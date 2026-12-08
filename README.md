<a href="https://netlicensing.io"><img src="https://netlicensing.io/img/netlicensing-stage-twitter.jpg" alt="Innovative License Management Solution"></a>

# [Labs64 NetLicensing](https://netlicensing.io) Client (Python)

[![Python Client - CI](https://github.com/Labs64/NetLicensingClient-python/workflows/Python%20Client%20-%20CI/badge.svg)](https://github.com/Labs64/NetLicensingClient-python/actions?query=workflow%3A%22Python+Client+-+CI%22)
[![PyPI](https://img.shields.io/pypi/v/netlicensing-client.svg)](https://pypi.org/project/netlicensing-client/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/netlicensing-client)](https://pypistats.org/packages/netlicensing-client)
[![PyVer](https://img.shields.io/pypi/pyversions/netlicensing-client.svg)](https://pypi.org/project/netlicensing-client)
[![codecov](https://codecov.io/gh/Labs64/NetLicensingClient-python/graph/badge.svg?token=3J0585YLgO)](https://codecov.io/gh/Labs64/NetLicensingClient-python)
[![Apache License 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://github.com/Labs64/NetLicensingClient-python/blob/master/LICENSE)
[![📖 Documentation](https://img.shields.io/badge/📖%20Documentation-Wiki-AB6543.svg)](https://netlicensing.io/wiki/restful-api)

Python client for the [Labs64 NetLicensing](https://netlicensing.io) RESTful API: a synchronous and an
asynchronous client with the same services, typed models, spec-accurate errors and an optional verifier for
signed (XML-DSig) validation responses. Python 3.12+, built on [httpx](https://www.python-httpx.org/) and
[Pydantic v2](https://docs.pydantic.dev/).

## Installation

```bash
pip install netlicensing-client
pip install "netlicensing-client[xmldsig]"   # adds signature verification (lxml, cryptography)
```

## Quickstart

Synchronous:

<!-- check -->
```python
from netlicensing import NetLicensingClient

with NetLicensingClient(api_key="YOUR_API_KEY") as client:  # or set NETLICENSING_API_KEY
    result = client.validate("CUSTOMER-1", {"productNumber": "P-1"})
    print("valid:", result.is_valid())
    for product in client.products.iterate({"active": True}):  # walks every page
        print(product.number)
```

Asynchronous (same services, every method is a coroutine):

<!-- check -->
```python
import asyncio

from netlicensing import AsyncNetLicensingClient


async def main() -> None:
    async with AsyncNetLicensingClient(api_key="YOUR_API_KEY") as client:
        result = await client.validate("CUSTOMER-1", {"productNumber": "P-1"})
        print("valid:", result.is_valid())


asyncio.run(main())
```

### Server integrations: one pool, many API keys

Clients are cheap and carry their own credentials, while the connection pool can be shared. A multi-tenant service
(for example an MCP server whose API key changes per request) passes one `httpx.AsyncClient` to short-lived clients;
the pool needs no `base_url` or `auth`, and an injected pool is never closed by the client:

```python
import httpx

from netlicensing import AsyncNetLicensingClient

pool = httpx.AsyncClient(limits=httpx.Limits(max_connections=50))


async def validate(api_key: str, licensee: str) -> bool:
    client = AsyncNetLicensingClient(api_key=api_key, http_client=pool)
    return (await client.validate(licensee, {"productNumber": "P-1"})).is_valid()
```

Errors carry `status_code`, `error_id`, `infos` and `retry_after` (see `netlicensing.exceptions`).

Without credentials, `python demo/app.py lifecycle` runs a full create / validate / clean-up round trip against the
public `demo:demo` account, and `python demo/app.py signed-validate` runs the signed online validation end to end
(key pair, API key, verification); see
[demo/README.md](https://github.com/Labs64/NetLicensingClient-python/blob/master/demo/README.md).

## Features

| Area | Client attribute |
|---|---|
| Products, modules, license templates | `products`, `product_modules`, `license_templates` |
| Licensees and licenses | `licensees` (`validate`, `transfer`), `licenses` |
| Validation | `client.validate(...)`, `validation.validate(...)` (JSON, or XML with signature check) |
| Tokens (Shop, API key) | `tokens` (`create_shop_token`, `create_api_key_token`) |
| Bundles, transactions, payment methods, notifications | `bundles` (`obtain`), `transactions`, `payment_methods`, `notifications` |
| Reference data, pricing table, reports | `utility`, `licensing_models`, `reporting` |

Every list call takes `page`, `items`, `sort_order` and `sort_direction`; `iterate()` walks all pages. Entities are
Pydantic models; vendor-defined custom properties are kept in `model_extra`. Every operation of the
[NetLicensing OpenAPI spec](https://netlicensing.io/NetLicensing-API/v2.x/netlicensing.yaml) is implemented except
the deprecated `GET` form of validate.

## Error handling

<!-- check -->
```python
from netlicensing import NetLicensingClient, NetLicensingNotFoundError, NetLicensingRateLimitError, NetLicensingError

client = NetLicensingClient(api_key="YOUR_API_KEY")
try:
    licensee = client.licensees.get("CUSTOMER-1")
except NetLicensingNotFoundError:  # the API answers 400, not 404, so this is keyed on the error id
    licensee = None
except NetLicensingRateLimitError as error:
    print("retry after", error.retry_after, "seconds")
except NetLicensingError as error:  # network, HTTP, validation and signature errors share this base
    print("failed:", error)
```

Idempotent requests are retried with backoff and `Retry-After`. `POST` and `DELETE` are retried only when the request
was never sent (connection or pool failure), so a write is not repeated. Errors derive from `NetLicensingError`
(`netlicensing.exceptions`).

HTTP errors carry `status_code`, `error_id`, `infos` (all types), `retry_after` and `is_netlicensing_response`
(`False` when a gateway or proxy answered). `retry_after` is a finite number of seconds or `None`. A malformed
`base_url` raises `NetLicensingValidationError`. Their message, `url` and `infos` mask token numbers and credentials.
`payload` and `__cause__` may hold raw data: do not show them to users. For `/token/...` requests the `__cause__` of
network errors is a masked copy, so tracebacks do not contain the number. `httpx` itself logs request URLs at `INFO`
level, including token numbers, and error trackers that capture local variables can record them too.

## Raw requests

`client.request()` returns the JSON envelope unchanged, with the same auth, retries and exceptions as the services.
`await` it on `AsyncNetLicensingClient`. The path is relative to the base URL and already percent-encoded. Only JSON is
supported: a success response with any other body raises `NetLicensingResponseError`, whatever `Accept` header you pass.

<!-- check -->
```python
from netlicensing import NetLicensingClient

client = NetLicensingClient(api_key="YOUR_API_KEY")
response = client.request("GET", "product", params={"filter": "active=true"})
print(response.status_code, response.payload)  # payload is None for an empty body
```

## Configuration

Constructor arguments win over environment variables, which win over the defaults.

| Environment variable | Default |
|---|---|
| `NETLICENSING_API_KEY` or `NETLICENSING_USERNAME` + `NETLICENSING_PASSWORD` | none (Basic auth) |
| `NETLICENSING_BASE_URL` | `https://go.netlicensing.io/core/v2/rest` |
| `NETLICENSING_TIMEOUT`, `NETLICENSING_CONNECT_TIMEOUT` | `30.0`, `10.0` seconds |
| `NETLICENSING_RETRIES`, `NETLICENSING_RETRY_BACKOFF` | `2`, `0.25` seconds |
| `NETLICENSING_MAX_RETRY_AFTER` | `60.0` seconds: a longer `Retry-After` raises instead of sleeping |
| `NETLICENSING_VERIFY` | `true` (TLS verification) |

`NETLICENSING_VENDOR_NUMBER` is read into the config as well. To share a connection pool or add a transport, pass
`http_client=` or `transport=`. An injected `http_client` is never closed, a client's credentials are applied per
request, and cookies stored on the pool are not sent, so tenants can share one pool. Give the shared pool no `auth` or
`Authorization` header of its own: a client without credentials would send it. Redirects are not followed.

Pass either `config=` or configuration keyword arguments (`api_key=`, `base_url=`, ...): both together raise
`NetLicensingValidationError`.

`NetLicensingConfig(...)` constructed directly reads no environment variables; pass it as `config=` when nothing may
come from the environment. An empty `api_key` raises instead of falling back.

## Signed validation responses

NetLicensing can sign validation responses ([how signing works](https://netlicensing.io/wiki/signing-the-response)).
The client verifies the XML-DSig signature locally, so a tampered or forged response is never trusted.

1. Generate an RSA key pair (`openssl genpkey -algorithm RSA -out private.pem -pkeyopt rsa_keygen_bits:2048`
   and `openssl rsa -in private.pem -pubout -out public.pem`).
2. Create the API key that carries the private key, in a secure environment (never on the client):

   ```python
   client.tokens.create_api_key_token(api_key_role="ROLE_APIKEY_LICENSEE", private_key=Path("private.pem").read_text())
   ```

3. Install the extra: `pip install "netlicensing-client[xmldsig]"`.
4. Pass the **public** key to `validate`. The client asks for `application/xml`, verifies the signature and parses
   only the signed content:

<!-- check -->
```python
from pathlib import Path

from netlicensing import NetLicensingClient, NetLicensingSignatureError

public_key = Path("public.pem").read_bytes()

with NetLicensingClient(api_key="...") as client:
    try:
        result = client.validate("my-licensee", product_number="P-1", public_key=public_key)
    except NetLicensingSignatureError:
        ...  # unsigned, tampered or signed with another key: treat as not licensed
```

A stored response can be checked offline with `netlicensing.xmldsig.verify_validation_file(xml, public_key)`;
`AsyncNetLicensingClient.validate` takes the same `public_key=` argument.

What is verified: exactly one enveloped signature (RSA-SHA1 as produced by NetLicensing, RSA-SHA256 or
ECDSA-SHA256) over the whole document, with C14N 1.0 and SHA-1/SHA-256 digests, against the key you pass. DOCTYPE and
entities are refused. Always pin the public key: `trust_inline_key=True` verifies against the key inside the response,
which proves integrity but not origin, and is meant for diagnostics only.

## References

- [NetLicensing RESTful API](https://netlicensing.io/wiki/restful-api) (wiki) and the
  [API reference](https://netlicensing.io/NetLicensing-API/)
- [Security / API key identification](https://netlicensing.io/wiki/security),
  [Licensing models](https://netlicensing.io/wiki/licensing-models),
  [Management console](https://ui.netlicensing.io)

## How to Contribute

Everyone is welcome to [contribute](https://github.com/Labs64/NetLicensingClient-python/blob/master/CONTRIBUTING.md). Once you are done, send a pull request and check the
[CI status](https://github.com/Labs64/NetLicensingClient-python/actions). For bugs, questions and discussions use
[GitHub Issues](https://github.com/Labs64/NetLicensingClient-python/issues).

## License

Open-source software under the [Apache License Version 2.0](https://github.com/Labs64/NetLicensingClient-python/blob/master/LICENSE).

---

Visit Labs64 NetLicensing at https://netlicensing.io
