"""Fixtures for the opt-in live suite against the public NetLicensing demo vendor (``demo:demo``).

Everything here is gated on ``NETLICENSING_LIVE_DEMO=1``; without it every live test skips and no request is made.
The demo account is shared with the world, so the suite only ever touches entities whose number starts with
``PYTEST-`` and deletes everything it creates, even when a test fails.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest

from netlicensing import AsyncNetLicensingClient, NetLicensingClient
from netlicensing.exceptions import NetLicensingError, NetLicensingNetworkError, NetLicensingNotFoundError

PREFIX_ROOT = "PYTEST-"
BASE_URL = os.getenv("NETLICENSING_BASE_URL", "https://go.netlicensing.io/core/v2/rest")

#: Services listed by the stray check by number prefix (tokens have server-generated numbers; see find_strays).
STRAY_SERVICES = ("products", "product_modules", "license_templates", "licensees", "licenses")
#: Services whose delete accepts ``force_cascade`` (spec: product, productmodule, licensetemplate, licensee, license).
CASCADE_SERVICES = frozenset({"products", "product_modules", "license_templates", "licensees", "licenses"})


def live_enabled() -> bool:
    return os.getenv("NETLICENSING_LIVE_DEMO") == "1"


def make_live_client() -> NetLicensingClient:
    return NetLicensingClient(
        username=os.getenv("NETLICENSING_DEMO_USERNAME", "demo"),
        password=os.getenv("NETLICENSING_DEMO_PASSWORD", "demo"),
        base_url=BASE_URL,
        retries=2,
    )


def find_strays(client: NetLicensingClient, prefix: str = PREFIX_ROOT) -> dict[str, list[str]]:
    """Numbers of every entity whose number starts with ``prefix``, per service (empty services omitted)."""

    strays: dict[str, list[str]] = {}
    for name in STRAY_SERVICES:
        numbers = [
            item.number
            for item in getattr(client, name).iterate()
            if isinstance(item.number, str) and item.number.startswith(prefix)
        ]
        if numbers:
            strays[name] = numbers
    # Tokens carry server-generated numbers; the ones tied to a PYTEST- licensee are ours.
    tokens = [
        token.number
        for token in client.tokens.iterate()
        if isinstance(token.number, str) and (token.licensee_number or "").startswith(prefix)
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


def sweep(client: NetLicensingClient) -> dict[str, list[str]]:
    """Delete leftovers of crashed runs: only ``PYTEST-`` products/licensees (children cascade), then re-check."""

    for service in ("products", "licensees"):
        for item in getattr(client, service).iterate():
            if isinstance(item.number, str) and item.number.startswith(PREFIX_ROOT):
                delete_entity(client, service, item.number, force_cascade=True)
    for token in client.tokens.iterate():
        if isinstance(token.number, str) and (token.licensee_number or "").startswith(PREFIX_ROOT):
            delete_entity(client, "tokens", token.number, force_cascade=False)
    return find_strays(client)


@pytest.fixture(scope="session")
def live_prefix() -> str:
    """Session-unique number prefix ``PYTEST-<uuid8>``."""

    return f"{PREFIX_ROOT}{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="session", autouse=True)
def _live_sweep() -> Iterator[None]:
    """Gate the whole live suite and clear leftovers of earlier crashed runs (``PYTEST-`` entities only)."""

    if not live_enabled():
        pytest.skip("set NETLICENSING_LIVE_DEMO=1 to run live demo-account tests")
    client = make_live_client()
    try:
        left = sweep(client)
    except NetLicensingNetworkError as exc:
        pytest.skip(f"demo service unreachable: {exc}")
    finally:
        client.close()
    assert not left, f"sweep could not delete earlier leftovers: {left}"
    yield


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Any:
    """Network failures (DNS, timeouts) mean the demo is unreachable: skip with the reason, do not fail."""

    try:
        return (yield)
    except NetLicensingNetworkError as exc:
        pytest.skip(f"demo service unreachable: {exc}")


@pytest.fixture
def live_client(_live_sweep: None) -> Iterator[NetLicensingClient]:
    client = make_live_client()
    yield client
    client.close()


@pytest.fixture
async def live_async_client(_live_sweep: None) -> AsyncIterator[AsyncNetLicensingClient]:
    client = AsyncNetLicensingClient(
        username=os.getenv("NETLICENSING_DEMO_USERNAME", "demo"),
        password=os.getenv("NETLICENSING_DEMO_PASSWORD", "demo"),
        base_url=BASE_URL,
        retries=2,
    )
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
            except NetLicensingError as exc:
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
