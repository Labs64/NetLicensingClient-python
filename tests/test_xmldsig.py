"""XML-DSig verification: the Java client's expectations, then adversarial cases."""

from __future__ import annotations

import base64
import builtins
import re
import time
from datetime import UTC, datetime, timedelta

import pytest

from netlicensing import (
    NetLicensingSignatureError,
    NetLicensingValidationError,
    contains_signature,
    verify_and_parse,
    verify_signature,
    verify_validation_file,
)
from netlicensing.xmldsig import INSTALL_HINT, require_extra
from tests.xmldsig_helpers import (
    C14N,
    DSIG,
    ENVELOPED,
    RSA_SHA256,
    SHA256,
    fixture,
    needs_extra,
    sign,
    signing_key_pem,
    signing_public_pem,
    unsigned_nlic,
)

PUBLIC = fixture("rsa_public.pem")
WRONG = fixture("rsa_public_wrong.pem")
NLIC = fixture("xml-signed-nlic-01.xml")


def _block_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name.split(".")[0] in {"lxml", "cryptography"}:
            raise ImportError(f"No module named {name!r}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)


# --- works without the extra ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("xml-not-signed.xml", False),
        ("xml-signed-inline-01.xml", True),
        ("xml-signed-inline-02.xml", True),
        ("xml-signed-nlic-01.xml", True),
        ("xml-signed-nlic-02-mismatch.xml", True),
        ("Isb-DEMO.xml", True),
    ],
)
def test_contains_signature(name, expected):
    assert contains_signature(fixture(name)) is expected
    assert contains_signature(fixture(name).decode("latin-1" if "inline-01" in name else "utf-8")) is expected


def test_contains_signature_refuses_malformed_and_doctype():
    with pytest.raises(NetLicensingSignatureError, match="Malformed XML"):
        contains_signature(b"<a>")
    with pytest.raises(NetLicensingSignatureError, match="DOCTYPE"):
        contains_signature(b'<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>')


@pytest.mark.parametrize(
    "call",
    [
        lambda: verify_signature(NLIC, PUBLIC),
        lambda: verify_signature(NLIC, None, trust_inline_key=True),
        lambda: verify_and_parse(NLIC, PUBLIC),
        lambda: verify_validation_file(NLIC, PUBLIC),
        require_extra,
    ],
)
def test_missing_extra_raises_import_error_with_install_command(monkeypatch, call):
    _block_extra(monkeypatch)
    with pytest.raises(ImportError) as excinfo:
        call()
    assert 'pip install "netlicensing-client[xmldsig]"' in str(excinfo.value)
    assert str(excinfo.value) == INSTALL_HINT


def test_contains_signature_works_without_the_extra(monkeypatch):
    _block_extra(monkeypatch)
    assert contains_signature(NLIC) is True


# --- mirror of XMLDSigValidatorCustomTest (Java) ------------------------------------------------------


@needs_extra
def test_not_signed_xml_has_no_signature_and_does_not_verify():
    document = fixture("xml-not-signed.xml")
    assert not contains_signature(document)
    with pytest.raises(NetLicensingSignatureError, match="no ds:Signature"):
        verify_signature(document, None, trust_inline_key=True)
    with pytest.raises(NetLicensingSignatureError, match="no ds:Signature"):
        verify_signature(document, PUBLIC)


@needs_extra
def test_multiple_signatures_are_rejected():
    document = fixture("xml-signed-inline-01.xml")
    signature = re.search(rb"<dsig:Signature.*</dsig:Signature>", document, flags=re.DOTALL)
    assert signature is not None
    doubled = document.replace(b"</eb:Invoice>", signature.group(0) + b"</eb:Invoice>")
    with pytest.raises(NetLicensingSignatureError, match="exactly one ds:Signature element, found 2"):
        verify_signature(doubled, None, trust_inline_key=True)


@needs_extra
@pytest.mark.parametrize("name", ["xml-signed-inline-01.xml", "xml-signed-inline-02.xml"])
def test_signed_inline_verifies_with_embedded_certificate(name):
    assert contains_signature(fixture(name))
    assert verify_signature(fixture(name), None, trust_inline_key=True) is None


@needs_extra
def test_signed_nlic_01_verifies_with_public_key():
    assert contains_signature(NLIC)
    assert verify_signature(NLIC, PUBLIC) is None
    assert verify_signature(NLIC, PUBLIC.decode()) is None


@needs_extra
def test_signed_nlic_01_content_mismatch_fails():
    with pytest.raises(NetLicensingSignatureError, match="Digest mismatch for reference 0"):
        verify_signature(fixture("xml-signed-nlic-02-mismatch.xml"), PUBLIC)


@needs_extra
def test_signed_nlic_01_wrong_key_fails():
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        verify_signature(NLIC, WRONG)


@needs_extra
def test_nlic_without_key_info_needs_a_public_key():
    with pytest.raises(NetLicensingSignatureError, match="no ds:KeyInfo"):
        verify_signature(NLIC, None, trust_inline_key=True)


# --- canonicalization guard ---------------------------------------------------------------------------


@needs_extra
def test_subtree_canonicalization_matches_inclusive_c14n():
    """lxml renders ``xmlns=""`` on grandchildren when canonicalizing a sub-element in place; we must not."""

    from lxml import etree

    from netlicensing.xmldsig import _c14n_subtree

    root = etree.fromstring(b'<r xmlns="urn:a" xmlns:p="urn:p" xmlns:q="urn:q"><s a="1"><t><u/></t></s></r>')
    assert _c14n_subtree(root[0], with_comments=False) == (
        b'<s xmlns="urn:a" xmlns:p="urn:p" xmlns:q="urn:q" a="1"><t><u></u></t></s>'
    )
    # The bytes the JDK canonicalizes (and NetLicensing signed) for the fixture's SignedInfo.
    signed_info = etree.fromstring(NLIC).find(f"{{{DSIG}}}Signature/{{{DSIG}}}SignedInfo")
    assert signed_info is not None
    expected = (
        b'<SignedInfo xmlns="http://www.w3.org/2000/09/xmldsig#" xmlns:ns2="http://netlicensing.labs64.com/schema/'
        b'context"><CanonicalizationMethod Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315#WithComments">'
        b'</CanonicalizationMethod><SignatureMethod Algorithm="http://www.w3.org/2000/09/xmldsig#rsa-sha1">'
        b'</SignatureMethod><Reference URI=""><Transforms><Transform Algorithm="http://www.w3.org/2000/09/xmldsig#'
        b'enveloped-signature"></Transform></Transforms><DigestMethod Algorithm="http://www.w3.org/2000/09/xmldsig#'
        b'sha1"></DigestMethod><DigestValue>ICC1F7ZKeQoayrzn1iGtw7Zt96s=</DigestValue></Reference></SignedInfo>'
    )
    assert _c14n_subtree(signed_info, with_comments=True) == expected


@needs_extra
def test_signer_output_verifies():
    """The test signer is sound: what it signs verifies with the matching public key."""

    verify_signature(sign(unsigned_nlic()), signing_public_pem())


# --- parsing the verified content ---------------------------------------------------------------------


@needs_extra
def test_verify_and_parse_returns_the_signed_envelope():
    envelope = verify_and_parse(NLIC, PUBLIC)
    assert envelope["ttl"] == "2020-12-28T22:53:06.681Z"
    assert envelope["items"]["item"][0]["property"][0] == {"name": "productModuleNumber", "value": "Msb-DEMO"}


@needs_extra
def test_verify_and_parse_of_a_non_netlicensing_document():
    with pytest.raises(NetLicensingValidationError, match="Not a NetLicensing response"):
        verify_and_parse(fixture("xml-signed-inline-01.xml"), None, trust_inline_key=True)


@needs_extra
def test_offline_validation_file_from_the_java_demo():
    result = verify_validation_file(fixture("Isb-DEMO.xml"), fixture("rsa_public.pem"))
    assert result.is_valid()
    validation = result.by_product_module("Msb-DEMO")
    assert validation is not None
    assert validation.licensing_model == "Subscription"
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        verify_validation_file(fixture("Isb-DEMO.xml"), fixture("rsa_public_wrong.pem"))


@needs_extra
@pytest.mark.parametrize("key", [None, "", b""])
def test_offline_validation_requires_a_key(key):
    with pytest.raises(NetLicensingSignatureError, match="needs the vendor public key"):
        verify_validation_file(fixture("Isb-DEMO.xml"), key)


# --- input forms --------------------------------------------------------------------------------------


@needs_extra
def test_str_bytes_bom_and_whitespace_inputs():
    text = NLIC.decode("utf-8")
    for document in (text, "﻿" + text, "\n  " + text, b"\xef\xbb\xbf" + NLIC, b"\r\n\t" + NLIC, bytearray(NLIC)):
        verify_signature(document, PUBLIC)
    latin1 = fixture("xml-signed-inline-01.xml")
    verify_signature(
        latin1.decode("latin-1"), None, trust_inline_key=True
    )  # declared ISO-8859-1, given as already-decoded text


@needs_extra
def test_wrong_input_types():
    with pytest.raises(TypeError):
        verify_signature(123, None, trust_inline_key=True)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="public_key must be str or bytes"):
        verify_signature(NLIC, 123)  # type: ignore[arg-type]


# --- adversarial: tampering ---------------------------------------------------------------------------


@needs_extra
@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (b">Msb-DEMO<", b">Msb-DEMX<", "Digest mismatch"),
        (b'name="valid">true<', b'name="valid">True<', "Digest mismatch"),
        (b'ttl="2020-12-28', b'ttl="2099-12-28', "Digest mismatch"),
        (b"ICC1F7ZKeQoayrzn1iGtw7Zt96s=", b"ICC1F7ZKeQoayrzn1iGtw7Zt96t=", "Signature does not verify"),
        (b"<SignatureValue>jYb0", b"<SignatureValue>jYb1", "Signature does not verify"),
        (b'URI=""', b'URI="" Id="x"', "Signature does not verify"),
    ],
)
def test_one_byte_tampering_fails(old, new, message):
    assert old in NLIC
    with pytest.raises(NetLicensingSignatureError, match=message):
        verify_signature(NLIC.replace(old, new, 1), PUBLIC)


@needs_extra
def test_comments_are_outside_the_signed_data():
    # URI="" excludes comments, so adding one keeps the digest; the returned envelope never contains it.
    commented = NLIC.replace(b">Msb-DEMO<", b">Msb-<!-- x -->DEMO<", 1)
    envelope = verify_and_parse(commented, PUBLIC)
    assert envelope["items"]["item"][0]["property"][0]["value"] == "Msb-DEMO"


# --- adversarial: signature wrapping ------------------------------------------------------------------

FORGED_ITEM = (
    b'<ns2:item type="ProductModuleValidation"><ns2:property name="productModuleNumber">FORGED</ns2:property>'
    b'<ns2:property name="valid">true</ns2:property></ns2:item>'
)


@needs_extra
def test_wrapping_signed_document_inside_a_forged_one_is_rejected():
    body = NLIC.split(b"?>", 1)[1]
    wrapped = (
        b'<ns2:netlicensing xmlns:ns2="http://netlicensing.labs64.com/schema/context">'
        b"<ns2:items>" + FORGED_ITEM + b"</ns2:items>" + body + b"</ns2:netlicensing>"
    )
    for call in (lambda: verify_signature(wrapped, PUBLIC), lambda: verify_and_parse(wrapped, PUBLIC)):
        with pytest.raises(NetLicensingSignatureError, match="direct child of the document element"):
            call()


@needs_extra
def test_forged_content_next_to_signed_content_is_rejected():
    forged = NLIC.replace(b"</ns2:items>", FORGED_ITEM + b"</ns2:items>", 1)
    with pytest.raises(NetLicensingSignatureError, match="Digest mismatch"):
        verify_and_parse(forged, PUBLIC)


@needs_extra
def test_signature_moved_into_the_content_is_rejected():
    signature = re.search(rb"<Signature>.*</Signature>", NLIC, flags=re.DOTALL)
    assert signature is not None
    moved = NLIC.replace(signature.group(0), b"").replace(
        b"<ns2:infos/>", b"<ns2:infos>" + signature.group(0) + b"</ns2:infos>"
    )
    with pytest.raises(NetLicensingSignatureError, match="direct child"):
        verify_signature(moved, PUBLIC)


@needs_extra
def test_reference_to_a_fragment_is_rejected():
    document = sign(unsigned_nlic(), uri="#items")
    with pytest.raises(NetLicensingSignatureError, match='Only same-document references with URI=""'):
        verify_signature(document, PUBLIC)


@needs_extra
def test_attacker_key_in_key_info_is_ignored_when_the_vendor_key_is_pinned():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    attacker = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    attacker_pem = attacker.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    forged = unsigned_nlic().replace(b">Msb-DEMO<", b">FORGED<")
    document = sign(forged, private_key_pem=attacker_pem, key_info=_key_info(_certificate(attacker)))
    verify_signature(
        document, None, trust_inline_key=True
    )  # inline mode: integrity only, the attacker's own certificate verifies
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        verify_and_parse(document, PUBLIC)


# --- adversarial: algorithms and structure ------------------------------------------------------------


@needs_extra
def test_rsa_sha256_is_accepted():
    document = sign(unsigned_nlic(), signature_method=RSA_SHA256, digest_method=SHA256, canonicalization=C14N)
    assert verify_and_parse(document, signing_public_pem())["items"]["item"][0]["type"] == "ProductModuleValidation"


@needs_extra
def test_trailing_c14n_transform_is_accepted():
    transforms = f'<Transforms><Transform Algorithm="{ENVELOPED}"/><Transform Algorithm="{C14N}"/></Transforms>'
    verify_signature(sign(unsigned_nlic(), transforms=transforms), signing_public_pem())


@needs_extra
@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"signature_method": DSIG + "hmac-sha1", "signature_value": "AAAA"}, "Unsupported signature method"),
        ({"signature_method": DSIG + "dsa-sha1", "signature_value": "AAAA"}, "Unsupported signature method"),
        (
            {"signature_method": "http://www.w3.org/2001/04/xmldsig-more#rsa-md5", "signature_value": "AAAA"},
            "Unsupported signature method",
        ),
        ({"digest_method": "http://www.w3.org/2001/04/xmldsig-more#md5"}, "Unsupported digest method"),
        ({"canonicalization": "http://www.w3.org/2001/10/xml-exc-c14n#"}, "Unsupported canonicalization"),
        ({"transforms": ""}, "Unsupported transforms"),
        ({"transforms": "<Transforms></Transforms>"}, "Unsupported transforms"),
        (
            {
                "transforms": f'<Transforms><Transform Algorithm="{ENVELOPED}"/>'
                '<Transform Algorithm="http://www.w3.org/TR/1999/REC-xslt-19991116"/></Transforms>'
            },
            "Unsupported transforms",
        ),
        (
            {
                "transforms": '<Transforms><Transform Algorithm="http://www.w3.org/TR/1999/REC-xpath-19991116"/></Transforms>'
            },
            "Unsupported transforms",
        ),
        (
            {"transforms": f'<Transforms><Transform Algorithm="{ENVELOPED}"><X/></Transform></Transforms>'},
            "must be empty",
        ),
        ({"transforms": f'<Transforms><Foo Algorithm="{ENVELOPED}"/></Transforms>'}, "Unexpected element"),
        ({"uri": "http://example.invalid/doc.xml"}, 'Only same-document references with URI=""'),
        ({"extra_signed_info": "<Foo/>"}, "Unexpected element"),
        ({"signature_value": "not base64!"}, "not valid base64"),
        ({"signature_value": ""}, "is empty"),
    ],
)
def test_unsupported_algorithms_and_structures_are_refused(options, message):
    with pytest.raises(NetLicensingSignatureError, match=message):
        verify_signature(sign(unsigned_nlic(), **options), signing_public_pem())


@needs_extra
def test_reference_without_uri_and_parameterized_methods_are_refused():
    document = sign(unsigned_nlic())
    cases = [
        (document.replace(b'<Reference URI="">', b"<Reference>"), 'URI=""'),
        (
            document.replace(b'#rsa-sha1"/>', b'#rsa-sha1"><HMACOutputLength>80</HMACOutputLength></SignatureMethod>'),
            "must be empty",
        ),
        (document.replace(b"<DigestMethod", b"<Foo/><DigestMethod"), "must contain ds:DigestMethod"),
        (document.replace(b"<SignatureMethod", b"<Foo/><SignatureMethod"), "Expected ds:SignatureMethod"),
        (document.replace(b"<CanonicalizationMethod Algorithm=", b"<CanonicalizationMethod A="), "has no Algorithm"),
        (re.sub(rb"<Reference.*</Reference>", b"", document), "has no ds:Reference"),
        (document.replace(b"<DigestValue>", b"<DigestValue><X/>"), "only base64 text"),
    ]
    for tampered, message in cases:
        with pytest.raises(NetLicensingSignatureError, match=message):
            verify_signature(tampered, signing_public_pem())


@needs_extra
def test_comments_and_processing_instructions_inside_the_signature_are_refused():
    for insert in (b"<!-- c -->", b"<?pi x?>"):
        tampered = NLIC.replace(b"</DigestValue>", insert + b"</DigestValue>", 1)
        with pytest.raises(NetLicensingSignatureError, match="Comments and processing instructions"):
            verify_signature(tampered, PUBLIC)


@needs_extra
def test_signature_element_order_and_children_are_checked():
    cases = [
        NLIC.replace(b"<SignedInfo>", b"<Foo/><SignedInfo>", 1),
        NLIC.replace(b"<SignatureValue>", b"<KeyInfo/><SignatureValue>", 1),
    ]
    for tampered in cases:
        with pytest.raises(NetLicensingSignatureError, match="must start with ds:SignedInfo"):
            verify_signature(tampered, PUBLIC)
    with pytest.raises(NetLicensingSignatureError, match="Unexpected element"):
        verify_signature(NLIC.replace(b"</Signature>", b"<Foo/></Signature>", 1), PUBLIC)
    # ds:Object and ds:KeyInfo are allowed and ignored when the key is pinned.
    verify_signature(NLIC.replace(b"</Signature>", b"<KeyInfo/><Object/></Signature>", 1), PUBLIC)


@needs_extra
def test_signature_as_root_is_refused():
    signature = re.search(rb"<Signature>.*</Signature>", NLIC, flags=re.DOTALL)
    assert signature is not None
    lone = signature.group(0).replace(b"<Signature>", f'<Signature xmlns="{DSIG}">'.encode(), 1)
    with pytest.raises(NetLicensingSignatureError, match="direct child"):
        verify_signature(lone, PUBLIC)


@needs_extra
def test_xml_attributes_on_ancestors_are_refused():
    tampered = NLIC.replace(b'ttl="', b'xml:lang="en" ttl="', 1)
    with pytest.raises(NetLicensingSignatureError, match="xml:\\* attributes"):
        verify_signature(tampered, PUBLIC)


# --- adversarial: parser --------------------------------------------------------------------------------


@needs_extra
def test_billion_laughs_is_refused_quickly():
    from tests.test_xml_envelope import BILLION_LAUGHS, XXE

    for document in (BILLION_LAUGHS, XXE):
        started = time.perf_counter()
        with pytest.raises(NetLicensingSignatureError, match="DOCTYPE"):
            verify_signature(document, PUBLIC)
        assert time.perf_counter() - started < 0.5


@needs_extra
@pytest.mark.parametrize("document", [b"", b"<a>", b"<a></b>", "not xml"])
def test_malformed_xml_is_refused(document):
    with pytest.raises(NetLicensingSignatureError, match="Malformed XML"):
        verify_signature(document, PUBLIC)


# --- keys -----------------------------------------------------------------------------------------------


def _certificate(private_key, *, days: int = 1, public_key=None):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import NameOID

    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.now(UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(public_key or private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
        .sign(private_key, hashes.SHA256())
    )


def _key_info(certificate, *, copies: int = 1) -> str:
    from cryptography.hazmat.primitives import serialization

    der = base64.b64encode(certificate.public_bytes(serialization.Encoding.DER)).decode()
    return f"<KeyInfo><X509Data>{f'<X509Certificate>{der}</X509Certificate>' * copies}</X509Data></KeyInfo>"


def _test_private_key():
    from cryptography.hazmat.primitives import serialization

    return serialization.load_pem_private_key(signing_key_pem(), None)


@needs_extra
def test_pem_certificate_is_accepted_as_public_key():
    from cryptography.hazmat.primitives import serialization

    # a certificate for the key that signed NLIC; who signs the certificate does not matter
    java_key = serialization.load_pem_public_key(PUBLIC)
    pem = _certificate(_test_private_key(), public_key=java_key).public_bytes(serialization.Encoding.PEM)
    verify_signature(NLIC, pem)
    verify_signature(NLIC, pem.decode())


@needs_extra
def test_inline_certificate_verifies_and_key_info_must_hold_exactly_one_certificate():
    certificate = _certificate(_test_private_key())
    verify_signature(sign(unsigned_nlic(), key_info=_key_info(certificate)), None, trust_inline_key=True)
    two = _key_info(certificate, copies=2)
    with pytest.raises(NetLicensingSignatureError, match="exactly one ds:X509Certificate"):
        verify_signature(sign(unsigned_nlic(), key_info=two), None, trust_inline_key=True)
    with pytest.raises(NetLicensingSignatureError, match="found 0"):
        verify_signature(
            sign(unsigned_nlic(), key_info="<KeyInfo><KeyName>x</KeyName></KeyInfo>"), None, trust_inline_key=True
        )
    bad = "<KeyInfo><X509Data><X509Certificate>AAAA</X509Certificate></X509Data></KeyInfo>"
    with pytest.raises(NetLicensingSignatureError, match="not a valid certificate"):
        verify_signature(sign(unsigned_nlic(), key_info=bad), None, trust_inline_key=True)


@needs_extra
@pytest.mark.parametrize(
    "key",
    [
        "not a key",
        b"-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n",
        "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n",
        "-----BEGIN CERTIFICATE-----\nAAAA\n",
        "-----BEGIN PUBLIC KEY-----é",
    ],
)
def test_invalid_public_keys_are_refused(key):
    with pytest.raises(NetLicensingSignatureError, match="public_key"):
        verify_signature(NLIC, key)


@needs_extra
def test_weak_or_mismatched_keys_are_refused():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    def pem(key) -> bytes:
        return key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    small = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    with pytest.raises(NetLicensingSignatureError, match="shorter than 2048"):
        verify_signature(NLIC, pem(small))
    with pytest.raises(NetLicensingSignatureError, match="needs an RSA key"):
        verify_signature(NLIC, pem(ec.generate_private_key(ec.SECP256R1())))
    inline_02 = fixture("xml-signed-inline-02.xml")
    with pytest.raises(NetLicensingSignatureError, match="needs an EC key"):
        verify_signature(inline_02, PUBLIC)
    with pytest.raises(NetLicensingSignatureError, match="curve secp256k1 is not supported"):
        verify_signature(inline_02, pem(ec.generate_private_key(ec.SECP256K1())))
    with pytest.raises(NetLicensingSignatureError, match="Signature does not verify"):
        verify_signature(inline_02, pem(ec.generate_private_key(ec.SECP256R1())))
    with pytest.raises(NetLicensingSignatureError, match="wrong length"):
        verify_signature(inline_02, pem(ec.generate_private_key(ec.SECP384R1())))


# --- XPath Filter 2.0 reference (xml-signed-inline-02) ----------------------------------------------------


@needs_extra
def test_tampering_with_the_xpath_selected_content_fails():
    document = fixture("xml-signed-inline-02.xml").replace(b"2011-09-12T08:12:52Z", b"2011-09-12T08:12:53Z", 1)
    with pytest.raises(NetLicensingSignatureError, match="Digest mismatch for reference 1"):
        verify_signature(document, None, trust_inline_key=True)


@needs_extra
@pytest.mark.parametrize(
    ("xpath", "message"),
    [
        ('Filter="subtract">//x', 'Filter="intersect"'),
        ('Filter="intersect">', 'Filter="intersect"'),
        ('Filter="intersect">//*', "exactly one element"),
        ('Filter="intersect">/ns2:netlicensing/*', "exactly one element"),
        ('Filter="intersect">//undefined:x', "Invalid XPath"),
        ('Filter="intersect">//comment()', "Unsupported XPath expression"),
        ('Filter="intersect">count(//*)', "Unsupported XPath expression"),
        ('Filter="intersect">//*[', "Unsupported XPath expression"),
        # EXSLT and XPath functions: no function call can pass the path grammar.
        ('xmlns:str="http://exslt.org/strings" Filter="intersect">//*[@Id=str:padding(3, \'a\')]', "Unsupported XPath"),
        ('Filter="intersect">str:padding(3, "a")', "Unsupported XPath expression"),
        ("Filter=\"intersect\">//*[@Id=concat('a', 'b')]", "Unsupported XPath expression"),
        ("Filter=\"intersect\">//*[contains(@Id, 'a')]", "Unsupported XPath expression"),
    ],
)
def test_xpath_filter2_restrictions(xpath, message):
    transform = (
        f'<Transforms><Transform Algorithm="http://www.w3.org/2002/06/xmldsig-filter2">'
        f'<XPath xmlns="http://www.w3.org/2002/06/xmldsig-filter2" {xpath}</XPath></Transform></Transforms>'
    )
    whole = f'<Transforms><Transform Algorithm="{ENVELOPED}"/></Transforms>'
    document = sign(unsigned_nlic().replace(b"<ns2:infos/>", b"<ns2:infos><!--c--></ns2:infos>"), transforms=whole)
    second = (
        f'<Reference URI="">{transform}<DigestMethod Algorithm="{SHA256}"/><DigestValue>AAAA</DigestValue></Reference>'
    )
    document = document.replace(b"</Reference>", b"</Reference>" + second.encode(), 1)
    # Re-sign so that the structure, not the signature, is what fails.
    signed = _resign(document)
    with pytest.raises(NetLicensingSignatureError, match=message):
        verify_signature(signed, signing_public_pem())


def _resign(document: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from lxml import etree

    from netlicensing.xmldsig import _c14n_subtree

    tree = etree.fromstring(document)
    signed_info = tree.find(f".//{{{DSIG}}}SignedInfo")
    assert signed_info is not None
    raw = _test_private_key().sign(_c14n_subtree(signed_info, with_comments=True), padding.PKCS1v15(), hashes.SHA1())
    return re.sub(
        rb"<SignatureValue>.*</SignatureValue>",
        b"<SignatureValue>" + base64.b64encode(raw) + b"</SignatureValue>",
        document,
        count=1,
    )


@needs_extra
def test_filter2_transform_structure_is_checked():
    base = sign(unsigned_nlic())
    bad = base.replace(
        b"</Reference>",
        b'</Reference><Reference URI=""><Transforms><Transform Algorithm="http://www.w3.org/2002/06/xmldsig-filter2"/>'
        b'</Transforms><DigestMethod Algorithm="http://www.w3.org/2000/09/xmldsig#sha1"/><DigestValue>AAAA</DigestValue>'
        b"</Reference>",
        1,
    )
    with pytest.raises(NetLicensingSignatureError, match="exactly one XPath element"):
        verify_signature(_resign(bad), signing_public_pem())
    only_filter = re.sub(
        rb"<Transform Algorithm=\"http://www.w3.org/2000/09/xmldsig#enveloped-signature\"/>",
        b'<Transform Algorithm="http://www.w3.org/2002/06/xmldsig-filter2">'
        b'<XPath xmlns="http://www.w3.org/2002/06/xmldsig-filter2" Filter="intersect">/*</XPath></Transform>',
        base,
        count=1,
    )
    with pytest.raises(NetLicensingSignatureError, match="No reference covers the whole document"):
        verify_signature(_resign(only_filter), signing_public_pem())


# --- internals ------------------------------------------------------------------------------------------


@needs_extra
def test_enveloped_transform_keeps_the_text_around_the_signature():
    from netlicensing.xmldsig import _enveloped_bytes

    ds = f'xmlns:ds="{DSIG}"'.encode()
    assert _enveloped_bytes(b"<r " + ds + b">a<x/>b<ds:Signature/>c</r>", None) == (
        b'<r xmlns:ds="http://www.w3.org/2000/09/xmldsig#">a<x></x>bc</r>'
    )
    assert _enveloped_bytes(b"<r " + ds + b">a<ds:Signature/>c<!--k-->d</r>", None) == (
        b'<r xmlns:ds="http://www.w3.org/2000/09/xmldsig#">acd</r>'
    )


@needs_extra
def test_lxml_parse_errors_are_signature_errors():
    from netlicensing.xmldsig import _parse_lxml

    with pytest.raises(NetLicensingSignatureError, match="Malformed XML"):
        _parse_lxml(b"<a>", None)


# --- review fixes -----------------------------------------------------------------------------------------

RELATIVE_NS_CASES = [
    pytest.param(
        lambda doc: doc.replace(
            b'xmlns:ns2="http://netlicensing.labs64.com/schema/context"', b'xmlns:ns2="relative/ns"'
        ),
        True,
        id="root",
    ),
    pytest.param(lambda doc: doc.replace(b"<ns2:infos/>", b'<r:x xmlns:r="rel"/>'), True, id="content"),
    pytest.param(lambda doc: doc.replace(b"<SignedInfo>", b'<SignedInfo xmlns:q="rel">'), True, id="signed-info"),
    pytest.param(
        lambda doc: doc.replace(
            b'xmlns:ns2="http://netlicensing.labs64.com/schema/context"', b'xmlns:ns2="relative/ns"'
        ),
        False,
        id="inline",
    ),
]


@needs_extra
@pytest.mark.parametrize(("mutate", "pinned"), RELATIVE_NS_CASES)
def test_relative_namespace_uris_raise_signature_errors(mutate, pinned):
    document = mutate(sign(unsigned_nlic(), key_info=_key_info(_certificate(_test_private_key()))))
    with pytest.raises(NetLicensingSignatureError, match="Cannot canonicalize"):
        verify_signature(document, signing_public_pem() if pinned else None, trust_inline_key=not pinned)


@needs_extra
def test_offline_result_keeps_the_signed_ttl():
    from datetime import UTC, datetime

    result = verify_validation_file(fixture("Isb-DEMO.xml"), PUBLIC)
    assert result.ttl == datetime(2020, 12, 28, 22, 53, 6, 681000, tzinfo=UTC)


def _inline_doc_with_filter2(element_count: int, expression: str) -> bytes:
    """Inline-mode document (attacker-style: own key, own certificate) with a second, XPath reference."""

    filler = b"".join(b"<ns2:x/>" for _ in range(element_count))
    unsigned = unsigned_nlic().replace(b"<ns2:infos/>", b"<ns2:infos>" + filler + b"</ns2:infos>")
    document = sign(unsigned, key_info=_key_info(_certificate(_test_private_key())))
    second = (
        '<Reference URI=""><Transforms><Transform Algorithm="http://www.w3.org/2002/06/xmldsig-filter2">'
        f'<XPath xmlns="http://www.w3.org/2002/06/xmldsig-filter2" Filter="intersect">{expression}</XPath>'
        f'</Transform></Transforms><DigestMethod Algorithm="{SHA256}"/><DigestValue>AAAA</DigestValue></Reference>'
    )
    return _resign(document.replace(b"</Reference>", b"</Reference>" + second.encode(), 1))


@needs_extra
def test_xpath_cost_is_bounded_in_inline_mode(monkeypatch):
    """The reviewer's quadratic expression never reaches the XPath engine; allowed paths are evaluated once."""

    from lxml import etree

    compiled: list[str] = []
    real_xpath = etree.XPath

    def counting_xpath(expression, **kwargs):
        compiled.append(expression)
        return real_xpath(expression, **kwargs)

    monkeypatch.setattr(etree, "XPath", counting_xpath)
    quadratic = "//*[count(//*[count(//*)=count(//*)])=count(//*)][1]"
    with pytest.raises(NetLicensingSignatureError, match="Unsupported XPath expression"):
        verify_signature(_inline_doc_with_filter2(4000, quadratic), None, trust_inline_key=True)
    assert compiled == []
    too_long = "/" + "/".join(["*"] * 17)
    with pytest.raises(NetLicensingSignatureError, match="Unsupported XPath expression"):
        verify_signature(_inline_doc_with_filter2(10, too_long), None, trust_inline_key=True)
    assert compiled == []
    # A grammar-conforming path on 4000 elements: one linear evaluation (the digest then fails: AAAA).
    started = time.perf_counter()
    with pytest.raises(NetLicensingSignatureError, match="Digest mismatch for reference 1"):
        verify_signature(_inline_doc_with_filter2(4000, "//ns2:infos"), None, trust_inline_key=True)
    assert compiled == ["//ns2:infos"]
    assert time.perf_counter() - started < 5  # generous: the evaluation is linear, this only catches blow-ups


@needs_extra
def test_certificate_keys_load_without_touching_the_global_warning_filters():
    import warnings
    from pathlib import Path

    from netlicensing import xmldsig

    before = list(warnings.filters)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        verify_signature(
            fixture("xml-signed-inline-01.xml"), None, trust_inline_key=True
        )  # certificate with a non-positive serial number
        inner = list(warnings.filters)
    assert caught == []
    assert inner[0][0] == "always"  # nothing inside verify_signature replaced the caller's filters
    assert list(warnings.filters) == before
    assert "catch_warnings" not in Path(xmldsig.__file__).read_text(encoding="utf-8")


@needs_extra
@pytest.mark.parametrize(
    "der",
    [
        b"",
        b"\x30",
        b"\x31\x00",
        b"\x30\x85\x00\x00\x00\x00\x01",  # 5-byte length
        b"\x30\x80",  # indefinite length (not DER)
        b"\x30\x05\x02\x01\x01",  # length past the end
        b"\x30\x03\x02\x01\x01",  # tbsCertificate is not a SEQUENCE
        b"\x30\x05\x30\x03\x02\x01\x01",  # too few fields
        b"\x30\x0f\x30\x0d\x02\x01\x01\x30\x00\x30\x00\x30\x00\x30\x00\x02\x00",  # SPKI is not a SEQUENCE
    ],
)
def test_malformed_certificate_der_is_refused(der):
    from netlicensing.xmldsig import _spki_from_certificate

    with pytest.raises(ValueError):
        _spki_from_certificate(der)


@needs_extra
def test_certificate_without_version_field_is_read():
    from cryptography.hazmat.primitives import serialization

    from netlicensing.xmldsig import _spki_from_certificate

    certificate = _certificate(_test_private_key())
    spki = certificate.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    assert _spki_from_certificate(certificate.public_bytes(serialization.Encoding.DER)) == spki
    # The same fields without the optional [0] version: serial, algorithm, issuer, validity, subject, SPKI.
    v1_tbs = b"\x02\x01\x01" + b"\x30\x00" * 4 + spki
    inner = b"\x30" + _der_length(len(v1_tbs)) + v1_tbs
    v1 = b"\x30" + _der_length(len(inner)) + inner
    assert _spki_from_certificate(v1) == spki


def _der_length(length: int) -> bytes:
    if length < 0x80:
        return bytes([length])
    encoded = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(encoded)]) + encoded
