"""Async licensee service (shared logic in ``netlicensing.services.licensee``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import Licensee
from netlicensing.services._dispatch import async_method
from netlicensing.services.licensee import LicenseeCalls


class AsyncLicenseeService(LicenseeCalls, AsyncResourceService[Licensee]):
    """CRUD, validation, and transfer operations for licensees (async)."""

    create = async_method(LicenseeCalls._prepare_create)
    update = async_method(LicenseeCalls._prepare_update)
    validate = async_method(LicenseeCalls._prepare_validate)
    transfer = async_method(LicenseeCalls._prepare_transfer)
