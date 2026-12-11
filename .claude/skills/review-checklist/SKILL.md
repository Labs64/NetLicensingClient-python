---
name: review-checklist
description: Use when reviewing a change to the NetLicensing Python client (NetLicensingClient-python) - lists its risk areas, compatibility promises and recurring defects to check in every review.
---

# Review checklist: NetLicensing Python client

The source of truth for the API is the OpenAPI spec:
https://netlicensing.io/NetLicensing-API/v2.x/netlicensing.yaml. Check names, paths, enum values and error ids
against it.

## Security model

- Credentials come from one place: explicit arguments, or else the environment, never a mix. An API key and a
  username or password together are refused. The library never falls back to `demo:demo`.
- NetLicensing signs only XML validation responses, and only for an API key with a `privateKey`. Signed validation
  with a username and password is refused before sending.
- Signature verification fails closed: a public key is required unless the caller sets `trust_inline_key=True`.
- Only the signed bytes are parsed into the result. XML with a DOCTYPE is refused.
- `ttl` is not enforced; documentation that mentions offline validation says so.
- Writes are never retried once sent. Secrets stay out of `repr()` and exception messages.
- Never commit private keys or real API keys.

## Compatibility

- Python 3.12 or newer. The sync and async clients offer the same methods (`_prepare_*` is written once).
- Any change a caller can observe goes into the release notes under "Behaviour change".

## Release

- By hand on `master`, with the version as input; the tag is the version (hatch-vcs).
- Renaming `netlicensing-publish-pypi.yml` breaks publishing until PyPI's Trusted Publisher is changed too.
