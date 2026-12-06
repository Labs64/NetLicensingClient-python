# XML-DSig verification

NetLicensing signs a validation response when two conditions hold: the response is XML, and the API key
used for the call has a `privateKey` property (`POST /licensee/{number}/validate` in
`tests/fixtures/netlicensing.yaml`). JSON responses always carry `"signature": null`. XML is the API's
default media type; this client asks for JSON everywhere except for a validation call that verifies the
signature (`public_key=...`).

## Library decision (spike, 2026-12-06)

The spike ran against the fixtures of the Java client (`tests/fixtures/xmldsig/`) and compared every
canonicalized byte string with the output of the JDK's own XML-DSig implementation
(`javax.xml.crypto.dsig`, the engine behind the Java client's validator).

| Candidate | Result |
|---|---|
| `signxml` 5.4.0 (lxml 6.2.1, cryptography 51.0.1), SHA-1 enabled through an explicit `SignatureConfiguration` | **Rejected.** It cannot verify `xml-signed-nlic-01.xml`, the real NetLicensing case: that document has no `KeyInfo`, and `signxml` only verifies against an X.509 certificate or an embedded `KeyValue`, never against a bare public key (`InvalidInput: Expected to find either KeyValue or X509Data`). It also rejects both inline fixtures (expired certificates; no trust anchors), computes a wrong digest for `xml-signed-inline-01.xml` with a pinned certificate (`URI=""` must include the processing instruction before the root element) and does not implement the XPath Filter 2.0 transform of `xml-signed-inline-02.xml`. |
| `cryptography` + `lxml`, verification written here | **Chosen.** All five Java expectations hold, and the canonical bytes of every `SignedInfo` and every reference are identical to the JDK's. |

Versions tested: lxml 6.2.1 / libxml2 2.14.6 with cryptography 51.0.1 (Python 3.11 to 3.15), and the
declared minimums lxml 5.1.0 / libxml2 2.12.3 with cryptography 42.0.0 (Python 3.11).

One trap found in the spike: lxml canonicalizes a *sub-element* wrongly when a default namespace is in
scope. `etree.tostring(element, method="c14n")` emits `xmlns=""` on grandchildren
(`<s xmlns="urn:a"><t><u xmlns="">`), in lxml 5.1 and 6.2 alike, so the canonical `SignedInfo` of the
NetLicensing fixture does not match what the server signed. The verifier therefore never canonicalizes a
sub-element in place: it copies the element into a new document whose root declares every namespace in
scope at the original position, and canonicalizes that document. A regression test pins the bytes.

### SHA-1

NetLicensing signs with RSA-SHA1 and SHA-1 digests, canonicalization C14N 1.0 (`#WithComments` for
`SignedInfo`). The server chooses the algorithm; a client cannot ask for another one. SHA-1 is broken for
collision resistance, so it is accepted **only** in this module and only for these two identifiers:

* `http://www.w3.org/2000/09/xmldsig#rsa-sha1` (signature method)
* `http://www.w3.org/2000/09/xmldsig#sha1` (digest method)

Nothing else in the library uses SHA-1. Forging a NetLicensing signature needs a second preimage (the
attacker does not choose the signed document), which is still impractical for SHA-1.

### Installation

```bash
pip install "netlicensing-client[xmldsig]"
```

The extra installs `lxml>=5.1` and `cryptography>=42`. The base install stays on `httpx` and `pydantic`.
Without the extra, the verifying functions raise `ImportError` with this command in the message; the
XML envelope parser itself uses only the standard library.

Python 3.16 (alpha): `cryptography` needs `cffi`, which does not build there yet, so the extra cannot be
installed. The `dev` extra pulls `[xmldsig]` only below 3.16; on 3.16 the XML-DSig tests skip with that
reason and `scripts/test-all.sh` measures coverage without `xmldsig.py`
(`scripts/coverage-without-xmldsig.toml`).

## What is verified

`verify_signature(xml, public_key=None)` returns `None` or raises `NetLicensingSignatureError`. It checks:

* The document parses, has no DOCTYPE and no entity declarations (refused before expansion, so billion
  laughs and XXE payloads fail fast), and nothing is fetched from the network.
* There is **exactly one** `ds:Signature` element, and it is a direct child of the document element.
* `ds:Signature` holds `ds:SignedInfo`, `ds:SignatureValue`, then optionally `ds:KeyInfo` and `ds:Object`
  elements, and no comments or processing instructions anywhere inside.
* `ds:SignedInfo` uses an allowed canonicalization and signature method (table below) with no parameters
  (`HMACOutputLength`, `InclusiveNamespaces` and the like are refused), and the signature value verifies
  over its canonical bytes. Everything after that is read from those verified bytes, re-parsed.
* Every `ds:Reference` has `URI=""` (no fragments, no external URIs) and an allowed digest; its digest
  matches. At least one reference has exactly the enveloped-signature transform (optionally followed by
  C14N 1.0): it covers the whole document except the signature. Any other reference may only select one
  element with one XPath Filter 2.0 `intersect` expression (the second reference of the Java fixture
  `xml-signed-inline-02.xml`). That expression must be a plain location path: a first step that may use `//`,
  then child steps (16 steps at most), each a name or `*` with at most one `[@attr='literal']` predicate. Function calls
  (XPath or EXSLT such as `str:padding`), other axes and unions are refused, so evaluation stays linear in
  the document size even in inline mode.
* The key: the `public_key` argument when given (`ds:KeyInfo` is then ignored completely), otherwise the
  single `ds:X509Certificate` in `ds:KeyInfo`. RSA keys need at least 2048 bits; EC keys must be on
  P-256, P-384 or P-521; the key type must match the signature method.

| Allowed | Identifiers |
|---|---|
| Canonicalization | `http://www.w3.org/TR/2001/REC-xml-c14n-20010315` and `...#WithComments` |
| Signature | `http://www.w3.org/2000/09/xmldsig#rsa-sha1` (NetLicensing), `http://www.w3.org/2001/04/xmldsig-more#rsa-sha256`, `http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256` |
| Digest | `http://www.w3.org/2000/09/xmldsig#sha1` (NetLicensing), `http://www.w3.org/2001/04/xmlenc#sha256` |
| Transforms | enveloped-signature, C14N 1.0 (last), XPath Filter 2.0 (`intersect`, path grammar above) |

Everything else (HMAC, DSA, MD5, exclusive C14N, XSLT, XPath 1.0 transforms, `#id` references, detached
signatures, several signatures) is refused.

`verify_and_parse(xml, public_key=None)` verifies the same way and returns the response envelope in the
JSON dict shape (`infos.info[]`, `items.item[]`, `ttl`). It is built from the canonical bytes of the
whole-document reference, that is the document exactly as signed, never from the bytes as received: content
added outside the signed data (signature wrapping) or inside comments cannot reach the result.

### What is not verified

* **Inline mode proves integrity, not authenticity.** `verify_signature(xml)` / `verify_and_parse(xml)`
  without `public_key`, and `validate(..., trust_inline_key=True)`, use the key in `ds:KeyInfo`. That only
  shows the document has not changed since someone signed it, and anybody can sign a forged response with
  their own key and embed its certificate (a test does exactly that). The certificate is not checked
  against a trust anchor, its validity dates or revocation (the Java client behaves the same). Inline mode
  exists for diagnostics and Java parity only; never base a licensing decision on it. Always pass the
  vendor public key in production.
* Freshness: the signature never expires, so a signed response or offline file can be replayed. The
  response's `ttl` attribute (validity timestamp, `xsd:dateTime`; `Netlicensing.ttl` in the spec) is part of
  the signed content and comes back as `ValidationResult.ttl`, typed `int | datetime | str | None`: an aware
  `datetime` for a timestamp, an `int` for a numeric string, the raw `str` for anything else, `None` when
  absent. Reject stale results yourself and check the type first, so the comparison cannot raise
  (`<!-- check -->` below runs it):

  <!-- check -->
  ```python
  from datetime import UTC, datetime

  from netlicensing import ValidationResult


  def is_fresh(result: ValidationResult, now: datetime | None = None) -> bool:
      """Only a timestamp in the future counts as fresh; int, str and None are not a verifiable deadline."""
      ttl = result.ttl
      return isinstance(ttl, datetime) and ttl > (now or datetime.now(UTC))


  assert not is_fresh(ValidationResult(ttl=None))
  assert not is_fresh(ValidationResult(ttl=1440))
  assert not is_fresh(ValidationResult(ttl="soon"))
  assert is_fresh(ValidationResult(ttl=datetime(2999, 1, 1, tzinfo=UTC)))
  ```

  The Java demo file `Isb-DEMO.xml` expired on 2020-12-28, which is why the examples below do not check it.
* `contains_signature(xml)` only reports whether a `ds:Signature` element exists. It verifies nothing.

## Keys

NetLicensing signs validation responses of an API key that has a `privateKey` property: create the API key
token (`POST /token`, `tokenType=APIKEY`) with the `privateKey` form field, which the spec describes as the
private key "on one line, without spaces". With this client that is
`client.tokens.create_api_key_token(privateKey=...)`. Generate the pair yourself, for example:

```bash
openssl genpkey -algorithm RSA -out rsa_private.pem -pkeyopt rsa_keygen_bits:2048
openssl rsa -in rsa_private.pem -pubout -out rsa_public.pem
```

Keep the private key out of your application. Ship the public key (`-----BEGIN PUBLIC KEY-----`, PEM
SubjectPublicKeyInfo; a PEM certificate also works) with the application and protect it from replacement:
whoever can swap the public key can forge validation results.

## Examples

The examples below are executed by `tests/test_xmldsig_docs.py` (a mock transport returns the signed
fixture `tests/fixtures/xmldsig/Isb-DEMO.xml`).

### Online verification options

`licensees.validate`, `validation.validate` and `client.validate` (sync and async) take three keyword-only
options:

| Arguments | Behaviour |
|---|---|
| none | JSON request, no verification (unchanged). |
| `public_key=PEM` (with or without `verify_signature=True`) | This one call requests `Accept: application/xml`, the response must carry a valid signature by that key, and the result is parsed from the signed content only. `ds:KeyInfo` is ignored, even with `trust_inline_key=True`. |
| `verify_signature=True` without `public_key` | **Fails closed**: `NetLicensingSignatureError("public_key is required for signature verification; ...")` before any request is sent. |
| `trust_inline_key=True` without `public_key` | Verifies against the certificate embedded in the response. Integrity only, not authenticity: diagnostics and Java parity, never production trust. |

Online, synchronous; every other call of the client stays JSON:

```python
from pathlib import Path

from netlicensing import NetLicensingClient, NetLicensingSignatureError

public_key = Path("rsa_public.pem").read_text()

with NetLicensingClient(api_key="YOUR_API_KEY") as client:
    try:
        result = client.validate("CUSTOMER-1", {"productNumber": "P-1"}, public_key=public_key)
    except NetLicensingSignatureError as error:
        print("rejected:", error)
    else:
        print("valid:", result.is_valid())
```

Online, asynchronous (same parameters on `licensees.validate` and `validation.validate`):

```python
import asyncio
from pathlib import Path

from netlicensing import AsyncNetLicensingClient


async def main() -> None:
    public_key = Path("rsa_public.pem").read_text()
    async with AsyncNetLicensingClient(api_key="YOUR_API_KEY") as client:
        result = await client.licensees.validate("CUSTOMER-1", verify_signature=True, public_key=public_key)
        print("valid:", result.is_valid())


asyncio.run(main())
```

Offline, from a stored validation response (the equivalent of the Java client's `validateOffline`). The
public key is required here:

```python
from pathlib import Path

from netlicensing import NetLicensingSignatureError, verify_validation_file

validation_file = Path("Isb-DEMO.xml").read_bytes()
try:
    result = verify_validation_file(validation_file, Path("rsa_public.pem").read_bytes())
except NetLicensingSignatureError as error:
    print("rejected:", error)
else:
    print("valid:", result.is_valid(), result.validations[0].product_module_number)
```

Errors:

* `NetLicensingSignatureError`: no signature, several signatures, wrong key, modified content, refused
  algorithm or structure, malformed XML, DOCTYPE, and `verify_signature=True` without `public_key` (raised
  before the request).
* `ImportError` naming `pip install "netlicensing-client[xmldsig]"`: the extra is missing (raised before
  any request is sent).
* An XML error response (`infos` with `type="error"`) raises the usual typed errors
  (`NetLicensingNotFoundError`, `NetLicensingAuthError`, ...), signed or not. Errors are not
  signature-checked: they never grant anything.
