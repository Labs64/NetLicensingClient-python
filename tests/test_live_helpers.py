"""Offline tests of the live suite's pure helpers (no network)."""

from __future__ import annotations

import httpx
import pytest

from tests.live.helpers import (
    PacedTransport,
    WritePacer,
    belongs_to,
    is_stale,
    new_session_prefix,
    parse_stamp,
    to_base36,
)

NOW = 1_800_000_000


def test_prefix_roundtrip():
    prefix = new_session_prefix(NOW)
    assert prefix.startswith("PYTEST-")
    assert parse_stamp(f"{prefix}-P-1") == NOW
    assert parse_stamp(prefix) == NOW
    assert to_base36(35) == "z" and to_base36(36) == "10" and to_base36(0) == "0"


@pytest.mark.parametrize(
    "number",
    ["PYTEST-60995836-L-4", "PYTEST-", "PYTEST-zzz", "pytest-1-abcdef12", "OTHER-1-abcdef12", "PYTEST-1-ABCDEF12", ""],
)
def test_unparsable_stamps_are_left_alone(number):
    assert parse_stamp(number) is None
    assert not is_stale(number, now=NOW, max_age=0)


def test_staleness_uses_age_threshold():
    old = f"PYTEST-{to_base36(NOW - 7201)}-abcdef12-P-1"
    fresh = f"PYTEST-{to_base36(NOW - 7199)}-abcdef12-P-1"
    assert is_stale(old, now=NOW, max_age=7200)
    assert not is_stale(fresh, now=NOW, max_age=7200)
    assert not is_stale(f"PYTEST-{to_base36(NOW + 100)}-abcdef12", now=NOW, max_age=7200)


def test_belongs_to_session_only():
    prefix = new_session_prefix(NOW)
    assert belongs_to(f"{prefix}-P-1", prefix)
    assert not belongs_to(f"{prefix}x-P-1", prefix)
    assert not belongs_to(new_session_prefix(NOW) + "-P-1", prefix)
    assert not belongs_to(None, prefix)


def test_paced_transport_delays_only_writes(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr("tests.live.helpers.time.sleep", slept.append)
    pacer = WritePacer(10.0)
    inner = httpx.MockTransport(lambda r: httpx.Response(200, request=r))
    with httpx.Client(transport=PacedTransport(inner, pacer)) as client:
        client.get("https://x.test/a")
        client.post("https://x.test/a")
        client.delete("https://x.test/a")
    assert len(slept) == 2
    assert slept[0] == 0.0 or slept[0] <= 10.0
    assert 9.0 < slept[1] <= 10.0
