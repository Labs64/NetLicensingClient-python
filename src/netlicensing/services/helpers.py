"""Service helper functions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import Enum
from typing import Any
from urllib.parse import quote

from netlicensing._core import is_dot_segment
from netlicensing.exceptions import NetLicensingValidationError
from netlicensing.models.base import FormValue, NetLicensingModel, serialize_form


def encode_filter(filter_: str | Mapping[str, str | bool | int | float] | None) -> str | None:
    """Build the ``filter`` parameter. A string is sent as it is.

    The API has no way to escape ``;`` or ``=``, so a mapping key or value containing one is refused: it
    would add or override filter keys.
    """

    if filter_ is None:
        return None
    if isinstance(filter_, str):
        return filter_
    parts = []
    for key, value in filter_.items():
        text = str(value).lower() if isinstance(value, bool) else str(value)
        if any(separator in item for item in (str(key), text) for separator in ";="):
            raise NetLicensingValidationError(f"filter key or value for {key!r} must not contain ';' or '='")
        parts.append(f"{key}={text}")
    return ";".join(parts)


def join_values(values: Sequence[str] | str | None) -> str | None:
    """Comma-join a multi-value form field (aliases, events, template numbers); a string is passed through."""

    if values is None or isinstance(values, str):
        return values
    return ",".join(str(value.value if isinstance(value, Enum) else value) for value in values)


def merge_fields(extra: Mapping[str, Any], /, **typed: Any) -> dict[str, Any]:
    """Combine typed arguments (given by API name) with ``**kwargs``, which may use API names too.

    An unset typed argument leaves the caller's value alone; setting the same field twice raises ``TypeError``.
    """

    fields = dict(extra)
    for name, value in typed.items():
        if value is None:
            continue
        if fields.get(name) is not None:
            raise TypeError(f"{name} was passed twice, by its Python name and by its API name")
        fields[name] = value
    return fields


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
