"""Base classes for NetLicensing services."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, Generic, TypeVar

from netlicensing.models import Page
from netlicensing.models.base import NetLicensingModel
from netlicensing.models.response import model_from_response, page_from_response
from netlicensing.services.helpers import clean_params, encode_filter, merge_payload, quote_segment

ModelT = TypeVar("ModelT", bound=NetLicensingModel)


def _merge_filter(
    filter_: str | Mapping[str, str | bool | int | float] | None,
    extras: Mapping[str, str | int],
) -> str | Mapping[str, str | bool | int | float] | None:
    """Merge paging/sort keys into a filter, overriding same-named user keys."""

    if not extras:
        return filter_
    merged: dict[str, str | bool | int | float] = {}
    if isinstance(filter_, str):
        for part in filter_.split(";"):
            if part:
                key, _, value = part.partition("=")
                merged[key] = value
    elif filter_ is not None:
        merged.update(filter_)
    for key in extras:
        merged.pop(key, None)
    merged.update(extras)
    return merged


class ResourceService(Generic[ModelT]):
    """Generic CRUD helper for NetLicensing resources."""

    endpoint: str
    item_type: str
    model: type[ModelT]
    supports_delete = True
    supports_create = True
    supports_update = True
    supports_force_cascade = False

    def __init__(self, client: Any) -> None:
        self.client = client

    def get(self, number: str) -> ModelT:
        payload = self.client._request("GET", f"{self.endpoint}/{quote_segment(number)}")
        return model_from_response(payload, model=self.model, item_type=self.item_type)

    def list(
        self,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
        *,
        page: int | None = None,
        items: int | None = None,
        sort_order: str | None = None,
        sort_direction: str | None = None,
        params: Mapping[str, Any] | None = None,
        **query: Any,
    ) -> Page[ModelT]:
        """List resources.

        ``page`` (0-based), ``items`` (page size, max 100), ``sort_order`` and
        ``sort_direction`` (``ASC``/``DESC``) are merged into the ``filter``
        parameter as the NetLicensing API expects.
        """

        if sort_direction is not None:
            sort_direction = sort_direction.upper()
            if sort_direction not in ("ASC", "DESC"):
                raise ValueError("sort_direction must be 'ASC' or 'DESC'")
        extras: dict[str, str | int] = {}
        if page is not None:
            extras["page"] = page
        if items is not None:
            extras["items"] = items
        if sort_order is not None:
            extras["sortorder"] = sort_order
        if sort_direction is not None:
            extras["sortdirection"] = sort_direction
        encoded_filter = encode_filter(_merge_filter(filter, extras))
        request_params = clean_params(params, **query)
        if encoded_filter:
            request_params["filter"] = encoded_filter
        payload = self.client._request("GET", self.endpoint, params=request_params)
        return page_from_response(payload, model=self.model, item_type=self.item_type)

    def iterate(
        self,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
        *,
        page_size: int = 100,
        params: Mapping[str, Any] | None = None,
        **query: Any,
    ) -> Iterator[ModelT]:
        """Iterate over all items, requesting pages ``0, 1, ...`` until ``has_next`` is false."""

        page_number = 0
        while True:
            result = self.list(filter, page=page_number, items=page_size, params=params, **query)
            yield from result.items
            if not result.items or not result.has_next:
                return
            page_number += 1

    def _create_resource(self, resource: ModelT | Mapping[str, Any] | None = None, **properties: Any) -> ModelT:
        payload = self.client._request("POST", self.endpoint, data=merge_payload(resource, **properties))
        return model_from_response(payload, model=self.model, item_type=self.item_type)

    def _update_resource(
        self,
        number: str,
        resource: ModelT | Mapping[str, Any] | None = None,
        **properties: Any,
    ) -> ModelT:
        payload = self.client._request(
            "POST", f"{self.endpoint}/{quote_segment(number)}", data=merge_payload(resource, **properties)
        )
        return model_from_response(payload, model=self.model, item_type=self.item_type)

    def delete(self, number: str, *, force_cascade: bool = False) -> bool:
        if force_cascade and not self.supports_force_cascade:
            raise ValueError(f"force_cascade is not supported when deleting {self.item_type} resources")
        params = {"forceCascade": True} if force_cascade else None
        self.client._request(
            "DELETE", f"{self.endpoint}/{quote_segment(number)}", params=params, expected_status={200, 202, 204}
        )
        return True
