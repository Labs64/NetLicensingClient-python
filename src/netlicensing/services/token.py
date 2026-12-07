"""Token service."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from netlicensing._core import Call
from netlicensing.models import ApiKeyRole, Token, TokenType
from netlicensing.services._dispatch import sync_method
from netlicensing.services.base import ResourceCalls, ResourceService


class TokenCalls(ResourceCalls[Token]):
    """Shared request building for tokens."""

    endpoint = "token"
    item_type = "Token"
    model = Token

    def _prepare_create(
        self,
        /,
        token: Token | dict[str, Any] | None = None,
        *,
        token_type: TokenType | str | None = None,
        licensee_number: str | None = None,
        bundle_number: str | None = None,
        bundle_price: Decimal | str | None = None,
        predefined_shopping_item: str | None = None,
        action: str | None = None,
        expiration_time: datetime | str | None = None,
        success_url_title: str | None = None,
        cancel_url_title: str | None = None,
        **properties: Any,
    ) -> Call[Token]:
        return self._prepare_create_resource(
            token,
            tokenType=token_type,
            licenseeNumber=licensee_number,
            bundleNumber=bundle_number,
            bundlePrice=bundle_price,
            predefinedShoppingItem=predefined_shopping_item,
            action=action,
            expirationTime=expiration_time,
            successURLTitle=success_url_title,
            cancelURLTitle=cancel_url_title,
            **properties,
        )

    def _prepare_create_shop_token(
        self,
        /,
        licensee_number: str,
        *,
        product_number: str | None = None,
        license_template_number: str | None = None,  # unverified: in neither TokenItem nor TokenForm
        success_url: str | None = None,
        cancel_url: str | None = None,
        success_url_title: str | None = None,
        cancel_url_title: str | None = None,
        bundle_number: str | None = None,
        bundle_price: Decimal | str | None = None,
        predefined_shopping_item: str | None = None,
        expiration_time: datetime | str | None = None,
        **properties: Any,
    ) -> Call[Token]:
        """Create a one-time NetLicensing Shop token and return its shop URL."""

        return self._prepare_create(
            token_type=TokenType.SHOP,
            licensee_number=licensee_number,
            productNumber=product_number,
            licenseTemplateNumber=license_template_number,
            successURL=success_url,
            cancelURL=cancel_url,
            success_url_title=success_url_title,
            cancel_url_title=cancel_url_title,
            bundle_number=bundle_number,
            bundle_price=bundle_price,
            predefined_shopping_item=predefined_shopping_item,
            expiration_time=expiration_time,
            **properties,
        )

    def _prepare_create_api_key_token(
        self,
        /,
        *,
        api_key_role: ApiKeyRole | str = ApiKeyRole.LICENSEE,
        licensee_number: str | None = None,
        private_key: str | None = None,
        **properties: Any,
    ) -> Call[Token]:
        return self._prepare_create(
            token_type=TokenType.APIKEY,
            licensee_number=licensee_number,
            apiKeyRole=api_key_role,
            privateKey=private_key,
            **properties,
        )


class TokenService(TokenCalls, ResourceService[Token]):
    """Operations for shop, API key, action, and default tokens."""

    create = sync_method(TokenCalls._prepare_create)
    create_shop_token = sync_method(TokenCalls._prepare_create_shop_token)
    create_api_key_token = sync_method(TokenCalls._prepare_create_api_key_token)
