"""Shared model helpers."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, ClassVar

from pydantic import BaseModel, BeforeValidator, ConfigDict

FormValue = str | list[str]


def _blank(value: str) -> bool:
    return value.strip() == "" or value.strip().lower() == "null"


def _lenient_int(value: Any) -> Any:
    if isinstance(value, str):
        if _blank(value):
            return None
        try:
            return int(value.strip())
        except ValueError:
            return value
    return value


def _lenient_decimal(value: Any) -> Any:
    if isinstance(value, str):
        if _blank(value):
            return None
        try:
            parsed = Decimal(value.strip())
        except ArithmeticError:
            return value
        return parsed if parsed.is_finite() else value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    return value


def _lenient_datetime(value: Any) -> Any:
    if isinstance(value, str) and _blank(value):
        return None
    return value


def _lenient_ttl(value: Any) -> Any:
    """``ttl``: an integer string becomes ``int``; an ISO 8601 timestamp an aware ``datetime`` (UTC if no offset)."""

    if isinstance(value, str):
        if _blank(value):
            return None
        text = value.strip()
        try:
            return int(text)
        except ValueError:
            pass
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return value
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    if isinstance(value, datetime) or (isinstance(value, int) and not isinstance(value, bool)):
        return value
    return None  # any other JSON type (bool, float, list, object) carries no usable ttl


#: Numeric property types that never raise: clean numbers are parsed, ``""``/``"null"`` become ``None``
#: and anything else is kept as the raw string (the API types every value as a string).
LenientInt = Annotated[int | str | None, BeforeValidator(_lenient_int)]
LenientDecimal = Annotated[Decimal | str | None, BeforeValidator(_lenient_decimal)]
LenientDatetime = Annotated[datetime | str | None, BeforeValidator(_lenient_datetime)]
#: Envelope ``ttl``: the spec (``Netlicensing.ttl`` in netlicensing.yaml) documents it as a string, "Validity
#: timestamp of the response (set on validation results)"; the XML schema types it ``xsd:dateTime``. Timestamps
#: become aware datetimes, integer strings stay ``int`` (older JSON responses), anything else the raw string.
LenientTTL = Annotated[int | datetime | str | None, BeforeValidator(_lenient_ttl)]


class NetLicensingModel(BaseModel):
    """Base model that accepts NetLicensing custom properties."""

    model_config = ConfigDict(extra="allow", populate_by_name=True, arbitrary_types_allowed=True)

    #: API (camelCase) property names that are response-only and never sent back by ``to_form()``.
    #: Honoured for declared fields and for custom properties kept in ``model_extra``.
    read_only_properties: ClassVar[frozenset[str]] = frozenset()

    def to_form(self, *, exclude: set[str] | None = None) -> dict[str, FormValue]:
        """Serialize the model for NetLicensing form-encoded requests."""

        return serialize_form(self, exclude=exclude)


def serialize_form(
    data: NetLicensingModel | Mapping[str, Any] | None, *, exclude: set[str] | None = None
) -> dict[str, FormValue]:
    """Convert model or mapping data into form values accepted by NetLicensing."""

    if data is None:
        return {}

    exclude = exclude or set()
    if isinstance(data, NetLicensingModel):
        raw = data.model_dump(by_alias=True, exclude_none=True, exclude=exclude)
        for key in data.read_only_properties:
            raw.pop(key, None)
    else:
        raw = {k: v for k, v in data.items() if k not in exclude and v is not None}

    form: dict[str, FormValue] = {}
    for key, value in raw.items():
        if value is None:  # pragma: no cover
            continue
        form[str(key)] = _serialize_value(value)
    return form


def _serialize_value(value: Any) -> FormValue:
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (str, int, float)):
        return str(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_serialize_scalar(item) for item in value]
    try:
        return json.dumps(value)
    except TypeError:
        return str(value)


def _serialize_scalar(value: Any) -> str:
    serialized = _serialize_value(value)
    if isinstance(serialized, list):
        return ",".join(serialized)
    return serialized
