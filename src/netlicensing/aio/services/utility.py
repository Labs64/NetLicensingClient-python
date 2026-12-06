"""Async utility service (shared logic in ``netlicensing.services.utility``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncService
from netlicensing.services._dispatch import async_method
from netlicensing.services.utility import UtilityCalls


class AsyncUtilityService(UtilityCalls, AsyncService):
    """Reference-data endpoints exposed by NetLicensing (async)."""

    list_countries = async_method(UtilityCalls._prepare_list_countries)
    list_license_types = async_method(UtilityCalls._prepare_list_license_types)
    list_licensing_models = async_method(UtilityCalls._prepare_list_licensing_models)
    list_currencies = async_method(UtilityCalls._prepare_list_currencies)
