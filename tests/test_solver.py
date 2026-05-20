from votee_guesser.feedback import parse_feedback  # type: ignore[import-not-found]
from votee_guesser.solver import (  # type: ignore[import-not-found]
    BEST_START_WORD,
    SolveAttempt,
    SolverError,
    feedback_for_answer,
    random_guess,
    select_next_guess,
    solve_puzzle_randomly,
    solve_puzzle,
)


def test_feedback_for_answer_handles_duplicate_letters_like_wordle():
    feedback = feedback_for_answer('alley', 'aptly')

    assert [item.result for item in feedback] == [
        'correct', 'present', 'absent', 'absent', 'correct']


def test_select_next_guess_prefers_more_informative_partition():
    guess = select_next_guess(
        candidates=['abcde', 'abfgh', 'ijfgh'],
        allowed_guesses=['xxxxx', 'abcde'],
    )

    assert guess == 'abcde'


def test_select_next_guess_uses_greedy_entropy_maximization():
    guess = select_next_guess(
        candidates=['abcde', 'abfgh', 'abijk', 'lmnop'],
        allowed_guesses=['abcde', 'xxxxx'],
    )

    assert guess == 'abcde'


def test_solve_puzzle_always_starts_with_best_start_word():
    guesses = []

    def make_guess(guess):
        guesses.append(guess)
        return feedback_for_answer(guess, 'acute')

    solve_puzzle(make_guess, candidates=['acute', BEST_START_WORD], max_attempts=1)

    assert guesses == [BEST_START_WORD]


def test_select_next_guess_uses_only_remaining_candidate_when_one_remains():
    guess = select_next_guess(
        candidates=['crane'], allowed_guesses=['frame', 'crane'])

    assert guess == 'crane'


def test_select_next_guess_bounds_exact_entropy_work_for_large_lists(monkeypatch):
    calls = []

    def fake_entropy(guess, candidates):
        calls.append(guess)
        return 1.0 if guess == calls[0] else 0.0

    monkeypatch.setattr('votee_guesser.solver._partition_entropy', fake_entropy)
    candidates = [f'aa{index:03d}' for index in range(700)]
    allowed = ['abcde'] + candidates

    guess = select_next_guess(candidates=candidates, allowed_guesses=allowed)

    assert guess == calls[0]
    assert 0 < len(calls) < len(allowed)


def test_solve_puzzle_recovers_with_fallback_candidates_when_primary_is_empty():
    def make_guess(guess):
        return feedback_for_answer(guess, 'acute')

    result = solve_puzzle(
        make_guess,
        candidates=[BEST_START_WORD],
        fallback_candidates=['acute', BEST_START_WORD],
        max_attempts=3,
    )

    assert result.status == 'solved'
    assert result.answer == 'acute'
    assert [attempt.guess for attempt in result.attempts] == [BEST_START_WORD, 'acute']


def test_random_guess_returns_requested_size():
    guess = random_guess(4)

    assert len(guess) == 4
    assert guess.isalpha()
    assert guess.islower()


def test_solve_puzzle_randomly_uses_random_same_size_guess():
    guesses = []

    def make_guess(guess):
        guesses.append(guess)
        return feedback_for_answer(guess, 'test')

    result = solve_puzzle_randomly(make_guess, size=4, max_attempts=1)

    assert result.status in {'solved', 'max_attempts'}
    assert len(guesses) == 1
    assert len(guesses[0]) == 4
    assert result.attempts[0].guess == guesses[0]


def test_solve_puzzle_randomly_reports_each_attempt():
    reported_attempts = []

    def make_guess(guess):
        return feedback_for_answer(guess, 'test')

    solve_puzzle_randomly(
        make_guess,
        size=4,
        max_attempts=1,
        on_attempt=reported_attempts.append,
    )

    assert len(reported_attempts) == 1
    assert isinstance(reported_attempts[0], SolveAttempt)
    assert reported_attempts[0].attempt_number == 1


def test_solve_puzzle_reports_each_attempt():
    reported_attempts = []

    def make_guess(guess):
        return feedback_for_answer(guess, 'crane')

    solve_puzzle(
        make_guess,
        candidates=['crane'],
        max_attempts=1,
        start_word='crane',
        on_attempt=reported_attempts.append,
    )

    assert len(reported_attempts) == 1
    assert reported_attempts[0].guess == 'crane'


def test_solve_puzzle_stops_when_word_is_solved():
    def make_guess(guess):
        assert guess == 'crane'
        return parse_feedback([
            {'slot': 0, 'guess': 'c', 'result': 'correct'},
            {'slot': 1, 'guess': 'r', 'result': 'correct'},
            {'slot': 2, 'guess': 'a', 'result': 'correct'},
            {'slot': 3, 'guess': 'n', 'result': 'correct'},
            {'slot': 4, 'guess': 'e', 'result': 'correct'},
        ])

    result = solve_puzzle(make_guess, candidates=['crane'], max_attempts=6, start_word='crane')

    assert result.status == 'solved'
    assert result.answer == 'crane'
    assert len(result.attempts) == 1
    assert result.attempts[0].remaining_count == 1


def test_solve_puzzle_stops_when_no_candidates_remain():
    def make_guess(guess):
        return parse_feedback([
            {'slot': index, 'guess': letter, 'result': 'absent'}
            for index, letter in enumerate(guess)
        ])

    result = solve_puzzle(make_guess, candidates=['crane'], max_attempts=6)

    assert result.status == 'no_candidates'
    assert result.answer is None
    assert result.attempts[0].remaining_count == 0


def test_solve_puzzle_stops_at_max_attempts():
    def make_guess(guess):
        return feedback_for_answer(guess, 'acute')

    result = solve_puzzle(make_guess, candidates=[
                          BEST_START_WORD, 'acute'], max_attempts=1)

    assert result.status == 'max_attempts'
    assert result.answer is None
    assert len(result.attempts) == 1


def test_solve_puzzle_rejects_empty_candidates():
    def make_guess(guess):
        raise AssertionError('make_guess should not be called')

    try:
        solve_puzzle(make_guess, candidates=[], max_attempts=6)
    except SolverError as exc:
        assert 'no candidate words loaded' in str(exc)
    else:
        raise AssertionError('expected SolverError')
