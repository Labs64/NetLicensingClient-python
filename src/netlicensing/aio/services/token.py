"""Async token service (shared logic in ``netlicensing.services.token``)."""

from __future__ import annotations

from netlicensing.aio.services.base import AsyncResourceService
from netlicensing.models import Token
from netlicensing.services._dispatch import async_method
from netlicensing.services.token import TokenCalls


class AsyncTokenService(TokenCalls, AsyncResourceService[Token]):
    """Operations for shop, API key, action, and default tokens (async)."""

    create = async_method(TokenCalls._prepare_create)
    create_shop_token = async_method(TokenCalls._prepare_create_shop_token)
    create_api_key_token = async_method(TokenCalls._prepare_create_api_key_token)
