"""Async notification service (shared logic in ``netlicensing.services.notification``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import Notification
from netlicensing.services._dispatch import async_method
from netlicensing.services.notification import NotificationCalls


class AsyncNotificationService(NotificationCalls, AsyncResourceService[Notification]):
    """CRUD operations for notifications (async)."""

    create = async_method(NotificationCalls._prepare_create)
    update = async_method(NotificationCalls._prepare_update)
