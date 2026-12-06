from __future__ import annotations

import contextlib

import httpx
import pytest

from tests.conftest import envelope, page_envelope


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=envelope("Product", {"number": "P"}), request=request)


def _raw(request: httpx.Request) -> str:
    return request.url.raw_path.decode()


def test_number_with_slash_is_encoded(make_client, requests_seen):
    make_client(_ok).products.get("A/B C")
    assert _raw(requests_seen[0]).endswith("/product/A%2FB%20C")


def test_dot_segments_cannot_escape(make_client, requests_seen):
    make_client(_ok).products.get("../x")
    assert _raw(requests_seen[0]) == "/core/v2/rest/product/..%2Fx"
    requests_seen.clear()
    make_client(_ok).products.get("..")
    assert _raw(requests_seen[0]) == "/core/v2/rest/product/%2E%2E"
    requests_seen.clear()
    make_client(_ok).products.get(".")
    assert _raw(requests_seen[0]) == "/core/v2/rest/product/%2E"


def test_query_and_fragment_chars_stay_in_path(make_client, requests_seen):
    client = make_client(_ok)
    client.products.get("x?y=1")
    client.products.get("P#1")
    assert _raw(requests_seen[0]).endswith("/product/x%3Fy%3D1")
    assert _raw(requests_seen[1]).endswith("/product/P%231")
    assert not requests_seen[0].url.params


@pytest.mark.parametrize(
    "call,suffix",
    [
        (lambda c: c.products.update("A/B", name="x"), "/product/A%2FB"),
        (lambda c: c.products.delete("A/B"), "/product/A%2FB"),
        (lambda c: c.licensees.validate("A/B"), "/licensee/A%2FB/validate"),
        (lambda c: c.licensees.transfer("A/B", "S"), "/licensee/A%2FB/transfer"),
        (lambda c: c.bundles.obtain("A/B", "L"), "/bundle/A%2FB/obtain"),
        (lambda c: c.tokens.delete("A/B"), "/token/A%2FB"),
        (lambda c: c.notifications.delete("A/B"), "/notification/A%2FB"),
    ],
)
def test_all_services_encode(make_client, requests_seen, call, suffix):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=page_envelope("Product", [{"number": "P"}]), request=request)

    with contextlib.suppress(Exception):
        call(make_client(handler))
    assert _raw(requests_seen[0]).split("?")[0].endswith(suffix)
