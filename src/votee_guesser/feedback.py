"""Feedback parsing and candidate filtering for Wordle-style results."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Literal

ResultKind = Literal['absent', 'present', 'correct']
VALID_RESULTS = {'absent', 'present', 'correct'}


class FeedbackError(ValueError):
    """Raised when API feedback cannot be trusted or applied."""


@dataclass(frozen=True, slots=True)
class FeedbackItem:
    """One slot of feedback returned by the Votee API."""

    slot: int
    letter: str
    result: ResultKind


def parse_feedback(payload: object) -> tuple[FeedbackItem, ...]:
    """Validate and normalize a Votee API feedback payload."""
    if not isinstance(payload, list):
        raise FeedbackError('feedback payload must be a list')

    items: list[FeedbackItem] = []
    for raw_item in payload:
        if not isinstance(raw_item, dict):
            raise FeedbackError('unexpected feedback item')

        slot = raw_item.get('slot')
        guess = raw_item.get('guess')
        result = raw_item.get('result')
        if not isinstance(slot, int) or not isinstance(guess, str) or result not in VALID_RESULTS:
            raise FeedbackError('unexpected feedback item')

        letter = guess.lower()
        if len(letter) != 1 or not letter.isalpha():
            raise FeedbackError('feedback guess must be a single letter')

        items.append(FeedbackItem(slot=slot, letter=letter, result=result))

    return tuple(sorted(items, key=lambda item: item.slot))


def is_solved(feedback: Iterable[FeedbackItem]) -> bool:
    """Return True when every returned slot is correct."""
    items = tuple(feedback)
    return bool(items) and all(item.result == 'correct' for item in items)


def feedback_guess(feedback: Iterable[FeedbackItem]) -> str:
    """Reconstruct the guessed word from slot feedback."""
    return ''.join(item.letter for item in sorted(feedback, key=lambda item: item.slot))


def filter_candidates(candidates: Iterable[str], feedback: Iterable[FeedbackItem]) -> list[str]:
    """Keep only words that are still possible after the received feedback."""
    items = tuple(feedback)
    min_counts, max_counts = _letter_count_bounds(items)

    remaining: list[str] = []
    for candidate in candidates:
        word = candidate.lower()
        if _matches_slots(word, items) and _matches_counts(word, min_counts, max_counts):
            remaining.append(word)

    return remaining


def _letter_count_bounds(items: Iterable[FeedbackItem]) -> tuple[Counter[str], dict[str, int]]:
    min_counts: Counter[str] = Counter()
    absent_letters: set[str] = set()

    for item in items:
        if item.result == 'absent':
            absent_letters.add(item.letter)
            continue

        min_counts[item.letter] += 1

    # In Wordle-style duplicate handling, an absent duplicate means the answer
    # contains no more than the number of confirmed non-absent copies.
    max_counts = {letter: min_counts[letter] for letter in absent_letters}
    return min_counts, max_counts


def _matches_slots(word: str, items: Iterable[FeedbackItem]) -> bool:
    for item in items:
        if item.slot < 0 or item.slot >= len(word):
            return False

        if item.result == 'correct' and word[item.slot] != item.letter:
            return False

        if item.result in {'present', 'absent'} and word[item.slot] == item.letter:
            return False

    return True


def _matches_counts(word: str, min_counts: Counter[str], max_counts: dict[str, int]) -> bool:
    counts = Counter(word)
    for letter, minimum in min_counts.items():
        if counts[letter] < minimum:
            return False

    for letter, maximum in max_counts.items():
        if counts[letter] > maximum:
            return False

    return True
