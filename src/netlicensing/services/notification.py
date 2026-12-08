"""Notification service."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from netlicensing._core import Call
from netlicensing.models import Notification, NotificationEvent, NotificationProtocol
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService
from netlicensing.services.helpers import join_values, merge_fields


class NotificationCalls(ResourceCalls[Notification]):
    """Shared request building for notifications."""

    endpoint = "notification"
    item_type = "Notification"
    model = Notification

    def _prepare_create(
        self,
        /,
        notification: Notification | dict[str, Any] | None = None,
        *,
        number: str | None = None,
        active: bool | None = None,
        name: str | None = None,
        protocol: NotificationProtocol | str | None = None,
        events: Sequence[NotificationEvent | str] | str | None = None,
        endpoint: str | None = None,
        payload: str | None = None,
        **properties: Any,
    ) -> Call[Notification]:
        return self._prepare_create_resource(
            notification,
            **merge_fields(
                properties,
                number=number,
                active=active,
                name=name,
                protocol=protocol,
                events=join_values(events),
                endpoint=endpoint,
                payload=payload,
            ),
        )

    def _prepare_update(
        self,
        /,
        number: str,
        notification: Notification | dict[str, Any] | None = None,
        *,
        active: bool | None = None,
        name: str | None = None,
        protocol: NotificationProtocol | str | None = None,
        events: Sequence[NotificationEvent | str] | str | None = None,
        endpoint: str | None = None,
        payload: str | None = None,
        **properties: Any,
    ) -> Call[Notification]:
        return self._prepare_update_resource(
            number,
            notification,
            **merge_fields(
                properties,
                active=active,
                name=name,
                protocol=protocol,
                events=join_values(events),
                endpoint=endpoint,
                payload=payload,
            ),
        )


class NotificationService(NotificationCalls, ResourceService[Notification]):
    """CRUD operations for notifications."""

    create = sync_method(NotificationCalls._prepare_create)
    update = sync_method(NotificationCalls._prepare_update)
