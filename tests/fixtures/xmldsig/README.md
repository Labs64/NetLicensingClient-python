# XML-DSig test fixtures

These files come from the NetLicensing Java client (https://github.com/Labs64/NetLicensingClient-java,
commit `06677f7`), licensed under the Apache License 2.0, like this project:

| File | Origin in NetLicensingClient-java |
|---|---|
| `xml-not-signed.xml`, `xml-signed-inline-01.xml`, `xml-signed-inline-02.xml` | `NetLicensingClient/src/test/resources/xmldsig/` (the first three originally from ph-xmldsig by Philip Helger, Apache-2.0, see the header of `xml-not-signed.xml`) |
| `xml-signed-nlic-01.xml`, `xml-signed-nlic-02-mismatch.xml`, `rsa_public.pem`, `rsa_public_wrong.pem`, `rsa_private.pem` | `NetLicensingClient/src/test/resources/xmldsig/` |
| `Isb-DEMO.xml` | `NetLicensingClient-demo/src/main/resources/` (byte-identical to `xml-signed-nlic-01.xml`; the demo's PEM files are identical to the ones here) |

The files are unchanged. `rsa_private.pem` is a published test key: the tests use it only to sign
modified documents for the adversarial cases. Never use it for anything else.

Expected results, as asserted by the Java `XMLDSigValidatorCustomTest`:

| Document | Key | Result |
|---|---|---|
| `xml-not-signed.xml` | any | no signature; verification fails |
| `xml-signed-inline-01.xml` (RSA-SHA1, C14N 1.0) | certificate in `KeyInfo` | valid |
| `xml-signed-inline-02.xml` (ECDSA-SHA256, two references) | certificate in `KeyInfo` | valid |
| `xml-signed-nlic-01.xml` (RSA-SHA1, C14N 1.0 WithComments, no `KeyInfo`) | `rsa_public.pem` | valid |
| `xml-signed-nlic-01.xml` | `rsa_public_wrong.pem` | invalid |
| `xml-signed-nlic-02-mismatch.xml` (content changed after signing) | `rsa_public.pem` | invalid |
