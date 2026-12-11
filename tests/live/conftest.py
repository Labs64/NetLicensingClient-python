"""Fixtures for the opt-in live suite against the public NetLicensing demo vendor (``demo:demo``).

Everything here is gated on ``NETLICENSING_LIVE_DEMO=1``; without it every live test skips and no request is made.
The demo account is shared with the world, so the suite only ever touches entities whose number starts with
``PYTEST-`` and deletes everything it creates, even when a test fails.
"""

from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest

from netlicensing import AsyncNetLicensingClient, NetLicensingClient
from netlicensing.exceptions import NetLicensingHTTPError, NetLicensingNetworkError, NetLicensingNotFoundError
from tests.live.helpers import (
    DEFAULT_SWEEP_MAX_AGE,
    DEFAULT_WRITE_DELAY,
    PREFIX_ROOT,
    PacedAsyncTransport,
    PacedTransport,
    WritePacer,
    belongs_to,
    is_stale,
    new_session_prefix,
)

BASE_URL = os.getenv("NETLICENSING_BASE_URL", "https://go.netlicensing.io/core/v2/rest")

#: Services whose delete accepts ``force_cascade`` (spec: product, productmodule, licensetemplate, licensee, license).
CASCADE_SERVICES = frozenset({"products", "product_modules", "license_templates", "licensees", "licenses"})
#: Every entity type a PYTEST- number can sit on, children first (the order the sweep deletes in).
SWEEP_SERVICES = (
    "licenses",
    "licensees",
    "license_templates",
    "product_modules",
    "bundles",
    "notifications",
    "products",
)
#: Services checked by number prefix (tokens have server-generated numbers; see find_strays).
STRAY_SERVICES = SWEEP_SERVICES

_PACER = WritePacer(float(os.getenv("NETLICENSING_LIVE_WRITE_DELAY", DEFAULT_WRITE_DELAY)))


def live_enabled() -> bool:
    return os.getenv("NETLICENSING_LIVE_DEMO") == "1"


def _credentials() -> dict[str, str]:
    return {
        "username": os.getenv("NETLICENSING_DEMO_USERNAME", "demo"),
        "password": os.getenv("NETLICENSING_DEMO_PASSWORD", "demo"),
    }


def make_live_client() -> NetLicensingClient:
    """Sync client for the demo vendor; write requests are paced (NETLICENSING_LIVE_WRITE_DELAY, default 0.5s)."""

    return NetLicensingClient(
        **_credentials(), base_url=BASE_URL, retries=2, transport=PacedTransport(httpx.HTTPTransport(), _PACER)
    )


def make_live_async_client() -> AsyncNetLicensingClient:
    return AsyncNetLicensingClient(
        **_credentials(),
        base_url=BASE_URL,
        retries=2,
        transport=PacedAsyncTransport(httpx.AsyncHTTPTransport(), _PACER),
    )


def find_strays(client: NetLicensingClient, session_prefix: str) -> dict[str, list[str]]:
    """Numbers of this session's entities (``belongs_to``) still on the account, per service."""

    strays: dict[str, list[str]] = {}
    for name in STRAY_SERVICES:
        numbers = [item.number for item in getattr(client, name).iterate() if belongs_to(item.number, session_prefix)]
        if numbers:
            strays[name] = numbers
    # Tokens carry server-generated numbers; the ones tied to this session's licensees are ours.
    tokens = [
        token.number
        for token in client.tokens.iterate()
        if isinstance(token.number, str) and belongs_to(token.licensee_number, session_prefix)
    ]
    if tokens:
        strays["tokens"] = tokens
    return strays


def delete_entity(client: NetLicensingClient, service: str, number: str, force_cascade: bool) -> bool:
    """Delete one entity; ``False`` when it was already gone."""

    resource = getattr(client, service)
    try:
        if force_cascade and service in CASCADE_SERVICES:
            resource.delete(number, force_cascade=True)
        else:
            resource.delete(number)
    except NetLicensingNotFoundError:
        return False
    return True


def sweep(client: NetLicensingClient, *, now: float | None = None, max_age: float | None = None) -> list[str]:
    """Delete ``PYTEST-`` entities of crashed runs: stamped numbers older than ``max_age`` seconds only.

    Children first, ``force_cascade`` where allowed. Unparsable stamps and young entities (possibly another live
    run's in-flight data on the shared account) are never touched. Returns the numbers deleted.
    """

    now = time.time() if now is None else now
    if max_age is None:
        max_age = float(os.getenv("NETLICENSING_LIVE_SWEEP_MAX_AGE_SECONDS", DEFAULT_SWEEP_MAX_AGE))
    deleted: list[str] = []
    for service in SWEEP_SERVICES:
        for item in list(getattr(client, service).iterate()):
            stale = isinstance(item.number, str) and is_stale(item.number, now=now, max_age=max_age)
            if stale and delete_entity(client, service, str(item.number), force_cascade=True):
                deleted.append(f"{service}/{item.number}")
    for token in list(client.tokens.iterate()):
        stale = isinstance(token.number, str) and is_stale(token.licensee_number or "", now=now, max_age=max_age)
        if stale and delete_entity(client, "tokens", str(token.number), force_cascade=False):
            deleted.append(f"tokens/{token.number}")
    return deleted


def is_throttled(error: NetLicensingHTTPError) -> bool:
    """A 403 that comes from the gateway in front of NetLicensing, not from NetLicensing itself."""

    return error.status_code == 403 and not error.is_netlicensing_response


@pytest.fixture(scope="session")
def live_prefix() -> str:
    """Session-unique number prefix ``PYTEST-<utc-epoch-seconds-base36>-<uuid8>``."""

    return new_session_prefix()


@pytest.fixture(scope="session", autouse=True)
def _live_sweep() -> Iterator[None]:
    """Gate the whole live suite and clear leftovers of earlier crashed runs (``PYTEST-`` entities only)."""

    if not live_enabled():
        pytest.skip("set NETLICENSING_LIVE_DEMO=1 to run live demo-account tests")
    client = make_live_client()
    try:
        sweep(client)
    except NetLicensingNetworkError as exc:
        pytest.skip(f"demo service unreachable: {exc}")
    except NetLicensingHTTPError as exc:
        if not is_throttled(exc):  # anything else may be a defect of the client: fail
            raise
        pytest.skip(f"the gateway throttles the demo account right now: {exc!r}")
    finally:
        client.close()
    yield


def _skip_on_network_error(exc: NetLicensingNetworkError) -> None:
    pytest.skip(f"demo service unreachable: {exc}")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Any:
    """Network failures (DNS, timeouts) in fixtures mean the demo is unreachable: skip with the reason."""

    try:
        return (yield)
    except NetLicensingNetworkError as exc:
        _skip_on_network_error(exc)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Any:
    """Same for the test body."""

    try:
        return (yield)
    except NetLicensingNetworkError as exc:
        _skip_on_network_error(exc)


@pytest.fixture
def live_client(_live_sweep: None) -> Iterator[NetLicensingClient]:
    client = make_live_client()
    yield client
    client.close()


@pytest.fixture
async def live_async_client(_live_sweep: None) -> AsyncIterator[AsyncNetLicensingClient]:
    client = make_live_async_client()
    yield client
    await client.aclose()


class CleanupRegistry:
    """Records created entities; ``cleanup()`` deletes them in reverse creation order."""

    def __init__(self, client: NetLicensingClient, prefix: str) -> None:
        self._client = client
        self._prefix = prefix
        self._counter = 0
        self.created: list[tuple[str, str, bool]] = []
        self.deleted: list[tuple[str, str]] = []
        self.already_gone: list[tuple[str, str]] = []

    def number(self, kind: str) -> str:
        """A fresh ``PYTEST-<uuid8>-<kind>-<n>`` number."""

        self._counter += 1
        return f"{self._prefix}-{kind}-{self._counter}"

    def register(self, service: str, number: str, force_cascade: bool = True) -> str:
        """Record an entity for deletion (call it right after, or before, creating it) and return its number."""

        if service != "tokens":  # token numbers are server-generated UUIDs; only tokens this run created get here
            assert number.startswith(PREFIX_ROOT), f"refusing to manage non-PYTEST entity {number!r}"
        self.created.append((service, number, force_cascade and service in CASCADE_SERVICES))
        return number

    def cleanup(self) -> list[str]:
        failures: list[str] = []
        for service, number, cascade in reversed(self.created):
            try:
                if delete_entity(self._client, service, number, cascade):
                    self.deleted.append((service, number))
                else:
                    self.already_gone.append((service, number))
            except Exception as exc:  # keep deleting the rest; report every stray at the end
                failures.append(f"{service}/{number}: {exc!r}")
        return failures


@pytest.fixture
def cleanup_registry(live_prefix: str) -> Iterator[CleanupRegistry]:
    """Deletes everything registered, after the test body, whether it passed or failed."""

    client = make_live_client()
    registry = CleanupRegistry(client, live_prefix)
    try:
        yield registry
    finally:
        try:
            failures = registry.cleanup()
        finally:
            client.close()
        for service, number in registry.deleted:
            print(f"LIVE-CLEANUP deleted {service}/{number}")
        for service, number in registry.already_gone:
            print(f"LIVE-CLEANUP already gone {service}/{number}")
        if failures:
            pytest.fail("live cleanup left stray entities:\n  " + "\n  ".join(failures), pytrace=False)
