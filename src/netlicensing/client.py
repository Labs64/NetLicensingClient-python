"""Synchronous NetLicensing REST client."""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any, TypeVar

import httpx

from netlicensing._core import (
    Call,
    RequestSpec,
    RetryPolicy,
    build_auth,
    build_default_headers,
    build_request,
    build_timeout,
    check_response,
    next_action,
)
from netlicensing.config import NetLicensingConfig
from netlicensing.exceptions import NetLicensingNetworkError
from netlicensing.models import Licensee, ValidationResult

try:
    from importlib.metadata import version as _pkg_version

    _CLIENT_VERSION = _pkg_version("netlicensing-client")
except Exception:  # pragma: no cover
    _CLIENT_VERSION = "0.1.0"  # pragma: no cover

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
        headers: Mapping[str, str] | None = None,
        config: NetLicensingConfig | None = None,
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        api_key = api_key or nlic_apikey
        self.config = config or NetLicensingConfig.from_env(
            api_key=api_key,
            username=username,
            password=password,
            vendor_number=vendor_number,
            base_url=base_url,
            timeout=timeout,
            connect_timeout=connect_timeout,
            retries=retries,
            retry_backoff=retry_backoff,
            max_retry_after=max_retry_after,
            headers=headers,
        )
        self._owns_http_client = http_client is None
        self._http = http_client or self._build_http_client(transport=transport)
        self._install_services()

    def _build_http_client(self, *, transport: httpx.BaseTransport | None = None) -> httpx.Client:
        creds = build_auth(self.config)
        return httpx.Client(
            base_url=f"{self.config.base_url}/",
            headers=build_default_headers(self.config, _CLIENT_VERSION),
            auth=httpx.BasicAuth(*creds) if creds else None,
            timeout=build_timeout(self.config),
            verify=self.config.verify,
            transport=transport,
        )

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

        return call.parse(self._send(call.request))

    def _send(self, spec: RequestSpec) -> Any:
        """Send ``spec`` with retries per :func:`netlicensing._core.next_action`; return the checked payload."""

        policy = RetryPolicy.from_config(self.config, retry=spec.retry)
        for attempt in range(max(policy.retries, 0) + 1):
            try:
                response = self._http.request(
                    spec.method,
                    spec.path,
                    params=spec.params,
                    data=spec.data,
                    json=spec.json,
                    headers=spec.headers,
                )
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
        return (
            "Labs64 NetLicensing is a Licensing-as-a-Service platform for "
            "software vendors and developers integrating license management."
        )

    def validate(self, licensee_number: str, validation_parameters: Any = None) -> ValidationResult:
        return self.licensees.validate(licensee_number, validation_parameters)

    def get_licensee(self, licensee_number: str) -> Licensee:
        return self.licensees.get(licensee_number)

    def delete_licensee(self, licensee_number: str) -> bool:
        return self.licensees.delete(licensee_number)


NetLicensing = NetLicensingClient
