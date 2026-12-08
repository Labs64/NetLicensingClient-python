"""Regressions found in review: camelCase kwargs, validate shortcuts and form serialisation."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from netlicensing import Licensee, Product
from netlicensing.models.response import validation_from_response
from tests.conftest import envelope, form_body, validation_envelope


@pytest.mark.parametrize(
    ("service", "method", "args", "item_type", "api_fields"),
    [
        ("tokens", "create", (), "Token", {"productNumber": "P", "privateKey": "K", "successURL": "u"}),
        ("tokens", "create_api_key_token", (), "Token", {"productNumber": "P"}),
        ("tokens", "create_shop_token", ("C",), "Token", {"productNumber": "P"}),
        ("licensees", "create", (), "Licensee", {"productNumber": "P", "markedForTransfer": "true"}),
        ("licensees", "update", ("X",), "Licensee", {"productNumber": "P", "markedForTransfer": "true"}),
        ("licenses", "create", (), "License", {"licenseeNumber": "C", "licenseTemplateNumber": "T"}),
        ("licenses", "update", ("X",), "License", {"licenseeNumber": "C", "startDate": "now"}),
        ("license_templates", "create", (), "LicenseTemplate", {"hideLicenses": "true", "licenseType": "FEATURE"}),
        ("license_templates", "update", ("X",), "LicenseTemplate", {"productModuleNumber": "M"}),
        ("product_modules", "create", (), "ProductModule", {"productNumber": "P", "licensingModel": "Rental"}),
        ("product_modules", "update", ("X",), "ProductModule", {"licensingModel": "Rental"}),
        ("transactions", "create", (), "Transaction", {"grandTotal": "1"}),
        ("transactions", "update", ("X",), "Transaction", {"grandTotal": "1"}),
        ("bundles", "create", (), "Bundle", {"licenseTemplateNumbers": "A,B"}),
    ],
)
def test_api_names_are_still_accepted_as_kwargs(
    make_client: Any,
    requests_seen: list[httpx.Request],
    service: str,
    method: str,
    args: Any,
    item_type: str,
    api_fields: dict[str, str],
) -> None:
    client = make_client(lambda r: httpx.Response(200, json=envelope(item_type, {"number": "X"}), request=r))
    getattr(getattr(client, service), method)(*args, **api_fields)
    assert api_fields.items() <= form_body(requests_seen[0]).items()


def test_python_and_api_name_together_are_rejected(make_client: Any, requests_seen: list[httpx.Request]) -> None:
    client = make_client(lambda r: httpx.Response(200, request=r))
    with pytest.raises(TypeError, match="productNumber"):
        client.licensees.create(product_number="P-1", productNumber="P-2")
    assert not requests_seen


@pytest.mark.parametrize("typo", ["publickey", "verify_signiture", "dryrun"])
def test_validate_shortcut_rejects_unknown_keywords(
    make_client: Any, requests_seen: list[httpx.Request], typo: str
) -> None:
    client = make_client(lambda r: httpx.Response(200, json=validation_envelope(True), request=r))
    with pytest.raises(TypeError, match=typo):
        client.validate("C-1", **{typo: "x"})
    assert not requests_seen


async def test_async_validate_shortcut_rejects_unknown_keywords(make_async_client: Any) -> None:
    client = make_async_client(lambda r: httpx.Response(200, json=validation_envelope(True), request=r))
    with pytest.raises(TypeError, match="publickey"):
        await client.validate("C-1", publickey="x")


def test_unreadable_licensee_item_keeps_the_module_validations() -> None:
    payload = validation_envelope(True)
    payload["items"]["item"].insert(0, {"type": "Licensee", "property": [{"name": "active", "value": ""}]})
    result = validation_from_response(payload)
    assert result.licensee is None
    assert result.is_valid()


def test_to_form_omits_empty_aliases_and_honours_excluded_discounts() -> None:
    assert "aliases" not in Licensee.model_validate({"aliases": ""}).to_form()
    assert "discount" not in Product(discounts=[]).to_form(exclude={"discounts"})
