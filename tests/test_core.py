from __future__ import annotations

import math
from datetime import UTC, datetime

import httpx
import pytest

from netlicensing._core import (
    RequestSpec,
    RetryPolicy,
    build_auth,
    build_default_headers,
    build_request,
    build_timeout,
    check_response,
    next_action,
    parse_payload,
    parse_retry_after,
)
from netlicensing.config import NetLicensingConfig
from netlicensing.exceptions import (
    NetLicensingAuthError,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingNotFoundError,
    NetLicensingPaymentRequiredError,
    NetLicensingRateLimitError,
    NetLicensingResponseError,
    NetLicensingTimeoutError,
)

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


def test_network_errors_retry_writes_only_when_never_sent():
    assert POLICY.should_retry("GET", None, 0, network_error=True)
    assert not POLICY.should_retry("POST", None, 0, network_error=True)
    assert POLICY.should_retry("POST", None, 0, network_error=True, not_sent=True)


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
        ("inf", math.inf),
        ("1e999", math.inf),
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


def test_build_request_normalises():
    spec = build_request("post", "/product", params={"a": 1, "b": None}, data={"x": "1", "y": None})
    assert spec.method == "POST"
    assert spec.path == "product"
    assert spec.params == {"a": 1}
    assert spec.data == {"x": "1"}
    assert spec.headers == {"Content-Type": "application/x-www-form-urlencoded"}
    assert spec.expected_status == frozenset(range(200, 300))
    assert spec.retry is True


def test_build_request_header_override_and_flags():
    spec = build_request(
        "GET", "p", headers={"Content-Type": "x/y"}, data={"a": "1"}, expected_status={404}, retry=False
    )
    assert spec.headers["Content-Type"] == "x/y"
    assert spec.expected_status == frozenset({404})
    assert spec.retry is False
    plain = build_request("get", "p")
    assert plain.headers == {} and plain.params is None and plain.data is None


def _resp(status, *, json=None, content=None, headers=None, method="GET"):
    request = httpx.Request(method, "https://x.test/p")
    if json is not None:
        return httpx.Response(status, json=json, headers=headers, request=request)
    return httpx.Response(status, content=content, headers=headers, request=request)


def test_parse_payload_cases():
    assert parse_payload(_resp(204)) is None
    assert parse_payload(_resp(200, content=b"")) is None
    assert parse_payload(_resp(200, content=b'{"a": 1}')) == {"a": 1}
    assert parse_payload(_resp(200, content=b'{"a": 1}', headers={"Content-Type": "text/plain"})) == {"a": 1}
    assert parse_payload(_resp(200, content=b'{"a": 1}', headers={"Content-Type": "text/html"})) == '{"a": 1}'
    assert parse_payload(_resp(500, content=b'{"a": 1}', headers={"Content-Type": "text/html"})) == {"a": 1}
    assert parse_payload(_resp(500, content=b"oops")) == "oops"


SPEC = build_request("GET", "p")


def _err(id_, value="boom"):
    return {"infos": {"info": [{"id": id_, "type": "ERROR", "value": value}]}}


@pytest.mark.parametrize(
    ("status", "body", "headers", "cls"),
    [
        (400, _err("NotFoundException"), None, NetLicensingNotFoundError),
        (400, _err("Other"), None, NetLicensingHTTPError),
        (401, None, None, NetLicensingAuthError),
        (403, None, None, NetLicensingAuthError),
        (402, None, None, NetLicensingPaymentRequiredError),
        (429, None, {"Retry-After": "7"}, NetLicensingRateLimitError),
        (404, None, None, NetLicensingHTTPError),
        (500, None, None, NetLicensingHTTPError),
        (200, _err("Boom"), None, NetLicensingHTTPError),
    ],
)
def test_check_response_mapping(status, body, headers, cls):
    response = _resp(status, json=body, headers=headers) if body else _resp(status, content=b"", headers=headers)
    with pytest.raises(cls) as exc_info:
        check_response(response, SPEC)
    assert type(exc_info.value) is cls
    assert exc_info.value.status_code == status


def test_check_response_rate_limit_retry_after_and_success():
    with pytest.raises(NetLicensingRateLimitError) as exc_info:
        check_response(_resp(429, content=b"", headers={"Retry-After": "7"}), SPEC)
    assert exc_info.value.retry_after == 7
    assert check_response(_resp(200, json={"ok": 1}), SPEC) == {"ok": 1}


CORE_POLICY = RetryPolicy(2, 0.5, 10.0)


def test_next_action_timeout_and_network():
    exc = httpx.ReadTimeout("t")
    mid = next_action(CORE_POLICY, SPEC, 0, exc=exc)
    assert mid.retry and mid.delay == 0.5 and mid.raise_now is None
    last = next_action(CORE_POLICY, SPEC, 2, exc=exc)
    assert not last.retry and isinstance(last.raise_now, NetLicensingTimeoutError)
    assert last.raise_now.__cause__ is exc
    net = next_action(CORE_POLICY, SPEC, 2, exc=httpx.ConnectError("c"))
    assert isinstance(net.raise_now, NetLicensingNetworkError)
    assert not isinstance(net.raise_now, NetLicensingTimeoutError)


def test_next_action_status():
    d = next_action(CORE_POLICY, SPEC, 1, response=_resp(503))
    assert d.retry and d.delay == 1.0
    post = build_request("POST", "p")
    assert next_action(CORE_POLICY, post, 0, response=_resp(503, method="POST")) == next_action(
        CORE_POLICY, post, 0, response=_resp(200)
    )
    ok = next_action(CORE_POLICY, SPEC, 0, response=_resp(200))
    assert not ok.retry and ok.raise_now is None


def test_next_action_retry_after_cap():
    inside = next_action(CORE_POLICY, SPEC, 0, response=_resp(429, content=b"", headers={"Retry-After": "3"}))
    assert inside.retry and inside.delay == 3.0
    over = next_action(CORE_POLICY, SPEC, 0, response=_resp(429, content=b"", headers={"Retry-After": "99"}))
    assert not over.retry and isinstance(over.raise_now, NetLicensingRateLimitError)
    huge = next_action(CORE_POLICY, SPEC, 0, response=_resp(429, content=b"", headers={"Retry-After": "1e999"}))
    assert isinstance(huge.raise_now, NetLicensingRateLimitError)


def test_next_action_retry_false_policy():
    policy = RetryPolicy.from_config(NetLicensingConfig(retries=5), retry=False)
    assert policy.retries == 0
    assert not next_action(policy, SPEC, 0, exc=httpx.ReadTimeout("t")).retry
    assert RetryPolicy.from_config(NetLicensingConfig(retries=5)).retries == 5


def test_config_rejects_nan_max_retry_after():
    with pytest.raises(ValueError):
        NetLicensingConfig(max_retry_after=float("nan"))


def test_client_helpers():
    cfg = NetLicensingConfig(api_key="k", headers={"X-A": "1"})
    assert build_auth(cfg) == ("apiKey", "k")
    assert build_auth(NetLicensingConfig(username="u", password="p")) == ("u", "p")
    assert build_auth(NetLicensingConfig()) is None
    headers = build_default_headers(cfg, "9")
    assert headers["User-Agent"] == "NetLicensing/Python 9" and headers["X-A"] == "1"
    assert build_timeout(cfg).connect == cfg.connect_timeout
    assert isinstance(SPEC, RequestSpec)


def test_config_rejects_non_finite_max_retry_after():
    for bad in (float("inf"), float("nan"), -1.0):
        with pytest.raises(ValueError):
            NetLicensingConfig(max_retry_after=bad)


def test_delay_never_non_finite():
    p = RetryPolicy(2, 0.5, math.inf)
    assert p.delay(0, math.inf) == 0.5
    assert p.delay(0, math.nan) == 0.5
    assert RetryPolicy(2, 0.5, 10.0).delay(0, 99.0) == 10.0
    assert math.isfinite(p.delay(0, 3.0))


@pytest.mark.parametrize("attempt", [31, 1023, 1024, 1999, 10**6])
def test_backoff_bounded_for_huge_attempt_numbers(attempt):
    policy = RetryPolicy(retries=2000, backoff=0.25, max_retry_after=60.0)
    delay = policy.delay(attempt)
    assert math.isfinite(delay)
    assert delay == 60.0  # capped at max(max_retry_after, backoff)


def test_backoff_cap_is_backoff_when_it_exceeds_max_retry_after():
    policy = RetryPolicy(retries=2000, backoff=5.0, max_retry_after=1.0)
    assert policy.delay(0) == 5.0
    assert policy.delay(2000) == 5.0


def test_backoff_exponent_capped_even_with_infinite_cap():
    policy = RetryPolicy(retries=2000, backoff=0.5, max_retry_after=math.inf)
    assert policy.delay(5000) == 0.5 * 2**30


_GATEWAY_HTML = b"<html><head><title>403 Forbidden</title></head><body>" + b"x" * 400 + b"</body></html>"


def test_check_response_403_gateway_html_is_generic_http_error():
    response = _resp(403, content=_GATEWAY_HTML, headers={"Content-Type": "text/html"})
    with pytest.raises(NetLicensingHTTPError) as exc_info:
        check_response(response, SPEC)
    error = exc_info.value
    assert type(error) is NetLicensingHTTPError
    assert error.status_code == 403
    assert str(error) == "HTTP 403: non-NetLicensing response (gateway/proxy?)"
    assert error.payload == response.text


def test_check_response_403_plain_text_is_generic_http_error():
    with pytest.raises(NetLicensingHTTPError) as exc_info:
        check_response(_resp(403, content=b"nope"), SPEC)
    assert type(exc_info.value) is NetLicensingHTTPError


@pytest.mark.parametrize(
    ("status", "kwargs"),
    [
        (401, {"content": _GATEWAY_HTML, "headers": {"Content-Type": "text/html"}}),
        (403, {"json": _err("Forbidden")}),
        (403, {"content": b""}),
        (
            403,
            {
                "content": b'<netlicensing xmlns="http://netlicensing.labs64.com/schema/context"><infos>'
                b'<info id="x" type="error">no</info></infos></netlicensing>',
                "headers": {"Content-Type": "application/xml"},
            },
        ),
    ],
)
def test_check_response_auth_error_kept(status, kwargs):
    with pytest.raises(NetLicensingAuthError):
        check_response(_resp(status, **kwargs), SPEC)


def _bad_json_response(status: int) -> httpx.Response:
    request = httpx.Request("GET", "https://example.test/core/v2/rest/product")
    return httpx.Response(status, content=b"<html>oops", headers={"Content-Type": "application/json"}, request=request)


def test_parse_payload_invalid_json_falls_back_to_text_on_error_status():
    assert parse_payload(_bad_json_response(502)) == "<html>oops"


def test_check_response_invalid_json_on_error_status_raises_typed_http_error():
    with pytest.raises(NetLicensingHTTPError) as exc_info:
        check_response(_bad_json_response(502), RequestSpec("GET", "product"))
    assert exc_info.value.status_code == 502


def test_check_response_invalid_json_on_success_raises_response_error():
    with pytest.raises(NetLicensingResponseError, match="invalid JSON in response"):
        check_response(_bad_json_response(200), RequestSpec("GET", "product"))
