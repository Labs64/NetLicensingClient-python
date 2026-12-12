"""The list of response-only fields shared by all NetLicensing clients (fixtures/read-only-fields.json)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from tests.conftest import envelope, form_body

FIELDS = json.loads((Path(__file__).parent / "fixtures" / "read-only-fields.json").read_text())
SERVICES = {
    "Product": "products",
    "ProductModule": "product_modules",
    "LicenseTemplate": "license_templates",
    "Licensee": "licensees",
    "License": "licenses",
    "Transaction": "transactions",
    "Token": "tokens",
    "Bundle": "bundles",
}


@pytest.mark.parametrize("item_type", SERVICES)
def test_entity_read_from_the_server_sends_no_response_only_field(make_client, requests_seen, item_type):
    case = FIELDS[item_type]
    props = {"number": "X-1", **case["required"], **case["readOnly"], **case["sent"], "myCustom": "keep"}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=envelope(item_type, props), request=request)

    service = getattr(make_client(handler), SERVICES[item_type])
    entity = service.get("X-1")
    requests_seen.clear()
    if item_type == "Token":
        service.create(entity)
    else:
        service.update("X-1", entity)
    body = form_body(requests_seen[0])

    assert not case["readOnly"].keys() & body.keys()
    assert case["sent"].keys() <= body.keys()
    assert body["myCustom"] == "keep"
