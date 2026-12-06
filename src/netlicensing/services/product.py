"""Product service."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from netlicensing.models import LicenseeSecretMode, LicenseTemplate, Product, ProductDiscount, VatMode
from netlicensing.models.response import model_from_response
from netlicensing.services.base import ResourceService
from netlicensing.services.helpers import quote_segment


def _discounts(discount: Sequence[ProductDiscount | str] | None) -> list[str] | None:
    if discount is None:
        return None
    return [d.as_api_value() if isinstance(d, ProductDiscount) else d for d in discount]


class ProductService(ResourceService[Product]):
    """CRUD operations for NetLicensing products."""

    endpoint = "product"
    item_type = "Product"
    model = Product
    supports_force_cascade = True

    def create(
        self,
        product: Product | dict[str, Any] | None = None,
        *,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        version: str | None = None,
        description: str | None = None,
        licensing_info: str | None = None,
        licensee_auto_create: bool | None = None,
        licensee_secret_mode: LicenseeSecretMode | str | None = None,
        vat_mode: VatMode | str | None = None,
        discount: Sequence[ProductDiscount | str] | None = None,
        **custom_properties: Any,
    ) -> Product:
        return self._create_resource(
            product,
            number=number,
            active=active,
            name=name,
            version=version,
            description=description,
            licensingInfo=licensing_info,
            licenseeAutoCreate=licensee_auto_create,
            licenseeSecretMode=licensee_secret_mode,
            vatMode=vat_mode,
            discount=_discounts(discount),
            **custom_properties,
        )

    def update(
        self,
        number: str,
        product: Product | dict[str, Any] | None = None,
        *,
        active: bool | None = None,
        name: str | None = None,
        version: str | None = None,
        description: str | None = None,
        licensing_info: str | None = None,
        licensee_auto_create: bool | None = None,
        licensee_secret_mode: LicenseeSecretMode | str | None = None,
        vat_mode: VatMode | str | None = None,
        discount: Sequence[ProductDiscount | str] | None = None,
        **custom_properties: Any,
    ) -> Product:
        return self._update_resource(
            number,
            product,
            active=active,
            name=name,
            version=version,
            description=description,
            licensingInfo=licensing_info,
            licenseeAutoCreate=licensee_auto_create,
            licenseeSecretMode=licensee_secret_mode,
            vatMode=vat_mode,
            discount=_discounts(discount),
            **custom_properties,
        )

    def resolve_discount(
        self, product_number: str, promo_code: str, *, cart_total: Decimal | str | None = None
    ) -> LicenseTemplate:
        """Resolve a promo code to its discount license template."""

        data: dict[str, str] | None = None
        if cart_total is not None:
            data = {"cartTotal": format(cart_total, "f") if isinstance(cart_total, Decimal) else str(cart_total)}
        payload = self.client._request(
            "POST",
            f"{self.endpoint}/{quote_segment(product_number)}/discount/{quote_segment(promo_code)}/resolve",
            data=data,
        )
        return model_from_response(payload, model=LicenseTemplate, item_type="LicenseTemplate")
