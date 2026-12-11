"""Polite HTTP: identifiable UA, >=2s between requests, request budget, stop on 429/503/403."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from . import USER_AGENT

MIN_DELAY = 2.0
TIMEOUT = 15


class BudgetExceeded(RuntimeError):
    pass


class Stopped(RuntimeError):
    """Raised when a previous response asked us to back off (429/503/403)."""


@dataclass
class Response:
    status: int
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    retry_after: int | None = None
    headers: dict = field(default_factory=dict)


def _retry_after(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


class PoliteFetcher:
    def __init__(self, opener=None, sleep=time.sleep, clock=time.monotonic, budget: int = 60, delay: float = MIN_DELAY):
        self._open = opener or urllib.request.urlopen
        self._sleep, self._clock = sleep, clock
        self.budget, self.delay = budget, max(delay, MIN_DELAY)
        self.requests = 0
        self.stopped: str | None = None
        self.log: list[tuple[str, int]] = []
        self._last: float | None = None

    def get(self, url: str, etag: str | None = None, last_modified: str | None = None) -> Response:
        if self.stopped:
            raise Stopped(self.stopped)
        if self.requests >= self.budget:
            raise BudgetExceeded(f"request budget {self.budget} reached")
        if self._last is not None:
            self._sleep(max(self.delay - (self._clock() - self._last), 0.0))
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        req = urllib.request.Request(url, headers=headers, method="GET")
        self.requests += 1
        self._last = self._clock()
        try:
            resp = self._open(req, timeout=TIMEOUT)
            out = self._wrap(resp.status, resp.headers, resp.read())
            resp.close()
        except urllib.error.HTTPError as err:
            out = self._wrap(err.code, err.headers, b"")
        except (urllib.error.URLError, TimeoutError, OSError):
            out = Response(status=0)
        self._last = self._clock()
        self.log.append((url, out.status))
        if out.status in (403, 429, 503):
            self.stopped = f"HTTP {out.status} (Retry-After={out.retry_after})"
        return out

    @staticmethod
    def _wrap(status, headers, body) -> Response:
        get = headers.get if headers is not None else (lambda *_: None)
        return Response(
            status=status,
            body=body,
            etag=get("ETag"),
            last_modified=get("Last-Modified"),
            retry_after=_retry_after(get("Retry-After")),
        )
