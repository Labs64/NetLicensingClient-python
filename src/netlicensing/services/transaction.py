"""Transaction service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from netlicensing._core import Call, make_call
from netlicensing.models import Transaction, TransactionSource, TransactionStatus
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService
from netlicensing.services.helpers import merge_fields


def _none(_payload: Any) -> None:
    return None


class TransactionCalls(ResourceCalls[Transaction]):
    """Shared request building for transactions."""

    endpoint = "transaction"
    item_type = "Transaction"
    model = Transaction
    supports_delete = False

    def _prepare_create(
        self,
        /,
        transaction: Transaction | dict[str, Any] | None = None,
        *,
        status: TransactionStatus | str | None = None,
        source: TransactionSource | str | None = None,
        grand_total: Decimal | str | None = None,
        discount: Decimal | str | None = None,
        currency: str | None = None,
        active: bool | None = None,
        number: str | None = None,
        **properties: Any,
    ) -> Call[Transaction]:
        return self._prepare_create_resource(
            transaction,
            **merge_fields(
                properties,
                status=status,
                source=source,
                grandTotal=grand_total,
                discount=discount,
                currency=currency,
                active=active,
                number=number,
            ),
        )

    def _prepare_update(
        self,
        /,
        number: str,
        transaction: Transaction | dict[str, Any] | None = None,
        *,
        source: TransactionSource | str | None = None,
        status: TransactionStatus | str | None = None,
        grand_total: Decimal | str | None = None,
        discount: Decimal | str | None = None,
        currency: str | None = None,
        active: bool | None = None,
        **properties: Any,
    ) -> Call[Transaction]:
        return self._prepare_update_resource(
            number,
            transaction,
            **merge_fields(
                properties,
                status=status,
                source=source,
                grandTotal=grand_total,
                discount=discount,
                currency=currency,
                active=active,
            ),
        )

    def _prepare_delete(self, /, number: str, *, force_cascade: bool = False) -> Call[bool]:
        raise NotImplementedError("NetLicensing does not expose public transaction deletion")

    def _prepare_send_order_confirmation(self, /, number: str) -> Call[None]:
        """E-mail the order confirmation. A GET with a side effect, so it is never retried."""

        return make_call(
            _none,
            "GET",
            self._item_path(number, "sendorderconfirmation"),
            expected_status={204},
            retry=False,
        )


class TransactionService(TransactionCalls, ResourceService[Transaction]):
    """Read and admin operations for transactions."""

    create = sync_method(TransactionCalls._prepare_create)
    update = sync_method(TransactionCalls._prepare_update)
    send_order_confirmation = sync_method(TransactionCalls._prepare_send_order_confirmation)
