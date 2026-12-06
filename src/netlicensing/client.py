"""Synchronous NetLicensing REST client."""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import httpx

from netlicensing._core import RetryPolicy, parse_retry_after
from netlicensing.config import NetLicensingConfig
from netlicensing.exceptions import (
    NetLicensingAuthError,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingNotFoundError,
    NetLicensingPaymentRequiredError,
    NetLicensingRateLimitError,
    NetLicensingTimeoutError,
)
from netlicensing.models import Licensee, ValidationResult
from netlicensing.models.response import NetLicensingResponse, response_message

try:
    from importlib.metadata import version as _pkg_version

    _CLIENT_VERSION = _pkg_version("netlicensing-client")
except Exception:  # pragma: no cover
    _CLIENT_VERSION = "0.1.0"  # pragma: no cover

JsonObject = Mapping[str, Any]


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
        request_headers = {
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": f"NetLicensing/Python {_CLIENT_VERSION}",
            **dict(self.config.headers),
        }
        auth: httpx.Auth | None = None
        if self.config.api_key:
            auth = httpx.BasicAuth("apiKey", self.config.api_key)
        elif self.config.username and self.config.password:
            auth = httpx.BasicAuth(self.config.username, self.config.password)
        timeout = httpx.Timeout(self.config.timeout, connect=self.config.connect_timeout)
        return httpx.Client(
            base_url=f"{self.config.base_url}/",
            headers=request_headers,
            auth=auth,
            timeout=timeout,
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

        expected_status = expected_status or set(range(200, 300))
        method = method.upper()
        url_path = path.lstrip("/")
        request_headers = dict(headers or {})
        if data is not None:
            request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        policy = self._retry_policy if retry else RetryPolicy(0, 0.0, self.config.max_retry_after)

        for attempt in range(max(policy.retries, 0) + 1):
            try:
                response = self._http.request(
                    method,
                    url_path,
                    params=_drop_none(params),
                    data=_drop_none(data),
                    json=json,
                    headers=request_headers,
                )
            except httpx.TimeoutException as exc:
                if policy.should_retry(method, None, attempt, network_error=True):
                    self._sleep(policy.delay(attempt))
                    continue
                raise NetLicensingTimeoutError(f"NetLicensing request timed out: {method} /{url_path}") from exc
            except httpx.RequestError as exc:
                if policy.should_retry(method, None, attempt, network_error=True):
                    self._sleep(policy.delay(attempt))
                    continue
                raise NetLicensingNetworkError(f"NetLicensing request failed: {method} /{url_path}") from exc

            if policy.should_retry(method, response.status_code, attempt):
                retry_after = parse_retry_after(response.headers.get("Retry-After"))
                # A Retry-After beyond the cap is the caller's decision: raise instead of sleeping.
                if not policy.exceeds_cap(retry_after):
                    self._sleep(policy.delay(attempt, retry_after))
                    continue
            return self._handle_response(response, expected_status=expected_status)

        raise NetLicensingNetworkError(f"NetLicensing request failed: {method} /{url_path}")  # pragma: no cover

    def _handle_response(self, response: httpx.Response, *, expected_status: set[int]) -> Any:
        payload = self._parse_payload(response)
        request_id = response.headers.get("X-Request-Id") or response.headers.get("X-Correlation-Id")
        errors = []
        if isinstance(payload, Mapping):
            errors = NetLicensingResponse.from_payload(payload).error_infos()
        failed = response.status_code not in expected_status
        if not failed and not errors:
            return payload
        if failed:
            message = response_message(payload, response.text or response.reason_phrase)
        else:
            message = "; ".join(info.value or "NetLicensing API error" for info in errors)
        error_id = errors[0].id if errors else None
        status = response.status_code
        extra: dict[str, Any] = {}
        error_cls: type[NetLicensingHTTPError]
        if error_id == "NotFoundException":
            error_cls = NetLicensingNotFoundError
        elif failed and status in {401, 403}:
            error_cls = NetLicensingAuthError
        elif status == 402:
            error_cls = NetLicensingPaymentRequiredError
        elif status == 429:
            error_cls = NetLicensingRateLimitError
            extra["retry_after"] = parse_retry_after(response.headers.get("Retry-After"))
        else:
            error_cls = NetLicensingHTTPError
        raise error_cls(
            message,
            status_code=status,
            payload=payload,
            method=response.request.method,
            url=str(response.request.url),
            request_id=request_id,
            error_id=error_id,
            infos=[{"id": info.id, "value": info.value} for info in errors],
            **extra,
        )

    def _parse_payload(self, response: httpx.Response) -> Any:
        if response.status_code == 204 or not response.content:
            return None
        content_type = response.headers.get("Content-Type", "").lower()
        if "json" in content_type:
            return response.json()
        if content_type.startswith("text/html") and response.is_success:
            return response.text
        try:
            return response.json()
        except ValueError:
            return response.text

    @property
    def _retry_policy(self) -> RetryPolicy:
        cfg = self.config
        return RetryPolicy(cfg.retries, cfg.retry_backoff, cfg.max_retry_after)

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


def _drop_none(values: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if values is None:
        return None
    return {key: value for key, value in values.items() if value is not None}


NetLicensing = NetLicensingClient
