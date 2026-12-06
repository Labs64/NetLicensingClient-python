"""Payment method service."""

from __future__ import annotations

from typing import Any

from netlicensing._core import Call
from netlicensing.models import PaymentMethod
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService


class PaymentMethodCalls(ResourceCalls[PaymentMethod]):
    """Shared request building for payment methods."""

    endpoint = "paymentmethod"
    item_type = "PaymentMethod"
    model = PaymentMethod
    supports_create = False
    supports_delete = False

    def _prepare_create(
        self, /, resource: PaymentMethod | dict[str, Any] | None = None, **properties: Any
    ) -> Call[PaymentMethod]:
        raise NotImplementedError("NetLicensing does not expose public payment method creation")

    def _prepare_update(
        self,
        /,
        number: str,
        payment_method: PaymentMethod | dict[str, Any] | None = None,
        **properties: Any,
    ) -> Call[PaymentMethod]:
        return self._prepare_update_resource(number, payment_method, **properties)

    def _prepare_delete(self, /, number: str, *, force_cascade: bool = False) -> Call[bool]:
        raise NotImplementedError("NetLicensing does not expose public payment method deletion")


class PaymentMethodService(PaymentMethodCalls, ResourceService[PaymentMethod]):
    """Read and update operations for payment methods."""

    create = sync_method(PaymentMethodCalls._prepare_create)
    update = sync_method(PaymentMethodCalls._prepare_update)
