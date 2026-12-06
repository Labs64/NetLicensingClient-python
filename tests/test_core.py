from __future__ import annotations

from datetime import UTC, datetime

import pytest

from netlicensing._core import RetryPolicy, parse_retry_after

POLICY = RetryPolicy(retries=2, backoff=0.25, max_retry_after=60.0)


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS", "get"])
def test_idempotent_methods_retry_retryable_status(method, status):
    assert POLICY.should_retry(method, status, 0)


@pytest.mark.parametrize("status", [408, 429, 500, 503])
@pytest.mark.parametrize("method", ["POST", "DELETE", "PUT"])
def test_writes_never_retry_on_status(method, status):
    assert not POLICY.should_retry(method, status, 0)


def test_non_retryable_status_not_retried():
    assert not POLICY.should_retry("GET", 400, 0)
    assert not POLICY.should_retry("GET", 404, 0)


def test_network_errors_retry_for_all_methods():
    assert POLICY.should_retry("POST", None, 0, network_error=True)


def test_attempts_capped_at_retries_plus_one():
    assert POLICY.should_retry("GET", 503, 1)
    assert not POLICY.should_retry("GET", 503, 2)
    assert not RetryPolicy(0, 0.25, 60).should_retry("GET", 503, 0)


def test_delay_exponential_without_retry_after():
    assert POLICY.delay(0) == 0.25
    assert POLICY.delay(2) == 1.0
    assert RetryPolicy(2, 0, 60).delay(3) == 0.0


def test_delay_prefers_retry_after():
    assert POLICY.delay(0, 2.0) == 2.0


def test_exceeds_cap():
    assert POLICY.exceeds_cap(300)
    assert not POLICY.exceeds_cap(60)
    assert not POLICY.exceeds_cap(None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2", 2.0),
        ("0", 0.0),
        ("1.5", 1.5),
        (" 300 ", 300.0),
        (None, None),
        ("", None),
        ("-1", None),
        ("soon", None),
        ("nan", None),
        ("inf", None),
    ],
)
def test_parse_retry_after_seconds(value, expected):
    assert parse_retry_after(value) == expected


def test_parse_retry_after_http_date():
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert parse_retry_after("Thu, 01 Jan 2026 00:00:30 GMT", now=now) == 30.0
    assert parse_retry_after("Wed, 31 Dec 2025 23:00:00 GMT", now=now) == 0.0


def test_parse_retry_after_garbage_date():
    assert parse_retry_after("Not, 99 Foo 2026 25:61:61 GMT") is None
