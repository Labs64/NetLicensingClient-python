"""Async bundle service (shared logic in ``netlicensing.services.bundle``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import Bundle
from netlicensing.services._dispatch import async_method
from netlicensing.services.bundle import BundleCalls


class AsyncBundleService(BundleCalls, AsyncResourceService[Bundle]):
    """CRUD and obtain operations for bundles (async)."""

    create = async_method(BundleCalls._prepare_create)
    update = async_method(BundleCalls._prepare_update)
    obtain = async_method(BundleCalls._prepare_obtain)
