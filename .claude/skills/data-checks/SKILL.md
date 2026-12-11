---
name: data-checks
description: Use when a question about the NetLicensing Python client needs real API behaviour or data - how to query the NetLicensing API and the public demo account safely.
---

# Data checks: NetLicensing API

## Environments

- Production API: `https://go.netlicensing.io/core/v2/rest`. It is the only environment.
- The public demo account (username `demo`, password `demo`) is shared by everyone, including other clients' CI.
  Vendor accounts need the vendor's own credentials: ask the user to run the query, never to paste credentials
  into the chat.
- The schema is the OpenAPI spec: https://netlicensing.io/NetLicensing-API/v2.x/netlicensing.yaml.

## Rules

- Reads (GET) are free to run. Use `-H 'Accept: application/json'`; only XML responses are signed.
- Writes only with numbers you generate, and delete them in the same session. Never delete or change an entity you
  did not create. Transactions cannot be deleted.
- Do not change the fixtures `DEMO-PKJFLJW26` (product) and `G36QQNFV-DEMO` (product module).
- The gateway throttles writes: after a few runs they fail with an HTML 403. Wait ten minutes.

## Pitfalls

- A missing entity answers 400 (`NotFoundException`), not 404.
- Lists return at most 100 items.

## Reporting a result

Say what the query showed, that it holds for the demo account at query time, and name the request.
