"""Async transaction service (shared logic in ``netlicensing.services.transaction``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import Transaction
from netlicensing.services._dispatch import async_method
from netlicensing.services.transaction import TransactionCalls


class AsyncTransactionService(TransactionCalls, AsyncResourceService[Transaction]):
    """Read and admin operations for transactions (async)."""

    create = async_method(TransactionCalls._prepare_create)
    update = async_method(TransactionCalls._prepare_update)
    send_order_confirmation = async_method(TransactionCalls._prepare_send_order_confirmation)
