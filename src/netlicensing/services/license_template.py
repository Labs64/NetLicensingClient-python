"""License template service."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from netlicensing.models import DiscountType, LicenseTemplate, LicenseType, TimeVolumePeriod
from netlicensing.services.base import ResourceService


class LicenseTemplateService(ResourceService[LicenseTemplate]):
    """CRUD operations for license templates."""

    endpoint = "licensetemplate"
    item_type = "LicenseTemplate"
    model = LicenseTemplate
    supports_force_cascade = True

    def create(
        self,
        license_template: LicenseTemplate | dict[str, Any] | None = None,
        *,
        product_module_number: str | None = None,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        license_type: LicenseType | str | None = None,
        price: Decimal | str | None = None,
        currency: str | None = None,
        time_volume: int | None = None,
        time_volume_period: TimeVolumePeriod | str | None = None,
        max_sessions: int | None = None,
        quantity: int | None = None,
        grace_period: bool | None = None,
        promo_code: str | None = None,
        discount_type: DiscountType | str | None = None,
        discount_amount: Decimal | str | None = None,
        discount_currency: str | None = None,
        min_cart_total: Decimal | str | None = None,
        start_date: datetime | str | None = None,
        end_date: datetime | str | None = None,
        **custom_properties: Any,
    ) -> LicenseTemplate:
        return self._create_resource(
            license_template,
            productModuleNumber=product_module_number,
            number=number,
            active=active,
            name=name,
            licenseType=license_type,
            price=price,
            currency=currency,
            timeVolume=time_volume,
            timeVolumePeriod=time_volume_period,
            maxSessions=max_sessions,
            quantity=quantity,
            gracePeriod=grace_period,
            promoCode=promo_code,
            discountType=discount_type,
            discountAmount=discount_amount,
            discountCurrency=discount_currency,
            minCartTotal=min_cart_total,
            startDate=start_date,
            endDate=end_date,
            **custom_properties,
        )

    def update(
        self,
        number: str,
        license_template: LicenseTemplate | dict[str, Any] | None = None,
        *,
        active: bool | None = None,
        name: str | None = None,
        license_type: LicenseType | str | None = None,
        price: Decimal | str | None = None,
        currency: str | None = None,
        time_volume: int | None = None,
        time_volume_period: TimeVolumePeriod | str | None = None,
        max_sessions: int | None = None,
        quantity: int | None = None,
        grace_period: bool | None = None,
        promo_code: str | None = None,
        discount_type: DiscountType | str | None = None,
        discount_amount: Decimal | str | None = None,
        discount_currency: str | None = None,
        min_cart_total: Decimal | str | None = None,
        start_date: datetime | str | None = None,
        end_date: datetime | str | None = None,
        **custom_properties: Any,
    ) -> LicenseTemplate:
        return self._update_resource(
            number,
            license_template,
            active=active,
            name=name,
            licenseType=license_type,
            price=price,
            currency=currency,
            timeVolume=time_volume,
            timeVolumePeriod=time_volume_period,
            maxSessions=max_sessions,
            quantity=quantity,
            gracePeriod=grace_period,
            promoCode=promo_code,
            discountType=discount_type,
            discountAmount=discount_amount,
            discountCurrency=discount_currency,
            minCartTotal=min_cart_total,
            startDate=start_date,
            endDate=end_date,
            **custom_properties,
        )
