"""Async licensing model service (shared logic in ``netlicensing.services.licensing_model``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncService
from netlicensing.services._dispatch import async_method
from netlicensing.services.licensing_model import LicensingModelCalls


class AsyncLicensingModelService(LicensingModelCalls, AsyncService):
    """Extra operations offered by specific licensing models (async)."""

    render_pricing_table = async_method(LicensingModelCalls._prepare_render_pricing_table)
