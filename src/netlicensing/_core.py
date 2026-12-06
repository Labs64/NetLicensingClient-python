"""Pure retry-policy logic (no I/O) shared by the transport layers."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Decides whether and how long to wait before another attempt.

    ``attempt`` is the zero-based index of the attempt that just failed.
    """

    retries: int
    backoff: float
    max_retry_after: float

    def should_retry(self, method: str, status: int | None, attempt: int, *, network_error: bool = False) -> bool:
        """Network/timeout errors retry for every method; status codes only for idempotent methods."""

        if attempt >= max(self.retries, 0):
            return False
        if network_error:
            return True
        return status in RETRYABLE_STATUS and method.upper() in IDEMPOTENT_METHODS

    def exceeds_cap(self, retry_after: float | None) -> bool:
        """True when the server asks for a longer wait than we are willing to sleep."""

        return retry_after is not None and retry_after > self.max_retry_after

    def delay(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            return retry_after
        return self.backoff * (2**attempt) if self.backoff > 0 else 0.0


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    """Parse a ``Retry-After`` header (seconds or HTTP-date) into seconds; invalid -> ``None``."""

    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
        return max(seconds, 0.0)
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds
