"""Licensee service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from netlicensing._core import Call, make_call
from netlicensing.models import Licensee, ValidationParameters, ValidationResult
from netlicensing.models.response import validation_from_response
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService, _true
from netlicensing.services.helpers import merge_payload


class LicenseeCalls(ResourceCalls[Licensee]):
    """Shared request building for licensees."""

    endpoint = "licensee"
    item_type = "Licensee"
    model = Licensee
    supports_force_cascade = True

    def _prepare_create(
        self,
        /,
        licensee: Licensee | dict[str, Any] | None = None,
        *,
        product_number: str | None = None,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        **custom_properties: Any,
    ) -> Call[Licensee]:
        return self._prepare_create_resource(
            licensee,
            productNumber=product_number,
            number=number,
            active=active,
            name=name,
            **custom_properties,
        )

    def _prepare_update(
        self,
        /,
        number: str,
        licensee: Licensee | dict[str, Any] | None = None,
        *,
        active: bool | None = None,
        name: str | None = None,
        marked_for_transfer: bool | None = None,
        **custom_properties: Any,
    ) -> Call[Licensee]:
        return self._prepare_update_resource(
            number,
            licensee,
            active=active,
            name=name,
            markedForTransfer=marked_for_transfer,
            **custom_properties,
        )

    def _prepare_validate(
        self,
        /,
        number: str,
        parameters: ValidationParameters | Mapping[str, Any] | None = None,
        *,
        product_number: str | None = None,
        licensee_name: str | None = None,
        for_offline_use: bool | None = None,
        dry_run: bool | None = None,
        product_module_parameters: dict[str, dict[str, Any] | None] | None = None,
        **extra_parameters: Any,
    ) -> Call[ValidationResult]:
        validation_parameters = parameters
        if not isinstance(validation_parameters, ValidationParameters):
            validation_parameters = ValidationParameters.model_validate(parameters or {})
        if product_module_parameters:
            validation_parameters.product_module_parameters.update(product_module_parameters)
        data = merge_payload(
            validation_parameters,
            productNumber=product_number,
            licenseeName=licensee_name,
            forOfflineUse=for_offline_use,
            dryRun=dry_run,
            **extra_parameters,
        )
        return make_call(validation_from_response, "POST", self._item_path(number, "validate"), data=data)

    def _prepare_transfer(self, /, number: str, source_licensee_number: str) -> Call[bool]:
        return make_call(
            _true,
            "POST",
            self._item_path(number, "transfer"),
            data={"sourceLicenseeNumber": source_licensee_number},
        )


class LicenseeService(LicenseeCalls, ResourceService[Licensee]):
    """CRUD, validation, and transfer operations for licensees."""

    create = sync_method(LicenseeCalls._prepare_create)
    update = sync_method(LicenseeCalls._prepare_update)
    validate = sync_method(LicenseeCalls._prepare_validate)
    transfer = sync_method(LicenseeCalls._prepare_transfer)
