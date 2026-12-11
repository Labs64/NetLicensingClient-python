"""Base classes for NetLicensing services.

``ResourceCalls`` holds the shared, I/O-free request building and result parsing for the CRUD endpoints;
``ResourceService`` (sync) and ``netlicensing.aio.services.AsyncResourceService`` are thin executors over it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from netlicensing._core import Call, make_call
from netlicensing.models import Page
from netlicensing.models.base import NetLicensingModel
from netlicensing.models.response import model_from_response, page_from_response
from netlicensing.services._dispatch import ServiceCalls, sync_method
from netlicensing.services.helpers import clean_params, encode_filter, merge_payload, quote_segment

if TYPE_CHECKING:
    from netlicensing.client import NetLicensingClient

ModelT = TypeVar("ModelT", bound=NetLicensingModel)

FilterArg = str | Mapping[str, str | bool | int | float] | None


def _merge_filter(filter_: FilterArg, extras: Mapping[str, str | int]) -> FilterArg:
    """Merge paging/sort keys into a filter, overriding same-named user keys."""

    if not extras:
        return filter_
    if isinstance(filter_, str):
        # The caller's own pairs are kept as written.
        kept = [part for part in filter_.split(";") if part and part.partition("=")[0] not in extras]
        return ";".join([*kept, str(encode_filter(extras))])
    merged: dict[str, str | bool | int | float] = dict(filter_ or {})
    for key in extras:
        merged.pop(key, None)
    merged.update(extras)
    return merged


def next_page(page_number: int, result: Page[Any]) -> int | None:
    """Page-advance rule shared by sync and async ``iterate``: stop on an empty page or ``has_next`` false."""

    if not result.items or not result.has_next:
        return None
    return page_number + 1


def _true(_payload: Any) -> bool:
    return True


class ResourceCalls(ServiceCalls, Generic[ModelT]):
    """Shared request building and parsing for a CRUD resource (no I/O)."""

    endpoint: str
    item_type: str
    model: type[ModelT]
    supports_delete = True
    supports_create = True
    supports_update = True
    supports_force_cascade = False

    def _item_path(self, number: str, *suffix: str) -> str:
        return "/".join((self.endpoint, quote_segment(number), *suffix))

    def _model_parser(self) -> Callable[[Any], ModelT]:
        model, item_type = self.model, self.item_type
        return lambda payload: model_from_response(payload, model=model, item_type=item_type)

    def _prepare_get(self, /, number: str) -> Call[ModelT]:
        return make_call(self._model_parser(), "GET", self._item_path(number))

    def _prepare_list(
        self,
        /,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
        *,
        page: int | None = None,
        items: int | None = None,
        sort_order: str | None = None,
        sort_direction: str | None = None,
        params: Mapping[str, Any] | None = None,
        **query: Any,
    ) -> Call[Page[ModelT]]:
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
        model, item_type = self.model, self.item_type
        return make_call(
            lambda payload: page_from_response(payload, model=model, item_type=item_type),
            "GET",
            self.endpoint,
            params=request_params,
        )

    def _prepare_page(
        self,
        filter: FilterArg,
        page: int,
        page_size: int,
        params: Mapping[str, Any] | None,
        query: Mapping[str, Any],
        *,
        sort_order: str | None = None,
        sort_direction: str | None = None,
    ) -> Call[Page[ModelT]]:
        """One page of ``iterate`` (shared by both flavors)."""

        return self._prepare_list(
            filter,
            page=page,
            items=page_size,
            sort_order=sort_order,
            sort_direction=sort_direction,
            params=params,
            **query,
        )

    def _prepare_create_resource(
        self, resource: ModelT | Mapping[str, Any] | None = None, /, **properties: Any
    ) -> Call[ModelT]:
        return make_call(self._model_parser(), "POST", self.endpoint, data=merge_payload(resource, **properties))

    def _prepare_update_resource(
        self, number: str, resource: ModelT | Mapping[str, Any] | None = None, /, **properties: Any
    ) -> Call[ModelT]:
        return make_call(
            self._model_parser(), "POST", self._item_path(number), data=merge_payload(resource, **properties)
        )

    def _prepare_delete(self, /, number: str, *, force_cascade: bool = False) -> Call[bool]:
        if force_cascade and not self.supports_force_cascade:
            raise ValueError(f"force_cascade is not supported when deleting {self.item_type} resources")
        params = {"forceCascade": True} if force_cascade else None
        return make_call(_true, "DELETE", self._item_path(number), params=params, expected_status={200, 202, 204})


class SyncService(ServiceCalls):
    """Base of the synchronous services: executes shared calls on a :class:`NetLicensingClient`."""

    def __init__(self, client: NetLicensingClient) -> None:
        self.client = client


class ResourceService(ResourceCalls[ModelT], SyncService):
    """Generic CRUD helper for NetLicensing resources (synchronous)."""

    get = sync_method(ResourceCalls._prepare_get)
    delete = sync_method(ResourceCalls._prepare_delete)

    def iterate(
        self,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
        *,
        page_size: int = 100,
        sort_order: str | None = None,
        sort_direction: str | None = None,
        params: Mapping[str, Any] | None = None,
        **query: Any,
    ) -> Iterator[ModelT]:
        """Iterate over all items, requesting pages ``0, 1, ...`` until ``has_next`` is false."""

        page_number: int | None = 0
        while page_number is not None:
            result = self.client._execute(
                self._prepare_page(
                    filter,
                    page_number,
                    page_size,
                    params,
                    query,
                    sort_order=sort_order,
                    sort_direction=sort_direction,
                )
            )
            yield from result.items
            page_number = next_page(page_number, result)

    def _create_resource(self, resource: ModelT | Mapping[str, Any] | None = None, **properties: Any) -> ModelT:
        """Kept for subclasses written against the pre-1.0 API; new code uses ``_prepare_create_resource``."""

        return self.client._execute(self._prepare_create_resource(resource, **properties))

    def _update_resource(
        self, number: str, resource: ModelT | Mapping[str, Any] | None = None, **properties: Any
    ) -> ModelT:
        """Kept for subclasses written against the pre-1.0 API; new code uses ``_prepare_update_resource``."""

        return self.client._execute(self._prepare_update_resource(number, resource, **properties))

    # Defined last: binding ``list`` in the class body shadows the builtin for the lines that follow.
    list = sync_method(ResourceCalls._prepare_list)
