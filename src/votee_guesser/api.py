"""HTTP client for the Votee word guessing API."""

from __future__ import annotations

import json
from types import TracebackType
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from votee_guesser.feedback import FeedbackError, FeedbackItem, parse_feedback

DEFAULT_BASE_URL = 'https://wordle.votee.dev:8000'
DEFAULT_TIMEOUT_SECONDS = 10.0


class ResponseLike(Protocol):
    """Minimal response interface used so tests can inject fake HTTP responses."""

    status: int

    def __enter__(self) -> ResponseLike:
        """Enter the response context."""
        ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        """Exit the response context."""
        ...

    def read(self) -> bytes:
        """Read the response body."""
        ...


class OpenFunc(Protocol):
    def __call__(self, request: Request, *, timeout: float) -> ResponseLike:
        """Open an HTTP request with a timeout."""
        ...


class ApiError(RuntimeError):
    """Raised when the Votee API request or response fails."""


class VoteeApiClient:
    """Small HTTP client for `/random`, `/daily`, and `/word/{word}`.

    This module does not start an API server. It only lets the Python CLI call
    the public Votee service and keeps the networking code separate from the
    solver so tests can replace the opener with a fake one.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        opener: OpenFunc | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self.timeout = timeout
        self._opener = opener or urlopen

    def guess_random(self, guess: str, size: int = 5, seed: int | None = None) -> tuple[FeedbackItem, ...]:
        """Guess against a random puzzle."""
        query: dict[str, str | int] = {'guess': guess, 'size': size}
        if seed is not None:
            query['seed'] = seed

        return self._get('/random', query)

    def guess_daily(self, guess: str, size: int = 5) -> tuple[FeedbackItem, ...]:
        """Guess against the daily puzzle."""
        return self._get('/daily', {'guess': guess, 'size': size})

    def guess_word(self, word: str, guess: str) -> tuple[FeedbackItem, ...]:
        """Guess against a selected word."""
        return self._get(f'/word/{quote(word)}', {'guess': guess})

    def _get(self, path: str, query: dict[str, str | int]) -> tuple[FeedbackItem, ...]:
        url = f'{self.base_url}{path}?{urlencode(query)}'
        request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'votee_guesser/0.1.0'})

        try:
            with self._opener(request, timeout=self.timeout) as response:
                status = getattr(response, 'status', 200)
                if status != 200:
                    raise ApiError(f'Votee API returned HTTP {status}')

                raw_body = response.read()
        except HTTPError as exc:
            raise ApiError(f'Votee API returned HTTP {exc.code}') from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise ApiError(f'Votee API request failed: {exc}') from exc

        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError('Votee API returned malformed JSON') from exc

        # Keep response validation at the boundary so the solver only handles
        # trusted FeedbackItem values instead of raw API dictionaries.
        try:
            return parse_feedback(payload)
        except FeedbackError as exc:
            raise ApiError(f'Votee API returned unexpected API response: {exc}') from exc


def normalize_base_url(base_url: str) -> str:
    """Normalize API hosts, including documentation URLs copied from Redoc."""
    parsed = urlsplit(base_url.strip())
    if not parsed.scheme or not parsed.netloc:
        raise ApiError('base URL must include scheme and host')

    path = parsed.path.rstrip('/')
    if path in {'/redoc', '/docs'}:
        path = ''

    return urlunsplit((parsed.scheme, parsed.netloc, path, '', '')).rstrip('/')
