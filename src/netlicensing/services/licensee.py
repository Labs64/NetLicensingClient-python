"""Licensee service."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import partial
from typing import Any

from netlicensing._core import Call, make_call
from netlicensing.exceptions import NetLicensingSignatureError
from netlicensing.models import Licensee, ValidationParameters, ValidationResult
from netlicensing.models.response import validation_from_response
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService, _true
from netlicensing.services.helpers import join_values, merge_fields, merge_payload
from netlicensing.xmldsig import PUBLIC_KEY_REQUIRED, _load_public_key, require_extra, verify_and_parse


def _verified_validation(body: bytes, *, public_key: str | bytes | None, trust_inline_key: bool) -> ValidationResult:
    """Verify the raw XML response and build the result from its signed content only."""

    return validation_from_response(verify_and_parse(body, public_key, trust_inline_key=trust_inline_key))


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
        aliases: Sequence[str] | str | None = None,
        marked_for_transfer: bool | None = None,
        **custom_properties: Any,
    ) -> Call[Licensee]:
        return self._prepare_create_resource(
            licensee,
            **merge_fields(
                custom_properties,
                productNumber=product_number,
                number=number,
                active=active,
                name=name,
                aliases=join_values(aliases),
                markedForTransfer=marked_for_transfer,
            ),
        )

    def _prepare_update(
        self,
        /,
        number: str,
        licensee: Licensee | dict[str, Any] | None = None,
        *,
        product_number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        aliases: Sequence[str] | str | None = None,
        marked_for_transfer: bool | None = None,
        **custom_properties: Any,
    ) -> Call[Licensee]:
        return self._prepare_update_resource(
            number,
            licensee,
            **merge_fields(
                custom_properties,
                productNumber=product_number,
                active=active,
                name=name,
                aliases=join_values(aliases),
                markedForTransfer=marked_for_transfer,
            ),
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
        verify_signature: bool = False,
        public_key: str | bytes | None = None,
        trust_inline_key: bool = False,
        **extra_parameters: Any,
    ) -> Call[ValidationResult]:
        """Validate the licensee's licenses.

        ``public_key`` (the vendor's PEM public key or certificate) turns on XML-DSig verification
        (``verify_signature=True`` is then redundant): the call asks for the XML response, verifies its
        signature against that key and parses the result from the signed content only. An unsigned, tampered
        or wrongly signed response raises :class:`~netlicensing.exceptions.NetLicensingSignatureError`.
        ``verify_signature=True`` without ``public_key`` fails closed before any request is sent.

        The server signs only for a client that authenticates with an API key that has a ``privateKey``.
        A client using a username and password is refused before any request is sent.

        ``trust_inline_key=True`` (with no ``public_key``) verifies against the key embedded in the response.
        That proves integrity only, not authenticity: anyone can sign a forged response with their own key.
        It exists for diagnostics and parity with the Java client; never rely on it for licensing decisions.
        Verification needs ``netlicensing-client[xmldsig]``.
        """

        validation_parameters = (
            parameters
            if isinstance(parameters, ValidationParameters)
            else ValidationParameters.model_validate(parameters or {})
        )
        if product_module_parameters:
            # A copy: the caller's instance must not pick up this call's module parameters.
            merged = {**validation_parameters.product_module_parameters, **product_module_parameters}
            validation_parameters = validation_parameters.model_copy(update={"product_module_parameters": merged})
        data = merge_payload(
            validation_parameters,
            productNumber=product_number,
            licenseeName=licensee_name,
            forOfflineUse=for_offline_use,
            dryRun=dry_run,
            **extra_parameters,
        )
        path = self._item_path(number, "validate")
        if not (verify_signature or public_key is not None or trust_inline_key):
            return make_call(validation_from_response, "POST", path, data=data)
        if public_key is None and not trust_inline_key:
            raise NetLicensingSignatureError(PUBLIC_KEY_REQUIRED)
        require_extra()  # fail before sending anything if the extra is missing
        if public_key is not None:
            _load_public_key(public_key)  # a malformed key fails here, before the request is sent
        call = make_call(
            partial(_verified_validation, public_key=public_key, trust_inline_key=trust_inline_key),
            "POST",
            path,
            data=data,
            headers={"Accept": "application/xml"},
            raw_body=True,
        )
        return replace(call, signed=True)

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
