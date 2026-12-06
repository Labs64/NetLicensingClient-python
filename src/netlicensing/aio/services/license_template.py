"""Async license template service (shared logic in ``netlicensing.services.license_template``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import LicenseTemplate
from netlicensing.services._dispatch import async_method
from netlicensing.services.license_template import LicenseTemplateCalls


class AsyncLicenseTemplateService(LicenseTemplateCalls, AsyncResourceService[LicenseTemplate]):
    """CRUD operations for license templates (async)."""

    create = async_method(LicenseTemplateCalls._prepare_create)
    update = async_method(LicenseTemplateCalls._prepare_update)
