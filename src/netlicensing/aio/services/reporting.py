"""Async reporting service (shared logic in ``netlicensing.services.reporting``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncService
from netlicensing.services._dispatch import async_method
from netlicensing.services.reporting import ReportingCalls


class AsyncReportingService(ReportingCalls, AsyncService):
    """Chart reports (usage and revenue) (async)."""

    get = async_method(ReportingCalls._prepare_get)
