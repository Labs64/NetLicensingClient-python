"""XML envelope -> JSON-shaped dict (standard library only, no extra needed)."""

from __future__ import annotations

import builtins
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from netlicensing._xml import XMLInputError, normalize_input, parse
from netlicensing.exceptions import NetLicensingValidationError
from netlicensing.models import Product
from netlicensing.models.response import (
    NetLicensingResponse,
    item_to_dict,
    page_from_response,
    validation_from_response,
    xml_to_envelope,
)

FIXTURES = Path(__file__).parent / "fixtures" / "xmldsig"
NS = 'xmlns="http://netlicensing.labs64.com/schema/context"'

BILLION_LAUGHS = (
    b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
    + b"".join(
        f'<!ENTITY lol{i} "{("&lol" + (str(i - 1) if i > 1 else "") + ";") * 10}">'.encode() for i in range(1, 10)
    )
    + b"]><netlicensing "
    + NS.encode()
    + b"><infos><info>&lol9;</info></infos></netlicensing>"
)
XXE = (
    b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
    b'<netlicensing xmlns="http://netlicensing.labs64.com/schema/context"><infos><info>&x;</info></infos>'
    b"</netlicensing>"
)


def test_signed_fixture_converts_to_json_shape():
    envelope = xml_to_envelope((FIXTURES / "xml-signed-nlic-01.xml").read_bytes())
    assert envelope == {
        "signature": None,
        "infos": {"info": []},
        "items": {
            "item": [
                {
                    "type": "ProductModuleValidation",
                    "property": [
                        {"name": "productModuleNumber", "value": "Msb-DEMO"},
                        {"name": "valid", "value": "true"},
                        {"name": "expires", "value": "2021-04-21T20:15:45.694Z"},
                        {"name": "productModuleName", "value": 'Module using "Subscription" licensing model'},
                        {"name": "licensingModel", "value": "Subscription"},
                    ],
                    "list": [],
                }
            ]
        },
        "ttl": "2020-12-28T22:53:06.681Z",
    }
    result = validation_from_response(envelope)
    assert result.is_valid()
    assert result.validations[0].product_module_number == "Msb-DEMO"
    assert result.validations[0].licensing_model == "Subscription"


def test_infos_pagination_nested_lists_and_id():
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<netlicensing {NS} id="req-1" ttl="2030-01-01T00:00:00Z">
  <infos><info id="NotFoundException" type="error">Requested licensee does not exist</info><info type="info"/></infos>
  <items pagenumber="0" itemsnumber="1" totalpages="1" totalitems="1" hasnext="false">
    <item type="Product">
      <property name="number">P-1</property>
      <property name="empty"/>
      <list name="discount">
        <property name="totalPrice">10</property>
        <list name="inner"><property name="a">b</property></list>
      </list>
    </item>
  </items>
</netlicensing>"""
    envelope = xml_to_envelope(xml)
    assert envelope["id"] == "req-1"
    assert envelope["infos"]["info"] == [
        {"id": "NotFoundException", "type": "ERROR", "value": "Requested licensee does not exist"},
        {"id": None, "type": "INFO", "value": ""},
    ]
    response = NetLicensingResponse.from_payload(envelope)
    assert [info.id for info in response.error_infos()] == ["NotFoundException"]
    assert response.pagination == {
        "pagenumber": "0",
        "itemsnumber": "1",
        "totalpages": "1",
        "totalitems": "1",
        "hasnext": "false",
    }
    item = envelope["items"]["item"][0]
    assert item_to_dict(item) == {
        "number": "P-1",
        "empty": "",
        "discount": [{"totalPrice": "10", "inner": [{"a": "b"}]}],
    }
    page = page_from_response(envelope, model=Product, item_type="Product")
    assert page.items[0].number == "P-1"
    assert page.has_next is False


def test_empty_envelope_and_unknown_elements_are_ignored():
    envelope = xml_to_envelope(
        f"<netlicensing {NS}><future/><items><item type='X'><other/></item></items></netlicensing>"
    )
    assert envelope == {
        "signature": None,
        "infos": {"info": []},
        "items": {"item": [{"type": "X", "property": [], "list": []}]},
        "ttl": None,
    }


@pytest.mark.parametrize(
    "xml",
    [
        "<netlicensing/>",
        '<netlicensing xmlns="urn:other"/>',
        "<Root><Child/></Root>",
    ],
)
def test_wrong_root_is_rejected(xml):
    with pytest.raises(NetLicensingValidationError, match="Not a NetLicensing response"):
        xml_to_envelope(xml)


@pytest.mark.parametrize("xml", ["", "<a>", "not xml", "<a></b>", b"\x00\x01"])
def test_malformed_xml_is_rejected(xml):
    with pytest.raises(NetLicensingValidationError, match="Malformed XML"):
        xml_to_envelope(xml)


def test_billion_laughs_is_rejected_before_expansion():
    started = time.perf_counter()
    with pytest.raises(NetLicensingValidationError, match="DOCTYPE"):
        xml_to_envelope(BILLION_LAUGHS)
    assert time.perf_counter() - started < 0.5


@pytest.mark.parametrize(
    "xml",
    [
        XXE,
        b'<!DOCTYPE netlicensing SYSTEM "http://example.invalid/x.dtd"><netlicensing/>',
        b"<!DOCTYPE netlicensing><netlicensing/>",
    ],
)
def test_any_doctype_is_rejected(xml):
    with pytest.raises(NetLicensingValidationError, match="DOCTYPE"):
        xml_to_envelope(xml)


def test_entities_are_refused():
    with pytest.raises(XMLInputError, match="DOCTYPE"):
        parse(b'<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>')
    with pytest.raises(XMLInputError, match="Malformed XML"):
        parse(b"<a>&undefined;</a>")


def test_str_bytes_bom_whitespace_and_declared_encoding():
    raw = (FIXTURES / "xml-signed-nlic-01.xml").read_bytes()
    expected = xml_to_envelope(raw)
    text = raw.decode("utf-8")
    assert xml_to_envelope(text) == expected
    assert xml_to_envelope("﻿" + text) == expected
    assert xml_to_envelope("\n  " + text) == expected
    assert xml_to_envelope(b"\xef\xbb\xbf" + raw) == expected
    assert xml_to_envelope(b"\r\n " + raw) == expected
    assert xml_to_envelope(bytearray(raw)) == expected
    latin1 = (
        f'<?xml version="1.0" encoding="ISO-8859-1"?>'
        f"<netlicensing {NS}><infos><info>Gr\xfc\xdfe</info></infos></netlicensing>"
    )
    assert xml_to_envelope(latin1.encode("latin-1"))["infos"]["info"][0]["value"] == "Grüße"
    # str input: the text is already decoded, so the declared encoding is ignored.
    assert xml_to_envelope(latin1)["infos"]["info"][0]["value"] == "Grüße"


def test_normalize_input_rejects_other_types():
    with pytest.raises(TypeError, match="str or bytes"):
        normalize_input(123)  # type: ignore[arg-type]
    assert normalize_input(b"\xef\xbb\xbf <a/>") == (b"\xef\xbb\xbf <a/>", None)


def test_converter_does_not_need_the_extra(monkeypatch):
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name.split(".")[0] in {"lxml", "cryptography"}:
            raise ImportError(f"blocked {name}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    envelope = xml_to_envelope((FIXTURES / "xml-signed-nlic-01.xml").read_bytes())
    assert envelope["items"]["item"][0]["type"] == "ProductModuleValidation"


SIGNED_TTL = datetime(2020, 12, 28, 22, 53, 6, 681000, tzinfo=UTC)


def test_ttl_timestamp_is_kept_as_an_aware_datetime():
    envelope = xml_to_envelope((FIXTURES / "xml-signed-nlic-01.xml").read_bytes())
    assert NetLicensingResponse.from_payload(envelope).ttl == SIGNED_TTL
    result = validation_from_response(envelope)
    assert result.ttl == SIGNED_TTL
    assert result.ttl.tzinfo is not None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("720", 720),
        (720, 720),
        ("2030-01-01T00:00:00Z", datetime(2030, 1, 1, tzinfo=UTC)),
        ("2030-01-01T02:00:00+02:00", datetime(2030, 1, 1, tzinfo=UTC)),
        ("2030-01-01T00:00:00", datetime(2030, 1, 1, tzinfo=UTC)),  # no offset: UTC assumed
        ("soon", "soon"),
        ("", None),
        (None, None),
        ({"x": 1}, None),
        (True, None),
        (1.5, None),
    ],
)
def test_ttl_forms(raw, expected):
    payload = {"items": {"item": []}, "ttl": raw}
    assert NetLicensingResponse.from_payload(payload).ttl == expected
    assert validation_from_response(payload).ttl == expected


def _nested_lists(depth: int) -> str:
    inner = '<property name="a">b</property>'
    for _ in range(depth):
        inner = f'<list name="l">{inner}</list>'
    return f"<netlicensing {NS}><items><item type='X'>{inner}</item></items></netlicensing>"


def test_nesting_up_to_the_limit_is_accepted():
    from netlicensing.models.response import MAX_LIST_DEPTH

    envelope = xml_to_envelope(_nested_lists(MAX_LIST_DEPTH))
    assert envelope["items"]["item"][0]["list"][0]["name"] == "l"


@pytest.mark.parametrize("depth", [65, 200, 500])
def test_deeply_nested_lists_are_refused(depth):
    from netlicensing.models.response import XMLNestingError

    with pytest.raises(XMLNestingError, match="nested deeper than 64"):
        xml_to_envelope(_nested_lists(depth))
    assert issubclass(XMLNestingError, NetLicensingValidationError)


@pytest.mark.parametrize("depth", [200, 500])
@pytest.mark.parametrize("status", [200, 500])
def test_deeply_nested_xml_response_raises_a_typed_error(make_client, depth, status):
    import httpx

    def handler(request):
        return httpx.Response(
            status, content=_nested_lists(depth).encode(), headers={"Content-Type": "application/xml"}
        )

    with pytest.raises(NetLicensingValidationError, match="nested deeper"):
        make_client(handler).products.get("P-1")
