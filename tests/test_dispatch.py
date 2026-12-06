"""The sync/async method generator: metadata, guards, and dynamic dispatch to ``_prepare_*``."""

from __future__ import annotations

import inspect
from typing import Any

import httpx
import pytest

from netlicensing._core import Call, make_call
from netlicensing.aio.services import AsyncProductService
from netlicensing.models import Product
from netlicensing.services import ProductService, ResourceService
from netlicensing.services._dispatch import ServiceCalls, async_method, sync_method
from tests.conftest import envelope, form_body


def test_generated_method_metadata_matches_hand_written_method():
    create = ProductService.create
    assert create.__name__ == "create"
    assert create.__qualname__ == "ProductService.create"
    assert create.__module__ == "netlicensing.services.product"
    signature = inspect.signature(create)
    assert list(signature.parameters)[:3] == ["self", "product", "number"]
    assert signature.parameters["self"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert signature.return_annotation == "Product"
    assert create.__annotations__["return"] == "Product"
    assert ProductService.resolve_discount.__doc__ == "Resolve a promo code to its discount license template."

    async_create = AsyncProductService.create
    assert async_create.__qualname__ == "AsyncProductService.create"
    assert async_create.__module__ == "netlicensing.aio.services.product"
    assert inspect.iscoroutinefunction(async_create)
    assert inspect.signature(async_create) == signature


def test_prepare_name_is_required():
    def build(self: Any) -> Call[int]:
        raise AssertionError

    with pytest.raises(TypeError, match="_prepare_<public name>"):
        sync_method(build)


def test_prepare_must_return_a_call():
    def _prepare_count(self: Any) -> int:
        raise AssertionError

    with pytest.raises(TypeError, match=r"-> Call\[...\]"):
        async_method(_prepare_count)


def test_generated_method_must_be_bound_under_its_public_name():
    class Calls(ServiceCalls):
        def _prepare_count(self, /) -> Call[int]:
            raise AssertionError

    with pytest.raises(TypeError, match="names must match"):

        class Service(Calls):
            total = sync_method(Calls._prepare_count)


def test_override_of_prepare_applies_to_both_flavors(make_client, requests_seen):
    class Custom(ProductService):
        def _prepare_get(self, /, number: str) -> Call[Product]:
            return make_call(lambda payload: Product(number="custom"), "GET", f"custom/{number}")

    client = make_client(lambda r: httpx.Response(200, json={}, request=r))
    assert Custom(client).get("X").number == "custom"
    assert requests_seen[0].url.path.endswith("/custom/X")


def test_sync_low_level_request_and_legacy_resource_helpers(make_client, requests_seen):
    class Legacy(ResourceService[Product]):
        endpoint = "product"
        item_type = "Product"
        model = Product

    client = make_client(lambda r: httpx.Response(200, json=envelope("Product", {"number": "P-1"}), request=r))
    assert client._request("GET", "/product/P-1")["items"]["item"][0]["type"] == "Product"
    legacy = Legacy(client)
    assert legacy._create_resource(None, number="P-1").number == "P-1"
    assert legacy._update_resource("P-1", {"name": "N"}).number == "P-1"
    assert form_body(requests_seen[1]) == {"number": "P-1"}
    assert form_body(requests_seen[2]) == {"name": "N"}
    assert requests_seen[2].url.path.endswith("/product/P-1")
