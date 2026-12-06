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
        verify_signature: bool = False,
        public_key: str | bytes | None = None,
        **extra_parameters: Any,
    ) -> Call[ValidationResult]:
        """Same as ``licensees.validate``, including XML-DSig verification (``verify_signature``, ``public_key``)."""

        return _LICENSEES._prepare_validate(
            licensee_number,
            parameters,
            verify_signature=verify_signature,
            public_key=public_key,
            **extra_parameters,
        )


class ValidationService(ValidationCalls, SyncService):
    """Convenience wrapper for licensee validation endpoints."""

    validate = sync_method(ValidationCalls._prepare_validate)
