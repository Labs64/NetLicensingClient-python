"""AsyncNetLicensingClient: every async service method, retries, errors, lifecycle and concurrency."""

from __future__ import annotations

import asyncio
import inspect
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from netlicensing import (
    ApiKeyRole,
    AsyncNetLicensingClient,
    LicenseType,
    LicensingModel,
    NetLicensingAuthError,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingNotFoundError,
    NetLicensingPaymentRequiredError,
    NetLicensingRateLimitError,
    NetLicensingResponseError,
    NetLicensingTimeoutError,
    NotificationProtocol,
    TokenType,
    TransactionStatus,
)
from netlicensing.aio import AsyncNetLicensingClient as AioExport
from netlicensing.aio.services.base import AsyncService
from tests.conftest import envelope, form_body, page_envelope, validation_envelope

BASE = "/core/v2/rest"
EMPTY = {"infos": {"info": []}, "items": {"item": []}}


def _json(body: Any, status: int = 200) -> Any:
    return lambda request: httpx.Response(status, json=body, request=request)


def _no_content(request: httpx.Request) -> httpx.Response:
    return httpx.Response(204, request=request)


def _reference(item_type: str, names: list[str]) -> dict[str, Any]:
    return {
        "infos": {"info": []},
        "items": {"item": [{"type": item_type, "property": [{"name": "name", "value": n}], "list": []} for n in names]},
    }


# (service attr, method, args, kwargs, HTTP method, path, form body or None, handler, check(result))
CASES: list[tuple[str, str, tuple[Any, ...], dict[str, Any], str, str, dict[str, str] | None, Any, Any]] = [
    # products
    ("products", "get", ("P-1",), {}, "GET", "/product/P-1", None,
     _json(envelope("Product", {"number": "P-1", "name": "One"})), lambda r: r.name == "One"),
    ("products", "list", ({"active": True},), {}, "GET", "/product", None,
     _json(page_envelope("Product", [{"number": "P-1"}, {"number": "P-2"}])), lambda r: len(r) == 2),
    ("products", "create", (), {"number": "P-3", "active": True}, "POST", "/product",
     {"number": "P-3", "active": "true"}, _json(envelope("Product", {"number": "P-3"})), lambda r: r.number == "P-3"),
    ("products", "update", ("P-1",), {"name": "Updated"}, "POST", "/product/P-1", {"name": "Updated"},
     _json(envelope("Product", {"number": "P-1", "name": "Updated"})), lambda r: r.name == "Updated"),
    ("products", "delete", ("P-1",), {"force_cascade": True}, "DELETE", "/product/P-1", None, _no_content,
     lambda r: r is True),
    ("products", "resolve_discount", ("P-1", "SAVE 10"), {"cart_total": Decimal("49.90")}, "POST",
     "/product/P-1/discount/SAVE%2010/resolve", {"cartTotal": "49.90"},
     _json(envelope("LicenseTemplate", {"number": "LT-1"})), lambda r: r.number == "LT-1"),
    # product modules
    ("product_modules", "create", (),
     {"product_number": "P-1", "number": "MOD-1", "licensing_model": LicensingModel.SUBSCRIPTION}, "POST",
     "/productmodule", {"productNumber": "P-1", "number": "MOD-1", "licensingModel": "Subscription"},
     _json(envelope("ProductModule", {"number": "MOD-1", "productNumber": "P-1"})),
     lambda r: r.product_number == "P-1"),
    ("product_modules", "update", ("MOD-1",), {"name": "M"}, "POST", "/productmodule/MOD-1", {"name": "M"},
     _json(envelope("ProductModule", {"number": "MOD-1", "name": "M"})), lambda r: r.name == "M"),
    ("product_modules", "get", ("MOD-1",), {}, "GET", "/productmodule/MOD-1", None,
     _json(envelope("ProductModule", {"number": "MOD-1"})), lambda r: r.number == "MOD-1"),
    ("product_modules", "delete", ("MOD-1",), {}, "DELETE", "/productmodule/MOD-1", None, _no_content,
     lambda r: r is True),
    # licensees
    ("licensees", "create", (), {"product_number": "P-1", "number": "C-1", "active": True}, "POST", "/licensee",
     {"productNumber": "P-1", "number": "C-1", "active": "true"},
     _json(envelope("Licensee", {"number": "C-1", "productNumber": "P-1"})), lambda r: r.product_number == "P-1"),
    ("licensees", "update", ("C-1",), {"name": "Alice", "marked_for_transfer": True}, "POST", "/licensee/C-1",
     {"name": "Alice", "markedForTransfer": "true"}, _json(envelope("Licensee", {"number": "C-1", "name": "Alice"})),
     lambda r: r.name == "Alice"),
    ("licensees", "validate", ("C-1",),
     {"product_number": "P-1", "dry_run": True, "product_module_parameters": {"MOD-1": {"nodeSecret": "m"}}},
     "POST", "/licensee/C-1/validate",
     {"productNumber": "P-1", "productModuleNumber0": "MOD-1", "nodeSecret0": "m", "dryRun": "true"},
     _json(validation_envelope(True)), lambda r: r.is_valid() and r.ttl == 1440),
    ("licensees", "transfer", ("C-2", "C-1"), {}, "POST", "/licensee/C-2/transfer", {"sourceLicenseeNumber": "C-1"},
     _json(EMPTY), lambda r: r is True),
    ("licensees", "list", (), {"page": 1, "items": 5}, "GET", "/licensee", None,
     _json(page_envelope("Licensee", [{"number": "C-1"}])), lambda r: r.items[0].number == "C-1"),
    # licenses
    ("licenses", "create", (), {"licensee_number": "C-1", "license_template_number": "LT-1", "number": "L-1"},
     "POST", "/license", {"licenseeNumber": "C-1", "licenseTemplateNumber": "LT-1", "number": "L-1"},
     _json(envelope("License", {"number": "L-1", "licenseeNumber": "C-1"})), lambda r: r.licensee_number == "C-1"),
    ("licenses", "update", ("L-1",), {"name": "Mine"}, "POST", "/license/L-1", {"name": "Mine"},
     _json(envelope("License", {"number": "L-1", "name": "Mine"})), lambda r: r.name == "Mine"),
    ("licenses", "delete", ("L-1",), {}, "DELETE", "/license/L-1", None, _no_content, lambda r: r is True),
    # license templates
    ("license_templates", "create", (),
     {"product_module_number": "MOD-1", "number": "LT-1", "license_type": LicenseType.FEATURE}, "POST",
     "/licensetemplate", {"productModuleNumber": "MOD-1", "number": "LT-1", "licenseType": "FEATURE"},
     _json(envelope("LicenseTemplate", {"number": "LT-1", "licenseType": "FEATURE"})),
     lambda r: r.license_type == LicenseType.FEATURE),
    ("license_templates", "update", ("LT-1",), {"name": "Renamed"}, "POST", "/licensetemplate/LT-1",
     {"name": "Renamed"}, _json(envelope("LicenseTemplate", {"number": "LT-1", "name": "Renamed"})),
     lambda r: r.name == "Renamed"),
    ("license_templates", "delete", ("LT-1",), {}, "DELETE", "/licensetemplate/LT-1", None, _no_content,
     lambda r: r is True),
    # tokens
    ("tokens", "create", (), {"token_type": TokenType.DEFAULT}, "POST", "/token", {"tokenType": "DEFAULT"},
     _json(envelope("Token", {"number": "T-0", "tokenType": "DEFAULT"})), lambda r: r.number == "T-0"),
    ("tokens", "create_shop_token", ("C-1",), {"product_number": "P-1", "success_url": "https://v.test/ok"},
     "POST", "/token",
     {"tokenType": "SHOP", "licenseeNumber": "C-1", "productNumber": "P-1", "successURL": "https://v.test/ok"},
     _json(envelope("Token", {"number": "T-1", "tokenType": "SHOP", "shopURL": "https://shop.test/T-1"})),
     lambda r: r.shop_url == "https://shop.test/T-1"),
    ("tokens", "create_api_key_token", (), {"api_key_role": ApiKeyRole.LICENSEE, "licensee_number": "C-1"},
     "POST", "/token", {"tokenType": "APIKEY", "licenseeNumber": "C-1", "apiKeyRole": "ROLE_APIKEY_LICENSEE"},
     _json(envelope("Token", {"number": "AK-1", "apiKeyRole": "ROLE_APIKEY_LICENSEE"})),
     lambda r: r.api_key_role == ApiKeyRole.LICENSEE),
    ("tokens", "list", (), {}, "GET", "/token", None, _json(page_envelope("Token", [{"number": "T-1"}])),
     lambda r: len(r) == 1),
    ("tokens", "get", ("T-1",), {}, "GET", "/token/T-1", None, _json(envelope("Token", {"number": "T-1"})),
     lambda r: r.number == "T-1"),
    ("tokens", "delete", ("T-1",), {}, "DELETE", "/token/T-1", None, _no_content, lambda r: r is True),
    # transactions
    ("transactions", "create", (), {"status": TransactionStatus.PENDING}, "POST", "/transaction",
     {"status": "PENDING"}, _json(envelope("Transaction", {"number": "TRX-1", "status": "PENDING"})),
     lambda r: r.status == TransactionStatus.PENDING),
    ("transactions", "update", ("TRX-1",), {"status": TransactionStatus.CLOSED}, "POST", "/transaction/TRX-1",
     {"status": "CLOSED"}, _json(envelope("Transaction", {"number": "TRX-1", "status": "CLOSED"})),
     lambda r: r.status == TransactionStatus.CLOSED),
    ("transactions", "get", ("TRX-1",), {}, "GET", "/transaction/TRX-1", None,
     _json(envelope("Transaction", {"number": "TRX-1"})), lambda r: r.number == "TRX-1"),
    ("transactions", "send_order_confirmation", ("T 1",), {}, "GET", "/transaction/T%201/sendorderconfirmation",
     None, _no_content, lambda r: r is None),
    # payment methods
    ("payment_methods", "update", ("PAYPAL",), {"active": True}, "POST", "/paymentmethod/PAYPAL",
     {"active": "true"}, _json(envelope("PaymentMethod", {"number": "PAYPAL"})), lambda r: r.number == "PAYPAL"),
    ("payment_methods", "get", ("PAYPAL",), {}, "GET", "/paymentmethod/PAYPAL", None,
     _json(envelope("PaymentMethod", {"number": "PAYPAL"})), lambda r: r.number == "PAYPAL"),
    ("payment_methods", "list", (), {}, "GET", "/paymentmethod", None,
     _json(page_envelope("PaymentMethod", [{"number": "PAYPAL"}])), lambda r: len(r) == 1),
    # bundles
    ("bundles", "create", (), {"number": "B-1", "name": "B", "license_template_numbers": ["LT-1", "LT-2"]}, "POST",
     "/bundle", {"number": "B-1", "name": "B", "licenseTemplateNumbers": "LT-1,LT-2"},
     _json(envelope("Bundle", {"number": "B-1", "licenseTemplateNumbers": "LT-1,LT-2"})),
     lambda r: r.license_template_numbers == ["LT-1", "LT-2"]),
    ("bundles", "update", ("B-1",), {"name": "B2"}, "POST", "/bundle/B-1", {"name": "B2"},
     _json(envelope("Bundle", {"number": "B-1", "name": "B2"})), lambda r: r.name == "B2"),
    ("bundles", "obtain", ("B-1", "C-1"), {"transaction_number": "TRX-9"}, "POST", "/bundle/B-1/obtain",
     {"licenseeNumber": "C-1", "transactionNumber": "TRX-9"},
     _json(page_envelope("License", [{"number": "L-1"}, {"number": "L-2"}])),
     lambda r: [lic.number for lic in r] == ["L-1", "L-2"]),
    ("bundles", "delete", ("B-1",), {}, "DELETE", "/bundle/B-1", None, _no_content, lambda r: r is True),
    # notifications
    ("notifications", "create", (), {"number": "N-1", "name": "Hook", "protocol": NotificationProtocol.WEBHOOK},
     "POST", "/notification", {"number": "N-1", "name": "Hook", "protocol": "WEBHOOK"},
     _json(envelope("Notification", {"number": "N-1", "name": "Hook"})), lambda r: r.name == "Hook"),
    ("notifications", "update", ("N-1",), {"name": "Hook 2"}, "POST", "/notification/N-1", {"name": "Hook 2"},
     _json(envelope("Notification", {"number": "N-1", "name": "Hook 2"})), lambda r: r.name == "Hook 2"),
    ("notifications", "delete", ("N-1",), {}, "DELETE", "/notification/N-1", None, _no_content,
     lambda r: r is True),
    # utility
    ("utility", "list_countries", ("isEu=true",), {}, "GET", "/utility/countries", None,
     _json(page_envelope("Country", [{"code": "DE", "name": "Germany"}])), lambda r: r.items[0].code == "DE"),
    ("utility", "list_license_types", (), {}, "GET", "/utility/licenseTypes", None,
     _json(_reference("LicenseType", ["FEATURE", "TIMEVOLUME"])), lambda r: r == ["FEATURE", "TIMEVOLUME"]),
    ("utility", "list_licensing_models", (), {}, "GET", "/utility/licensingModels", None,
     _json(_reference("LicensingModelProperties", ["Subscription"])), lambda r: r == ["Subscription"]),
    ("utility", "list_currencies", (), {}, "GET", "/utility/currencies", None,
     _json(_reference("Currency", ["EUR", "USD"])), lambda r: r == ["EUR", "USD"]),
    # licensing models / reporting / validation
    ("licensing_models", "render_pricing_table", ("M 1",), {}, "GET", "/licensingmodel/PricingTable/render", None,
     lambda request: httpx.Response(200, text="<table/>", headers={"Content-Type": "text/html"}, request=request),
     lambda r: r == "<table/>"),
    ("reporting", "get", ("requests-day", {"start": "2026-01-01"}), {}, "GET", "/reporting/requests-day", None,
     _json(envelope("Chart", {"data": "[1, 2]"})), lambda r: r.data == [1, 2]),
    ("validation", "validate", ("C-1", {"productNumber": "P-1"}), {}, "POST", "/licensee/C-1/validate",
     {"productNumber": "P-1"}, _json(validation_envelope(False)), lambda r: not r.is_valid()),
]  # fmt: skip

# Methods exercised by dedicated tests below instead of the table.
DEDICATED = {"iterate", "create:payment_methods", "delete:payment_methods", "delete:transactions"}


@pytest.mark.parametrize(
    ("attr", "method", "args", "kwargs", "http_method", "path", "form", "handler", "check"),
    CASES,
    ids=[f"{c[0]}.{c[1]}" for c in CASES],
)
async def test_async_service_method(
    make_async_client, requests_seen, attr, method, args, kwargs, http_method, path, form, handler, check
):
    client = make_async_client(handler)
    bound = getattr(getattr(client, attr), method)
    assert inspect.iscoroutinefunction(bound)
    result = await bound(*args, **kwargs)
    assert check(result), result
    assert len(requests_seen) == 1
    request = requests_seen[0]
    assert request.method == http_method
    assert request.url.raw_path.split(b"?")[0] == f"{BASE}{path}".encode()
    if form is not None:
        assert form_body(request) == form
    assert request.headers["Authorization"].startswith("Basic ")


async def test_table_covers_every_async_service_method():
    covered = {(attr, method) for attr, method, *_ in CASES}
    client = AsyncNetLicensingClient(api_key="k")
    missing = []
    for attr, service in vars(client).items():
        if not isinstance(service, AsyncService):
            continue
        for name in dir(service):
            if name.startswith("_") or not inspect.ismethod(getattr(service, name)):
                continue
            if (attr, name) in covered or name in DEDICATED or f"{name}:{attr}" in DEDICATED:
                continue
            # Inherited CRUD methods are covered once per implementation, not once per service.
            if name in {"get", "list", "delete"} and any(m == name for _, m, *_ in CASES):
                continue
            missing.append(f"{attr}.{name}")
    await client.aclose()
    assert missing == []


# ---------------------------------------------------------------------------
# Specific behaviours
# ---------------------------------------------------------------------------


def _paged_handler(pages: list[list[dict[str, object]]]) -> Any:
    async def handler(request: httpx.Request) -> httpx.Response:
        flt = dict(p.split("=", 1) for p in request.url.params.get("filter", "").split(";") if p)
        idx = int(flt.get("page", 0))
        payload = page_envelope("Product", pages[idx])
        payload["items"]["hasnext"] = "true" if idx < len(pages) - 1 else "false"
        return httpx.Response(200, json=payload, request=request)

    return handler


async def test_iterate_walks_all_pages(make_async_client, requests_seen):
    client = make_async_client(_paged_handler([[{"number": "P-1"}, {"number": "P-2"}], [{"number": "P-3"}]]))
    iterator = client.products.iterate({"active": True}, page_size=2, sort_order="name", sort_direction="ASC")
    assert inspect.isasyncgen(iterator)
    assert [p.number async for p in iterator] == ["P-1", "P-2", "P-3"]
    assert [r.url.params["filter"] for r in requests_seen] == [
        "active=true;page=0;items=2;sortorder=name;sortdirection=ASC",
        "active=true;page=1;items=2;sortorder=name;sortdirection=ASC",
    ]


async def test_iterate_stops_on_empty_page_even_if_has_next(make_async_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = page_envelope("Product", [])
        payload["items"]["hasnext"] = "true"
        return httpx.Response(200, json=payload, request=request)

    client = make_async_client(handler)
    assert [p async for p in client.licensees.iterate(page_size=2)] == []
    assert len(requests_seen) == 1


async def test_list_invalid_sort_direction_raises_before_request(make_async_client, requests_seen):
    client = make_async_client(_no_content)
    with pytest.raises(ValueError):
        await client.products.list(sort_direction="up")
    assert requests_seen == []


async def test_unsupported_operations_raise(make_async_client, requests_seen):
    client = make_async_client(_no_content)
    with pytest.raises(NotImplementedError):
        await client.payment_methods.create()
    with pytest.raises(NotImplementedError):
        await client.payment_methods.delete("X")
    with pytest.raises(NotImplementedError):
        await client.transactions.delete("TRX-1")
    with pytest.raises(ValueError, match="force_cascade"):
        await client.bundles.delete("B-1", force_cascade=True)
    assert requests_seen == []


async def test_render_pricing_table_accept_is_per_call(make_async_client, requests_seen):
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/PricingTable/render"):
            return httpx.Response(200, text="<t/>", headers={"Content-Type": "text/html"}, request=request)
        return httpx.Response(200, json=envelope("Product", {"number": "P-1"}), request=request)

    client = make_async_client(handler)
    assert await client.licensing_models.render_pricing_table("M 1") == "<t/>"
    await client.products.get("P-1")
    assert requests_seen[0].headers["Accept"] == "text/html"
    assert requests_seen[0].url.params["productModuleNumber"] == "M 1"
    assert requests_seen[1].headers["Accept"] == "application/json"


async def test_client_shortcuts(make_async_client, requests_seen):
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/validate"):
            return httpx.Response(200, json=validation_envelope(True), request=request)
        if request.method == "DELETE":
            return httpx.Response(204, request=request)
        return httpx.Response(200, json=envelope("Licensee", {"number": "C-1"}), request=request)

    client = make_async_client(handler)
    assert (await client.validate("C-1", {"productNumber": "P-1"})).is_valid()
    assert (await client.validate("C-1", product_number="P-1", dry_run=True)).is_valid()
    assert (await client.validation.validate("C-1", product_number="P-1")).is_valid()
    assert (await client.get_licensee("C-1")).number == "C-1"
    assert await client.delete_licensee("C-1") is True
    assert "NetLicensing" in await client.about()
    assert [r.method for r in requests_seen] == ["POST", "POST", "POST", "GET", "DELETE"]


async def test_low_level_request(make_async_client, requests_seen):
    client = make_async_client(_json(envelope("Product", {"number": "P-1"})))
    payload = await client._request("GET", "/product/P-1", params={"a": 1, "b": None})
    assert payload["items"]["item"][0]["type"] == "Product"
    assert requests_seen[0].url.params == httpx.QueryParams({"a": "1"})


# ---------------------------------------------------------------------------
# Retries
# ---------------------------------------------------------------------------


async def test_retry_with_backoff_sleeps_exponentially(make_async_client, requests_seen):
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, request=request)
        return httpx.Response(200, json=envelope("Product", {"number": "P-1"}), request=request)

    client = make_async_client(handler, retries=2, retry_backoff=0.5)
    with patch("netlicensing.async_client.asyncio.sleep", new_callable=AsyncMock) as sleep:
        product = await client.products.get("P-1")
    assert product.number == "P-1"
    assert [c.args[0] for c in sleep.await_args_list] == [0.5, 1.0]
    assert len(requests_seen) == 3


async def test_retry_honours_retry_after_header(make_async_client, requests_seen):
    responses = [
        httpx.Response(429, headers={"Retry-After": "2"}, json={}),
        httpx.Response(200, json=envelope("Product", {"number": "P-1"})),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        response = responses.pop(0)
        response.request = request
        return response

    client = make_async_client(handler, retries=2, retry_backoff=0.5)
    with patch("netlicensing.async_client.asyncio.sleep", new_callable=AsyncMock) as sleep:
        await client.products.get("P-1")
    sleep.assert_awaited_once_with(2.0)


async def test_no_sleep_when_backoff_is_zero(make_async_client, requests_seen):
    statuses = [503, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        status = statuses.pop(0)
        body = envelope("Product", {"number": "P-1"}) if status == 200 else {}
        return httpx.Response(status, json=body, request=request)

    client = make_async_client(handler)
    with patch("netlicensing.async_client.asyncio.sleep", new_callable=AsyncMock) as sleep:
        await client.products.get("P-1")
    sleep.assert_not_awaited()
    assert len(requests_seen) == 2


async def test_retry_after_over_cap_raises_immediately(make_async_client, requests_seen):
    client = make_async_client(
        lambda r: httpx.Response(429, headers={"Retry-After": "600"}, json={}, request=r),
        retries=3,
        max_retry_after=60,
    )
    sleep_patch = patch("netlicensing.async_client.asyncio.sleep", new_callable=AsyncMock)
    with sleep_patch as sleep, pytest.raises(NetLicensingRateLimitError) as info:
        await client.products.get("P-1")
    assert info.value.retry_after == 600.0
    sleep.assert_not_awaited()
    assert len(requests_seen) == 1


async def test_429_on_post_is_not_retried(make_async_client, requests_seen):
    client = make_async_client(lambda r: httpx.Response(429, headers={"Retry-After": "1"}, json={}, request=r))
    sleep_patch = patch("netlicensing.async_client.asyncio.sleep", new_callable=AsyncMock)
    with sleep_patch as sleep, pytest.raises(NetLicensingRateLimitError):
        await client.products.create(number="P-1")
    sleep.assert_not_awaited()
    assert len(requests_seen) == 1


async def test_retry_false_makes_one_attempt_on_status(make_async_client, requests_seen):
    client = make_async_client(lambda r: httpx.Response(503, request=r), retries=3)
    with pytest.raises(NetLicensingHTTPError) as info:
        await client.transactions.send_order_confirmation("T-1")
    assert info.value.status_code == 503
    assert len(requests_seen) == 1


async def test_retry_false_makes_one_attempt_on_timeout(make_async_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = make_async_client(handler, retries=3)
    with pytest.raises(NetLicensingTimeoutError):
        await client.transactions.send_order_confirmation("T-1")
    assert len(requests_seen) == 1


async def test_timeout_is_retried_then_mapped(make_async_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    client = make_async_client(handler, retries=2)
    with pytest.raises(NetLicensingTimeoutError) as info:
        await client.products.get("P-1")
    assert isinstance(info.value.__cause__, httpx.ConnectTimeout)
    assert len(requests_seen) == 3


async def test_network_error_is_mapped(make_async_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = make_async_client(handler, retries=1)
    with pytest.raises(NetLicensingNetworkError) as info:
        await client.products.create(number="P-1")  # network errors retry for every method
    assert not isinstance(info.value, NetLicensingTimeoutError)
    assert isinstance(info.value.__cause__, httpx.ConnectError)
    assert len(requests_seen) == 2


# ---------------------------------------------------------------------------
# Error mapping
# ---------------------------------------------------------------------------


def _error_body(error_id: str, value: str) -> dict[str, Any]:
    return {"infos": {"info": [{"id": error_id, "type": "ERROR", "value": value}]}, "items": None}


@pytest.mark.parametrize(
    ("status", "body", "headers", "error_cls"),
    [
        (400, _error_body("NotFoundException", "missing"), {}, NetLicensingNotFoundError),
        (401, _error_body("AuthError", "bad key"), {}, NetLicensingAuthError),
        (402, _error_body("PaymentRequired", "plan"), {}, NetLicensingPaymentRequiredError),
        (429, _error_body("RateLimit", "slow down"), {"Retry-After": "5"}, NetLicensingRateLimitError),
    ],
)
async def test_error_mapping(make_async_client, status, body, headers, error_cls):
    client = make_async_client(lambda r: httpx.Response(status, json=body, headers=headers, request=r), retries=0)
    with pytest.raises(error_cls) as info:
        await client.licensees.get("C-1")
    assert info.value.status_code == status
    assert info.value.error_id == body["infos"]["info"][0]["id"]


async def test_gateway_html_403_is_not_an_auth_error(make_async_client):
    client = make_async_client(
        lambda r: httpx.Response(403, html="<html><title>403 Forbidden</title></html>", request=r), retries=0
    )
    with pytest.raises(NetLicensingHTTPError) as info:
        await client.licensees.get("C-1")
    assert type(info.value) is NetLicensingHTTPError
    assert "non-NetLicensing response" in str(info.value)


# ---------------------------------------------------------------------------
# Lifecycle and concurrency
# ---------------------------------------------------------------------------


async def test_async_with_closes_owned_client():
    transport = httpx.MockTransport(_json(envelope("Product", {"number": "P-1"})))
    async with AsyncNetLicensingClient(api_key="k", base_url="https://example.test/rest", transport=transport) as c:
        assert (await c.products.get("P-1")).number == "P-1"
        http = c._http
        assert not http.is_closed
    assert http.is_closed


async def test_injected_http_client_is_not_closed():
    transport = httpx.MockTransport(_json(envelope("Product", {"number": "P-1"})))
    async with httpx.AsyncClient(base_url="https://example.test/rest/", transport=transport) as http:
        async with AsyncNetLicensingClient(api_key="k", http_client=http) as client:
            assert client._http is http
            await client.products.get("P-1")
        assert not http.is_closed
        await client.aclose()  # idempotent and still does not close the injected client
        assert not http.is_closed


async def test_aclose_without_context_manager():
    client = AsyncNetLicensingClient(api_key="k")
    await client.aclose()
    assert client._http.is_closed


async def test_gather_twenty_concurrent_requests(make_async_client, requests_seen):
    in_flight = 0
    peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        number = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=envelope("Product", {"number": number}), request=request)

    client = make_async_client(handler)
    numbers = [f"P-{i}" for i in range(20)]
    products = await asyncio.gather(*(client.products.get(n) for n in numbers))
    assert [p.number for p in products] == numbers
    assert sorted(r.url.path for r in requests_seen) == sorted(f"{BASE}/product/{n}" for n in numbers)
    assert len({r.url.path for r in requests_seen}) == 20
    assert peak > 1  # requests actually overlapped


def test_exports():
    import netlicensing

    assert netlicensing.AsyncNetLicensingClient is AsyncNetLicensingClient is AioExport
    assert "AsyncNetLicensingClient" in netlicensing.__all__
    assert netlicensing.NetLicensing is netlicensing.NetLicensingClient


async def test_async_invalid_json_body_maps_to_typed_errors(make_async_client):
    def bad(status):
        return lambda request: httpx.Response(
            status, content=b"not json", headers={"Content-Type": "application/json"}, request=request
        )

    with pytest.raises(NetLicensingHTTPError) as exc_info:
        await make_async_client(bad(400)).products.get("P-1")
    assert exc_info.value.status_code == 400
    with pytest.raises(NetLicensingResponseError, match="invalid JSON"):
        await make_async_client(bad(200)).products.get("P-1")
