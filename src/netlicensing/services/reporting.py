"""Reporting service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from netlicensing._core import Call, make_call
from netlicensing.models import Chart
from netlicensing.models.response import model_from_response
from netlicensing.services._dispatch import ServiceCalls, sync_method
from netlicensing.services.base import SyncService
from netlicensing.services.helpers import encode_filter, quote_segment

ReportName = Literal["requests-day", "licenses-revenue-day", "revenue-license-type"]


def _chart(payload: Any) -> Chart:
    return model_from_response(payload, model=Chart, item_type="Chart")


class ReportingCalls(ServiceCalls):
    """Shared request building for chart reports."""

    def _prepare_get(
        self,
        /,
        report_name: ReportName | str,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
    ) -> Call[Chart]:
        """Fetch a report; ``filter`` keys per spec: ``start``, ``end``, ``unit``."""

        return make_call(
            _chart, "GET", f"reporting/{quote_segment(report_name)}", params={"filter": encode_filter(filter)}
        )


class ReportingService(ReportingCalls, SyncService):
    """Chart reports (usage and revenue)."""

    get = sync_method(ReportingCalls._prepare_get)
