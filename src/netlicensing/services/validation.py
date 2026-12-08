"""Validation service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from netlicensing._core import Call
from netlicensing.models import ValidationParameters, ValidationResult
from netlicensing.services._dispatch import ServiceCalls, sync_method
from netlicensing.services.base import SyncService
from netlicensing.services.licensee import LicenseeCalls

_LICENSEES = LicenseeCalls()


class ValidationCalls(ServiceCalls):
    """Shared request building for validation (same request as ``licensees.validate``)."""

    def _prepare_validate(
        self,
        /,
        licensee_number: str,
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
        """Same as ``licensees.validate``, including XML-DSig verification.

        ``public_key`` turns verification on; ``verify_signature=True`` without it fails closed unless
        ``trust_inline_key=True`` (integrity only, not authenticity: diagnostics and Java parity only).
        """

        return _LICENSEES._prepare_validate(
            licensee_number,
            parameters,
            product_number=product_number,
            licensee_name=licensee_name,
            for_offline_use=for_offline_use,
            dry_run=dry_run,
            product_module_parameters=product_module_parameters,
            verify_signature=verify_signature,
            public_key=public_key,
            trust_inline_key=trust_inline_key,
            **extra_parameters,
        )


class ValidationService(ValidationCalls, SyncService):
    """Convenience wrapper for licensee validation endpoints."""

    validate = sync_method(ValidationCalls._prepare_validate)
