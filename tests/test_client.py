from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest

from netlicensing import (
    NetLicensingAuthError,
    NetLicensingClient,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingResponseError,
    NetLicensingTimeoutError,
)
from netlicensing.config import NetLicensingConfig
from tests.conftest import envelope, validation_envelope


def test_api_key_auth_header(make_client, requests_seen):
    client = make_client(lambda request: httpx.Response(204, request=request))

    assert client.products.delete("P-1")

    auth = requests_seen[0].headers["Authorization"]
    scheme, token = auth.split(" ", 1)
    assert scheme == "Basic"
    assert base64.b64decode(token).decode() == "apiKey:secret-api-key"
    assert str(requests_seen[0].url) == "https://example.test/core/v2/rest/product/P-1"


def test_username_password_auth_header(requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        return httpx.Response(204, request=request)

    client = NetLicensingClient(
        username="admin",
        password="secret",
        base_url="https://example.test/core/v2/rest",
        retries=0,
        transport=httpx.MockTransport(handler),
    )
    client.products.delete("P-1")

    auth = requests_seen[0].headers["Authorization"]
    scheme, token = auth.split(" ", 1)
    assert scheme == "Basic"
    assert base64.b64decode(token).decode() == "admin:secret"


def test_config_reads_environment(monkeypatch):
    monkeypatch.setenv("NETLICENSING_API_KEY", "env-key")
    monkeypatch.setenv("NETLICENSING_VENDOR_NUMBER", "VENDOR-1")

    config = NetLicensingConfig.from_env()

    assert config.api_key == "env-key"
    assert config.vendor_number == "VENDOR-1"
    assert config.base_url == "https://go.netlicensing.io/core/v2/rest"


def test_http_error_maps_auth_error(make_client):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"infos": {"info": [{"id": "403", "type": "ERROR", "value": "Access is denied"}]}},
            request=request,
        )

    client = make_client(handler)

    with pytest.raises(NetLicensingAuthError) as exc:
        client.products.get("P-1")

    assert exc.value.status_code == 403
    assert "Access is denied" in str(exc.value)


def test_gateway_html_403_is_not_an_auth_error(make_client):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, html="<html><title>403 Forbidden</title></html>", request=request)

    with pytest.raises(NetLicensingHTTPError) as exc:
        make_client(handler).products.get("P-1")

    assert type(exc.value) is NetLicensingHTTPError
    assert "non-NetLicensing response" in str(exc.value)


def test_network_error_is_wrapped(requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns failed", request=request)

    client = NetLicensingClient(
        api_key="secret-api-key",
        base_url="https://example.test/core/v2/rest",
        retry_backoff=0,
        retries=0,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(NetLicensingNetworkError):
        client.products.get("P-1")


def test_timeout_error_is_wrapped():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    client = NetLicensingClient(
        api_key="key",
        base_url="https://example.test/core/v2/rest",
        retries=0,
        retry_backoff=0,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(NetLicensingTimeoutError):
        client.products.get("P-1")


def test_context_manager_closes_client():
    handler = lambda req: httpx.Response(204, request=req)  # noqa: E731

    with NetLicensingClient(
        api_key="key",
        base_url="https://example.test/core/v2/rest",
        retries=0,
        transport=httpx.MockTransport(handler),
    ) as client:
        assert client is not None


def test_about_returns_string():
    client = NetLicensingClient(
        api_key="key",
        base_url="https://example.test/core/v2/rest",
        retries=0,
    )
    about = client.about()
    assert "NetLicensing" in about
    client.close()


def test_retry_on_server_error(requests_seen):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, request=request)
        return httpx.Response(200, json=envelope("Product", {"number": "P-1", "active": True}), request=request)

    client = NetLicensingClient(
        api_key="key",
        base_url="https://example.test/core/v2/rest",
        retries=2,
        retry_backoff=0,
        transport=httpx.MockTransport(handler),
    )
    product = client.products.get("P-1")
    assert product.number == "P-1"
    assert len(requests_seen) == 3


def test_validate_shortcut(make_client):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=validation_envelope(True), request=request)

    client = make_client(handler)
    result = client.validate("CUST-1")
    assert result.is_valid()


def test_get_licensee_shortcut(make_client):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=envelope("Licensee", {"number": "CUST-1", "active": "true"}), request=request)

    client = make_client(handler)
    licensee = client.get_licensee("CUST-1")
    assert licensee.number == "CUST-1"


def test_delete_licensee_shortcut(make_client):
    client = make_client(lambda req: httpx.Response(204, request=req))
    assert client.delete_licensee("CUST-1") is True


def test_api_error_info_in_200_response_raises(make_client):
    """A 200 response that contains ERROR infos should still raise."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "infos": {"info": [{"id": "EX001", "type": "ERROR", "value": "Something went wrong"}]},
                "items": {"item": []},
            },
            request=request,
        )

    client = make_client(handler)
    from netlicensing import NetLicensingHTTPError

    with pytest.raises(NetLicensingHTTPError, match="Something went wrong"):
        client.products.get("P-1")


def test_config_env_numeric_overrides(monkeypatch):
    monkeypatch.setenv("NETLICENSING_TIMEOUT", "60")
    monkeypatch.setenv("NETLICENSING_RETRIES", "5")
    monkeypatch.setenv("NETLICENSING_RETRY_BACKOFF", "1.5")

    config = NetLicensingConfig.from_env()

    assert config.timeout == 60.0
    assert config.retries == 5
    assert config.retry_backoff == 1.5


# --- Task 5: spec-accurate errors -------------------------------------------------


def _error_body(info_id: str, value: str = "boom") -> dict[str, Any]:
    return {"infos": {"info": [{"id": info_id, "type": "ERROR", "value": value}]}}


def test_400_not_found_info_maps_to_not_found_error(make_client):
    from netlicensing import NetLicensingNotFoundError

    client = make_client(lambda r: httpx.Response(400, json=_error_body("NotFoundException", "gone"), request=r))
    with pytest.raises(NetLicensingNotFoundError) as exc_info:
        client.products.get("P-1")
    assert exc_info.value.error_id == "NotFoundException"
    assert exc_info.value.status_code == 400
    assert exc_info.value.infos == [{"id": "NotFoundException", "type": "ERROR", "value": "gone"}]


def test_400_other_error_id_stays_plain_http_error(make_client):
    from netlicensing import NetLicensingNotFoundError

    client = make_client(lambda r: httpx.Response(400, json=_error_body("MalformedRequestException"), request=r))
    with pytest.raises(NetLicensingHTTPError) as exc_info:
        client.products.get("P-1")
    assert not isinstance(exc_info.value, NetLicensingNotFoundError)
    assert exc_info.value.error_id == "MalformedRequestException"


def test_plain_404_is_not_not_found(make_client):
    from netlicensing import NetLicensingNotFoundError

    client = make_client(lambda r: httpx.Response(404, text="nope", request=r))
    with pytest.raises(NetLicensingHTTPError) as exc_info:
        client.products.get("P-1")
    assert not isinstance(exc_info.value, NetLicensingNotFoundError)
    assert exc_info.value.error_id is None
    assert exc_info.value.infos == []


def test_402_maps_to_payment_required(make_client):
    from netlicensing import NetLicensingPaymentRequiredError

    client = make_client(lambda r: httpx.Response(402, json=_error_body("PaymentRequired"), request=r))
    with pytest.raises(NetLicensingPaymentRequiredError):
        client.products.get("P-1")


def test_2xx_envelope_with_not_found_maps_to_not_found(make_client):
    from netlicensing import NetLicensingNotFoundError

    client = make_client(lambda r: httpx.Response(200, json=_error_body("NotFoundException"), request=r))
    with pytest.raises(NetLicensingNotFoundError) as exc_info:
        client.products.get("P-1")
    assert exc_info.value.error_id == "NotFoundException"


# --- Task 5: Retry-After and retry policy -----------------------------------------


def _client(handler, **kwargs):
    from unittest.mock import patch  # noqa: F401

    return NetLicensingClient(
        api_key="k",
        base_url="https://example.test/core/v2/rest",
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def _flaky(seen, status, headers, then_ok=True):
    def handler(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(status, headers=headers, request=request)
        return httpx.Response(200, json=envelope("Product", {"number": "P-1"}), request=request)

    return handler


def test_429_retry_after_seconds_sleeps_then_succeeds():
    from unittest.mock import patch

    seen: list[httpx.Request] = []
    client = _client(_flaky(seen, 429, {"Retry-After": "2"}), retry_backoff=0.25)
    with patch("netlicensing.client.time.sleep") as sleep:
        assert client.products.get("P-1").number == "P-1"
    sleep.assert_called_once_with(2.0)
    assert len(seen) == 2


def test_429_retry_after_over_cap_raises_immediately():
    from unittest.mock import patch

    from netlicensing import NetLicensingRateLimitError

    seen: list[httpx.Request] = []
    client = _client(_flaky(seen, 429, {"Retry-After": "300"}))
    with patch("netlicensing.client.time.sleep") as sleep, pytest.raises(NetLicensingRateLimitError) as exc_info:
        client.products.get("P-1")
    assert exc_info.value.retry_after == 300
    assert exc_info.value.status_code == 429
    sleep.assert_not_called()
    assert len(seen) == 1


def test_429_on_post_makes_exactly_one_request():
    from unittest.mock import patch

    from netlicensing import NetLicensingRateLimitError

    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(429, headers={"Retry-After": "1"}, request=request)

    client = _client(handler)
    with patch("netlicensing.client.time.sleep") as sleep, pytest.raises(NetLicensingRateLimitError) as exc_info:
        client.products.create(number="P-1")
    assert exc_info.value.retry_after == 1
    assert len(seen) == 1
    sleep.assert_not_called()


def test_429_http_date_retry_after_is_honoured():
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime
    from unittest.mock import patch

    seen: list[httpx.Request] = []
    when = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    client = _client(_flaky(seen, 429, {"Retry-After": when}))
    with patch("netlicensing.client.time.sleep") as sleep:
        client.products.get("P-1")
    (delay,) = sleep.call_args.args
    assert 25 <= delay <= 30


def test_429_garbage_retry_after_falls_back_to_backoff():
    from unittest.mock import patch

    seen: list[httpx.Request] = []
    client = _client(_flaky(seen, 429, {"Retry-After": "soon"}), retry_backoff=0.5)
    with patch("netlicensing.client.time.sleep") as sleep:
        client.products.get("P-1")
    sleep.assert_called_once_with(0.5)


def test_503_without_retry_after_uses_exponential_backoff():
    from unittest.mock import patch

    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        if len(seen) < 3:
            return httpx.Response(503, request=request)
        return httpx.Response(200, json=envelope("Product", {"number": "P-1"}), request=request)

    client = _client(handler, retries=2, retry_backoff=0.5)
    with patch("netlicensing.client.time.sleep") as sleep:
        client.products.get("P-1")
    assert [c.args[0] for c in sleep.call_args_list] == [0.5, 1.0]


def test_max_retry_after_is_configurable(monkeypatch):
    from unittest.mock import patch

    seen: list[httpx.Request] = []
    client = _client(_flaky(seen, 503, {"Retry-After": "120"}), max_retry_after=200)
    with patch("netlicensing.client.time.sleep") as sleep:
        client.products.get("P-1")
    sleep.assert_called_once_with(120.0)
    monkeypatch.setenv("NETLICENSING_MAX_RETRY_AFTER", "5")
    assert NetLicensingConfig.from_env().max_retry_after == 5.0
    assert NetLicensingConfig().max_retry_after == 60.0
    with pytest.raises(ValueError):
        NetLicensingConfig(max_retry_after=-1)


def test_retry_after_inf_with_default_cap_raises_without_sleeping():
    from unittest.mock import patch

    from netlicensing import NetLicensingRateLimitError

    seen: list[httpx.Request] = []
    client = _client(_flaky(seen, 429, {"Retry-After": "1e999"}))
    with patch("netlicensing.client.time.sleep") as sleep, pytest.raises(NetLicensingRateLimitError):
        client.products.get("P-1")
    sleep.assert_not_called()


def test_invalid_json_body_maps_to_typed_errors(make_client):
    def bad(status):
        return lambda request: httpx.Response(
            status, content=b"not json", headers={"Content-Type": "application/json"}, request=request
        )

    with pytest.raises(NetLicensingHTTPError) as exc_info:
        make_client(bad(400)).products.get("P-1")
    assert exc_info.value.status_code == 400
    with pytest.raises(NetLicensingResponseError, match="invalid JSON"):
        make_client(bad(200)).products.get("P-1")


def test_non_object_json_body_maps_to_response_error(make_client):
    client = make_client(lambda r: httpx.Response(200, json=[], request=r))
    with pytest.raises(NetLicensingResponseError, match="invalid JSON"):
        client.products.list()


def test_client_verify_kwarg_and_config_conflict():
    from netlicensing import AsyncNetLicensingClient, NetLicensingValidationError

    with NetLicensingClient(api_key="k", verify=False) as client:
        assert client.config.verify is False
    async_client = AsyncNetLicensingClient(api_key="k", verify=False)
    assert async_client.config.verify is False

    cfg = NetLicensingConfig(api_key="k")
    with pytest.raises(NetLicensingValidationError, match="not both"):
        NetLicensingClient(api_key="other", config=cfg)
    with pytest.raises(NetLicensingValidationError, match="not both"):
        AsyncNetLicensingClient(api_key="other", config=cfg)
