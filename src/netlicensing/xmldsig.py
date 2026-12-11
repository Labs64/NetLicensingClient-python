"""XML-DSig verification of signed NetLicensing responses.

Needs the optional extra: ``pip install "netlicensing-client[xmldsig]"`` (``lxml`` and ``cryptography``).
:func:`contains_signature` works without it.

The verifier accepts exactly what NetLicensing produces plus the documents of the Java client's tests:

* one ``ds:Signature``, a direct child of the document element, enveloped;
* ``SignedInfo`` canonicalized with C14N 1.0 (with or without comments);
* signature methods RSA-SHA1 (NetLicensing), RSA-SHA256, ECDSA-SHA256; digests SHA-1 and SHA-256;
* references with ``URI=""`` only: at least one with just the enveloped-signature transform (it covers the
  whole document and is the only data :func:`verify_and_parse` returns), others may select one element with
  a single XPath Filter 2.0 ``intersect`` expression;
* the key is the ``public_key`` argument (``ds:KeyInfo`` is then ignored) or, without it, the single
  ``ds:X509Certificate`` in ``ds:KeyInfo``. The certificate is not checked against any trust anchor,
  expiry or revocation: inline mode proves integrity, not origin.

Everything else is refused with :class:`~netlicensing.exceptions.NetLicensingSignatureError`.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import hmac
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from netlicensing._xml import XMLInputError, normalize_input
from netlicensing._xml import parse as _parse_stdlib
from netlicensing.exceptions import NetLicensingSignatureError
from netlicensing.models.entities import ValidationResult
from netlicensing.models.response import XMLNestingError, validation_from_response, xml_to_envelope

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.types import PublicKeyTypes
    from lxml import etree

__all__ = [
    "INSTALL_HINT",
    "PUBLIC_KEY_REQUIRED",
    "contains_signature",
    "require_extra",
    "verify_and_parse",
    "verify_signature",
    "verify_validation_file",
]

PUBLIC_KEY_REQUIRED = (
    "public_key is required for signature verification; pass trust_inline_key=True to verify against the key "
    "embedded in the response (integrity only, not authenticity)"
)
INSTALL_HINT = 'XML signature verification needs the optional extra: pip install "netlicensing-client[xmldsig]"'

DSIG_NS = "http://www.w3.org/2000/09/xmldsig#"
XPATH_FILTER2_NS = "http://www.w3.org/2002/06/xmldsig-filter2"
_XML_NS = "http://www.w3.org/XML/1998/namespace"

C14N_10 = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
C14N_10_WITH_COMMENTS = C14N_10 + "#WithComments"
ENVELOPED_SIGNATURE = DSIG_NS + "enveloped-signature"
XPATH_FILTER2 = XPATH_FILTER2_NS
RSA_SHA1 = DSIG_NS + "rsa-sha1"
RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
ECDSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
SHA1 = DSIG_NS + "sha1"
SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"

#: Canonicalization algorithm -> include comments.
CANONICALIZATION_METHODS: dict[str, bool] = {C14N_10: False, C14N_10_WITH_COMMENTS: True}
#: Signature algorithm -> (key family, hash). SHA-1 is accepted here only because NetLicensing signs with it.
SIGNATURE_METHODS: dict[str, tuple[str, str]] = {
    RSA_SHA1: ("rsa", "sha1"),
    RSA_SHA256: ("rsa", "sha256"),
    ECDSA_SHA256: ("ec", "sha256"),
}
#: Digest algorithm -> hash.
DIGEST_METHODS: dict[str, str] = {SHA1: "sha1", SHA256: "sha256"}
MIN_RSA_KEY_BITS = 2048
ALLOWED_EC_CURVES = frozenset({"secp256r1", "secp384r1", "secp521r1"})

# XPath Filter 2.0 expressions are limited to this grammar: an absolute location path whose first step may
# use the descendant axis ("//") and whose other steps are child steps ("/"), each a name test or "*" with at
# most one [@attr='literal'] predicate. No function call (XPath or EXSLT, e.g. str:padding), no other axis,
# no union. Evaluation is then linear in the document size: one scan for the first step, child steps after it.
_XPATH_NAME = r"(?:[A-Za-z_][\w.-]*:)?[A-Za-z_][\w.-]*"
_XPATH_STEP = rf"(?:\*|{_XPATH_NAME})(?:\[@{_XPATH_NAME}='[^']*'\])?"
_XPATH_PATH = re.compile(rf"//?{_XPATH_STEP}(?:/{_XPATH_STEP})*")
_XPATH_STEPS = re.compile(rf"/{_XPATH_STEP}")
MAX_XPATH_STEPS = 16

_DIGESTS: dict[str, Callable[[bytes], Any]] = {"sha1": hashlib.sha1, "sha256": hashlib.sha256}


def _ds(local: str) -> str:
    return f"{{{DSIG_NS}}}{local}"


def require_extra() -> None:
    """Raise :class:`ImportError` naming the install command unless ``lxml`` and ``cryptography`` import."""

    try:
        import cryptography.hazmat.primitives.asymmetric.ec  # noqa: F401
        import cryptography.x509  # noqa: F401
        import lxml.etree  # noqa: F401
    except ImportError as exc:
        raise ImportError(INSTALL_HINT) from exc


def contains_signature(xml: str | bytes) -> bool:
    """True if the document contains at least one ``ds:Signature`` element (nothing is verified).

    Works without the extra. Malformed XML or XML with a DOCTYPE raises
    :class:`~netlicensing.exceptions.NetLicensingSignatureError`.
    """

    try:
        root = _parse_stdlib(xml)
    except XMLInputError as exc:
        raise NetLicensingSignatureError(f"Cannot read the document: {exc}") from exc
    return next(root.iter(_ds("Signature")), None) is not None


def verify_signature(xml: str | bytes, public_key: str | bytes | None, *, trust_inline_key: bool = False) -> None:
    """Verify the enveloped XML-DSig signature of ``xml``; return ``None`` or raise.

    ``public_key`` is the vendor's PEM public key (``-----BEGIN PUBLIC KEY-----``) or a PEM certificate.

    A ``public_key`` of ``None`` is refused unless ``trust_inline_key=True``.

    .. warning::
       ``trust_inline_key=True`` with no ``public_key`` uses the certificate embedded in ``ds:KeyInfo``. That
       proves integrity only, not authenticity: anyone can sign a forged document with their own key and
       embed its certificate. Use it for diagnostics only; always pass the vendor key for trust decisions.

    Raises :class:`~netlicensing.exceptions.NetLicensingSignatureError` on any failure, and
    :class:`ImportError` if the ``xmldsig`` extra is not installed.
    """

    _verify(xml, public_key, trust_inline_key)


def verify_and_parse(
    xml: str | bytes, public_key: str | bytes | None, *, trust_inline_key: bool = False
) -> dict[str, Any]:
    """Verify ``xml`` like :func:`verify_signature` and return its envelope in the JSON dict shape.

    A ``public_key`` of ``None`` is refused unless ``trust_inline_key=True``, which proves integrity only,
    not authenticity (see :func:`verify_signature`).

    The envelope is built only from the canonical bytes covered by the whole-document reference (the
    document as signed, without the signature), never from the input as received, so content placed
    outside the signed data cannot reach the caller.
    """

    signed = _verify(xml, public_key, trust_inline_key)
    try:
        return xml_to_envelope(signed)
    except XMLNestingError as exc:
        raise _fail(f"Signed content refused: {exc}") from exc


def verify_validation_file(xml: str | bytes, public_key: str | bytes) -> ValidationResult:
    """Offline validation: verify a stored validation response against the vendor public key and parse it.

    ``public_key`` is required: verifying offline against the key inside the file proves nothing. A missing
    key raises :class:`~netlicensing.exceptions.NetLicensingSignatureError`, like the online path.

    The ``ttl`` is not checked, so an expired file is still accepted: compare ``result.ttl`` with the current
    time and validate online again once it has passed.
    """

    if not public_key:
        raise _fail("verify_validation_file needs the vendor public key (PEM)")
    return validation_from_response(verify_and_parse(xml, public_key))


# --- implementation -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Reference:
    whole_document: bool
    digest: str
    digest_value: bytes
    xpath: str | None = None
    namespaces: dict[str, str] = field(default_factory=dict)


def _fail(message: str) -> NetLicensingSignatureError:
    return NetLicensingSignatureError(message)


def _verify(xml: str | bytes, public_key: str | bytes | None, trust_inline_key: bool) -> bytes:
    """Verify and return the canonical bytes of the whole-document reference."""

    if public_key is None and not trust_inline_key:
        raise _fail(PUBLIC_KEY_REQUIRED)
    require_extra()
    key = _load_public_key(public_key) if public_key is not None else None
    try:
        # The stdlib pass refuses DOCTYPEs before lxml sees the document.
        _parse_stdlib(xml)
    except XMLInputError as exc:
        raise _fail(f"Cannot verify: {exc}") from exc
    data, encoding = normalize_input(xml)
    tree = _parse_lxml(data, encoding)
    signature = _the_signature(tree)
    for node in signature.iter():
        if not isinstance(node.tag, str):
            raise _fail("Comments and processing instructions are not allowed inside ds:Signature")
    signed_info_element, signature_value, key_info = _signature_parts(signature)

    method = _algorithm(_child(signed_info_element, 0, "CanonicalizationMethod"))
    if method not in CANONICALIZATION_METHODS:
        raise _fail(f"Unsupported canonicalization method {method!r}")
    signed_info_bytes = _c14n_subtree(signed_info_element, with_comments=CANONICALIZATION_METHODS[method])
    # Everything below reads the SignedInfo re-parsed from the exact bytes that the signature covers.
    signature_method, references = _read_signed_info(_parse_lxml(signed_info_bytes, None).getroot(), method)

    family, hash_name = SIGNATURE_METHODS[signature_method]
    if key is None:
        key = _key_from_key_info(key_info)
    _check_signature_value(key, family, hash_name, _base64(signature_value), signed_info_bytes)

    signed_document: bytes | None = None
    for index, reference in enumerate(references):
        if reference.whole_document:
            signed_document = signed_document or _enveloped_bytes(data, encoding)
            octets = signed_document
        else:
            octets = _xpath_bytes(data, encoding, reference)
        if not hmac.compare_digest(_DIGESTS[reference.digest](octets).digest(), reference.digest_value):
            raise _fail(f"Digest mismatch for reference {index}: the signed content was modified")
    if signed_document is None:  # pragma: no cover - _read_signed_info guarantees a whole-document reference
        raise _fail("No reference covers the whole document")
    return signed_document


def _parser(encoding: str | None) -> etree.XMLParser:
    from lxml import etree

    return etree.XMLParser(
        encoding=encoding,
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_comments=False,
        remove_pis=False,
        collect_ids=False,
    )


def _parse_lxml(data: bytes, encoding: str | None) -> etree._ElementTree:
    from lxml import etree

    try:
        root = etree.fromstring(data, _parser(encoding))
    except etree.XMLSyntaxError as exc:
        raise _fail(f"Malformed XML: {exc}") from exc
    tree = root.getroottree()
    if tree.docinfo.internalDTD is not None or tree.docinfo.doctype:  # pragma: no cover - stdlib pass refuses first
        raise _fail("XML with a DOCTYPE is not accepted")
    return tree


def _the_signature(tree: etree._ElementTree) -> etree._Element:
    root = tree.getroot()
    signatures = list(root.iter(_ds("Signature")))
    if not signatures:
        raise _fail("The document has no ds:Signature element (it is not signed)")
    if len(signatures) != 1:
        raise _fail(f"Expected exactly one ds:Signature element, found {len(signatures)}")
    signature = signatures[0]
    if signature.getparent() is not root:
        raise _fail("ds:Signature must be a direct child of the document element")
    return signature


def _signature_parts(signature: etree._Element) -> tuple[etree._Element, etree._Element, etree._Element | None]:
    children = list(signature)
    if len(children) < 2 or children[0].tag != _ds("SignedInfo") or children[1].tag != _ds("SignatureValue"):
        raise _fail("ds:Signature must start with ds:SignedInfo and ds:SignatureValue")
    rest = children[2:]
    key_info = None
    if rest and rest[0].tag == _ds("KeyInfo"):
        key_info, rest = rest[0], rest[1:]
    for extra in rest:
        if extra.tag != _ds("Object"):
            raise _fail(f"Unexpected element {extra.tag!r} in ds:Signature")
    return children[0], children[1], key_info


def _child(parent: etree._Element, index: int, local: str) -> etree._Element:
    children = list(parent)
    if index >= len(children) or children[index].tag != _ds(local):
        raise _fail(f"Expected ds:{local} at position {index + 1} in {parent.tag!r}")
    return children[index]


def _algorithm(element: etree._Element, *, leaf: bool = True) -> str:
    if leaf and (len(element) or (element.text or "").strip()):
        raise _fail(f"{element.tag!r} must be empty (parameters are not supported)")
    algorithm = element.get("Algorithm")
    if not algorithm:
        raise _fail(f"{element.tag!r} has no Algorithm")
    return algorithm


def _read_signed_info(signed_info: etree._Element, canonicalization: str) -> tuple[str, list[_Reference]]:
    if signed_info.tag != _ds("SignedInfo"):  # pragma: no cover - the bytes come from the SignedInfo element
        raise _fail("ds:SignedInfo expected")
    children = list(signed_info)
    if _algorithm(_child(signed_info, 0, "CanonicalizationMethod")) != canonicalization:  # pragma: no cover
        raise _fail("Canonicalization method changed during canonicalization")
    signature_method = _algorithm(_child(signed_info, 1, "SignatureMethod"))
    if signature_method not in SIGNATURE_METHODS:
        raise _fail(f"Unsupported signature method {signature_method!r}")
    references = [_read_reference(element) for element in children[2:]]
    if not references:
        raise _fail("ds:SignedInfo has no ds:Reference")
    if not any(reference.whole_document for reference in references):
        raise _fail('No reference covers the whole document (URI="" with only the enveloped-signature transform)')
    return signature_method, references


def _read_reference(element: etree._Element) -> _Reference:
    if element.tag != _ds("Reference"):
        raise _fail(f"Unexpected element {element.tag!r} in ds:SignedInfo")
    uri = element.get("URI")
    if uri != "":
        raise _fail(f'Only same-document references with URI="" are supported, got URI={uri!r}')
    children = list(element)
    transforms: list[etree._Element] = []
    if children and children[0].tag == _ds("Transforms"):
        transforms = list(children[0])
        children = children[1:]
    if len(children) != 2 or children[0].tag != _ds("DigestMethod") or children[1].tag != _ds("DigestValue"):
        raise _fail("ds:Reference must contain ds:DigestMethod and ds:DigestValue")
    digest_method = _algorithm(children[0])
    if digest_method not in DIGEST_METHODS:
        raise _fail(f"Unsupported digest method {digest_method!r}")
    digest = DIGEST_METHODS[digest_method]
    digest_value = _base64(children[1])

    for transform in transforms:
        if transform.tag != _ds("Transform"):
            raise _fail(f"Unexpected element {transform.tag!r} in ds:Transforms")
    # A trailing C14N 1.0 transform is the default node-set -> octets conversion anyway; comments are already
    # gone because URI="" excludes them.
    if transforms and transforms[-1].get("Algorithm") in CANONICALIZATION_METHODS:
        _algorithm(transforms[-1])
        transforms = transforms[:-1]
    algorithms = [transform.get("Algorithm") for transform in transforms]
    if algorithms == [ENVELOPED_SIGNATURE]:
        _algorithm(transforms[0])
        return _Reference(whole_document=True, digest=digest, digest_value=digest_value)
    if algorithms == [XPATH_FILTER2]:
        xpath, namespaces = _read_filter2(transforms[0])
        return _Reference(False, digest, digest_value, xpath, namespaces)
    raise _fail(f"Unsupported transforms {algorithms!r}")


def _read_filter2(transform: etree._Element) -> tuple[str, dict[str, str]]:
    children = list(transform)
    if len(children) != 1 or children[0].tag != f"{{{XPATH_FILTER2_NS}}}XPath":
        raise _fail("XPath Filter 2.0 transform must contain exactly one XPath element")
    xpath = children[0]
    if xpath.get("Filter") != "intersect" or len(xpath) or not (xpath.text or "").strip():
        raise _fail('Only a single XPath Filter 2.0 expression with Filter="intersect" is supported')
    expression = (xpath.text or "").strip()
    if not _XPATH_PATH.fullmatch(expression) or len(_XPATH_STEPS.findall(expression)) > MAX_XPATH_STEPS:
        raise _fail(
            f"Unsupported XPath expression {expression!r}: only a location path of at most {MAX_XPATH_STEPS} named "
            "steps with optional [@attribute='literal'] predicates is accepted (no functions, axes or unions)"
        )
    namespaces = {prefix: uri for prefix, uri in xpath.nsmap.items() if prefix}
    return expression, namespaces


def _base64(element: etree._Element) -> bytes:
    if len(element):
        raise _fail(f"{element.tag!r} must contain only base64 text")
    text = "".join((element.text or "").split())
    try:
        value = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _fail(f"{element.tag!r} is not valid base64") from exc
    if not value:
        raise _fail(f"{element.tag!r} is empty")
    return value


def _c14n_subtree(element: etree._Element, *, with_comments: bool) -> bytes:
    """Inclusive C14N 1.0 of ``element`` and its descendants as a document subset.

    lxml mis-renders sub-elements in place (spurious ``xmlns=""`` on grandchildren when a default namespace
    is in scope), so the element is copied into a new document whose root declares every namespace that is
    in scope at the original position, which is what inclusive C14N renders on the apex element.
    """

    from lxml import etree

    for ancestor in element.iterancestors():
        if any(str(name).startswith(f"{{{_XML_NS}}}") for name in ancestor.attrib):
            raise _fail("xml:* attributes on ancestors of signed elements are not supported")
    # lxml-stubs type nsmap keys as str; lxml uses None for the default namespace (valid at runtime).
    apex = etree.Element(element.tag, nsmap=cast("dict[str, str]", element.nsmap))
    for name, value in element.attrib.items():
        apex.set(name, value)
    apex.text = element.text
    for child in element:
        apex.append(copy.deepcopy(child))
    return _canonicalize(apex, with_comments=with_comments)


def _enveloped_bytes(data: bytes, encoding: str | None) -> bytes:
    """URI="" + enveloped-signature + C14N 1.0 without comments, on a fresh parse of the input."""

    tree = _parse_lxml(data, encoding)
    signature = _the_signature(tree)
    parent = signature.getparent()
    assert parent is not None  # _the_signature checked it
    if signature.tail:
        previous = signature.getprevious()
        if previous is not None:
            previous.tail = (previous.tail or "") + signature.tail
        else:
            parent.text = (parent.text or "") + signature.tail
    parent.remove(signature)
    return _canonicalize(tree, with_comments=False)


def _canonicalize(node: etree._Element | etree._ElementTree, *, with_comments: bool) -> bytes:
    """C14N 1.0 of a whole (sub)document; libxml2 refuses some input (e.g. relative namespace URIs)."""

    from lxml import etree

    try:
        return etree.tostring(node, method="c14n", with_comments=with_comments)
    except etree.C14NError as exc:
        raise _fail(f"Cannot canonicalize the document (for example, a relative namespace URI): {exc}") from exc


def _xpath_bytes(data: bytes, encoding: str | None, reference: _Reference) -> bytes:
    from lxml import etree

    tree = _parse_lxml(data, encoding)
    try:
        # regexp=False keeps the EXSLT regular expression functions (and their backtracking) out.
        select = etree.XPath(reference.xpath or "", namespaces=reference.namespaces, regexp=False, smart_strings=False)
        nodes = select(tree)
    except etree.XPathError as exc:
        raise _fail(f"Invalid XPath in reference: {exc}") from exc
    node = nodes[0] if isinstance(nodes, list) and len(nodes) == 1 else None
    if not isinstance(node, etree._Element) or not isinstance(node.tag, str):
        raise _fail("The XPath Filter 2.0 expression must select exactly one element")
    return _c14n_subtree(node, with_comments=False)


def _der_element(data: bytes, offset: int) -> tuple[int, int, int]:
    """Read one DER TLV at ``offset``: ``(tag, content start, end)``. Raises ValueError on malformed input."""

    if offset + 2 > len(data):
        raise ValueError("truncated DER")
    tag, length, position = data[offset], data[offset + 1], offset + 2
    if length & 0x80:
        size = length & 0x7F
        if size == 0 or size > 4 or position + size > len(data):
            raise ValueError("unsupported DER length")
        length = int.from_bytes(data[position : position + size], "big")
        position += size
    end = position + length
    if end > len(data):
        raise ValueError("DER length past the end of the data")
    return tag, position, end


def _spki_from_certificate(der: bytes) -> bytes:
    """Return the SubjectPublicKeyInfo of an X.509 certificate, without parsing anything else.

    Only the key is used (the certificate is never trusted), and walking the DER directly avoids
    cryptography's certificate parser, which warns about legacy certificates (non-positive serial numbers, as
    in the Java fixtures). Silencing that warning would need the process-wide warning filters, which is not
    thread-safe.
    """

    tag, start, end = _der_element(der, 0)
    if tag != 0x30:
        raise ValueError("certificate is not a SEQUENCE")
    tag, offset, tbs_end = _der_element(der, start)
    if tag != 0x30:
        raise ValueError("tbsCertificate is not a SEQUENCE")
    fields: list[tuple[int, int, int]] = []
    while offset < tbs_end and len(fields) < 7:
        tag, _, field_end = _der_element(der, offset)
        fields.append((tag, offset, field_end))
        offset = field_end
    if fields and fields[0][0] == 0xA0:  # explicit [0] version
        fields = fields[1:]
    # serialNumber, signature, issuer, validity, subject, subjectPublicKeyInfo
    if len(fields) < 6 or fields[5][0] != 0x30:
        raise ValueError("certificate has no subjectPublicKeyInfo")
    return der[fields[5][1] : fields[5][2]]


_PEM_CERTIFICATE = re.compile(rb"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", re.DOTALL)


def _load_certificate_key(der_or_pem: bytes, *, pem: bool) -> PublicKeyTypes:
    from cryptography.hazmat.primitives.serialization import load_der_public_key

    der = der_or_pem
    if pem:
        match = _PEM_CERTIFICATE.search(der_or_pem)
        if match is None:
            raise ValueError("no PEM certificate")
        der = base64.b64decode(b"".join(match.group(1).split()), validate=True)
    return load_der_public_key(_spki_from_certificate(der))


def _load_public_key(public_key: str | bytes) -> PublicKeyTypes:
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    if isinstance(public_key, str):
        try:
            pem = public_key.strip().encode("ascii")
        except UnicodeEncodeError as exc:
            raise _fail("public_key must be PEM text") from exc
    elif isinstance(public_key, bytes | bytearray | memoryview):
        pem = bytes(public_key).strip()
    else:
        raise TypeError(f"public_key must be str or bytes, not {type(public_key).__name__}")
    try:
        if b"-----BEGIN CERTIFICATE-----" in pem:
            return _load_certificate_key(pem, pem=True)
        return load_pem_public_key(pem)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise _fail("public_key is not a PEM public key (SubjectPublicKeyInfo) or PEM certificate") from exc


def _key_from_key_info(key_info: etree._Element | None) -> PublicKeyTypes:
    from cryptography.exceptions import UnsupportedAlgorithm

    if key_info is None:
        raise _fail("No public key was given and the signature has no ds:KeyInfo")
    certificates = key_info.findall(f"{_ds('X509Data')}/{_ds('X509Certificate')}")
    if len(certificates) != 1:
        raise _fail(f"Expected exactly one ds:X509Certificate in ds:KeyInfo, found {len(certificates)}")
    try:
        return _load_certificate_key(_base64(certificates[0]), pem=False)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise _fail("ds:X509Certificate is not a valid certificate") from exc


def _check_signature_value(key: PublicKeyTypes, family: str, hash_name: str, value: bytes, signed: bytes) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    algorithm: hashes.HashAlgorithm = hashes.SHA1() if hash_name == "sha1" else hashes.SHA256()
    try:
        if family == "rsa":
            if not isinstance(key, rsa.RSAPublicKey):
                raise _fail("The signature method needs an RSA key")
            if key.key_size < MIN_RSA_KEY_BITS:
                raise _fail(f"RSA keys shorter than {MIN_RSA_KEY_BITS} bits are refused")
            key.verify(value, signed, padding.PKCS1v15(), algorithm)
        else:
            if not isinstance(key, ec.EllipticCurvePublicKey):
                raise _fail("The signature method needs an EC key")
            if key.curve.name not in ALLOWED_EC_CURVES:
                raise _fail(f"EC curve {key.curve.name} is not supported")
            size = (key.curve.key_size + 7) // 8
            if len(value) != 2 * size:
                raise _fail("ECDSA signature value has the wrong length")
            r, s = int.from_bytes(value[:size], "big"), int.from_bytes(value[size:], "big")
            key.verify(encode_dss_signature(r, s), signed, ec.ECDSA(algorithm))
    except InvalidSignature as exc:
        raise _fail("Signature does not verify: wrong key, or ds:SignedInfo was modified") from exc
