"""Bundle service."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from netlicensing._core import Call, make_call
from netlicensing.models import Bundle, License, Page
from netlicensing.models.response import page_from_response
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService
from netlicensing.services.helpers import join_values, merge_fields


def _licenses(payload: Any) -> Page[License]:
    return page_from_response(payload, model=License, item_type="License")


class BundleCalls(ResourceCalls[Bundle]):
    """Shared request building for bundles."""

    endpoint = "bundle"
    item_type = "Bundle"
    model = Bundle

    def _prepare_create(
        self,
        /,
        bundle: Bundle | dict[str, Any] | None = None,
        *,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        price: Decimal | str | None = None,
        currency: str | None = None,
        description: str | None = None,
        license_template_numbers: Sequence[str] | str | None = None,
        **properties: Any,
    ) -> Call[Bundle]:
        return self._prepare_create_resource(
            bundle,
            **merge_fields(
                properties,
                number=number,
                active=active,
                name=name,
                price=price,
                currency=currency,
                description=description,
                licenseTemplateNumbers=join_values(license_template_numbers),
            ),
        )

    def _prepare_update(
        self,
        /,
        number: str,
        bundle: Bundle | dict[str, Any] | None = None,
        *,
        active: bool | None = None,
        name: str | None = None,
        price: Decimal | str | None = None,
        currency: str | None = None,
        description: str | None = None,
        license_template_numbers: Sequence[str] | str | None = None,
        **properties: Any,
    ) -> Call[Bundle]:
        return self._prepare_update_resource(
            number,
            bundle,
            **merge_fields(
                properties,
                active=active,
                name=name,
                price=price,
                currency=currency,
                description=description,
                licenseTemplateNumbers=join_values(license_template_numbers),
            ),
        )

    def _prepare_obtain(
        self, /, number: str, licensee_number: str, *, transaction_number: str | None = None
    ) -> Call[Page[License]]:
        return make_call(
            _licenses,
            "POST",
            self._item_path(number, "obtain"),
            data={"licenseeNumber": licensee_number, "transactionNumber": transaction_number},
        )


class BundleService(BundleCalls, ResourceService[Bundle]):
    """CRUD and obtain operations for bundles."""

    create = sync_method(BundleCalls._prepare_create)
    update = sync_method(BundleCalls._prepare_update)
    obtain = sync_method(BundleCalls._prepare_obtain)
