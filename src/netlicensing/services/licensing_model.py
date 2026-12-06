"""Licensing-model specific operations."""

from __future__ import annotations

from typing import Any

from netlicensing._core import Call, make_call
from netlicensing.services._dispatch import ServiceCalls, sync_method
from netlicensing.services.base import SyncService


def _html(payload: Any) -> str:
    return payload if isinstance(payload, str) else str(payload)


class LicensingModelCalls(ServiceCalls):
    """Shared request building for licensing-model operations."""

    def _prepare_render_pricing_table(self, /, product_module_number: str) -> Call[str]:
        """Render the HTML pricing table of a ``PricingTable`` product module."""

        return make_call(
            _html,
            "GET",
            "licensingmodel/PricingTable/render",
            params={"productModuleNumber": product_module_number},
            headers={"Accept": "text/html"},
        )


class LicensingModelService(LicensingModelCalls, SyncService):
    """Extra operations offered by specific licensing models."""

    render_pricing_table = sync_method(LicensingModelCalls._prepare_render_pricing_table)
