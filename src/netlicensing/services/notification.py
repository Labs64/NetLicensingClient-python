"""Notification service."""

from __future__ import annotations

from typing import Any

from netlicensing._core import Call
from netlicensing.models import Notification
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService


class NotificationCalls(ResourceCalls[Notification]):
    """Shared request building for notifications."""

    endpoint = "notification"
    item_type = "Notification"
    model = Notification

    def _prepare_create(
        self, /, notification: Notification | dict[str, Any] | None = None, **properties: Any
    ) -> Call[Notification]:
        return self._prepare_create_resource(notification, **properties)

    def _prepare_update(
        self,
        /,
        number: str,
        notification: Notification | dict[str, Any] | None = None,
        **properties: Any,
    ) -> Call[Notification]:
        return self._prepare_update_resource(number, notification, **properties)


class NotificationService(NotificationCalls, ResourceService[Notification]):
    """CRUD operations for notifications."""

    create = sync_method(NotificationCalls._prepare_create)
    update = sync_method(NotificationCalls._prepare_update)
