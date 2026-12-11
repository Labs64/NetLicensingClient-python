"""Synchronous NetLicensing REST client."""

from __future__ import annotations

import time
from collections.abc import Mapping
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
from netlicensing.config import NetLicensingConfig
from netlicensing.exceptions import NetLicensingNetworkError
from netlicensing.models import Licensee, ValidationParameters, ValidationResult

try:
    from importlib.metadata import version as _pkg_version

    _CLIENT_VERSION = _pkg_version("netlicensing-client")
except Exception:  # pragma: no cover
    from netlicensing._version import __version__ as _CLIENT_VERSION

JsonObject = Mapping[str, Any]
T = TypeVar("T")


class NetLicensingClient:
    """Thin Pythonic wrapper around the NetLicensing RESTful API."""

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
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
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
        self._http = http_client or self._build_http_client(transport=transport)
        self._install_services()

    def _build_http_client(self, *, transport: httpx.BaseTransport | None = None) -> httpx.Client:
        return guard_url(lambda: httpx.Client(**http_client_options(self.config, _CLIENT_VERSION), transport=transport))

    def _install_services(self) -> None:
        from netlicensing.services import (
            BundleService,
            LicenseeService,
            LicenseService,
            LicenseTemplateService,
            LicensingModelService,
            NotificationService,
            PaymentMethodService,
            ProductModuleService,
            ProductService,
            ReportingService,
            TokenService,
            TransactionService,
            UtilityService,
            ValidationService,
        )

        self.products = ProductService(self)
        self.product_modules = ProductModuleService(self)
        self.licensees = LicenseeService(self)
        self.licenses = LicenseService(self)
        self.license_templates = LicenseTemplateService(self)
        self.tokens = TokenService(self)
        self.transactions = TransactionService(self)
        self.payment_methods = PaymentMethodService(self)
        self.bundles = BundleService(self)
        self.notifications = NotificationService(self)
        self.utility = UtilityService(self)
        self.licensing_models = LicensingModelService(self)
        self.reporting = ReportingService(self)
        self.validation = ValidationService(self)

    def close(self) -> None:
        if self._owns_http_client:
            self._http.close()

    def __enter__(self) -> NetLicensingClient:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:  # type: ignore[no-untyped-def]
        self.close()

    def request(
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
        result: RawResponse = self._send(spec)
        return result

    def _request(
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
        """Low-level request helper used by services.

        ``retry=False`` makes exactly one attempt (for side-effecting calls).
        """

        return self._send(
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

    def _execute(self, call: Call[T]) -> T:
        """Run a service :class:`~netlicensing._core.Call` and parse its payload."""

        check_signing_auth(self.config, call)
        return call.parse(self._send(call.request))

    def _send(self, spec: RequestSpec) -> Any:
        """Send ``spec`` with retries per :func:`netlicensing._core.next_action`; return the checked payload."""

        policy = RetryPolicy.from_config(self.config, retry=spec.retry)
        for attempt in range(max(policy.retries, 0) + 1):
            try:
                request, send_options = prepare_request(self._http, self.config, _CLIENT_VERSION, spec)
                response = self._http.send(request, **send_options)
            except httpx.RequestError as exc:
                decision = next_action(policy, spec, attempt, exc=exc)
            else:
                decision = next_action(policy, spec, attempt, response=response)
            if decision.retry:
                self._sleep(decision.delay)
                continue
            if decision.raise_now is not None:
                raise decision.raise_now
            return check_response(response, spec)

        raise NetLicensingNetworkError(  # pragma: no cover
            f"NetLicensing request failed: {spec.method} /{spec.path}"
        )

    @staticmethod
    def _sleep(seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    def about(self) -> str:
        return ABOUT

    def validate(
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

        return self.licensees.validate(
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

    def get_licensee(self, licensee_number: str) -> Licensee:
        return self.licensees.get(licensee_number)

    def delete_licensee(self, licensee_number: str) -> bool:
        return self.licensees.delete(licensee_number)


NetLicensing = NetLicensingClient
