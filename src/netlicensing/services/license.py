"""License service."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from netlicensing._core import Call
from netlicensing.models import License, TimeVolumePeriod
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService
from netlicensing.services.helpers import merge_fields


class LicenseCalls(ResourceCalls[License]):
    """Shared request building for licenses."""

    endpoint = "license"
    item_type = "License"
    model = License
    supports_force_cascade = True

    def _prepare_create(
        self,
        /,
        license: License | dict[str, Any] | None = None,
        *,
        licensee_number: str | None = None,
        license_template_number: str | None = None,
        transaction_number: str | None = None,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        hidden: bool | None = None,
        start_date: datetime | str | None = None,
        time_volume: int | None = None,
        time_volume_period: TimeVolumePeriod | str | None = None,
        max_sessions: int | None = None,
        quantity: int | None = None,
        used_quantity: int | None = None,
        parent_feature: str | None = None,
        grace_period: bool | None = None,
        **custom_properties: Any,
    ) -> Call[License]:
        return self._prepare_create_resource(
            license,
            **merge_fields(
                custom_properties,
                licenseeNumber=licensee_number,
                licenseTemplateNumber=license_template_number,
                transactionNumber=transaction_number,
                number=number,
                active=active,
                name=name,
                hidden=hidden,
                startDate=start_date,
                timeVolume=time_volume,
                timeVolumePeriod=time_volume_period,
                maxSessions=max_sessions,
                quantity=quantity,
                usedQuantity=used_quantity,
                parentFeature=parent_feature,
                gracePeriod=grace_period,
            ),
        )

    def _prepare_update(
        self,
        /,
        number: str,
        license: License | dict[str, Any] | None = None,
        *,
        licensee_number: str | None = None,
        license_template_number: str | None = None,
        transaction_number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        hidden: bool | None = None,
        start_date: datetime | str | None = None,
        time_volume: int | None = None,
        time_volume_period: TimeVolumePeriod | str | None = None,
        max_sessions: int | None = None,
        quantity: int | None = None,
        used_quantity: int | None = None,
        parent_feature: str | None = None,
        grace_period: bool | None = None,
        **custom_properties: Any,
    ) -> Call[License]:
        return self._prepare_update_resource(
            number,
            license,
            **merge_fields(
                custom_properties,
                licenseeNumber=licensee_number,
                licenseTemplateNumber=license_template_number,
                transactionNumber=transaction_number,
                active=active,
                name=name,
                hidden=hidden,
                startDate=start_date,
                timeVolume=time_volume,
                timeVolumePeriod=time_volume_period,
                maxSessions=max_sessions,
                quantity=quantity,
                usedQuantity=used_quantity,
                parentFeature=parent_feature,
                gracePeriod=grace_period,
            ),
        )


class LicenseService(LicenseCalls, ResourceService[License]):
    """CRUD operations for licenses."""

    create = sync_method(LicenseCalls._prepare_create)
    update = sync_method(LicenseCalls._prepare_update)
