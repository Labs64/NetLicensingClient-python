"""Async product service (shared logic in ``netlicensing.services.product``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import Product
from netlicensing.services._dispatch import async_method
from netlicensing.services.product import ProductCalls


class AsyncProductService(ProductCalls, AsyncResourceService[Product]):
    """CRUD operations for NetLicensing products (async)."""

    create = async_method(ProductCalls._prepare_create)
    update = async_method(ProductCalls._prepare_update)
    resolve_discount = async_method(ProductCalls._prepare_resolve_discount)
