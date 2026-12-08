"""NetLicensing response envelope parsing."""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import suppress
from enum import Enum
from typing import Any, TypeVar

from pydantic import Field, ValidationError

from netlicensing.exceptions import NetLicensingValidationError
from netlicensing.models.base import LenientTTL, NetLicensingModel
from netlicensing.models.entities import Licensee, ProductModuleValidation, ValidationResult
from netlicensing.models.pagination import Page


class InfoType(str, Enum):  # noqa: UP042
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class Info(NetLicensingModel):
    id: str | None = None
    type: InfoType | str | None = None
    value: str | None = None


class NetLicensingResponse(NetLicensingModel):
    signature: str | None = None
    infos: list[Info] = Field(default_factory=list)
    items: list[dict[str, Any]] = Field(default_factory=list)
    ttl: LenientTTL = None
    pagination: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any] | None) -> NetLicensingResponse:
        payload = payload or {}
        infos_raw = _ensure_list(_dig(payload, "infos", "info"))
        items_obj = payload.get("items") if isinstance(payload, Mapping) else {}
        items_raw = _ensure_list(_dig(payload, "items", "item"))
        pagination: dict[str, Any] = {}
        if isinstance(items_obj, Mapping):
            for key in ("pagenumber", "itemsnumber", "totalpages", "totalitems", "hasnext"):
                if key in items_obj and items_obj[key] is not None:
                    pagination[key] = items_obj[key]
        return cls(
            signature=payload.get("signature"),
            infos=[Info.model_validate(info) for info in infos_raw if isinstance(info, Mapping)],
            items=[dict(item) for item in items_raw if isinstance(item, Mapping)],
            ttl=payload.get("ttl"),
            pagination=pagination,
        )

    def error_infos(self) -> list[Info]:
        return [info for info in self.infos if str(info.type) == InfoType.ERROR.value]


ModelT = TypeVar("ModelT", bound=NetLicensingModel)


def page_from_response(
    payload: Mapping[str, Any] | None,
    *,
    model: type[ModelT],
    item_type: str,
) -> Page[ModelT]:
    response = NetLicensingResponse.from_payload(payload)
    items = [model.model_validate(item_to_dict(item)) for item in response.items if item.get("type") == item_type]
    return Page[ModelT](items=items, **response.pagination)


def model_from_response(
    payload: Mapping[str, Any] | None,
    *,
    model: type[ModelT],
    item_type: str,
) -> ModelT:
    page = page_from_response(payload, model=model, item_type=item_type)
    if not page.items:
        raise NetLicensingValidationError(f"Response did not contain item of type {item_type!r}")
    return page.items[0]


def validation_from_response(payload: Mapping[str, Any] | None) -> ValidationResult:
    response = NetLicensingResponse.from_payload(payload)
    licensee = None
    for item in response.items:
        if item.get("type") == "Licensee":
            # Informational only: an unreadable value must not cost the caller the validation result.
            with suppress(ValidationError):
                licensee = Licensee.model_validate(item_to_dict(item))
            break
    validations = [
        ProductModuleValidation.model_validate(item_to_dict(item))
        for item in response.items
        if item.get("type") == "ProductModuleValidation"
    ]
    return ValidationResult(licensee=licensee, validations=validations, ttl=response.ttl)


def item_to_dict(item: Mapping[str, Any] | None, *, cast: bool = False) -> dict[str, Any]:
    """Convert an API item/list envelope to a flat Python mapping.

    The API sends every property value as a string; values stay strings unless
    ``cast=True`` (blanket true/false/null/JSON coercion). Typed model fields
    are coerced by pydantic instead.
    """

    if not item:
        return {}
    result: dict[str, Any] = {}
    for prop in _ensure_list(item.get("property")):
        if isinstance(prop, Mapping) and "name" in prop:
            result[str(prop["name"])] = _cast_value(prop.get("value")) if cast else prop.get("value")
    for list_item in _ensure_list(item.get("list")):
        if isinstance(list_item, Mapping) and "name" in list_item:
            name = str(list_item["name"])
            result.setdefault(name, [])
            result[name].append(item_to_dict(list_item, cast=cast))
    return result


CONTEXT_NS = "http://netlicensing.labs64.com/schema/context"
#: Deepest ``<list>`` nesting accepted in an XML envelope (deeper input raises :class:`XMLNestingError`).
MAX_LIST_DEPTH = 64


class XMLNestingError(NetLicensingValidationError):
    """An XML envelope nests ``<list>`` elements deeper than :data:`MAX_LIST_DEPTH`."""


_PAGINATION_ATTRIBUTES = ("pagenumber", "itemsnumber", "totalpages", "totalitems", "hasnext")


def xml_to_envelope(xml: str | bytes) -> dict[str, Any]:
    """Parse a NetLicensing XML response into the dict shape of the JSON envelope.

    The result has ``infos.info[]`` (``id``, ``type`` upper-cased like JSON, ``value``), ``items.item[]``
    (``type``, ``property[]`` of ``name``/``value``, nested ``list[]``), the pagination attributes of
    ``items``, ``ttl``, ``id`` and ``signature: None``, so ``item_to_dict``, ``validation_from_response``
    and the other parsers work unchanged. A ``ds:Signature`` element is ignored: this function does **not**
    verify anything (see :func:`netlicensing.xmldsig.verify_and_parse`).

    Parsing uses the standard library only and refuses DOCTYPEs and entity declarations. Raises
    :class:`~netlicensing.exceptions.NetLicensingValidationError` for malformed or refused XML and for a
    root element other than ``{http://netlicensing.labs64.com/schema/context}netlicensing``.
    """

    from netlicensing._xml import XMLInputError, parse

    try:
        root = parse(xml)
    except XMLInputError as exc:
        raise NetLicensingValidationError(str(exc)) from exc
    return element_to_envelope(root)


def element_to_envelope(root: Any) -> dict[str, Any]:
    """Convert a ``netlicensing`` root element parsed by :mod:`xml.etree.ElementTree` to the JSON envelope shape."""

    if root.tag != _qname("netlicensing"):
        raise NetLicensingValidationError(f"Not a NetLicensing response: root element is {root.tag!r}")
    envelope: dict[str, Any] = {
        "signature": None,
        "infos": {"info": []},
        "items": {"item": []},
        "ttl": root.get("ttl"),
    }
    if root.get("id") is not None:
        envelope["id"] = root.get("id")
    for infos in _children(root, "infos"):
        for info in _children(infos, "info"):
            info_type = info.get("type")
            envelope["infos"]["info"].append(
                {
                    "id": info.get("id"),
                    "type": info_type.upper() if info_type is not None else None,
                    "value": _text(info),
                }
            )
    for items in _children(root, "items"):
        for key in _PAGINATION_ATTRIBUTES:
            if items.get(key) is not None:
                envelope["items"][key] = items.get(key)
        for item in _children(items, "item"):
            envelope["items"]["item"].append({"type": item.get("type"), **_properties_and_lists(item)})
    return envelope


def _properties_and_lists(element: Any, depth: int = 0) -> dict[str, Any]:
    if depth > MAX_LIST_DEPTH:
        raise XMLNestingError(f"<list> elements nested deeper than {MAX_LIST_DEPTH} levels")
    return {
        "property": [{"name": prop.get("name"), "value": _text(prop)} for prop in _children(element, "property")],
        "list": [
            {"name": child.get("name"), **_properties_and_lists(child, depth + 1)}
            for child in _children(element, "list")
        ],
    }


def _qname(local: str) -> str:
    return f"{{{CONTEXT_NS}}}{local}"


def _children(element: Any, local: str) -> list[Any]:
    tag = _qname(local)
    return [child for child in element if child.tag == tag]


def _text(element: Any) -> str:
    text = element.text
    return text if isinstance(text, str) else ""


def response_message(payload: Any, fallback: str) -> str:
    if isinstance(payload, Mapping):
        response = NetLicensingResponse.from_payload(payload)
        errors = [info.value for info in response.error_infos() if info.value]
        if errors:
            return "; ".join(errors)
        infos = [info.value for info in response.infos if info.value]
        if infos:
            return "; ".join(infos)
    return fallback


def _dig(mapping: Mapping[str, Any], *path: str) -> Any:
    value: Any = mapping
    for part in path:
        if not isinstance(value, Mapping):
            return None
        value = value.get(part)
    return value


def _ensure_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _cast_value(value: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if stripped == "true":
        return True
    if stripped == "false":
        return False
    if stripped == "null":
        return None
    if (stripped.startswith("{") and stripped.endswith("}")) or (stripped.startswith("[") and stripped.endswith("]")):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return value
    return value
