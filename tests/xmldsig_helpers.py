"""Shared helpers for the XML-DSig tests: fixtures and a minimal enveloped signer (test key only)."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "xmldsig"
DSIG = "http://www.w3.org/2000/09/xmldsig#"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
C14N_WC = C14N + "#WithComments"
RSA_SHA1 = DSIG + "rsa-sha1"
RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
SHA1 = DSIG + "sha1"
SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"
ENVELOPED = DSIG + "enveloped-signature"

HAVE_EXTRA = all(importlib.util.find_spec(name) is not None for name in ("lxml", "cryptography"))
needs_extra = pytest.mark.skipif(
    not HAVE_EXTRA,
    reason=(
        "netlicensing-client[xmldsig] is not installed"
        + (
            " (cryptography needs cffi, which does not build on Python 3.16 alphas)"
            if sys.version_info >= (3, 16)
            else ""
        )
    ),
)


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def unsigned_nlic() -> bytes:
    """``xml-signed-nlic-01.xml`` with its Signature element removed."""

    return re.sub(rb"<Signature>.*</Signature>", b"", fixture("xml-signed-nlic-01.xml"), flags=re.DOTALL)


def sign(
    unsigned: bytes,
    *,
    private_key_pem: bytes | None = None,
    signature_method: str = RSA_SHA1,
    digest_method: str = SHA1,
    canonicalization: str = C14N_WC,
    transforms: str | None = None,
    uri: str = "",
    key_info: str = "",
    extra_signed_info: str = "",
    signature_value: str | None = None,
) -> bytes:
    """Sign ``unsigned`` (a document whose root start tag is the first tag) with an enveloped signature."""

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from lxml import etree

    from netlicensing.xmldsig import _c14n_subtree

    document = etree.fromstring(unsigned).getroottree()
    algorithm = hashlib.sha1 if digest_method == SHA1 else hashlib.sha256
    digest = algorithm(etree.tostring(document, method="c14n", with_comments=False)).digest()
    if transforms is None:
        transforms = f'<Transforms><Transform Algorithm="{ENVELOPED}"/></Transforms>'
    signed_info = (
        f'<SignedInfo><CanonicalizationMethod Algorithm="{canonicalization}"/>'
        f'<SignatureMethod Algorithm="{signature_method}"/>'
        f'<Reference URI="{uri}">{transforms}<DigestMethod Algorithm="{digest_method}"/>'
        f"<DigestValue>{base64.b64encode(digest).decode()}</DigestValue></Reference>{extra_signed_info}</SignedInfo>"
    )
    signature = f'<Signature xmlns="{DSIG}">{signed_info}<SignatureValue>@@SIG@@</SignatureValue>{key_info}</Signature>'
    match = re.search(rb"<[A-Za-z][^>]*>", unsigned.split(b"?>", 1)[-1] if unsigned.startswith(b"<?") else unsigned)
    assert match is not None
    start_tag = match.group(0)
    document_bytes = unsigned.replace(start_tag, start_tag + signature.encode(), 1)
    if signature_value is None:
        tree = etree.fromstring(document_bytes)
        signed_info_element = tree.find(f".//{{{DSIG}}}SignedInfo")
        assert signed_info_element is not None
        signed_bytes = _c14n_subtree(signed_info_element, with_comments=canonicalization.endswith("#WithComments"))
        key = serialization.load_pem_private_key(private_key_pem or fixture("rsa_private.pem"), None)
        hash_algorithm = hashes.SHA1() if signature_method == RSA_SHA1 else hashes.SHA256()
        raw = key.sign(signed_bytes, padding.PKCS1v15(), hash_algorithm)
        signature_value = base64.b64encode(raw).decode()
    return document_bytes.replace(b"@@SIG@@", signature_value.encode(), 1)
