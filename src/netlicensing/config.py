"""Client configuration for NetLicensing."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from netlicensing.exceptions import NetLicensingValidationError

DEFAULT_BASE_URL = "https://go.netlicensing.io/core/v2/rest"
DEFAULT_TIMEOUT = 30.0
DEFAULT_CONNECT_TIMEOUT = 10.0
DEFAULT_RETRIES = 2
DEFAULT_RETRY_BACKOFF = 0.25
DEFAULT_MAX_RETRY_AFTER = 60.0


@dataclass(frozen=True, slots=True)
class NetLicensingConfig:
    """Immutable NetLicensing client configuration.

    Values can be passed explicitly to :class:`netlicensing.NetLicensingClient`
    or loaded from environment variables with :meth:`from_env`. Constructing this class directly reads no
    environment variables.
    """

    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = field(default=None, repr=False)  # secrets stay out of repr() and tracebacks
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    vendor_number: str | None = None
    timeout: float = DEFAULT_TIMEOUT
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT
    retries: int = DEFAULT_RETRIES
    retry_backoff: float = DEFAULT_RETRY_BACKOFF
    max_retry_after: float = DEFAULT_MAX_RETRY_AFTER
    verify: bool = True
    headers: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _refuse_empty_api_key(self.api_key)
        if self.api_key and (self.username or self.password):
            raise NetLicensingValidationError("use an API key or a username and password, not both")
        object.__setattr__(self, "base_url", self.base_url.rstrip("/"))
        if not (math.isfinite(self.max_retry_after) and self.max_retry_after >= 0):
            raise ValueError("max_retry_after must be a finite number >= 0")

    @classmethod
    def from_env(
        cls,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        username: str | None = None,
        password: str | None = None,
        vendor_number: str | None = None,
        timeout: float | None = None,
        connect_timeout: float | None = None,
        retries: int | None = None,
        retry_backoff: float | None = None,
        max_retry_after: float | None = None,
        verify: bool | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> NetLicensingConfig:
        """Build configuration from explicit arguments and environment defaults.

        Credentials are taken as a whole from one place: if any of ``api_key``, ``username`` or ``password``
        is passed, none of them is read from the environment. An API key together with a username or
        password raises :class:`~netlicensing.exceptions.NetLicensingValidationError`.
        """

        _refuse_empty_api_key(api_key)  # before ``or`` below would replace "" with the environment
        if not (api_key or username or password):
            api_key = os.getenv("NETLICENSING_API_KEY")
            username = os.getenv("NETLICENSING_USERNAME")
            password = os.getenv("NETLICENSING_PASSWORD")
        return cls(
            base_url=base_url or os.getenv("NETLICENSING_BASE_URL") or DEFAULT_BASE_URL,
            api_key=api_key or None,
            username=username or None,
            password=password or None,
            vendor_number=vendor_number or os.getenv("NETLICENSING_VENDOR_NUMBER") or None,
            timeout=timeout if timeout is not None else _float_env("NETLICENSING_TIMEOUT", DEFAULT_TIMEOUT),
            connect_timeout=connect_timeout
            if connect_timeout is not None
            else _float_env("NETLICENSING_CONNECT_TIMEOUT", DEFAULT_CONNECT_TIMEOUT),
            retries=retries if retries is not None else _int_env("NETLICENSING_RETRIES", DEFAULT_RETRIES),
            retry_backoff=retry_backoff
            if retry_backoff is not None
            else _float_env("NETLICENSING_RETRY_BACKOFF", DEFAULT_RETRY_BACKOFF),
            max_retry_after=max_retry_after
            if max_retry_after is not None
            else _float_env("NETLICENSING_MAX_RETRY_AFTER", DEFAULT_MAX_RETRY_AFTER),
            verify=verify if verify is not None else _bool_env("NETLICENSING_VERIFY", True),
            headers=headers or {},
        )

    @property
    def has_auth(self) -> bool:
        return bool(self.api_key or (self.username and self.password))


def _refuse_empty_api_key(api_key: str | None) -> None:
    if api_key is not None and not api_key.strip():
        raise NetLicensingValidationError("api_key must not be empty; use None for no API key")


def _float_env(name: str, default: float) -> float:
    value = os.getenv(name)
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if not value:
        return default
    return value.lower() not in {"0", "false", "no", "off"}
