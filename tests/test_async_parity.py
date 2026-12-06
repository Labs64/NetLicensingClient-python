"""Parity guard: every public sync method has an async twin with the same parameters, and vice versa."""

from __future__ import annotations

import inspect
import re
from typing import Any

import pytest

import netlicensing.aio.services as aio_services
import netlicensing.services as sync_services
from netlicensing import AsyncNetLicensingClient, NetLicensingClient
from netlicensing.aio.services.base import AsyncService
from netlicensing.services.base import SyncService

# Methods that legitimately differ by name between the flavors (sync name -> async name).
CLIENT_RENAMES = {"close": "aclose"}

SYNC_SERVICE_CLASSES = [getattr(sync_services, name) for name in sorted(sync_services.__all__)]


def _public_methods(cls: type) -> dict[str, Any]:
    return {
        name: getattr(cls, name)
        for name in dir(cls)
        if not name.startswith("_") and inspect.isfunction(getattr(cls, name))
    }


def _normalize_return(annotation: Any) -> Any:
    """``X`` (sync) and ``X`` of a coroutine, ``Awaitable[X]``, ``Iterator[X]``/``AsyncIterator[X]`` compare equal."""

    if not isinstance(annotation, str):
        return annotation
    for pattern in (r"^Awaitable\[(.*)\]$", r"^Coroutine\[Any, Any, (.*)\]$"):
        match = re.match(pattern, annotation)
        if match:
            annotation = match.group(1)
    return re.sub(r"^Async(Iterator|Iterable|Generator)\[", r"\1[", annotation)


def _shape(func: Any) -> tuple[list[tuple[str, Any, Any, Any]], Any]:
    signature = inspect.signature(func)
    params = [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()]
    return params, _normalize_return(signature.return_annotation)


def _assert_pair(sync_cls: type, async_cls: type, renames: dict[str, str] | None = None) -> None:
    renames = renames or {}
    sync_methods = _public_methods(sync_cls)
    async_methods = _public_methods(async_cls)
    expected_async_names = {renames.get(name, name) for name in sync_methods}
    missing = sorted(expected_async_names - set(async_methods))
    extra = sorted(set(async_methods) - expected_async_names)
    assert not missing, f"{async_cls.__name__} lacks async counterparts for: {missing}"
    assert not extra, f"{async_cls.__name__} has methods with no sync counterpart: {extra}"
    for name, sync_method in sync_methods.items():
        async_method = async_methods[renames.get(name, name)]
        assert inspect.iscoroutinefunction(async_method) or inspect.isasyncgenfunction(async_method), (
            f"{async_cls.__name__}.{name} must be async"
        )
        assert not (inspect.iscoroutinefunction(sync_method) or inspect.isasyncgenfunction(sync_method))
        assert _shape(sync_method) == _shape(async_method), f"{sync_cls.__name__}.{name} signature differs"


def _async_twin(sync_cls: type) -> type:
    name = f"Async{sync_cls.__name__}"
    assert hasattr(aio_services, name), f"netlicensing.aio.services has no {name}"
    twin: type = getattr(aio_services, name)
    return twin


@pytest.mark.parametrize("sync_cls", SYNC_SERVICE_CLASSES, ids=lambda cls: cls.__name__)
def test_every_sync_service_has_an_async_twin_with_identical_methods(sync_cls):
    _assert_pair(sync_cls, _async_twin(sync_cls))


def test_no_async_service_without_sync_twin():
    sync_names = {f"Async{name}" for name in sync_services.__all__}
    assert set(aio_services.__all__) == sync_names


async def test_client_service_attributes_match():
    sync_client = NetLicensingClient(api_key="k")
    async_client = AsyncNetLicensingClient(api_key="k")
    try:
        sync_attrs = {k: type(v) for k, v in vars(sync_client).items() if isinstance(v, SyncService)}
        async_attrs = {k: type(v) for k, v in vars(async_client).items() if isinstance(v, AsyncService)}
        assert set(sync_attrs) == set(async_attrs)
        assert len(sync_attrs) == 14
        for attr, sync_cls in sync_attrs.items():
            assert async_attrs[attr] is _async_twin(sync_cls), attr
    finally:
        sync_client.close()
        await async_client.aclose()


def test_client_shortcuts_match():
    _assert_pair(NetLicensingClient, AsyncNetLicensingClient, CLIENT_RENAMES)


def test_constructor_kwargs_match():
    sync_params = inspect.signature(NetLicensingClient).parameters
    async_params = inspect.signature(AsyncNetLicensingClient).parameters
    assert list(sync_params) == list(async_params)
    transport_types = {"http_client", "transport"}
    for name, param in sync_params.items():
        other = async_params[name]
        assert (param.kind, param.default) == (other.kind, other.default), name
        if name not in transport_types:
            assert param.annotation == other.annotation, name
    assert async_params["http_client"].annotation == "httpx.AsyncClient | None"
    assert async_params["transport"].annotation == "httpx.AsyncBaseTransport | None"


def test_guard_detects_a_sync_only_method():
    """The guard itself fails when someone adds a sync method without its async twin."""

    class Fake(sync_services.ProductService):
        def export(self, number: str) -> str:
            return number

    with pytest.raises(AssertionError, match=r"lacks async counterparts for: \['export'\]"):
        _assert_pair(Fake, aio_services.AsyncProductService)


def test_guard_detects_a_signature_drift():
    class Fake(aio_services.AsyncProductService):
        async def resolve_discount(self, product_number: str, promo_code: str) -> Any:
            return None

    with pytest.raises(AssertionError, match="signature differs"):
        _assert_pair(sync_services.ProductService, Fake)
