"""Async payment method service (shared logic in ``netlicensing.services.payment_method``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import PaymentMethod
from netlicensing.services._dispatch import async_method
from netlicensing.services.payment_method import PaymentMethodCalls


class AsyncPaymentMethodService(PaymentMethodCalls, AsyncResourceService[PaymentMethod]):
    """Read and update operations for payment methods (async)."""

    create = async_method(PaymentMethodCalls._prepare_create)
    update = async_method(PaymentMethodCalls._prepare_update)
