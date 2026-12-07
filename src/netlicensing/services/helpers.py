"""Service helper functions."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from netlicensing._core import is_dot_segment
from netlicensing.exceptions import NetLicensingValidationError
from netlicensing.models.base import FormValue, NetLicensingModel, serialize_form


def encode_filter(filter_: str | Mapping[str, str | bool | int | float] | None) -> str | None:
    if filter_ is None:
        return None
    if isinstance(filter_, str):
        return filter_
    return ";".join(f"{key}={value}" for key, value in filter_.items())


def merge_payload(
    resource: NetLicensingModel | Mapping[str, Any] | None = None,
    /,
    **properties: Any,
) -> dict[str, FormValue]:
    form = resource.to_form() if isinstance(resource, NetLicensingModel) else serialize_form(resource)
    form.update(serialize_form(properties))
    return form


def clean_params(params: Mapping[str, Any] | None = None, **extra: Any) -> dict[str, FormValue]:
    combined: dict[str, Any] = {}
    if params:
        combined.update(params)
    combined.update(extra)
    return serialize_form(combined)


def quote_segment(value: str) -> str:
    """Percent-encode a caller-supplied value for use as a single URL path segment."""

    text = str(value)
    if not text.strip():
        # ``GET /product/`` is the list endpoint: an empty number must never silently turn into one.
        raise NetLicensingValidationError("an entity number must not be empty")
    if is_dot_segment(text):
        # Even encoded, a proxy or servlet container may decode and resolve it to another endpoint.
        raise NetLicensingValidationError("an entity number must not be a '.' or '..' path segment")
    return quote(text, safe="")
