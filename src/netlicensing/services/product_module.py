"""Product module service."""

from __future__ import annotations

from typing import Any

from netlicensing._core import Call
from netlicensing.models import LicensingModel, NodeSecretMode, ProductModule
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService
from netlicensing.services.helpers import merge_fields


class ProductModuleCalls(ResourceCalls[ProductModule]):
    """Shared request building for product modules."""

    endpoint = "productmodule"
    item_type = "ProductModule"
    model = ProductModule
    supports_force_cascade = True

    def _prepare_create(
        self,
        /,
        product_module: ProductModule | dict[str, Any] | None = None,
        *,
        product_number: str | None = None,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        licensing_model: LicensingModel | str | None = None,
        max_checkout_validity: int | None = None,
        yellow_threshold: int | None = None,
        red_threshold: int | None = None,
        node_secret_mode: NodeSecretMode | str | None = None,
        **custom_properties: Any,
    ) -> Call[ProductModule]:
        return self._prepare_create_resource(
            product_module,
            **merge_fields(
                custom_properties,
                productNumber=product_number,
                number=number,
                active=active,
                name=name,
                licensingModel=licensing_model,
                maxCheckoutValidity=max_checkout_validity,
                yellowThreshold=yellow_threshold,
                redThreshold=red_threshold,
                nodeSecretMode=node_secret_mode,
            ),
        )

    def _prepare_update(
        self,
        /,
        number: str,
        product_module: ProductModule | dict[str, Any] | None = None,
        *,
        product_number: str | None = None,
        licensing_model: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        max_checkout_validity: int | None = None,
        yellow_threshold: int | None = None,
        red_threshold: int | None = None,
        node_secret_mode: NodeSecretMode | str | None = None,
        **custom_properties: Any,
    ) -> Call[ProductModule]:
        return self._prepare_update_resource(
            number,
            product_module,
            **merge_fields(
                custom_properties,
                productNumber=product_number,
                licensingModel=licensing_model,
                active=active,
                name=name,
                maxCheckoutValidity=max_checkout_validity,
                yellowThreshold=yellow_threshold,
                redThreshold=red_threshold,
                nodeSecretMode=node_secret_mode,
            ),
        )


class ProductModuleService(ProductModuleCalls, ResourceService[ProductModule]):
    """CRUD operations for product modules."""

    create = sync_method(ProductModuleCalls._prepare_create)
    update = sync_method(ProductModuleCalls._prepare_update)
