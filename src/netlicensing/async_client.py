"""Asynchronous NetLicensing REST client (``httpx.AsyncClient``) on the shared sans-I/O core."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from types import TracebackType
from typing import Any, TypeVar

import httpx

from netlicensing._core import (
    ABOUT,
    Call,
    RawResponse,
    RequestSpec,
    RetryPolicy,
    build_raw_request,
    build_request,
    check_response,
    check_signing_auth,
    guard_url,
    http_client_options,
    next_action,
    prepare_request,
    resolve_config,
)
from netlicensing.client import _CLIENT_VERSION
from netlicensing.config import NetLicensingConfig
from netlicensing.exceptions import NetLicensingNetworkError
from netlicensing.models import Licensee, ValidationParameters, ValidationResult

T = TypeVar("T")


class AsyncNetLicensingClient:
    """``async`` twin of :class:`~netlicensing.NetLicensingClient`.

    Same constructor arguments and service attributes; every service method is a coroutine
    (``iterate`` is an async generator). Use ``async with`` or ``await client.aclose()``; a client passed
    as ``http_client`` is never closed by this class, so one pool can be shared by several clients.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        nlic_apikey: str | None = None,
        username: str | None = None,
        password: str | None = None,
        vendor_number: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        connect_timeout: float | None = None,
        retries: int | None = None,
        retry_backoff: float | None = None,
        max_retry_after: float | None = None,
        verify: bool | None = None,
        headers: Mapping[str, str] | None = None,
        config: NetLicensingConfig | None = None,
        http_client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = resolve_config(
            config=config,
            api_key=api_key,
            nlic_apikey=nlic_apikey,
            username=username,
            password=password,
            vendor_number=vendor_number,
            base_url=base_url,
            timeout=timeout,
            connect_timeout=connect_timeout,
            retries=retries,
            retry_backoff=retry_backoff,
            max_retry_after=max_retry_after,
            verify=verify,
            headers=headers,
        )
        self._owns_http_client = http_client is None
        self._http = http_client or guard_url(
            lambda: httpx.AsyncClient(**http_client_options(self.config, _CLIENT_VERSION), transport=transport)
        )
        self._install_services()

    def _install_services(self) -> None:
        from netlicensing.aio.services import (
            AsyncBundleService,
            AsyncLicenseeService,
            AsyncLicenseService,
            AsyncLicenseTemplateService,
            AsyncLicensingModelService,
            AsyncNotificationService,
            AsyncPaymentMethodService,
            AsyncProductModuleService,
            AsyncProductService,
            AsyncReportingService,
            AsyncTokenService,
            AsyncTransactionService,
            AsyncUtilityService,
            AsyncValidationService,
        )

        self.products = AsyncProductService(self)
        self.product_modules = AsyncProductModuleService(self)
        self.licensees = AsyncLicenseeService(self)
        self.licenses = AsyncLicenseService(self)
        self.license_templates = AsyncLicenseTemplateService(self)
        self.tokens = AsyncTokenService(self)
        self.transactions = AsyncTransactionService(self)
        self.payment_methods = AsyncPaymentMethodService(self)
        self.bundles = AsyncBundleService(self)
        self.notifications = AsyncNotificationService(self)
        self.utility = AsyncUtilityService(self)
        self.licensing_models = AsyncLicensingModelService(self)
        self.reporting = AsyncReportingService(self)
        self.validation = AsyncValidationService(self)

    async def aclose(self) -> None:
        """Close the HTTP client if this instance created it (an injected ``http_client`` stays open)."""

        if self._owns_http_client:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncNetLicensingClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        data: Mapping[str, str | list[str]] | None = None,
        headers: Mapping[str, str] | None = None,
        retry: bool = True,
    ) -> RawResponse:
        """Send one API request and return status, headers and the JSON envelope unchanged.

        Auth, headers, timeouts, retries and exceptions are those of the services. ``path`` is relative to the
        base URL and already percent-encoded. Only JSON is supported: a success response with any other body raises
        ``NetLicensingResponseError``, whatever ``Accept`` header was passed.
        """

        spec = build_raw_request(method, path, params=params, data=data, headers=headers, retry=retry)
        result: RawResponse = await self._send(spec)
        return result

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
        expected_status: set[int] | None = None,
        retry: bool = True,
    ) -> Any:
        """Low-level request helper (``retry=False`` makes exactly one attempt)."""

        return await self._send(
            build_request(
                method,
                path,
                params=params,
                data=data,
                json=json,
                headers=headers,
                expected_status=expected_status,
                retry=retry,
            )
        )

    async def _execute(self, call: Call[T]) -> T:
        """Run a service :class:`~netlicensing._core.Call` and parse its payload."""

        check_signing_auth(self.config, call)
        return call.parse(await self._send(call.request))

    async def _send(self, spec: RequestSpec) -> Any:
        """Send ``spec`` with retries per :func:`netlicensing._core.next_action`; return the checked payload."""

        policy = RetryPolicy.from_config(self.config, retry=spec.retry)
        for attempt in range(max(policy.retries, 0) + 1):
            try:
                request, send_options = prepare_request(self._http, self.config, _CLIENT_VERSION, spec)
                response = await self._http.send(request, **send_options)
            except httpx.RequestError as exc:
                decision = next_action(policy, spec, attempt, exc=exc)
            else:
                decision = next_action(policy, spec, attempt, response=response)
            if decision.retry:
                if decision.delay > 0:
                    await asyncio.sleep(decision.delay)
                continue
            if decision.raise_now is not None:
                raise decision.raise_now
            return check_response(response, spec)

        raise NetLicensingNetworkError(  # pragma: no cover
            f"NetLicensing request failed: {spec.method} /{spec.path}"
        )

    async def about(self) -> str:
        return ABOUT

    async def validate(
        self,
        licensee_number: str,
        validation_parameters: ValidationParameters | Mapping[str, Any] | None = None,
        *,
        product_number: str | None = None,
        licensee_name: str | None = None,
        for_offline_use: bool | None = None,
        dry_run: bool | None = None,
        product_module_parameters: dict[str, dict[str, Any] | None] | None = None,
        verify_signature: bool = False,
        public_key: str | bytes | None = None,
        trust_inline_key: bool = False,
    ) -> ValidationResult:
        """Validate a licensee; see ``licensees.validate`` for XML-DSig verification (``public_key``)."""

        return await self.licensees.validate(
            licensee_number,
            validation_parameters,
            product_number=product_number,
            licensee_name=licensee_name,
            for_offline_use=for_offline_use,
            dry_run=dry_run,
            product_module_parameters=product_module_parameters,
            verify_signature=verify_signature,
            public_key=public_key,
            trust_inline_key=trust_inline_key,
        )

    async def get_licensee(self, licensee_number: str) -> Licensee:
        return await self.licensees.get(licensee_number)

    async def delete_licensee(self, licensee_number: str) -> bool:
        return await self.licensees.delete(licensee_number)
