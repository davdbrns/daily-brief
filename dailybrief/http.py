"""A small, polite HTTP client: timeouts, limited retries, per-host pacing, one User-Agent."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER = 60


class FetchError(RuntimeError):
    """A request failed after all retries. The message is shown in the source status."""


class HttpClient:
    def __init__(self, settings: dict, *, opener=urllib.request.urlopen, sleep=time.sleep, clock=time.monotonic):
        self.user_agent = settings["user_agent"]
        self.timeout = settings["timeout_seconds"]
        self.retries = settings["retries"]
        self.backoff = settings["backoff_seconds"]
        self.min_interval = settings["min_interval_seconds"]
        self.host_intervals = settings.get("host_intervals", {})
        self._open, self._sleep, self._clock = opener, sleep, clock
        self._last_request: dict[str, float] = {}

    def _pace(self, host: str) -> None:
        interval = self.host_intervals.get(host, self.min_interval)
        last = self._last_request.get(host)
        if last is not None:
            wait = interval - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request[host] = self._clock()

    def get(self, url: str) -> bytes:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise FetchError(f"refusing non-http URL {url!r}")
        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "identity"})
        error = "unknown error"
        for attempt in range(self.retries + 1):
            self._pace(parts.hostname or "")
            delay = self.backoff * (2**attempt)
            try:
                with self._open(request, timeout=self.timeout) as response:
                    return response.read()
            except urllib.error.HTTPError as exc:
                error = f"HTTP {exc.code}"
                if exc.code not in RETRY_STATUS:
                    break
                retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
                if retry_after.isdigit():
                    delay = min(int(retry_after), MAX_RETRY_AFTER)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                reason = getattr(exc, "reason", exc)
                error = f"network error: {reason}"
            if attempt < self.retries:
                self._sleep(delay)
        raise FetchError(error)
