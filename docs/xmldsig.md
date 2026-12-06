# XML-DSig verification

NetLicensing signs a validation response when two conditions hold: the response is XML, and the API key
used for the call has a `privateKey` property (`POST /licensee/{number}/validate` in
`tests/fixtures/netlicensing.yaml`). JSON responses always carry `"signature": null`. XML is the API's
default media type; this client asks for JSON everywhere except for a validation call made with
`verify_signature=True` (or with a `public_key`).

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
