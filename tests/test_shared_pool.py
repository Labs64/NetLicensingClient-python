"""A shared ``http_client`` carries no base URL or credentials: every client brings its own."""

from __future__ import annotations

import httpx
import pytest

from netlicensing import AsyncNetLicensingClient, NetLicensingClient, NetLicensingValidationError
from tests.conftest import page_envelope


def _recording_handler(seen: list[httpx.Request]):  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=page_envelope("Currency", []), request=request)

    return handler


def test_sync_clients_share_a_bare_pool_with_their_own_keys() -> None:
    seen: list[httpx.Request] = []
    with httpx.Client(transport=httpx.MockTransport(_recording_handler(seen))) as pool:
        for key in ("k1", "k2"):
            client = NetLicensingClient(api_key=key, http_client=pool)
            client.utility.list_currencies()
            client.close()
        assert not pool.is_closed
    assert [r.url.path for r in seen] == ["/core/v2/rest/utility/currencies"] * 2
    assert seen[0].headers["authorization"] != seen[1].headers["authorization"]


async def test_async_clients_share_a_bare_pool_with_their_own_keys() -> None:
    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(_recording_handler(seen))) as pool:
        for key in ("k1", "k2"):
            client = AsyncNetLicensingClient(api_key=key, http_client=pool)
            await client.utility.list_currencies()
            await client.aclose()
        assert not pool.is_closed
    assert seen[0].headers["authorization"] != seen[1].headers["authorization"]
    assert seen[0].url.host == "go.netlicensing.io"


@pytest.mark.parametrize("number", ["", "  "])
def test_empty_entity_number_is_rejected_before_any_request(number: str) -> None:
    seen: list[httpx.Request] = []
    client = NetLicensingClient(api_key="k", transport=httpx.MockTransport(_recording_handler(seen)))
    with pytest.raises(NetLicensingValidationError):
        client.products.get(number)
    assert seen == []
