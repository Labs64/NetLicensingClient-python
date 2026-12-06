# Security Policy

NetLicensing holds API keys and license data, so security reports are taken seriously.

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report privately through GitHub:
[Report a vulnerability](https://github.com/Labs64/NetLicensingClient-python/security/advisories/new).

If you cannot use GitHub, contact Labs64 through [netlicensing.io](https://netlicensing.io).

Please include what you found, which version is affected, how to reproduce it, and what an
attacker could do with it. We aim to acknowledge reports within three business days and to keep
you updated until a fix ships.

## Supported versions

Only the latest 1.x release receives security fixes. Python 3.12 or newer is required.

## What the library does to protect you

- No implicit demo credentials. Unlike the demo apps, the library never falls back to
  `demo:demo`; without an API key or username/password it sends unauthenticated requests.
- TLS verification is on by default (`verify=True`, `NETLICENSING_VERIFY`); disabling it is an
  explicit choice.
- API keys and passwords are excluded from `NetLicensingConfig.__repr__`.
- Entity numbers are percent-encoded as a single path segment, so a value such as `../token` or
  `A/B?x=1` cannot change the request target.
- Status-code retries apply only to idempotent methods; a write cannot be duplicated by a retry.
  A `Retry-After` longer than the configured cap raises instead of sleeping silently.
- XML-DSig verification refuses DOCTYPEs, entity declarations and network access; it verifies the
  enveloped signature before parsing the validation result and fails closed on missing, tampered or
  wrongly signed input. Inline-key verification (`trust_inline_key=True`) proves integrity only,
  not authenticity, and is documented as diagnostic/Java-parity use.
- HTTP errors expose `payload` (the server body) and `url`; both can contain customer data or a
  token number. Do not log them verbatim in a service that handles untrusted users.

## Hardening tips

- Use the least powerful API key role that does the job (`ROLE_APIKEY_LICENSEE`,
  `ROLE_APIKEY_ANALYTICS`, `ROLE_APIKEY_OPERATION`, `ROLE_APIKEY_MAINTENANCE` or
  `ROLE_APIKEY_ADMIN`).
- Keep API keys and the XML-DSig private key out of source control and logs.
- For signed validation, pin the vendor public key and check `ValidationResult.ttl` for freshness;
  see [docs/xmldsig.md](docs/xmldsig.md).
- Redact secrets before returning API responses to another user or model (the MCP server does this
  in its own layer; see [docs/mcp-adoption.md](docs/mcp-adoption.md)).
