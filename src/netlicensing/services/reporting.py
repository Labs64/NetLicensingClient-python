"""Reporting service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from netlicensing.models import Chart
from netlicensing.models.response import model_from_response
from netlicensing.services.helpers import encode_filter, quote_segment

ReportName = Literal["requests-day", "licenses-revenue-day", "revenue-license-type"]


class ReportingService:
    """Chart reports (usage and revenue)."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def get(
        self,
        report_name: ReportName | str,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
    ) -> Chart:
        """Fetch a report; ``filter`` keys per spec: ``start``, ``end``, ``unit``."""

        payload = self.client._request(
            "GET",
            f"reporting/{quote_segment(report_name)}",
            params={"filter": encode_filter(filter)},
        )
        return model_from_response(payload, model=Chart, item_type="Chart")
