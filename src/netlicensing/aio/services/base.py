"""Async service bases: execute the shared ``Call`` objects with ``await client._execute(call)``."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import TYPE_CHECKING, Any

from netlicensing.services._dispatch import ServiceCalls, async_method
from netlicensing.services.base import ModelT, ResourceCalls, next_page

if TYPE_CHECKING:
    from netlicensing.async_client import AsyncNetLicensingClient


class AsyncService(ServiceCalls):
    """Base of the asynchronous services: executes shared calls on an :class:`AsyncNetLicensingClient`."""

    def __init__(self, client: AsyncNetLicensingClient) -> None:
        self.client = client


class AsyncResourceService(ResourceCalls[ModelT], AsyncService):
    """Generic CRUD helper for NetLicensing resources (asynchronous)."""

    get = async_method(ResourceCalls._prepare_get)
    delete = async_method(ResourceCalls._prepare_delete)

    async def iterate(
        self,
        filter: str | Mapping[str, str | bool | int | float] | None = None,
        *,
        page_size: int = 100,
        sort_order: str | None = None,
        sort_direction: str | None = None,
        params: Mapping[str, Any] | None = None,
        **query: Any,
    ) -> AsyncIterator[ModelT]:
        """Iterate over all items, requesting pages ``0, 1, ...`` until ``has_next`` is false."""

        page_number: int | None = 0
        while page_number is not None:
            result = await self.client._execute(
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
            for item in result.items:
                yield item
            page_number = next_page(page_number, result)

    # Defined last: binding ``list`` in the class body shadows the builtin for the lines that follow.
    list = async_method(ResourceCalls._prepare_list)
