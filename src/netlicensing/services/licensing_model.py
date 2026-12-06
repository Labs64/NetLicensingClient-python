"""Licensing-model specific operations."""

from __future__ import annotations

from typing import Any


class LicensingModelService:
    """Extra operations offered by specific licensing models."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def render_pricing_table(self, product_module_number: str) -> str:
        """Render the HTML pricing table of a ``PricingTable`` product module."""

        html = self.client._request(
            "GET",
            "licensingmodel/PricingTable/render",
            params={"productModuleNumber": product_module_number},
            headers={"Accept": "text/html"},
        )
        return html if isinstance(html, str) else str(html)
