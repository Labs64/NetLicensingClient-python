"""Async license service (shared logic in ``netlicensing.services.license``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import License
from netlicensing.services._dispatch import async_method
from netlicensing.services.license import LicenseCalls


class AsyncLicenseService(LicenseCalls, AsyncResourceService[License]):
    """CRUD operations for licenses (async)."""

    create = async_method(LicenseCalls._prepare_create)
    update = async_method(LicenseCalls._prepare_update)
