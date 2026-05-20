import json
from urllib.error import HTTPError, URLError

import pytest

from votee_guesser.api import ApiError, VoteeApiClient
from votee_guesser.feedback import FeedbackItem


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        if isinstance(self.payload, bytes):
            return self.payload

        return json.dumps(self.payload).encode('utf-8')


def test_guess_random_calls_random_endpoint_with_query_parameters():
    requests = []

    def opener(request, timeout):
        requests.append((request.full_url, timeout))
        return FakeResponse([
            {'slot': 0, 'guess': 'c', 'result': 'correct'},
            {'slot': 1, 'guess': 'r', 'result': 'absent'},
        ])

    client = VoteeApiClient('https://wordle.votee.dev:8000/redoc', timeout=3, opener=opener)

    feedback = client.guess_random('crane', size=5, seed=123)

    assert requests == [
        ('https://wordle.votee.dev:8000/random?guess=crane&size=5&seed=123', 3)
    ]
    assert feedback == (
        FeedbackItem(slot=0, letter='c', result='correct'),
        FeedbackItem(slot=1, letter='r', result='absent'),
    )


def test_guess_daily_calls_daily_endpoint():
    requests = []

    def opener(request, timeout):
        requests.append(request.full_url)
        return FakeResponse([])

    client = VoteeApiClient('https://example.test', opener=opener)

    client.guess_daily('slate', size=6)

    assert requests == ['https://example.test/daily?guess=slate&size=6']


def test_guess_word_encodes_selected_word_in_path():
    requests = []

    def opener(request, timeout):
        requests.append(request.full_url)
        return FakeResponse([])

    client = VoteeApiClient('https://example.test', opener=opener)

    client.guess_word('sp ace', 'crane')

    assert requests == ['https://example.test/word/sp%20ace?guess=crane']


def test_api_timeout_raises_api_error():
    def opener(request, timeout):
        raise URLError(TimeoutError('timed out'))

    client = VoteeApiClient('https://example.test', opener=opener)

    with pytest.raises(ApiError, match='request failed'):
        client.guess_daily('crane')


def test_api_non_200_raises_api_error():
    def opener(request, timeout):
        raise HTTPError(request.full_url, 500, 'server error', hdrs=None, fp=None)

    client = VoteeApiClient('https://example.test', opener=opener)

    with pytest.raises(ApiError, match='HTTP 500'):
        client.guess_daily('crane')


def test_api_malformed_json_raises_api_error():
    def opener(request, timeout):
        return FakeResponse(b'not-json')

    client = VoteeApiClient('https://example.test', opener=opener)

    with pytest.raises(ApiError, match='malformed JSON'):
        client.guess_daily('crane')


def test_api_unexpected_schema_raises_api_error():
    def opener(request, timeout):
        return FakeResponse({'detail': 'not a feedback list'})

    client = VoteeApiClient('https://example.test', opener=opener)

    with pytest.raises(ApiError, match='unexpected API response'):
        client.guess_daily('crane')
