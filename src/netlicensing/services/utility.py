"""Utility/reference-data service."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from netlicensing._core import Call, make_call
from netlicensing.models import Country, Page
from netlicensing.models.response import NetLicensingResponse, item_to_dict, page_from_response
from netlicensing.services._dispatch import ServiceCalls, sync_method
from netlicensing.services.base import SyncService


def _countries(payload: Any) -> Page[Country]:
    return page_from_response(payload, model=Country, item_type="Country")


class UtilityCalls(ServiceCalls):
    """Shared request building for the reference-data endpoints."""

    def _prepare_list_countries(self, /, filter: str | None = None) -> Call[Page[Country]]:
        params = {"filter": filter} if filter else None
        return make_call(_countries, "GET", "utility/countries", params=params)

    def _prepare_list_license_types(self, /) -> Call[list[str]]:
        return make_call(self._values_of("LicenseType"), "GET", "utility/licenseTypes")

    def _prepare_list_licensing_models(self, /) -> Call[list[str]]:
        return make_call(self._values_of("LicensingModelProperties"), "GET", "utility/licensingModels")

    def _prepare_list_currencies(self, /) -> Call[list[str]]:
        return make_call(self._values_of("Currency"), "GET", "utility/currencies")

    @classmethod
    def _values_of(cls, item_type: str) -> Callable[[Any], list[str]]:
        return lambda payload: cls._reference_values(payload, item_type)

    @staticmethod
    def _reference_values(payload: Any, item_type: str) -> list[str]:
        response = NetLicensingResponse.from_payload(payload)
        values: list[str] = []
        for item in response.items:
            if item.get("type") == item_type:
                data = item_to_dict(item)
                value = data.get("name") or data.get("number") or data.get("value") or data.get("licenseType")
                if value is not None:
                    values.append(str(value))
        return values


class UtilityService(UtilityCalls, SyncService):
    """Reference-data endpoints exposed by NetLicensing."""

    list_countries = sync_method(UtilityCalls._prepare_list_countries)
    list_license_types = sync_method(UtilityCalls._prepare_list_license_types)
    list_licensing_models = sync_method(UtilityCalls._prepare_list_licensing_models)
    list_currencies = sync_method(UtilityCalls._prepare_list_currencies)
