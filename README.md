# votee_guesser

`votee_guesser` is a Python program that automatically guesses Votee
Wordle-style words. You do not need to run your own API server. The program
calls the public Votee API from the provided OpenAPI contract.

Default API host: `https://wordle.votee.dev:8000`

## Project Layout

```text
Votee/
  README.md
  requirements.txt
  pyproject.toml
  logs/
    votee_guesser.log  # append-only trace output from local runs
  src/votee_guesser/
    __main__.py
    api.py       # HTTP client for the public Votee service, not a server
    cli.py       # command-line entry point and argument validation
    feedback.py  # API feedback parsing and candidate filtering
    solver.py    # word-list loading, fallback, random guessing, and entropy scoring
    data/words_5.txt
    data/possibleWords_5.txt
  tests/
```

## Requirements

- Python 3.11 or newer
- Internet access for live Votee API runs
- `pytest` for tests

The application uses only Python's standard library. `requirements.txt` contains
test tooling so a fresh environment can run the test suite.

## Installation

From PowerShell, go to the project directory:

```powershell
cd E:\Votee\Votee
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run this once for the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Install test requirements:

```powershell
python -m pip install -r requirements.txt
```

Optional: install the package in editable mode so `python -m votee_guesser`
works without setting `PYTHONPATH`:

```powershell
python -m pip install -e .
```

To confirm the environment is using the virtual environment, run:

```powershell
python -c "import sys; print(sys.executable)"
```

The printed path should include `E:\Votee\Votee\.venv`.

## Running With Python

Run from the project directory. If you did not run `pip install -e .`, set
`PYTHONPATH` so Python can find the package under `src`:

```powershell
$env:PYTHONPATH = "src"
```

Solve the daily puzzle:

```powershell
python -m votee_guesser daily
```

Solve a random puzzle:

```powershell
python -m votee_guesser random
```

Solve a seeded random puzzle:

```powershell
python -m votee_guesser random --seed 123
```

Solve against a selected word:

```powershell
python -m votee_guesser word crane
```

Use a custom word list and log file:

```powershell
python -m votee_guesser random --word-list .\src\votee_guesser\data\words_5.txt --log-file .\logs\votee_guesser.log
```

Useful options:

```powershell
python -m votee_guesser daily --size 5 --max-attempts 6 --timeout 10 --base-url https://wordle.votee.dev:8000
```

Only 5-letter datasets are bundled. If you run a different size without
`--word-list`, the program warns that the guess is not smart and uses simple
random guesses for that size:

```powershell
python -m votee_guesser daily --size 4
```

The default maximum attempts is `6` for smart word-list solving and `100` for
the random fallback. Passing `--max-attempts` overrides either default.

After `pip install -e .`, you can omit `PYTHONPATH` and use the same commands.

## Optional Console Command

If you installed with `pip install -e .`, you can also run:

```powershell
votee_guesser daily
votee_guesser random --seed 123
votee_guesser word crane
```

## Input Validation

The program validates common bad inputs before making a request:

- `--max-attempts` must be at least `1`
- `--size` must be at least `1`
- `--timeout` must be greater than `0`
- `word` mode normalizes uppercase selected words to lowercase
- `word` mode requires the selected word length to match `--size`
- `word` mode requires the selected word to contain letters only

Set the API host with an environment variable:

```powershell
$env:VOTEE_BASE_URL = "https://wordle.votee.dev:8000"
```

If you paste a documentation URL such as
`https://wordle.votee.dev:8000/redoc`, the client normalizes it to
`https://wordle.votee.dev:8000`.

## Trace Log

Attempts are printed to the terminal in real time as soon as API feedback is
received. The final solved/stopped summary prints after the run completes.

Every run writes a trace log. The default path is
`logs/votee_guesser.log`. The program creates the `logs` folder
automatically if it does not exist.

Logs are append-only. Each run adds a new block instead of replacing old
content, so you can trace multiple solves in the same file.

Example:

```text
run_started_at=2026-05-21T06:15:00+00:00
mode=word size=5 max_attempts=6 base_url=https://wordle.votee.dev:8000
attempt=1 at=2026-05-21T06:15:00+00:00 guess=arise remaining=5 feedback=pcaac
attempt=2 at=2026-05-21T06:15:01+00:00 guess=craft remaining=1 feedback=cccaa
attempt=3 at=2026-05-21T06:15:01+00:00 guess=crane remaining=1 feedback=ccccc
run_finished_at=2026-05-21T06:15:01+00:00 status=solved attempts_used=3 solve_seconds=1.238 answer=crane
```

Feedback letters:

- `a`: absent
- `p`: present
- `c`: correct

`solve_seconds` is the measured time spent solving the puzzle, including API
requests. `attempts_used` is the number of guesses sent for that run.

## Core Solve Algorithm

The program uses candidate filtering plus greedy entropy maximization.

1. Always start with `slate`, the fixed high-information opener.
2. Load the primary candidate list from `words_5.txt`.
3. Send the guess to the Votee API.
4. Parse the returned slot feedback.
5. Remove impossible words from the candidate list.
6. If the primary list becomes empty, replay all previous feedback against
   `possibleWords_5.txt` and continue from that wider fallback list.
7. Print each attempt immediately, then stop when solved, no candidates remain,
   or `--max-attempts` is reached.

After the opening guess, each possible guess is scored by simulating how every
remaining candidate would answer that guess. Those simulated answers form
feedback buckets. The solver computes Shannon entropy for the buckets:

```text
entropy = -sum(probability(bucket) * log2(probability(bucket)))
```

The solver greedily chooses the word with the highest entropy, because a
higher-entropy guess is expected to split the remaining candidates into more
useful groups and remove more uncertainty after the next API response.

For large candidate sets, the solver first ranks guesses with a cheap
letter-frequency heuristic, then computes exact feedback entropy only for the
best bounded pool. This keeps the first few guesses responsive with the large
bundled word files while still using entropy to choose the final guess.

Duplicate letters are handled with Wordle-style count rules. For example, if a
guess contains two copies of a letter and one copy is marked `absent`, the
solver does not simply ban the letter. It uses the non-absent copies to infer
the maximum number of times that letter can appear.

## Running Tests

From `E:\Votee\Votee`:

```powershell
python -m pytest
```

The tests cover:

- feedback parsing and schema validation
- duplicate-letter filtering
- entropy solver scoring, fallback replay, and stopping conditions
- invalid CLI input handling
- API timeout, HTTP error, malformed JSON, and unexpected schema handling
- CLI argument flow and log output
- non-5-letter random fallback behavior
- real-time attempt progress callbacks
- `python -m votee_guesser` without package installation

## Known Limitations

- Only 5-letter words are bundled. Other word sizes use random guessing unless
  you provide a matching custom word list.
- The solver falls back from `words_5.txt` to `possibleWords_5.txt`, but it can
  still stop with `no_candidates` if neither file can explain the API feedback.
- Automated tests mock the API; live API behavior depends on network access and
the remote service.

## Data source

- [https://github.com/tabatkins/wordle-list/words.txt](https://github.com/tabatkins/wordle-list.git)

