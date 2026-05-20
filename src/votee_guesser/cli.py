"""Command-line interface for the Votee word guesser."""

from __future__ import annotations

import argparse
import os
import random
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from votee_guesser.api import DEFAULT_BASE_URL, DEFAULT_TIMEOUT_SECONDS, ApiError, VoteeApiClient
from votee_guesser.feedback import FeedbackItem
from votee_guesser.solver import (
    SolverError,
    SolveResult,
    load_possible_word_list,
    load_word_list,
    solve_puzzle,
    solve_puzzle_randomly,
)

ClientFactory = Callable[[str, float], VoteeApiClient]
SMART_DEFAULT_MAX_ATTEMPTS = 6
RANDOM_DEFAULT_MAX_ATTEMPTS = 100


def main(argv: Sequence[str] | None = None, client_factory: ClientFactory | None = None) -> int:
    """Run the Votee guesser CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        _validate_args(args)
        factory = client_factory or (
            lambda base_url, timeout: VoteeApiClient(base_url, timeout=timeout))
        client = factory(args.base_url, args.timeout)
        run_started_at = _utc_now()
        solve_started = time.perf_counter()
        make_guess = _build_guess_func(args, client)
        if _uses_random_guessing(args):
            # Bundled datasets exist only for size 5. Without a custom list,
            # fall back to visible, uninformed guesses instead of crashing.
            print(
                f'Warning: no bundled dataset exists for size {args.size}; '
                'using random guesses, so the guess is not smart.'
            )
            result = solve_puzzle_randomly(
                make_guess=make_guess,
                size=args.size,
                max_attempts=args.max_attempts,
                rng=random.Random(
                    args.seed) if args.mode == 'random' else None,
                on_attempt=_print_attempt,
            )
        else:
            candidates = load_word_list(args.word_list, size=args.size)
            if not candidates:
                raise SolverError('no candidate words loaded')
            # Custom word lists are treated as authoritative. The bundled fallback
            # is only used with the default list to recover uncommon API answers.
            fallback_candidates = None if args.word_list else load_possible_word_list(
                size=args.size)
            result = solve_puzzle(
                make_guess=make_guess,
                candidates=candidates,
                fallback_candidates=fallback_candidates,
                max_attempts=args.max_attempts,
                on_attempt=_print_attempt,
            )
        solve_seconds = time.perf_counter() - solve_started
        run_finished_at = _utc_now()
    except (ApiError, SolverError, OSError) as exc:
        print(f'Error: {exc}')
        return 2

    _print_result(result, solve_seconds)
    _write_log(Path(args.log_file), args, result,
               run_started_at, run_finished_at, solve_seconds)
    return 0 if result.status == 'solved' else 1


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(
        prog='votee_guesser',
        description='Automatically guess Votee Wordle-style words.',
    )
    subparsers = parser.add_subparsers(dest='mode', required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--size', type=int, default=5,
                        help='word size to solve, default: 5')
    common.add_argument('--max-attempts', type=int,
                        help='maximum guesses before stopping')
    common.add_argument('--base-url', default=os.getenv('VOTEE_BASE_URL',
                        DEFAULT_BASE_URL), help='Votee API base URL')
    common.add_argument('--timeout', type=float,
                        default=DEFAULT_TIMEOUT_SECONDS, help='HTTP timeout in seconds')
    common.add_argument(
        '--word-list', help='path to a newline-delimited candidate word list')
    common.add_argument('--log-file', default='logs/votee_guesser.log',
                        help='path for the attempt trace log')

    random_parser = subparsers.add_parser(
        'random', parents=[common], help='solve a random puzzle')
    random_parser.add_argument(
        '--seed', type=int, help='optional random puzzle seed')

    subparsers.add_parser(
        'daily', parents=[common], help='solve the daily puzzle')

    word_parser = subparsers.add_parser(
        'word', parents=[common], help='solve a selected word')
    word_parser.add_argument(
        'word', help='target word for the /word/{word} endpoint')
    return parser


def _build_guess_func(args: argparse.Namespace, client: VoteeApiClient):
    """Adapt each CLI mode to the single-argument callback expected by solver."""
    if args.mode == 'random':
        return lambda guess: client.guess_random(guess, size=args.size, seed=args.seed)

    if args.mode == 'daily':
        return lambda guess: client.guess_daily(guess, size=args.size)

    return lambda guess: client.guess_word(args.word, guess)


def _validate_args(args: argparse.Namespace) -> None:
    if args.size < 1:
        raise SolverError('--size must be at least 1')

    if args.max_attempts is None:
        # Smart solving should stay Wordle-like, but random fallback needs more
        # tries because it has no candidate knowledge.
        args.max_attempts = RANDOM_DEFAULT_MAX_ATTEMPTS if _uses_random_guessing(args) else SMART_DEFAULT_MAX_ATTEMPTS

    if args.max_attempts < 1:
        raise SolverError('--max-attempts must be at least 1')

    if args.timeout <= 0:
        raise SolverError('--timeout must be greater than 0')

    if args.mode != 'word':
        return

    # The API path should receive a normalized target word, while guesses remain
    # generated by the solver.
    args.word = args.word.lower()
    if not args.word.isalpha():
        raise SolverError('selected word must contain letters only')

    if len(args.word) != args.size:
        raise SolverError('selected word length must match --size')


def _uses_random_guessing(args: argparse.Namespace) -> bool:
    return args.size != 5 and not args.word_list


def _print_result(result: SolveResult, solve_seconds: float) -> None:
    attempts_used = len(result.attempts)
    if result.status == 'solved':
        suffix = 'attempt' if attempts_used == 1 else 'attempts'
        print(
            f'Solved in {attempts_used} {suffix} ({solve_seconds:.3f}s): {result.answer}')
        return

    print(
        f'Stopped with status={result.status} after {attempts_used} attempts ({solve_seconds:.3f}s)')


def _print_attempt(attempt) -> None:
    """Print one attempt immediately after API feedback arrives."""
    print(
        f'Attempt {attempt.attempt_number}: '
        f'guess={attempt.guess} feedback={_feedback_marks(attempt.feedback)} '
        f'remaining={attempt.remaining_count}',
        flush=True,
    )


def _write_log(
    path: Path,
    args: argparse.Namespace,
    result: SolveResult,
    run_started_at: str,
    run_finished_at: str,
    solve_seconds: float,
) -> None:
    """Append a plain-text trace so failed or partial runs can be inspected."""
    lines = [
        f'run_started_at={run_started_at}',
        f'mode={args.mode} size={args.size} max_attempts={args.max_attempts} base_url={args.base_url}',
    ]
    for attempt in result.attempts:
        lines.append(
            f'attempt={attempt.attempt_number} at={_utc_now()} guess={attempt.guess} '
            f'remaining={attempt.remaining_count} feedback={_feedback_marks(attempt.feedback)}'
        )

    lines.append(
        f'run_finished_at={run_finished_at} status={result.status} '
        f'attempts_used={len(result.attempts)} solve_seconds={solve_seconds:.3f} answer={result.answer or ""}'
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as log_file:
        log_file.write('\n'.join(lines) + '\n\n')


def _feedback_marks(feedback: tuple[FeedbackItem, ...]) -> str:
    marks = {'absent': 'a', 'present': 'p', 'correct': 'c'}
    return ''.join(marks[item.result] for item in feedback)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


if __name__ == '__main__':
    raise SystemExit(main())
