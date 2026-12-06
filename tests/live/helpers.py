"""Network-free helpers of the live suite (unit-tested in tests/test_live_helpers.py)."""

from __future__ import annotations

import asyncio
import re
import threading
import time
import uuid

import httpx

PREFIX_ROOT = "PYTEST-"
DEFAULT_SWEEP_MAX_AGE = 7200.0
DEFAULT_WRITE_DELAY = 0.5

_STAMPED = re.compile(r"^PYTEST-([0-9a-z]{1,13})-([0-9a-f]{8})(?:-|$)")
_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"


def to_base36(value: int) -> str:
    if value < 0:
        raise ValueError("negative")
    digits = ""
    while True:
        value, rem = divmod(value, 36)
        digits = _ALPHABET[rem] + digits
        if not value:
            return digits


def new_session_prefix(now: float | None = None) -> str:
    """``PYTEST-<utc-epoch-seconds-base36>-<uuid8>``."""

    stamp = int(time.time() if now is None else now)
    return f"{PREFIX_ROOT}{to_base36(stamp)}-{uuid.uuid4().hex[:8]}"


def parse_stamp(number: str) -> int | None:
    """Embedded epoch seconds of a stamped ``PYTEST-`` number; ``None`` for anything else (never swept)."""

    match = _STAMPED.match(number)
    return int(match.group(1), 36) if match else None


def is_stale(number: str, *, now: float, max_age: float) -> bool:
    """True only for a stamped ``PYTEST-`` number older than ``max_age`` seconds."""

    stamp = parse_stamp(number)
    return stamp is not None and now - stamp > max_age


def belongs_to(number: str | None, session_prefix: str) -> bool:
    return isinstance(number, str) and (number == session_prefix or number.startswith(session_prefix + "-"))


class WritePacer:
    """Enforces a minimum delay between write (non-GET) requests, process-wide."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self._last = 0.0
        self._lock = threading.Lock()

    def wait_time(self) -> float:
        with self._lock:
            now = time.monotonic()
            wait = max(0.0, self._last + self.delay - now)
            self._last = now + wait
            return wait


def _is_write(request: httpx.Request) -> bool:
    return request.method not in ("GET", "HEAD", "OPTIONS")


class PacedTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, pacer: WritePacer) -> None:
        self._inner = inner
        self._pacer = pacer

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if _is_write(request):
            time.sleep(self._pacer.wait_time())
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


class PacedAsyncTransport(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport, pacer: WritePacer) -> None:
        self._inner = inner
        self._pacer = pacer

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if _is_write(request):
            await asyncio.sleep(self._pacer.wait_time())
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()
