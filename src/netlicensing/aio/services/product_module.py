"""Async product module service (shared logic in ``netlicensing.services.product_module``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import ProductModule
from netlicensing.services._dispatch import async_method
from netlicensing.services.product_module import ProductModuleCalls


class AsyncProductModuleService(ProductModuleCalls, AsyncResourceService[ProductModule]):
    """CRUD operations for product modules (async)."""

    create = async_method(ProductModuleCalls._prepare_create)
    update = async_method(ProductModuleCalls._prepare_update)
