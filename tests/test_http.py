import urllib.error
from email.message import Message

import pytest

from dailybrief.http import FetchError, HttpClient

SETTINGS = {
    "user_agent": "DailyBriefBot/test",
    "timeout_seconds": 5,
    "retries": 2,
    "backoff_seconds": 1,
    "min_interval_seconds": 1,
    "host_intervals": {"slow.example": 3},
}


class Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def http_error(code, retry_after=None):
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://x.example", code, "error", headers, None)


def client_with(answers, sleeps):
    calls = []

    def opener(request, timeout):
        calls.append(request)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Response(answer)

    return HttpClient(SETTINGS, opener=opener, sleep=sleeps.append, clock=lambda: 0.0), calls


def test_retries_then_succeeds_and_sends_user_agent():
    sleeps = []
    client, calls = client_with([http_error(503), b"ok"], sleeps)
    assert client.get("https://x.example/feed") == b"ok"
    assert calls[0].get_header("User-agent") == "DailyBriefBot/test"
    assert len(calls) == 2


def test_gives_up_after_limited_retries():
    client, calls = client_with([http_error(500)] * 3, [])
    with pytest.raises(FetchError, match="HTTP 500"):
        client.get("https://x.example/feed")
    assert len(calls) == 3


def test_client_errors_are_not_retried():
    client, calls = client_with([http_error(404)], [])
    with pytest.raises(FetchError, match="HTTP 404"):
        client.get("https://x.example/feed")
    assert len(calls) == 1


def test_retry_after_is_respected():
    sleeps = []
    client, _ = client_with([http_error(429, "7"), b"ok"], sleeps)
    client.get("https://x.example/feed")
    assert 7 in sleeps


def test_per_host_pacing():
    sleeps = []
    client, _ = client_with([b"a", b"b"], sleeps)
    client.get("https://slow.example/1")
    client.get("https://slow.example/2")
    assert sleeps == [3.0]


def test_only_http_urls():
    client, _ = client_with([], [])
    with pytest.raises(FetchError):
        client.get("file:///etc/passwd")
