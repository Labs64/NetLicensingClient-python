"""Safe XML input handling shared by the envelope parser and the XML-DSig verifier (standard library only)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, NoReturn
from xml.parsers import expat

_UTF8_BOM = b"\xef\xbb\xbf"
_LEADING_WHITESPACE = b" \t\r\n"


class XMLInputError(ValueError):
    """The input is not well-formed XML, or it is XML this library refuses to parse (DTDs, entities)."""


def normalize_input(xml: str | bytes) -> tuple[bytes, str | None]:
    """Return ``(data, encoding_override)`` ready for a parser.

    ``str`` input is encoded as UTF-8 and the parser is told to ignore the encoding named in the XML
    declaration (the text is already decoded). A leading BOM (``str``) and leading whitespace are removed
    so that a declaration preceded by a newline still parses; ``bytes`` that start with a UTF-8 BOM are
    left as they are and the parser honours the BOM.
    """

    if isinstance(xml, str):
        return xml.lstrip("﻿").lstrip(" \t\r\n").encode("utf-8"), "utf-8"
    if isinstance(xml, bytes | bytearray | memoryview):
        data = bytes(xml)
        if not data.startswith(_UTF8_BOM):
            data = data.lstrip(_LEADING_WHITESPACE)
        return data, None
    raise TypeError(f"XML must be str or bytes, not {type(xml).__name__}")


def parse(xml: str | bytes) -> ET.Element:
    """Parse ``xml`` with expat into an ``ElementTree`` element, refusing any DOCTYPE or entity declaration.

    The DOCTYPE handler fires at ``<!DOCTYPE`` before the internal subset is read, so entity expansion
    attacks (billion laughs) and external entities (XXE) are rejected before any expansion. No network or
    file access happens. Comments and processing instructions are dropped; element names are
    ``{namespace}local`` like ``xml.etree.ElementTree``.
    """

    data, encoding = normalize_input(xml)
    parser = expat.ParserCreate(encoding=encoding, namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    builder = ET.TreeBuilder()

    def name(raw: str) -> str:
        return "{" + raw if "}" in raw else raw

    def start(tag: str, attrs: dict[str, str]) -> None:
        builder.start(name(tag), {name(key): value for key, value in attrs.items()})

    def doctype(*_: Any) -> NoReturn:
        # Entities can only be declared inside a DOCTYPE, so refusing it refuses every entity declaration.
        raise XMLInputError("XML with a DOCTYPE is not accepted (DTDs and entity declarations are refused)")

    parser.StartDoctypeDeclHandler = doctype
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda tag: builder.end(name(tag))
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(data, True)
    except expat.ExpatError as exc:
        raise XMLInputError(f"Malformed XML: {exc}") from exc
    return builder.close()
