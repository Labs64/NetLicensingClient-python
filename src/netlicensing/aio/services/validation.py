"""Async validation service (shared logic in ``netlicensing.services.validation``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncService
from netlicensing.services._dispatch import async_method
from netlicensing.services.validation import ValidationCalls


class AsyncValidationService(ValidationCalls, AsyncService):
    """Convenience wrapper for licensee validation endpoints (async)."""

    validate = async_method(ValidationCalls._prepare_validate)
