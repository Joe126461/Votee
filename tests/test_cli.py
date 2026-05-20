import re

import votee_guesser.cli as cli  # type: ignore[import-not-found]
from votee_guesser.cli import main  # type: ignore[import-not-found]
from votee_guesser.feedback import parse_feedback  # type: ignore[import-not-found]
from votee_guesser.solver import BEST_START_WORD, SolveAttempt, SolveResult  # type: ignore[import-not-found]


class FakeClient:
    def __init__(self):
        self.calls = []

    def guess_random(self, guess, size=5, seed=None):
        self.calls.append(('random', guess, size, seed))
        return _correct_feedback(guess)

    def guess_daily(self, guess, size=5):
        self.calls.append(('daily', guess, size))
        return _correct_feedback(guess)

    def guess_word(self, word, guess):
        self.calls.append(('word', word, guess))
        return _correct_feedback(guess)


def test_main_random_solves_and_writes_trace_log(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    log_file = tmp_path / 'attempts.log'
    client = FakeClient()

    exit_code = main([
        'random',
        '--seed',
        '123',
        '--word-list',
        str(word_list),
        '--log-file',
        str(log_file),
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out
    log_text = log_file.read_text(encoding='utf-8')

    assert exit_code == 0
    assert client.calls == [('random', BEST_START_WORD, 5, 123)]
    assert 'Solved in 1 attempt' in output
    assert 'run_started_at=' in log_text
    assert 'attempt=1 at=' in log_text
    assert f'guess={BEST_START_WORD} remaining=0' in log_text
    assert 'status=solved attempts_used=1 solve_seconds=' in log_text
    assert re.search(r'solve_seconds=\d+\.\d{3}', log_text)


def test_main_appends_trace_log_in_logs_folder_by_default(tmp_path, monkeypatch):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)

    first_client = FakeClient()
    second_client = FakeClient()
    args = ['daily', '--word-list', str(word_list)]

    assert main(args, client_factory=lambda base_url, timeout: first_client) == 0
    assert main(args, client_factory=lambda base_url, timeout: second_client) == 0

    log_file = tmp_path / 'logs' / 'votee_guesser.log'
    log_text = log_file.read_text(encoding='utf-8')

    assert log_file.exists()
    assert log_text.count('run_started_at=') == 2
    assert log_text.count('status=solved attempts_used=1') == 2


def test_main_loads_fallback_candidates_for_default_word_list(monkeypatch, tmp_path):
    captured = {}

    def fake_solve_puzzle(make_guess, candidates, max_attempts=6, allowed_guesses=None, fallback_candidates=None, on_attempt=None):
        captured['candidates'] = candidates
        captured['fallback_candidates'] = fallback_candidates
        return SolveResult(status='solved', attempts=(), answer='acute')

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, 'load_word_list', lambda path, size=5: ['soare'])
    monkeypatch.setattr(cli, 'load_possible_word_list', lambda size=5: ['acute', 'soare'])
    monkeypatch.setattr(cli, 'solve_puzzle', fake_solve_puzzle)

    exit_code = main(['daily'], client_factory=lambda base_url, timeout: FakeClient())

    assert exit_code == 0
    assert captured == {
        'candidates': ['soare'],
        'fallback_candidates': ['acute', 'soare'],
    }


def test_main_prints_attempt_when_solver_reports_progress(monkeypatch, tmp_path, capsys):
    feedback = _correct_feedback(BEST_START_WORD)
    attempt = SolveAttempt(
        attempt_number=1,
        guess=BEST_START_WORD,
        feedback=feedback,
        remaining_count=1,
    )

    def fake_solve_puzzle(make_guess, candidates, max_attempts=6, allowed_guesses=None, fallback_candidates=None, on_attempt=None):
        assert on_attempt is not None
        on_attempt(attempt)
        return SolveResult(status='solved', attempts=(attempt,), answer=BEST_START_WORD)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, 'load_word_list', lambda path, size=5: [BEST_START_WORD])
    monkeypatch.setattr(cli, 'load_possible_word_list', lambda size=5: [BEST_START_WORD])
    monkeypatch.setattr(cli, 'solve_puzzle', fake_solve_puzzle)

    exit_code = main(['daily'], client_factory=lambda base_url, timeout: FakeClient())

    output = capsys.readouterr().out

    assert exit_code == 0
    assert output.count(f'Attempt 1: guess={BEST_START_WORD}') == 1
    assert 'Solved in 1 attempt' in output


def test_main_uses_random_guessing_for_non_default_size(monkeypatch, tmp_path, capsys):
    def fail_load_word_list(path, size=5):
        raise AssertionError('bundled word list should not be loaded')

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, 'load_word_list', fail_load_word_list)
    monkeypatch.setattr(cli, 'load_possible_word_list', fail_load_word_list)
    client = FakeClient()

    exit_code = main([
        'daily',
        '--size',
        '4',
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out

    assert exit_code == 0
    assert 'Warning:' in output
    assert 'not smart' in output
    assert len(client.calls) == 1
    assert client.calls[0][0] == 'daily'
    assert client.calls[0][2] == 4
    assert len(client.calls[0][1]) == 4


def test_main_defaults_random_guessing_to_100_attempts(monkeypatch, tmp_path):
    captured = {}

    def fake_solve_puzzle_randomly(make_guess, size, max_attempts=6, rng=None, on_attempt=None):
        captured['size'] = size
        captured['max_attempts'] = max_attempts
        return SolveResult(status='max_attempts', attempts=(), answer=None)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, 'solve_puzzle_randomly', fake_solve_puzzle_randomly)

    exit_code = main(['daily', '--size', '4'], client_factory=lambda base_url, timeout: FakeClient())

    assert exit_code == 1
    assert captured == {
        'size': 4,
        'max_attempts': 100,
    }


def test_main_respects_explicit_random_guessing_max_attempts(monkeypatch, tmp_path):
    captured = {}

    def fake_solve_puzzle_randomly(make_guess, size, max_attempts=6, rng=None, on_attempt=None):
        captured['max_attempts'] = max_attempts
        return SolveResult(status='max_attempts', attempts=(), answer=None)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, 'solve_puzzle_randomly', fake_solve_puzzle_randomly)

    exit_code = main([
        'daily',
        '--size',
        '4',
        '--max-attempts',
        '7',
    ], client_factory=lambda base_url, timeout: FakeClient())

    assert exit_code == 1
    assert captured == {'max_attempts': 7}


def test_main_word_mode_uses_selected_word_endpoint(tmp_path):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'word',
        'crane',
        '--word-list',
        str(word_list),
    ], client_factory=lambda base_url, timeout: client)

    assert exit_code == 0
    assert client.calls == [('word', 'crane', BEST_START_WORD)]


def test_main_word_mode_normalizes_selected_word_to_lowercase(tmp_path):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'word',
        'CRANE',
        '--word-list',
        str(word_list),
    ], client_factory=lambda base_url, timeout: client)

    assert exit_code == 0
    assert client.calls == [('word', 'crane', BEST_START_WORD)]


def test_main_returns_error_when_word_list_has_no_valid_words(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('toolong\n12345\n', encoding='utf-8')

    exit_code = main(['daily', '--word-list', str(word_list)])

    output = capsys.readouterr().out

    assert exit_code == 2
    assert 'no candidate words loaded' in output


def test_main_rejects_negative_max_attempts_before_request(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'daily',
        '--word-list',
        str(word_list),
        '--max-attempts',
        '-1',
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out

    assert exit_code == 2
    assert client.calls == []
    assert '--max-attempts must be at least 1' in output


def test_main_rejects_non_positive_size_before_request(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'daily',
        '--word-list',
        str(word_list),
        '--size',
        '0',
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out

    assert exit_code == 2
    assert client.calls == []
    assert '--size must be at least 1' in output


def test_main_rejects_non_positive_timeout_before_request(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'daily',
        '--word-list',
        str(word_list),
        '--timeout',
        '0',
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out

    assert exit_code == 2
    assert client.calls == []
    assert '--timeout must be greater than 0' in output


def test_main_rejects_selected_word_that_does_not_match_size(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'word',
        'toolong',
        '--word-list',
        str(word_list),
        '--size',
        '5',
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out

    assert exit_code == 2
    assert client.calls == []
    assert 'selected word length must match --size' in output


def test_main_rejects_selected_word_with_non_letters(tmp_path, capsys):
    word_list = tmp_path / 'words.txt'
    word_list.write_text('crane\n', encoding='utf-8')
    client = FakeClient()

    exit_code = main([
        'word',
        'cr4ne',
        '--word-list',
        str(word_list),
    ], client_factory=lambda base_url, timeout: client)

    output = capsys.readouterr().out

    assert exit_code == 2
    assert client.calls == []
    assert 'selected word must contain letters only' in output


def _correct_feedback(guess):
    return parse_feedback([
        {'slot': index, 'guess': letter, 'result': 'correct'}
        for index, letter in enumerate(guess)
    ])
