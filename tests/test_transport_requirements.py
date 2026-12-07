"""Behaviour needed to use the client as a multi-tenant transport (requirements R1-R8), sync and async."""

from __future__ import annotations

import asyncio
import inspect
import traceback
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from netlicensing import (
    AsyncNetLicensingClient,
    NetLicensingClient,
    NetLicensingConfig,
    NetLicensingError,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingRateLimitError,
    NetLicensingResponseError,
    NetLicensingValidationError,
)
from tests.conftest import envelope, form_body

BASE = "https://example.test/core/v2/rest"
API_KEY = "tenant-api-key-123"


@pytest.fixture(params=["sync", "async"])
def run(request) -> Callable[..., Any]:
    """``run(handler, lambda client: ...)`` on either flavor; returns the (awaited) result."""

    def runner(handler: Callable[[httpx.Request], httpx.Response], use: Callable[[Any], Any], **kwargs: Any) -> Any:
        options: dict[str, Any] = {"api_key": API_KEY, "base_url": BASE, "retry_backoff": 0}
        options.update(kwargs)
        transport = httpx.MockTransport(handler)
        if request.param == "sync":
            with NetLicensingClient(transport=transport, **options) as client:
                return use(client)

        async def main() -> Any:
            async with AsyncNetLicensingClient(transport=transport, **options) as client:
                result = use(client)
                return await result if inspect.isawaitable(result) else result

        return asyncio.run(main())

    return runner


def recording(seen: list[httpx.Request], outcome: Any) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(outcome, type) and issubclass(outcome, Exception):
            raise outcome(f"boom {request.url}", request=request)
        return outcome

    return handler


# R1 -- no repeated writes


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.RemoteProtocolError])
def test_write_that_may_have_been_sent_is_not_repeated(run, method, error):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingNetworkError):
        run(recording(seen, error), lambda c: c.request(method, "license"))
    assert len(seen) == 1


@pytest.mark.parametrize("method", ["POST", "DELETE", "GET"])
@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout])
def test_request_that_was_never_sent_is_retried(run, method, error):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingNetworkError):
        run(recording(seen, error), lambda c: c.request(method, "license"))
    assert len(seen) == 3


def test_get_keeps_retrying_read_timeouts(run):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingNetworkError):
        run(recording(seen, httpx.ReadTimeout), lambda c: c.request("GET", "product"))
    assert len(seen) == 3


def test_retry_false_is_never_retried(run):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingNetworkError):
        run(recording(seen, httpx.ConnectError), lambda c: c.request("GET", "product", retry=False))
    assert len(seen) == 1


def test_service_post_is_sent_once_on_read_timeout(run):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingNetworkError):
        run(recording(seen, httpx.ReadTimeout), lambda c: c.bundles.obtain("B-1", "L-1"))
    assert len(seen) == 1


def test_redirects_are_not_followed_even_on_an_injected_pool():
    seen: list[httpx.Request] = []
    handler = recording(seen, httpx.Response(307, headers={"Location": f"{BASE}/elsewhere"}))
    pool = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    with pool, pytest.raises(NetLicensingHTTPError):
        NetLicensingClient(api_key=API_KEY, base_url=BASE, http_client=pool).request("POST", "license")
    assert len(seen) == 1


# R2 -- public low-level request


def test_request_returns_the_envelope_unchanged(run):
    body = {
        "infos": {"info": [{"id": "W1", "type": "WARNING", "value": "careful"}]},
        "items": {
            "pagenumber": "0",
            "hasnext": "false",
            "item": [{"type": "License", "property": [], "list": [{"name": "feature", "property": [], "list": []}]}],
        },
        "ttl": 1440,
    }
    result = run(lambda r: httpx.Response(200, json=body, headers={"X-Extra": "1"}), lambda c: c.request("GET", "x"))
    assert result.status_code == 200
    assert result.headers["x-extra"] == "1"
    assert result.payload == body


def test_request_distinguishes_204_on_delete(run):
    result = run(lambda r: httpx.Response(204), lambda c: c.request("DELETE", "product/P-1"))
    assert (result.status_code, result.payload) == (204, None)


def test_request_sends_encoded_path_params_data_and_headers(run):
    seen: list[httpx.Request] = []
    run(
        recording(seen, httpx.Response(200, json={})),
        lambda c: c.request(
            "post",
            "/licensee/a%2Fb%20c/validate",
            params={"q": "1", "none": None},
            data={"one": "x", "many": ["a", "b"]},
            headers={"accept": "application/xml;q=0, application/json"},
        ),
    )
    sent = seen[0]
    assert sent.method == "POST"
    assert sent.url.raw_path == b"/core/v2/rest/licensee/a%2Fb%20c/validate?q=1"
    assert sent.content == b"one=x&many=a&many=b"
    assert sent.headers.get_list("accept") == ["application/xml;q=0, application/json"]
    assert sent.headers["authorization"].startswith("Basic ")
    assert "x-requested-with" not in sent.headers


@pytest.mark.parametrize("path", ["product/..", "product/%2e%2E/token", "product?x=1", "product#x", "pro\nduct"])
def test_request_refuses_paths_that_would_be_rewritten(run, path):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingValidationError):
        run(recording(seen, httpx.Response(200, json={})), lambda c: c.request("GET", path))
    assert seen == []


def test_request_raises_the_service_exceptions(run):
    body = {"infos": {"info": [{"id": "NotFoundException", "type": "ERROR", "value": "gone"}]}}
    with pytest.raises(NetLicensingHTTPError) as caught:
        run(lambda r: httpx.Response(200, json=body), lambda c: c.request("GET", "product/P-1"))
    assert caught.value.error_id == "NotFoundException"


# R3 -- no secrets in exception text


def _echo_error(status: int) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        text = f"token SECRET-TOKEN not usable with {API_KEY} at {request.url}"
        body = {"infos": {"info": [{"id": "SomeException", "type": "ERROR", "value": text}]}}
        return httpx.Response(status, json=body)

    return handler


FAILURES = {
    "400": _echo_error(400),
    "403": _echo_error(403),
    "500": _echo_error(500),
    "timeout": recording([], httpx.ReadTimeout),
    "connect": recording([], httpx.ConnectError),
}


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("method", ["GET", "DELETE"])
@pytest.mark.parametrize("suffix", ["", "/extra"])
def test_token_number_and_api_key_never_appear(run, failure, method, suffix):
    with pytest.raises(NetLicensingError) as caught:
        run(FAILURES[failure], lambda c: c.request(method, f"token/SECRET-TOKEN{suffix}"))
    error = caught.value
    visible = [str(error), repr(error), str(getattr(error, "url", "")), str(getattr(error, "infos", ""))]
    for text in visible:
        assert "SECRET-TOKEN" not in text
        assert API_KEY not in text


@pytest.mark.parametrize("method", ["get", "delete"])
def test_token_service_errors_are_masked(run, method):
    with pytest.raises(NetLicensingError) as caught:
        run(_echo_error(400), lambda c: getattr(c.tokens, method)("SECRET-TOKEN"))
    assert "SECRET-TOKEN" not in f"{caught.value!r} {caught.value.url}"
    assert "/token/***" in caught.value.url


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError])
def test_traceback_of_a_token_request_has_no_token_number(run, error):
    with pytest.raises(NetLicensingNetworkError) as caught:
        run(recording([], error), lambda c: c.tokens.get("SECRET-TOKEN"))
    # format_exception_only is what a logger prints for each exception; the frames below it are caller source.
    chained: BaseException | None = caught.value
    while chained is not None:
        assert "SECRET-TOKEN" not in "".join(traceback.format_exception_only(chained))
        assert "SECRET-TOKEN" not in f"{chained} {chained!r}"
        chained = chained.__cause__ or chained.__context__
    # The kind of transport failure stays available, with its message.
    assert type(caught.value.__cause__) is error
    assert "boom" in str(caught.value.__cause__)


def test_cause_of_other_requests_is_the_original_error(run):
    with pytest.raises(NetLicensingNetworkError) as caught:
        run(recording([], httpx.ReadTimeout), lambda c: c.products.get("P-1"))
    assert caught.value.__cause__.request.url.path.endswith("/product/P-1")


def test_password_never_appears(run):
    def handler(request: httpx.Request) -> httpx.Response:
        body = {"infos": {"info": [{"id": "X", "type": "ERROR", "value": "bad hunter2-password"}]}}
        return httpx.Response(401, json=body)

    with pytest.raises(NetLicensingHTTPError) as caught:
        run(handler, lambda c: c.request("GET", "product"), api_key=None, username="u", password="hunter2-password")
    assert "hunter2" not in str(caught.value)


# R4 -- no raw foreign bodies


@pytest.mark.parametrize(
    ("status", "content_type", "body"),
    [
        (403, "text/html", "<html>blocked by internal-host-7</html>"),
        (502, "text/html", "<html>upstream internal-host-7 down</html>"),
        (500, "application/json", '{"trace": "internal-host-7"}'),
        (503, "text/plain", "internal-host-7"),
        (500, "application/json", "{broken internal-host-7"),
    ],
)
def test_foreign_error_body_stays_in_payload_only(run, status, content_type, body):
    response = httpx.Response(status, content=body.encode(), headers={"Content-Type": content_type})
    with pytest.raises(NetLicensingHTTPError) as caught:
        run(lambda r: response, lambda c: c.request("POST", "product"))
    error = caught.value
    assert str(error) == f"HTTP {status}: non-NetLicensing response (gateway/proxy?)"
    assert "internal-host-7" not in repr(error)
    assert "internal-host-7" in str(error.payload)
    assert error.is_netlicensing_response is False


def test_netlicensing_error_is_flagged(run):
    with pytest.raises(NetLicensingHTTPError) as caught:
        run(_echo_error(400), lambda c: c.request("GET", "product"))
    assert caught.value.is_netlicensing_response is True


# R5 -- complete error information


@pytest.mark.parametrize("status", [400, 401, 402, 429, 503])
def test_every_http_error_carries_full_information(run, status):
    infos = [
        {"id": "E1", "type": "ERROR", "value": "first"},
        {"id": "W1", "type": "WARNING", "value": "second"},
        {"id": "I1", "type": "INFO", "value": "third"},
    ]
    response = httpx.Response(status, json={"infos": {"info": infos}}, headers={"Retry-After": "7"})
    with pytest.raises(NetLicensingHTTPError) as caught:
        run(lambda r: response, lambda c: c.request("POST", "product"))
    error = caught.value
    assert (error.status_code, error.error_id, error.retry_after) == (status, "E1", 7.0)
    assert error.infos == infos
    assert isinstance(error, NetLicensingRateLimitError) is (status == 429)


def test_retry_after_is_none_without_header(run):
    with pytest.raises(NetLicensingHTTPError) as caught:
        run(_echo_error(400), lambda c: c.request("GET", "product"))
    assert caught.value.retry_after is None


@pytest.mark.parametrize("content_type", ["application/json", "text/html", "text/plain"])
@pytest.mark.parametrize(
    "use",
    [lambda c: c.request("GET", "product/P-1"), lambda c: c.products.get("P-1"), lambda c: c.products.delete("P-1")],
)
def test_2xx_that_is_not_json_is_a_response_error(run, content_type, use):
    response = httpx.Response(200, content=b"<html>login</html>", headers={"Content-Type": content_type})
    with pytest.raises(NetLicensingResponseError) as caught:
        run(lambda r: response, use)
    assert caught.value.status_code == 200
    assert not isinstance(caught.value, NetLicensingValidationError)
    assert "login" not in str(caught.value)


def test_pricing_table_html_is_still_returned(run):
    response = httpx.Response(200, content=b"<table/>", headers={"Content-Type": "text/html"})
    assert run(lambda r: response, lambda c: c.licensing_models.render_pricing_table("M-1")) == "<table/>"


# R6 -- one pool, several tenants


def _cookie_handler(seen: list[httpx.Request]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=envelope("Product", {"number": "P-1"}), headers={"Set-Cookie": "sid=A; Path=/"})

    return handler


def test_cookies_do_not_cross_clients_sharing_a_pool():
    seen: list[httpx.Request] = []
    with httpx.Client(transport=httpx.MockTransport(_cookie_handler(seen))) as pool:
        NetLicensingClient(api_key="key-a", base_url=BASE, http_client=pool).products.get("P-1")
        NetLicensingClient(api_key="key-b", base_url=BASE, http_client=pool).products.get("P-1")
    assert "cookie" not in seen[1].headers


async def test_cookies_do_not_cross_async_clients_sharing_a_pool():
    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(_cookie_handler(seen))) as pool:
        await AsyncNetLicensingClient(api_key="key-a", base_url=BASE, http_client=pool).products.get("P-1")
        await AsyncNetLicensingClient(api_key="key-b", base_url=BASE, http_client=pool).products.get("P-1")
    assert "cookie" not in seen[1].headers


def test_explicit_cookie_header_is_still_sent(run):
    seen: list[httpx.Request] = []
    run(
        recording(seen, httpx.Response(200, json={})),
        lambda c: c.request("GET", "product", headers={"Cookie": "mine=1"}),
    )
    assert seen[0].headers["cookie"] == "mine=1"


def test_explicit_cookie_header_wins_over_cookies_stored_on_the_pool():
    seen: list[httpx.Request] = []
    with httpx.Client(transport=httpx.MockTransport(_cookie_handler(seen))) as pool:
        NetLicensingClient(api_key="key-a", base_url=BASE, http_client=pool).products.get("P-1")
        client = NetLicensingClient(api_key="key-b", base_url=BASE, http_client=pool, headers={"Cookie": "mine=1"})
        client.products.get("P-1")
    assert seen[1].headers.get_list("cookie") == ["mine=1"]


# R7 -- explicit configuration


def test_empty_api_key_is_refused_by_a_direct_config():
    with pytest.raises(NetLicensingValidationError):
        NetLicensingConfig(api_key="")


@pytest.mark.parametrize("client_cls", [NetLicensingClient, AsyncNetLicensingClient])
@pytest.mark.parametrize("argument", ["api_key", "nlic_apikey"])
def test_empty_api_key_raises_instead_of_using_the_environment(monkeypatch, client_cls, argument):
    monkeypatch.setenv("NETLICENSING_API_KEY", "from-env")
    with pytest.raises(NetLicensingValidationError):
        client_cls(**{argument: ""})


def test_direct_config_reads_no_environment(monkeypatch):
    for name in ["API_KEY", "USERNAME", "PASSWORD", "VENDOR_NUMBER", "BASE_URL", "TIMEOUT", "RETRIES", "VERIFY"]:
        monkeypatch.setenv(f"NETLICENSING_{name}", "0")
    assert NetLicensingConfig() == NetLicensingConfig(
        base_url="https://go.netlicensing.io/core/v2/rest", timeout=30.0, retries=2, verify=True
    )
    assert NetLicensingConfig().has_auth is False


# R8 -- dot segments


@pytest.mark.parametrize("number", [".", "..", "%2e", "%2E%2E", ".%2e", "%252E%252E", "a/../b", "..%2Fx"])
@pytest.mark.parametrize(
    "use",
    [
        lambda c, n: c.products.get(n),
        lambda c, n: c.products.delete(n),
        lambda c, n: c.licensees.validate(n),
        lambda c, n: c.products.update(n, name="x"),
    ],
)
def test_dot_segments_are_refused_before_sending(run, number, use):
    seen: list[httpx.Request] = []
    with pytest.raises(NetLicensingValidationError):
        run(recording(seen, httpx.Response(200, json={})), lambda c: use(c, number))
    assert seen == []


def test_numbers_containing_dots_are_allowed(run):
    seen: list[httpx.Request] = []
    handler = recording(seen, httpx.Response(200, json=envelope("Product", {"number": "v1..2"})))
    assert run(handler, lambda c: c.products.get("v1..2")).number == "v1..2"
    assert form_body(seen[0]) == {}


# 1.1.1 -- request headers, non-finite Retry-After, invalid URLs


def test_x_requested_with_is_not_sent_unless_the_caller_asks(run):
    seen: list[httpx.Request] = []
    handler = recording(seen, httpx.Response(200, json={}))
    run(handler, lambda c: c.request("GET", "product"))
    run(handler, lambda c: c.request("GET", "product"), headers={"X-Requested-With": "XMLHttpRequest"})
    assert "x-requested-with" not in seen[0].headers
    assert seen[1].headers["x-requested-with"] == "XMLHttpRequest"


@pytest.mark.parametrize("value", ["inf", "1e999", "Infinity"])
def test_non_finite_retry_after_is_not_retried_and_reported_as_none(run, value):
    seen: list[httpx.Request] = []
    handler = recording(seen, httpx.Response(429, headers={"Retry-After": value}))
    with pytest.raises(NetLicensingRateLimitError) as caught:
        run(handler, lambda c: c.request("GET", "product"))
    assert len(seen) == 1
    assert caught.value.retry_after is None


# Neither a password in the base URL nor a token number may show up. The second URL makes httpx quote
# part of the password in its own message ("Invalid port").
PASSWORD = "hunter2secret"
BAD_BASE_URLS = [f"http://user:{PASSWORD}@[::1/core", f"http://user:{PASSWORD}/x@example.test/core"]
TOKEN_NUMBER = "0b6f1c52-token-number"


def _assert_safe_url_error(error: BaseException) -> None:
    assert isinstance(error, NetLicensingValidationError)
    assert error.__cause__ is None and error.__context__ is None
    text = "".join(traceback.format_exception(error))
    assert PASSWORD not in text and TOKEN_NUMBER not in text


@pytest.mark.parametrize("client_cls", [NetLicensingClient, AsyncNetLicensingClient])
@pytest.mark.parametrize("base_url", BAD_BASE_URLS)
def test_invalid_base_url_is_refused_at_construction(client_cls, base_url):
    with pytest.raises(NetLicensingError) as caught:
        client_cls(api_key=API_KEY, base_url=base_url)
    _assert_safe_url_error(caught.value)


@pytest.mark.parametrize("flavor", ["sync", "async"])
@pytest.mark.parametrize("base_url", BAD_BASE_URLS)
def test_invalid_url_on_an_injected_pool_is_wrapped_and_not_retried(flavor, base_url):
    seen: list[httpx.Request] = []
    transport = httpx.MockTransport(recording(seen, httpx.Response(200, json={})))
    options: dict[str, Any] = {"api_key": API_KEY, "base_url": base_url}

    async def send_async() -> None:
        async with httpx.AsyncClient(transport=transport) as pool:
            await AsyncNetLicensingClient(http_client=pool, **options).tokens.get(TOKEN_NUMBER)

    with pytest.raises(NetLicensingError) as caught:
        if flavor == "sync":
            with httpx.Client(transport=transport) as pool:
                NetLicensingClient(http_client=pool, **options).tokens.get(TOKEN_NUMBER)
        else:
            asyncio.run(send_async())
    _assert_safe_url_error(caught.value)
    assert seen == []
