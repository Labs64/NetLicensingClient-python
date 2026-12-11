"""Pure (no I/O) request building, response checking and retry logic shared by the sync and async clients."""

from __future__ import annotations

import base64
import binascii
import contextlib
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Generic, TypeVar
from urllib.parse import unquote

import httpx

from netlicensing.config import NetLicensingConfig
from netlicensing.exceptions import (
    NetLicensingAuthError,
    NetLicensingHTTPError,
    NetLicensingNetworkError,
    NetLicensingNotFoundError,
    NetLicensingPaymentRequiredError,
    NetLicensingRateLimitError,
    NetLicensingResponseError,
    NetLicensingSignatureError,
    NetLicensingTimeoutError,
    NetLicensingValidationError,
)
from netlicensing.models.response import (
    Info,
    InfoType,
    NetLicensingResponse,
    XMLNestingError,
    response_message,
    xml_to_envelope,
)

ABOUT = (
    "Labs64 NetLicensing is a Licensing-as-a-Service platform for "
    "software vendors and developers integrating license management."
)
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_MAX_BACKOFF_EXPONENT = 30
#: Transport errors raised before any byte of the request left the client.
_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
#: Everything after ``token/``: for APIKEY and SHOP tokens the number is the credential.
_TOKEN_PATH = re.compile(r"((?:^|/)token/+)[^?#\s'\"]+", re.IGNORECASE)
_MASK = "***"
_FOREIGN_RESPONSE = "non-NetLicensing response (gateway/proxy?)"
#: Shorter values are not searched for in free text: replacing them would garble the message.
_MIN_SECRET_LENGTH = 4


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

    def should_retry(
        self, method: str, status: int | None, attempt: int, *, network_error: bool = False, not_sent: bool = False
    ) -> bool:
        """Idempotent methods retry on network errors and retryable statuses.

        Other methods retry only when ``not_sent``: the request certainly never reached the server.
        """

        if attempt >= max(self.retries, 0):
            return False
        idempotent = method.upper() in IDEMPOTENT_METHODS
        if network_error:
            return idempotent or not_sent
        return idempotent and status in RETRYABLE_STATUS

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


def _finite(seconds: float | None) -> float | None:
    """The public ``retry_after``: ``inf`` only serves the retry policy, and callers cannot ``int()`` it."""

    return seconds if seconds is not None and math.isfinite(seconds) else None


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
    #: Return a :class:`RawResponse` holding the JSON envelope unchanged.
    envelope: bool = False


@dataclass(frozen=True, slots=True)
class RawResponse:
    """Result of ``client.request()``: status, headers and the decoded JSON envelope (``None`` for an empty body).

    ``headers`` and ``payload`` are kept out of ``repr()`` because they may hold secrets.
    """

    status_code: int
    headers: httpx.Headers = field(repr=False)
    payload: Any = field(repr=False)


def is_dot_segment(value: str) -> bool:
    """True when ``value``, however often percent-encoded, contains a ``.`` or ``..`` path segment."""

    decoded = unquote(value)
    while decoded != value:
        value, decoded = decoded, unquote(decoded)
    return any(segment in (".", "..") for segment in re.split(r"[/\\]", decoded))


def build_raw_request(
    method: str,
    path: str,
    *,
    params: Mapping[str, Any] | None = None,
    data: Mapping[str, str | list[str]] | None = None,
    headers: Mapping[str, str] | None = None,
    retry: bool = True,
) -> RequestSpec:
    """Spec for ``client.request()``; refuses paths that would not be sent as written."""

    if "?" in path or "#" in path or not path.isprintable():
        raise NetLicensingValidationError("path must be percent-encoded; pass the query string as params")
    if is_dot_segment(path):
        raise NetLicensingValidationError("path must not contain '.' or '..' segments")
    return build_request(method, path, params=params, data=data, headers=headers, retry=retry, envelope=True)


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
    envelope: bool = False,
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
        envelope=envelope,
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
    signed: bool = False  # the response must be signed, which takes an API key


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


def resolve_config(
    *,
    config: NetLicensingConfig | None = None,
    api_key: str | None = None,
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
) -> NetLicensingConfig:
    """Return explicit ``config`` (rejecting conflicting overrides) or build one from args + env."""

    resolved_api_key = api_key if api_key is not None else nlic_apikey
    if config is not None:
        overrides = (
            resolved_api_key,
            username,
            password,
            vendor_number,
            base_url,
            timeout,
            connect_timeout,
            retries,
            retry_backoff,
            max_retry_after,
            verify,
            headers,
        )
        if any(value is not None for value in overrides):
            raise NetLicensingValidationError("pass either config or configuration keyword arguments, not both")
        return config
    return NetLicensingConfig.from_env(
        api_key=resolved_api_key,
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


def build_default_headers(config: NetLicensingConfig, client_version: str) -> dict[str, str]:
    # No ``X-Requested-With: XMLHttpRequest``: it makes the API answer 401 without a body (and without the
    # ``WWW-Authenticate`` challenge, which ``httpx`` ignores anyway), hiding the "Unauthorized" error info.
    return {
        "Accept": "application/json",
        "User-Agent": f"NetLicensing/Python {client_version}",
        **dict(config.headers),
    }


def build_auth(config: NetLicensingConfig) -> tuple[str, str] | None:
    if config.api_key:
        return ("apiKey", config.api_key)
    if config.username and config.password:
        return (config.username, config.password)
    return None


def check_signing_auth(config: NetLicensingConfig, call: Call[Any]) -> None:
    """Refuse, before sending, a call whose response the server would not sign."""

    if call.signed and not config.api_key and config.username:
        raise NetLicensingSignatureError(
            "signed responses need API key identification (an API key with a privateKey), not a username and password"
        )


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
        "headers": httpx.Headers(build_default_headers(config, client_version)),
    }
    kwargs["headers"].update(spec.headers)
    creds = build_auth(config)
    if creds:
        kwargs["auth"] = httpx.BasicAuth(*creds)
    return kwargs


def guard_url(build: Callable[[], T]) -> T:
    """Run ``build``, turning ``httpx.InvalidURL`` into a :class:`NetLicensingValidationError`.

    ``httpx`` quotes parts of the URL, possibly of a password, so its error is neither chained nor kept as context:
    the new one is raised outside the ``except`` block.
    """

    try:
        return build()
    except httpx.InvalidURL:
        pass
    raise NetLicensingValidationError("invalid request URL: check base_url and the request path")


def prepare_request(
    client: httpx.Client | httpx.AsyncClient, config: NetLicensingConfig, client_version: str, spec: RequestSpec
) -> tuple[httpx.Request, dict[str, Any]]:
    """The ``httpx.Request`` for ``spec`` and the keyword arguments to ``send`` it with.

    Cookies stored on ``client`` are removed, so a pool shared by several tenants cannot leak one tenant's session
    to another; only a ``Cookie`` header configured by the caller is sent. Redirects are never followed: that would
    repeat a write and bring the stored cookies back.
    """

    options = request_kwargs(config, client_version, spec)
    auth = options.pop("auth", None)
    request = guard_url(
        lambda: client.build_request(spec.method, params=spec.params, data=spec.data, json=spec.json, **options)
    )
    if "cookie" not in options["headers"]:
        request.headers.pop("cookie", None)
    send_options: dict[str, Any] = {"follow_redirects": False}
    if auth is not None:
        send_options["auth"] = auth
    return request, send_options


def _secrets(request: httpx.Request) -> list[str]:
    """Values of this request that must not show up in exception text."""

    found: list[str] = []
    scheme, _, credential = request.headers.get("Authorization", "").partition(" ")
    if credential:
        found.append(credential)
        if scheme.lower() == "basic":
            with contextlib.suppress(binascii.Error, UnicodeDecodeError):
                found.append(base64.b64decode(credential).decode().partition(":")[2])
    path = request.url.raw_path.decode("ascii", "replace").partition("?")[0]
    _, marker, tail = path.partition("/token/")
    if marker:
        number = tail.split("/")[0]
        found += [number, unquote(number)]
    return sorted({value for value in found if len(value) >= _MIN_SECRET_LENGTH}, key=len, reverse=True)


def redact(text: str, secrets: list[str] | None = None) -> str:
    text = _TOKEN_PATH.sub(rf"\g<1>{_MASK}", text)
    for secret in secrets or []:
        text = text.replace(secret, _MASK)
    return text


def parse_payload(response: httpx.Response) -> Any:
    """JSON -> object; a NetLicensing XML envelope -> the same dict shape (unverified); anything else -> text."""

    if response.status_code == 204 or not response.content:
        return None
    content_type = response.headers.get("Content-Type", "").lower()
    if "json" in content_type:
        try:
            return response.json()
        except ValueError:
            return response.text  # check_response raises; the typed error carries the text in ``payload``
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


def _is_envelope(payload: Any) -> bool:
    return isinstance(payload, Mapping) and ("infos" in payload or "items" in payload)


def _http_error(
    error_cls: type[NetLicensingHTTPError],
    message: str,
    response: httpx.Response,
    payload: Any,
    *,
    infos: list[Info] | None = None,
) -> NetLicensingHTTPError:
    secrets = _secrets(response.request)
    errors = [info for info in infos or [] if info.type == InfoType.ERROR]
    return error_cls(
        redact(message, secrets),
        status_code=response.status_code,
        payload=payload,
        method=response.request.method,
        url=redact(str(response.request.url), secrets),
        request_id=response.headers.get("X-Request-Id") or response.headers.get("X-Correlation-Id"),
        error_id=errors[0].id if errors else None,
        infos=[
            {
                "id": info.id,
                "type": info.type.value if isinstance(info.type, InfoType) else info.type,
                "value": None if info.value is None else redact(info.value, secrets),
            }
            for info in infos or []
        ],
        retry_after=_finite(parse_retry_after(response.headers.get("Retry-After"))),
        is_netlicensing_response=_is_envelope(payload),
    )


def check_response(response: httpx.Response, spec: RequestSpec) -> Any:
    """Return the result of a successful response or raise the matching typed error.

    The result is the parsed payload, the raw bytes if ``spec.raw_body``, or a :class:`RawResponse` if
    ``spec.envelope``.
    """

    try:
        payload = parse_payload(response)
    except (XMLNestingError, NetLicensingValidationError):
        if not spec.raw_body:
            raise
        payload = None  # the raw body goes to the verifier, which refuses it with a signature error
    envelope = _is_envelope(payload)
    infos = NetLicensingResponse.from_payload(payload).infos if envelope else []
    errors = [info for info in infos if info.type == InfoType.ERROR]
    failed = response.status_code not in spec.expected_status
    if not failed and not errors:
        if spec.raw_body:
            return response.content
        if spec.envelope:
            try:
                body = response.json() if response.content else None
            except ValueError:
                raise _http_error(
                    NetLicensingResponseError, "invalid JSON in response", response, response.text
                ) from None
            return RawResponse(response.status_code, response.headers, body)
        # Non-object JSON or text where an envelope is expected (a login page, broken JSON, JSON array);
        # only text/html calls want text.
        if (
            payload is not None
            and not isinstance(payload, Mapping)
            and "text/html" not in spec.headers.get("Accept", "")
        ):
            raise _http_error(NetLicensingResponseError, "invalid JSON in response", response, payload)
        return payload

    status = response.status_code
    foreign = failed and not envelope
    if foreign:
        message = _FOREIGN_RESPONSE
    elif failed:
        message = response_message(payload, response.reason_phrase)
    else:
        message = "; ".join(info.value or "NetLicensing API error" for info in errors)
    # A 403 with a non-JSON body comes from a gateway, not from the API's authorization.
    gateway = foreign and status == 403 and payload is not None and not isinstance(payload, Mapping)
    error_cls: type[NetLicensingHTTPError]
    if errors and errors[0].id == "NotFoundException":
        error_cls = NetLicensingNotFoundError
    elif failed and not gateway and status in {401, 403}:
        error_cls = NetLicensingAuthError
    elif status == 402:
        error_cls = NetLicensingPaymentRequiredError
    elif status == 429:
        error_cls = NetLicensingRateLimitError
    else:
        error_cls = NetLicensingHTTPError
    raise _http_error(error_cls, message, response, payload, infos=infos)


def _safe_cause(exc: Exception, path: str) -> Exception:
    """``exc``, or for a token path a masked copy: tracebacks and error trackers print the cause.

    The copy keeps the type and message but drops the request and the underlying ``httpcore`` error.
    """

    _, marker, tail = f"/{path}".partition("/token/")
    if not marker:
        return exc
    number = tail.split("/")[0]
    secrets = [value for value in (number, unquote(number)) if len(value) >= _MIN_SECRET_LENGTH]
    message = redact(str(exc), secrets)
    error_cls = type(exc) if isinstance(exc, httpx.RequestError) else httpx.RequestError
    return error_cls(message)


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
        not_sent = isinstance(exc, _NEVER_SENT)
        if policy.should_retry(spec.method, None, attempt, network_error=True, not_sent=not_sent):
            return RetryDecision(retry=True, delay=policy.delay(attempt))
        error: Exception
        target = redact(f"/{spec.path}")
        if isinstance(exc, httpx.TimeoutException):
            error = NetLicensingTimeoutError(f"NetLicensing request timed out: {spec.method} {target}")
        else:
            error = NetLicensingNetworkError(f"NetLicensing request failed: {spec.method} {target}")
        error.__cause__ = _safe_cause(exc, spec.path)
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
