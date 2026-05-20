"""Efficient candidate-filtering solver for Votee word puzzles."""

from __future__ import annotations

import random as random_module
import string
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib import resources
from math import log2
from pathlib import Path

from votee_guesser.feedback import FeedbackItem, ResultKind, feedback_guess, filter_candidates, is_solved

GuessFunc = Callable[[str], tuple[FeedbackItem, ...]]
SolveStatus = str
BEST_START_WORD = 'slate'
# Exact entropy is O(allowed guesses * remaining candidates), so large lists
# use a fast prefilter before doing the more expensive bucket simulation.
MAX_EXACT_ENTROPY_PAIRS = 250_000
LARGE_LIST_GUESS_POOL = 128


class SolverError(ValueError):
    """Raised when the solver cannot start with the provided configuration."""


@dataclass(frozen=True, slots=True)
class SolveAttempt:
    """One request/response cycle during a solve."""

    attempt_number: int
    guess: str
    feedback: tuple[FeedbackItem, ...]
    remaining_count: int


AttemptCallback = Callable[[SolveAttempt], None]


@dataclass(frozen=True, slots=True)
class SolveResult:
    """Final outcome of a solve run."""

    status: SolveStatus
    attempts: tuple[SolveAttempt, ...]
    answer: str | None


def load_word_list(path: str | None = None, size: int = 5) -> list[str]:
    """Load candidate words from a custom path or the bundled list."""
    if path:
        raw_words = Path(path).read_text(encoding='utf-8').splitlines()
    else:
        resource = resources.files('votee_guesser').joinpath(
            f'data/words_{size}.txt')
        raw_words = resource.read_text(encoding='utf-8').splitlines()

    return normalize_words(raw_words, size=size)


def load_possible_word_list(size: int = 5) -> list[str]:
    """Load the wider fallback word list bundled with the package."""
    resource = resources.files('votee_guesser').joinpath(
        f'data/possibleWords_{size}.txt')
    raw_words = resource.read_text(encoding='utf-8').splitlines()
    return normalize_words(raw_words, size=size)


def normalize_words(words: Iterable[str], size: int = 5) -> list[str]:
    """Normalize and deduplicate words while preserving sorted determinism."""
    normalized = {
        word.strip().lower()
        for word in words
        if len(word.strip()) == size and word.strip().isalpha()
    }
    return sorted(normalized)


def feedback_for_answer(guess: str, answer: str) -> tuple[FeedbackItem, ...]:
    """Simulate Votee/Wordle feedback for scoring candidate guesses."""
    guess = guess.lower()
    answer = answer.lower()
    if len(guess) != len(answer):
        raise SolverError('guess and answer must have the same length')

    results: list[ResultKind] = ['absent'] * len(guess)
    unmatched_answer_letters: Counter[str] = Counter()

    # First pass reserves exact matches. Present/absent decisions happen later
    # so duplicate letters follow Wordle count rules.
    for index, letter in enumerate(guess):
        if letter == answer[index]:
            results[index] = 'correct'
            continue

        unmatched_answer_letters[answer[index]] += 1

    # Second pass marks present letters only while unmatched answer copies
    # remain, preventing extra duplicate letters from being over-counted.
    for index, letter in enumerate(guess):
        if results[index] == 'correct':
            continue

        if unmatched_answer_letters[letter] > 0:
            results[index] = 'present'
            unmatched_answer_letters[letter] -= 1

    return tuple(
        FeedbackItem(slot=index, letter=letter, result=results[index])
        for index, letter in enumerate(guess)
    )


def select_next_guess(candidates: Iterable[str], allowed_guesses: Iterable[str] | None = None) -> str:
    """Choose the guess that maximizes expected feedback entropy."""
    candidate_words = tuple(sorted(set(candidates)))
    if not candidate_words:
        raise SolverError('no candidate words loaded')

    allowed_words = tuple(sorted(set(allowed_guesses or candidate_words)))
    candidate_set = set(candidate_words)
    if len(candidate_words) == 1:
        return candidate_words[0]

    guess_pool = _bounded_guess_pool(allowed_words, candidate_words)
    # Prefer high-entropy guesses. Ties favor actual candidates, then the
    # cheaper frequency score, then lexical order for deterministic results.
    scored_guesses = [
        (_partition_entropy(guess, candidate_words), guess in candidate_set, guess)
        for guess in guess_pool
    ]
    return max(scored_guesses, key=lambda item: (item[0], item[1], _frequency_prefilter_score(item[2], candidate_words), item[2]))[2]


def random_guess(size: int, rng: random_module.Random | None = None) -> str:
    """Build a simple random lowercase guess for sizes without bundled data."""
    if size < 1:
        raise SolverError('size must be at least 1')

    generator = rng or random_module
    return ''.join(generator.choice(string.ascii_lowercase) for _ in range(size))


def solve_puzzle_randomly(
    make_guess: GuessFunc,
    size: int,
    max_attempts: int = 100,
    rng: random_module.Random | None = None,
    on_attempt: AttemptCallback | None = None,
) -> SolveResult:
    """Solve with uninformed random guesses when no word dataset is available."""
    if max_attempts < 1:
        raise SolverError('max_attempts must be at least 1')

    attempts: list[SolveAttempt] = []
    for attempt_number in range(1, max_attempts + 1):
        # Non-5-letter puzzles have no bundled vocabulary, so this path cannot
        # filter candidates. It simply keeps trying same-size letter strings.
        guess = random_guess(size, rng=rng)
        feedback = make_guess(guess)
        attempt = SolveAttempt(
            attempt_number=attempt_number,
            guess=guess,
            feedback=feedback,
            remaining_count=0,
        )
        attempts.append(attempt)
        if on_attempt:
            # Let the CLI stream progress immediately instead of waiting for
            # the final SolveResult.
            on_attempt(attempt)

        if is_solved(feedback):
            return SolveResult(status='solved', attempts=tuple(attempts), answer=feedback_guess(feedback))

    return SolveResult(status='max_attempts', attempts=tuple(attempts), answer=None)


def solve_puzzle(
    make_guess: GuessFunc,
    candidates: Iterable[str],
    max_attempts: int = 6,
    allowed_guesses: Iterable[str] | None = None,
    fallback_candidates: Iterable[str] | None = None,
    start_word: str = BEST_START_WORD,
    on_attempt: AttemptCallback | None = None,
) -> SolveResult:
    """Solve a puzzle by repeatedly guessing and narrowing candidates."""
    if max_attempts < 1:
        raise SolverError('max_attempts must be at least 1')

    remaining = tuple(sorted(set(candidates)))
    if not remaining:
        raise SolverError('no candidate words loaded')

    allowed_set = set(allowed_guesses or remaining)
    if len(start_word) == len(remaining[0]):
        allowed_set.add(start_word)

    allowed = tuple(sorted(allowed_set))
    fallback_words = tuple(sorted(set(fallback_candidates or ())))
    attempts: list[SolveAttempt] = []
    feedback_history: list[tuple[FeedbackItem, ...]] = []
    has_used_fallback = False

    for attempt_number in range(1, max_attempts + 1):
        if attempt_number == 1 and len(start_word) == len(remaining[0]) and start_word in allowed:
            guess = start_word
        else:
            guess = select_next_guess(remaining, allowed)

        feedback = make_guess(guess)
        feedback_history.append(feedback)
        remaining = tuple(filter_candidates(remaining, feedback))
        if not remaining and fallback_words and not has_used_fallback:
            # The primary list is conservative. If the API answer is outside
            # it, replay all known feedback against the wider allowed list once.
            has_used_fallback = True
            remaining = _replay_feedback(fallback_words, feedback_history)
            allowed = tuple(sorted(set(allowed).union(fallback_words)))

        attempt = SolveAttempt(
            attempt_number=attempt_number,
            guess=guess,
            feedback=feedback,
            remaining_count=len(remaining),
        )
        attempts.append(attempt)
        if on_attempt:
            # Report after filtering/fallback replay so remaining_count matches
            # the state the next guess will use.
            on_attempt(attempt)

        if is_solved(feedback):
            return SolveResult(status='solved', attempts=tuple(attempts), answer=feedback_guess(feedback))

        if not remaining:
            return SolveResult(status='no_candidates', attempts=tuple(attempts), answer=None)

    return SolveResult(status='max_attempts', attempts=tuple(attempts), answer=None)


def _bounded_guess_pool(allowed_words: tuple[str, ...], candidate_words: tuple[str, ...]) -> tuple[str, ...]:
    if len(allowed_words) * len(candidate_words) <= MAX_EXACT_ENTROPY_PAIRS:
        return allowed_words

    candidate_set = set(candidate_words)
    ranked = sorted(
        allowed_words,
        key=lambda word: (_frequency_prefilter_score(
            word, candidate_words), word in candidate_set, word),
        reverse=True,
    )
    return tuple(ranked[:LARGE_LIST_GUESS_POOL])


def _frequency_prefilter_score(guess: str, candidates: tuple[str, ...]) -> float:
    positional_counts = [Counter(word[index] for word in candidates)
                         for index in range(len(guess))]
    global_counts = Counter(
        letter for word in candidates for letter in set(word))
    seen: set[str] = set()
    score = 0.0

    for index, letter in enumerate(guess):
        score += positional_counts[index][letter] / len(candidates)
        if letter not in seen:
            score += global_counts[letter] / len(candidates)
            seen.add(letter)

    return score


def _partition_entropy(guess: str, candidates: tuple[str, ...]) -> float:
    buckets: dict[tuple[str, ...], int] = defaultdict(int)
    for answer in candidates:
        signature = tuple(
            item.result for item in feedback_for_answer(guess, answer))
        buckets[signature] += 1

    total = len(candidates)
    return -sum((size / total) * log2(size / total) for size in buckets.values())


def _replay_feedback(candidates: tuple[str, ...], feedback_history: Iterable[tuple[FeedbackItem, ...]]) -> tuple[str, ...]:
    remaining = tuple(candidates)
    for feedback in feedback_history:
        remaining = tuple(filter_candidates(remaining, feedback))

    return remaining
