"""Pure (no I/O) request building, response checking and retry logic shared by the sync and async clients."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, Generic, TypeVar

import httpx

from netlicensing.exceptions import (
    NetLicensingAuthError,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingNotFoundError,
    NetLicensingPaymentRequiredError,
    NetLicensingRateLimitError,
    NetLicensingTimeoutError,
    NetLicensingValidationError,
)
from netlicensing.models.response import NetLicensingResponse, XMLNestingError, response_message, xml_to_envelope

if TYPE_CHECKING:
    from netlicensing.config import NetLicensingConfig

ABOUT = (
    "Labs64 NetLicensing is a Licensing-as-a-Service platform for "
    "software vendors and developers integrating license management."
)
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_MAX_BACKOFF_EXPONENT = 30


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Decides whether and how long to wait before another attempt.

    ``attempt`` is the zero-based index of the attempt that just failed.
    """

    retries: int
    backoff: float
    max_retry_after: float

    @classmethod
    def from_config(cls, config: NetLicensingConfig, *, retry: bool = True) -> RetryPolicy:
        """Build the policy for a request; ``retry=False`` means exactly one attempt."""

        if not retry:
            return cls(0, 0.0, config.max_retry_after)
        return cls(config.retries, config.retry_backoff, config.max_retry_after)

    def should_retry(self, method: str, status: int | None, attempt: int, *, network_error: bool = False) -> bool:
        """Network/timeout errors retry for every method; status codes only for idempotent methods."""

        if attempt >= max(self.retries, 0):
            return False
        if network_error:
            return True
        return status in RETRYABLE_STATUS and method.upper() in IDEMPOTENT_METHODS

    def exceeds_cap(self, retry_after: float | None) -> bool:
        """True when the server asks for a longer wait than we are willing to sleep."""

        return retry_after is not None and retry_after > self.max_retry_after

    def delay(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            capped = min(retry_after, self.max_retry_after)
            if math.isfinite(capped) and capped >= 0:
                return capped
        if not (self.backoff > 0 and math.isfinite(self.backoff)):
            return 0.0
        # Bounded exponential backoff: the exponent is capped so 2**n cannot overflow a float, and
        # the result never exceeds max(max_retry_after, backoff), so it is always finite.
        exponential = self.backoff * 2.0 ** min(max(attempt, 0), _MAX_BACKOFF_EXPONENT)
        return min(exponential, max(self.max_retry_after, self.backoff))


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    """Parse a ``Retry-After`` header (seconds or HTTP-date) into seconds; invalid -> ``None``."""

    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
        return max(seconds, 0.0)
    if math.isnan(seconds) or seconds < 0:
        return None
    return seconds  # may be inf: always exceeds any finite cap


_FORM_CONTENT_TYPE = "application/x-www-form-urlencoded"
_SUCCESS_STATUS = frozenset(range(200, 300))


def _drop_none(values: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if values is None:
        return None
    return {key: value for key, value in values.items() if value is not None}


@dataclass(frozen=True, slots=True)
class RequestSpec:
    """Transport-independent description of one API request."""

    method: str
    path: str
    params: dict[str, Any] | None = None
    data: dict[str, Any] | None = None
    json: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    expected_status: frozenset[int] = _SUCCESS_STATUS
    retry: bool = True
    #: Return the raw response bytes on success instead of the parsed payload (errors are still mapped).
    raw_body: bool = False


def build_request(
    method: str,
    path: str,
    *,
    params: Mapping[str, Any] | None = None,
    data: Mapping[str, Any] | None = None,
    json: Any = None,
    headers: Mapping[str, str] | None = None,
    expected_status: set[int] | frozenset[int] | None = None,
    retry: bool = True,
    raw_body: bool = False,
) -> RequestSpec:
    request_headers = dict(headers or {})
    if data is not None:
        request_headers.setdefault("Content-Type", _FORM_CONTENT_TYPE)
    return RequestSpec(
        method=method.upper(),
        path=path.lstrip("/"),
        params=_drop_none(params),
        data=_drop_none(data),
        json=json,
        headers=request_headers,
        expected_status=frozenset(expected_status) if expected_status else _SUCCESS_STATUS,
        retry=retry,
        raw_body=raw_body,
    )


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Call(Generic[T]):
    """One API operation, fully described without I/O: the request to send and how to parse its payload.

    Services build a ``Call`` once; the sync client runs it with ``client._execute(call)`` and the async
    client with ``await client._execute(call)``. ``parse`` receives the payload returned by
    :func:`check_response` (already checked for errors).
    """

    request: RequestSpec
    parse: Callable[[Any], T]


def make_call(
    parse: Callable[[Any], T],
    method: str,
    path: str,
    *,
    params: Mapping[str, Any] | None = None,
    data: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
    expected_status: set[int] | frozenset[int] | None = None,
    retry: bool = True,
    raw_body: bool = False,
) -> Call[T]:
    """Build a :class:`Call` from the same arguments as :func:`build_request` plus a result parser.

    With ``raw_body=True`` the parser receives the response bytes (for signature verification).
    """

    return Call(
        build_request(
            method,
            path,
            params=params,
            data=data,
            headers=headers,
            expected_status=expected_status,
            retry=retry,
            raw_body=raw_body,
        ),
        parse,
    )


def build_default_headers(config: NetLicensingConfig, client_version: str) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "User-Agent": f"NetLicensing/Python {client_version}",
        **dict(config.headers),
    }


def build_auth(config: NetLicensingConfig) -> tuple[str, str] | None:
    if config.api_key:
        return ("apiKey", config.api_key)
    if config.username and config.password:
        return (config.username, config.password)
    return None


def build_timeout(config: NetLicensingConfig) -> httpx.Timeout:
    return httpx.Timeout(config.timeout, connect=config.connect_timeout)


def http_client_options(config: NetLicensingConfig, client_version: str) -> dict[str, Any]:
    """Keyword arguments for ``httpx.Client`` / ``httpx.AsyncClient`` built from ``config``."""

    creds = build_auth(config)
    return {
        "base_url": f"{config.base_url}/",
        "headers": build_default_headers(config, client_version),
        "auth": httpx.BasicAuth(*creds) if creds else None,
        "timeout": build_timeout(config),
        "verify": config.verify,
    }


def request_kwargs(config: NetLicensingConfig, client_version: str, spec: RequestSpec) -> dict[str, Any]:
    """Per-request ``httpx`` arguments: absolute URL, default headers and, when set, this client's credentials.

    Sent with every request instead of living only on the ``httpx`` client, so an injected ``http_client`` (a pool
    shared by several clients, each with its own API key) needs no ``base_url`` or ``auth`` of its own.
    """

    kwargs: dict[str, Any] = {
        "url": f"{config.base_url.rstrip('/')}/{spec.path}",
        "headers": {**build_default_headers(config, client_version), **(spec.headers or {})},
    }
    creds = build_auth(config)
    if creds:
        kwargs["auth"] = httpx.BasicAuth(*creds)
    return kwargs


def parse_payload(response: httpx.Response) -> Any:
    """JSON -> object; a NetLicensing XML envelope -> the same dict shape (unverified); anything else -> text."""

    if response.status_code == 204 or not response.content:
        return None
    content_type = response.headers.get("Content-Type", "").lower()
    if "json" in content_type:
        try:
            return response.json()
        except ValueError:
            if response.is_success:
                raise NetLicensingValidationError("invalid JSON in response") from None
            return response.text  # error status with a broken JSON body: the typed HTTP error carries the text
    if "xml" in content_type or (not content_type and response.content.lstrip().startswith(b"<")):
        try:
            return xml_to_envelope(response.content)
        except XMLNestingError:
            raise
        except NetLicensingValidationError:
            pass  # not a NetLicensing XML envelope: fall through (JSON mislabelled as XML, HTML, text)
    if content_type.startswith("text/html") and response.is_success:
        return response.text
    try:
        return response.json()
    except ValueError:
        return response.text


def check_response(response: httpx.Response, spec: RequestSpec) -> Any:
    """Return the parsed payload (the raw bytes if ``spec.raw_body``) or raise the matching typed error."""

    try:
        payload = parse_payload(response)
    except (XMLNestingError, NetLicensingValidationError):
        if not spec.raw_body:
            raise
        payload = None  # the raw body goes to the verifier, which refuses it with a signature error
    request_id = response.headers.get("X-Request-Id") or response.headers.get("X-Correlation-Id")
    errors = []
    if isinstance(payload, Mapping):
        errors = NetLicensingResponse.from_payload(payload).error_infos()
    failed = response.status_code not in spec.expected_status
    if not failed and not errors:
        return response.content if spec.raw_body else payload
    gateway = failed and response.status_code == 403 and payload is not None and not isinstance(payload, Mapping)
    if gateway:
        excerpt = response.text[:200]
        payload = excerpt
        message = f"non-NetLicensing response (gateway/proxy?): {excerpt}"
    elif failed:
        message = response_message(payload, response.text or response.reason_phrase)
    else:
        message = "; ".join(info.value or "NetLicensing API error" for info in errors)
    error_id = errors[0].id if errors else None
    status = response.status_code
    extra: dict[str, Any] = {}
    error_cls: type[NetLicensingHTTPError]
    if error_id == "NotFoundException":
        error_cls = NetLicensingNotFoundError
    elif failed and not gateway and status in {401, 403}:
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


@dataclass(frozen=True, slots=True)
class RetryDecision:
    retry: bool = False
    delay: float = 0.0
    raise_now: Exception | None = None


def next_action(
    policy: RetryPolicy,
    spec: RequestSpec,
    attempt: int,
    *,
    response: httpx.Response | None = None,
    exc: Exception | None = None,
) -> RetryDecision:
    """Decide what to do after attempt ``attempt`` (zero-based) produced a response or an error."""

    if exc is not None:
        if policy.should_retry(spec.method, None, attempt, network_error=True):
            return RetryDecision(retry=True, delay=policy.delay(attempt))
        error: Exception
        if isinstance(exc, httpx.TimeoutException):
            error = NetLicensingTimeoutError(f"NetLicensing request timed out: {spec.method} /{spec.path}")
        else:
            error = NetLicensingNetworkError(f"NetLicensing request failed: {spec.method} /{spec.path}")
        error.__cause__ = exc
        return RetryDecision(raise_now=error)
    if response is None:  # pragma: no cover
        raise ValueError("next_action needs a response or an exception")
    if policy.should_retry(spec.method, response.status_code, attempt):
        retry_after = parse_retry_after(response.headers.get("Retry-After"))
        if not policy.exceeds_cap(retry_after):
            return RetryDecision(retry=True, delay=policy.delay(attempt, retry_after))
        # A Retry-After beyond the cap is the caller's decision: raise instead of sleeping.
        try:
            check_response(response, spec)
        except NetLicensingHTTPError as error:
            return RetryDecision(raise_now=error)
    return RetryDecision()
