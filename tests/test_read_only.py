"""MODEL-1/2/3/12: read-only response properties never go back out in to_form()."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import envelope, form_body

# (service attr, item type, response props, keys that must not be re-sent)
CASES = [
    ("bundles", "Bundle", {"number": "B-1", "name": "n", "productNumber": "P-1"}, {"productNumber"}),
    (
        "transactions",
        "Transaction",
        {
            "number": "T-1",
            "status": "CLOSED",
            "dateCreated": "2024-01-01T00:00:00Z",
            "dateClosed": "2024-01-02T00:00:00Z",
            "paymentMethod": "PAYPAL",
        },
        {"dateCreated", "dateClosed"},
    ),
    (
        "licenses",
        "License",
        {"number": "L-1", "price": "1.00", "currency": "EUR", "productModuleNumber": "M-1"},
        {"price", "currency", "productModuleNumber"},
    ),
    (
        "license_templates",
        "LicenseTemplate",
        {"number": "LT-1", "productModuleName": "Mod", "price": "1.00"},
        {"productModuleName"},
    ),
    ("tokens", "Token", {"number": "K-1", "oAuth": "x", "tokenType": "SHOP"}, {"oAuth"}),
]


@pytest.mark.parametrize(("attr", "item_type", "props", "forbidden"), CASES)
def test_get_then_update_does_not_resend_read_only(make_client, requests_seen, attr, item_type, props, forbidden):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=envelope(item_type, {**props, "myCustom": "keep"}), request=request)

    client = make_client(handler)
    service = getattr(client, attr)
    entity = service.get(props["number"])
    requests_seen.clear()
    if attr == "tokens":
        service.create(entity)
    else:
        service.update(props["number"], entity)
    body = form_body(requests_seen[0])
    assert not forbidden & body.keys()
    assert body["myCustom"] == "keep"
    if "paymentMethod" in props:
        assert body["paymentMethod"] == props["paymentMethod"]
