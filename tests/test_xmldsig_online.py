"""validate(verify_signature=True): XML on the wire, verification, typed errors; sync and async."""

from __future__ import annotations

import builtins

import httpx
import pytest

from netlicensing import NetLicensingNotFoundError, NetLicensingSignatureError, ValidationParameters
from netlicensing._core import build_request, check_response, make_call, parse_payload
from netlicensing.exceptions import NetLicensingHTTPError
from tests.conftest import form_body, validation_envelope
from tests.xmldsig_helpers import fixture, needs_extra

PUBLIC = fixture("rsa_public.pem").decode()
SIGNED = fixture("xml-signed-nlic-01.xml")
UNSIGNED = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    b'<ns2:netlicensing xmlns:ns2="http://netlicensing.labs64.com/schema/context" ttl="2020-12-28T22:53:06.681Z">'
    b'<ns2:infos/><ns2:items><ns2:item type="ProductModuleValidation">'
    b'<ns2:property name="productModuleNumber">Msb-DEMO</ns2:property><ns2:property name="valid">true</ns2:property>'
    b"</ns2:item></ns2:items></ns2:netlicensing>"
)
NOT_FOUND = (
    b'<?xml version="1.0" encoding="UTF-8"?><netlicensing xmlns="http://netlicensing.labs64.com/schema/context">'
    b'<infos><info id="NotFoundException" type="error">Requested licensee does not exist</info></infos>'
    b"</netlicensing>"
)
XML = {"Content-Type": "application/xml"}


def _xml(body: bytes, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=body, headers=XML, request=request)

    return handler


# --- core: raw body and XML payloads ------------------------------------------------------------------


def test_raw_body_is_returned_on_success_and_json_path_is_unchanged():
    request = httpx.Request("POST", "https://example.test/x")
    raw_spec = build_request("POST", "x", raw_body=True)
    assert check_response(httpx.Response(200, content=SIGNED, headers=XML, request=request), raw_spec) == SIGNED
    json_spec = build_request("POST", "x")
    assert check_response(httpx.Response(200, json={"a": 1}, request=request), json_spec) == {"a": 1}
    assert make_call(lambda body: body, "POST", "x", raw_body=True).request.raw_body is True
    assert make_call(lambda body: body, "POST", "x").request.raw_body is False


def test_parse_payload_reads_xml_envelopes():
    request = httpx.Request("GET", "https://example.test/x")
    payload = parse_payload(httpx.Response(400, content=NOT_FOUND, headers=XML, request=request))
    assert payload["infos"]["info"][0] == {
        "id": "NotFoundException",
        "type": "ERROR",
        "value": "Requested licensee does not exist",
    }
    # Without a Content-Type, a body starting with "<" is tried as XML too.
    assert parse_payload(httpx.Response(400, content=b"\n" + NOT_FOUND, request=request))["infos"]["info"]
    # Non-envelope XML and HTML stay text.
    assert parse_payload(httpx.Response(500, content=b"<html>oops</html>", headers=XML, request=request)) == (
        "<html>oops</html>"
    )
    text_html = {"Content-Type": "text/html"}
    assert parse_payload(httpx.Response(500, content=b"<p>x</p>", headers=text_html, request=request)) == "<p>x</p>"


@needs_extra
@pytest.mark.parametrize("status", [200, 400])
def test_xml_error_envelope_maps_to_typed_errors(make_client, status):
    client = make_client(_xml(NOT_FOUND, status))
    with pytest.raises(NetLicensingNotFoundError) as excinfo:
        client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)
    assert excinfo.value.error_id == "NotFoundException"
    assert "Requested licensee does not exist" in str(excinfo.value)


@needs_extra
def test_xml_500_without_envelope_is_an_http_error(make_client):
    client = make_client(_xml(b"<html>down</html>", 500))
    with pytest.raises(NetLicensingHTTPError) as excinfo:
        client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)
    assert excinfo.value.status_code == 500


# --- sync ------------------------------------------------------------------------------------------------


@needs_extra
def test_sync_validate_verifies_signed_xml(make_client, requests_seen):
    client = make_client(_xml(SIGNED))
    result = client.licensees.validate(
        "C-1", ValidationParameters(product_number="P-1"), verify_signature=True, public_key=PUBLIC
    )
    assert result.is_valid()
    assert result.validations[0].product_module_number == "Msb-DEMO"
    request = requests_seen[0]
    assert request.headers["Accept"] == "application/xml"
    assert request.method == "POST"
    assert request.url.path.endswith("/licensee/C-1/validate")
    assert form_body(request) == {"productNumber": "P-1"}


@needs_extra
def test_public_key_alone_turns_verification_on(make_client, requests_seen):
    client = make_client(_xml(SIGNED))
    assert client.licensees.validate("C-1", public_key=PUBLIC).is_valid()
    assert requests_seen[0].headers["Accept"] == "application/xml"


@needs_extra
def test_inline_mode_needs_key_info(make_client):
    client = make_client(_xml(SIGNED))
    with pytest.raises(NetLicensingSignatureError, match="no ds:KeyInfo"):
        client.licensees.validate("C-1", verify_signature=True)


@needs_extra
@pytest.mark.parametrize(
    ("body", "message"),
    [
        (UNSIGNED, "not signed"),
        (fixture("xml-signed-nlic-02-mismatch.xml"), "Digest mismatch"),
        (SIGNED.replace(b">true<", b">false<"), "Digest mismatch"),
        (b"", "Malformed XML"),
    ],
)
def test_sync_unsigned_or_tampered_responses_raise(make_client, body, message):
    client = make_client(_xml(body))
    with pytest.raises(NetLicensingSignatureError, match=message):
        client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)


@needs_extra
def test_sync_json_response_with_verification_raises(make_client):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=validation_envelope(True), request=request)

    client = make_client(handler)
    with pytest.raises(NetLicensingSignatureError, match="Malformed XML"):
        client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)


@needs_extra
def test_wrong_key_raises(make_client):
    client = make_client(_xml(SIGNED))
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        client.licensees.validate("C-1", verify_signature=True, public_key=fixture("rsa_public_wrong.pem").decode())


@needs_extra
def test_shortcut_and_validation_service_thread_the_options(make_client, requests_seen):
    client = make_client(_xml(SIGNED))
    assert client.validate("C-1", {"productNumber": "P-1"}, verify_signature=True, public_key=PUBLIC).is_valid()
    assert client.validation.validate("C-1", verify_signature=True, public_key=PUBLIC).is_valid()
    assert [request.headers["Accept"] for request in requests_seen] == ["application/xml", "application/xml"]


def test_default_validate_stays_json(make_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=validation_envelope(True), request=request)

    client = make_client(handler)
    assert client.validate("C-1").is_valid()
    assert requests_seen[0].headers["Accept"] == "application/json"


def test_missing_extra_fails_before_any_request(make_client, requests_seen, monkeypatch):
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name.split(".")[0] in {"lxml", "cryptography"}:
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    client = make_client(_xml(SIGNED))
    with pytest.raises(ImportError, match=r'pip install "netlicensing-client\[xmldsig\]"'):
        client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)
    assert requests_seen == []


# --- async -----------------------------------------------------------------------------------------------


@needs_extra
async def test_async_validate_verifies_signed_xml(make_async_client, requests_seen):
    client = make_async_client(_xml(SIGNED))
    result = await client.licensees.validate("C-1", {"productNumber": "P-1"}, verify_signature=True, public_key=PUBLIC)
    assert result.is_valid()
    assert result.validations[0].product_module_number == "Msb-DEMO"
    assert requests_seen[0].headers["Accept"] == "application/xml"
    assert form_body(requests_seen[0]) == {"productNumber": "P-1"}
    assert (await client.validate("C-1", verify_signature=True, public_key=PUBLIC)).is_valid()
    assert (await client.validation.validate("C-1", public_key=PUBLIC)).is_valid()
    assert {request.headers["Accept"] for request in requests_seen} == {"application/xml"}


@needs_extra
@pytest.mark.parametrize(
    ("body", "message"), [(UNSIGNED, "not signed"), (fixture("xml-signed-nlic-02-mismatch.xml"), "Digest mismatch")]
)
async def test_async_unsigned_or_tampered_responses_raise(make_async_client, body, message):
    client = make_async_client(_xml(body))
    with pytest.raises(NetLicensingSignatureError, match=message):
        await client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)


@needs_extra
async def test_async_xml_error_envelope_maps_to_typed_errors(make_async_client):
    client = make_async_client(_xml(NOT_FOUND, 400))
    with pytest.raises(NetLicensingNotFoundError):
        await client.licensees.validate("C-1", verify_signature=True, public_key=PUBLIC)
