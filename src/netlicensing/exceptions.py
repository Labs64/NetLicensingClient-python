"""Exception hierarchy for the NetLicensing client."""

from __future__ import annotations

from typing import Any


class NetLicensingError(Exception):
    """Base exception for all NetLicensing client errors."""


class NetLicensingNetworkError(NetLicensingError):
    """Raised for transport-level failures such as DNS and connection errors."""


class NetLicensingTimeoutError(NetLicensingNetworkError):
    """Raised when a NetLicensing request times out."""


class NetLicensingHTTPError(NetLicensingError):
    """Raised for non-success HTTP responses or API-level error payloads."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        payload: Any = None,
        method: str | None = None,
        url: str | None = None,
        request_id: str | None = None,
        error_id: str | None = None,
        infos: list[dict[str, str | None]] | None = None,
    ) -> None:
        self.status_code = status_code
        self.payload = payload
        self.method = method
        self.url = url
        self.request_id = request_id
        #: ``id`` of the first ERROR info in the envelope (e.g. ``NotFoundException``).
        self.error_id = error_id
        #: ``{"id", "value"}`` for every ERROR info in the envelope.
        self.infos: list[dict[str, str | None]] = infos or []
        prefix = f"HTTP {status_code}: " if status_code is not None else ""
        super().__init__(f"{prefix}{message}")


class NetLicensingAuthError(NetLicensingHTTPError):
    """Raised for authentication or authorization failures."""


class NetLicensingNotFoundError(NetLicensingHTTPError):
    """Raised when the API reports ``NotFoundException`` (the spec returns 400 for a missing entity)."""


class NetLicensingPaymentRequiredError(NetLicensingHTTPError):
    """Raised for HTTP 402."""


class NetLicensingRateLimitError(NetLicensingHTTPError):
    """Raised for HTTP 429; ``retry_after`` is the parsed ``Retry-After`` in seconds, if any."""

    def __init__(self, message: str, *, retry_after: float | None = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class NetLicensingValidationError(NetLicensingError):
    """Raised when a client-side validation or response parsing error occurs."""


class NetLicensingSignatureError(NetLicensingError):
    """Raised when an XML-DSig signature is missing, malformed, unsupported, or does not verify."""
