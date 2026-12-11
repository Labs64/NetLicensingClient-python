"""validate(verify_signature=True): XML on the wire, verification, typed errors; sync and async."""

from __future__ import annotations

import builtins
from datetime import UTC, datetime

import httpx
import pytest

from netlicensing import NetLicensingNotFoundError, NetLicensingSignatureError, ValidationParameters
from netlicensing._core import build_request, check_response, make_call, parse_payload
from netlicensing.exceptions import NetLicensingHTTPError, NetLicensingValidationError
from netlicensing.xmldsig import PUBLIC_KEY_REQUIRED
from tests.conftest import form_body, validation_envelope
from tests.xmldsig_helpers import fixture, needs_extra, signing_public_pem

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
    assert result.ttl == datetime(2020, 12, 28, 22, 53, 6, 681000, tzinfo=UTC)  # the signed ttl attribute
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


def test_verify_signature_without_public_key_fails_closed_before_any_request(make_client, requests_seen):
    client = make_client(_xml(SIGNED))
    for call in (
        lambda: client.licensees.validate("C-1", verify_signature=True),
        lambda: client.validate("C-1", verify_signature=True),
        lambda: client.validation.validate("C-1", verify_signature=True),
    ):
        with pytest.raises(NetLicensingSignatureError, match="public_key is required") as excinfo:
            call()
        assert str(excinfo.value) == PUBLIC_KEY_REQUIRED
    assert requests_seen == []


async def test_async_verify_signature_without_public_key_fails_closed(make_async_client, requests_seen):
    client = make_async_client(_xml(SIGNED))
    with pytest.raises(NetLicensingSignatureError, match="trust_inline_key=True"):
        await client.licensees.validate("C-1", verify_signature=True)
    with pytest.raises(NetLicensingSignatureError, match="public_key is required"):
        await client.validate("C-1", verify_signature=True)
    with pytest.raises(NetLicensingSignatureError, match="public_key is required"):
        await client.validation.validate("C-1", verify_signature=True)
    assert requests_seen == []


@needs_extra
def test_trust_inline_key_uses_the_embedded_certificate(make_client, requests_seen):
    client = make_client(_xml(fixture("xml-signed-inline-01.xml")))
    # The inline fixture is an invoice, not a NetLicensing envelope: verification passes, parsing refuses it.
    with pytest.raises(NetLicensingValidationError, match="Not a NetLicensing response"):
        client.licensees.validate("C-1", trust_inline_key=True)
    assert requests_seen[0].headers["Accept"] == "application/xml"
    client = make_client(_xml(SIGNED))  # no KeyInfo to trust
    with pytest.raises(NetLicensingSignatureError, match="no ds:KeyInfo"):
        client.licensees.validate("C-1", verify_signature=True, trust_inline_key=True)


@needs_extra
async def test_attacker_signed_response_passes_only_with_trust_inline_key(make_client, make_async_client):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from tests.test_xmldsig import _certificate, _key_info
    from tests.xmldsig_helpers import sign, unsigned_nlic

    attacker = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    attacker_pem = attacker.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    forged = sign(
        unsigned_nlic().replace(b">Msb-DEMO<", b">FORGED<"),
        private_key_pem=attacker_pem,
        key_info=_key_info(_certificate(attacker)),
    )
    client = make_client(_xml(forged))
    assert client.licensees.validate("C-1", trust_inline_key=True).validations[0].product_module_number == "FORGED"
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        client.licensees.validate("C-1", public_key=PUBLIC)
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        client.licensees.validate("C-1", public_key=PUBLIC, trust_inline_key=True)  # a pinned key always wins
    async_client = make_async_client(_xml(forged))
    assert (await async_client.validate("C-1", trust_inline_key=True)).validations[0].product_module_number == "FORGED"
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        await async_client.validate("C-1", verify_signature=True, public_key=PUBLIC)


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


@needs_extra
@pytest.mark.parametrize(
    "old_new",
    [
        (b'xmlns:ns2="http://netlicensing.labs64.com/schema/context"', b'xmlns:ns2="relative/ns"'),
        (b"<ns2:infos/>", b'<r:x xmlns:r="rel"/>'),
        (b"<SignedInfo>", b'<SignedInfo xmlns:q="rel">'),
    ],
)
def test_relative_namespace_uris_raise_signature_errors_online(make_client, old_new):
    client = make_client(_xml(SIGNED.replace(*old_new, 1)))
    with pytest.raises(NetLicensingSignatureError, match="Cannot canonicalize"):
        client.validate("C-1", public_key=PUBLIC)


@needs_extra
@pytest.mark.parametrize("depth", [200, 500])
def test_deeply_nested_signed_response_is_a_signature_error(make_client, depth):
    from tests.xmldsig_helpers import sign

    inner = b'<ns2:property name="a">b</ns2:property>'
    for _ in range(depth):
        inner = b'<ns2:list name="l">' + inner + b"</ns2:list>"
    unsigned = (
        b'<ns2:netlicensing xmlns:ns2="http://netlicensing.labs64.com/schema/context"><ns2:items>'
        b'<ns2:item type="ProductModuleValidation">' + inner + b"</ns2:item></ns2:items></ns2:netlicensing>"
    )
    # Depth 200 is signed with the test key, so verification passes and the converter refuses the nesting;
    # depth 500 exceeds libxml2's depth limit (huge_tree is off), so parsing for verification refuses it.
    document = sign(unsigned) if depth < 256 else unsigned
    client = make_client(_xml(document))
    with pytest.raises(NetLicensingSignatureError, match="nested deeper than 64" if depth < 256 else "Malformed XML"):
        client.validate("C-1", public_key=signing_public_pem())


@needs_extra
async def test_malformed_public_key_fails_before_any_request(make_client, make_async_client, requests_seen):
    client = make_client(_xml(SIGNED))
    for key in ("not a key", "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n", b""):
        with pytest.raises(NetLicensingSignatureError, match="public_key is not a PEM"):
            client.validate("C-1", public_key=key)
    async_client = make_async_client(_xml(SIGNED))
    with pytest.raises(NetLicensingSignatureError, match="public_key is not a PEM"):
        await async_client.licensees.validate("C-1", public_key="not a key")
    with pytest.raises(NetLicensingSignatureError, match="public_key is not a PEM"):
        await async_client.validation.validate("C-1", verify_signature=True, public_key="not a key")
    assert requests_seen == []
