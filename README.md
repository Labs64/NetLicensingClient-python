<a href="https://netlicensing.io"><img src="https://netlicensing.io/img/netlicensing-stage-twitter.jpg" alt="Innovative License Management Solution"></a>

# [Labs64 NetLicensing](https://netlicensing.io) Client (Python)

[![Python Client - CI](https://github.com/Labs64/NetLicensingClient-python/workflows/Python%20Client%20-%20CI/badge.svg)](https://github.com/Labs64/NetLicensingClient-python/actions?query=workflow%3A%22Python+Client+-+CI%22)
[![PyPI](https://img.shields.io/pypi/v/netlicensing-client.svg)](https://pypi.org/project/netlicensing-client/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/netlicensing-client)](https://pypistats.org/packages/netlicensing-client)
[![PyVer](https://img.shields.io/pypi/pyversions/netlicensing-client.svg)](https://pypi.org/project/netlicensing-client)
[![codecov](https://codecov.io/gh/Labs64/NetLicensingClient-python/graph/badge.svg?token=3J0585YLgO)](https://codecov.io/gh/Labs64/NetLicensingClient-python)
<br>
[![Apache License 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://github.com/Labs64/NetLicensingClient-python/blob/master/LICENSE)
[![📖 Documentation](https://img.shields.io/badge/📖%20Documentation-Wiki-AB6543.svg)](https://netlicensing.io/wiki/restful-api)
[![NetLicensing @ LinkedIn](https://img.shields.io/badge/NetLicensing-0077B5.svg?logo=LinkedIn)](https://www.linkedin.com/showcase/netlicensing)

Python client for the [Labs64 NetLicensing](https://netlicensing.io) RESTful API: a synchronous and an
asynchronous client with the same services, typed models, spec-accurate errors and an optional verifier for
signed (XML-DSig) validation responses. Python 3.11+, built on [httpx](https://www.python-httpx.org/) and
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

Without credentials, `python demo/app.py lifecycle` runs a full create / validate / clean-up round trip against the
public `demo:demo` account (see [demo/README.md](demo/README.md)).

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
the deprecated `GET` form of validate; see [docs/spec-coverage.md](docs/spec-coverage.md).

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

Idempotent requests are retried with backoff and `Retry-After`; writes are never retried on a status code. Details:
[docs/errors-and-retries.md](docs/errors-and-retries.md).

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
`http_client=` or `transport=` ([docs/sync-async.md](docs/sync-async.md)).

## Signed validation responses

`client.validate(..., public_key=PEM)` requests XML, verifies the XML-DSig signature against your vendor public key
and parses only the signed content; `verify_validation_file()` does the same offline for a stored response. Always
pin the public key. See [docs/xmldsig.md](docs/xmldsig.md) for what is and is not verified.

## Documentation

- [docs/index.md](docs/index.md): map of all guides
- [docs/sync-async.md](docs/sync-async.md), [docs/errors-and-retries.md](docs/errors-and-retries.md),
  [docs/architecture.md](docs/architecture.md), [docs/xmldsig.md](docs/xmldsig.md),
  [docs/testing.md](docs/testing.md), [docs/spec-coverage.md](docs/spec-coverage.md),
  [docs/mcp-adoption.md](docs/mcp-adoption.md)
- [CHANGELOG.md](CHANGELOG.md), [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md)

## References

- [NetLicensing RESTful API](https://netlicensing.io/wiki/restful-api) (wiki) and the
  [API reference](https://netlicensing.io/NetLicensing-API/)
- [Security / API key identification](https://netlicensing.io/wiki/security),
  [Licensing models](https://netlicensing.io/wiki/licensing-models),
  [Management console](https://ui.netlicensing.io)
- [netlicensing-client on PyPI](https://pypi.org/project/netlicensing-client/)
- Other Labs64 clients: [Java](https://github.com/Labs64/NetLicensingClient-java),
  [JavaScript](https://github.com/Labs64/NetLicensingClient-javascript); the
  [NetLicensing MCP server](https://github.com/Labs64/NetLicensing-MCP)

## How to Contribute

Everyone is welcome to [contribute](CONTRIBUTING.md). Once you are done, send a pull request and check the
[CI status](https://github.com/Labs64/NetLicensingClient-python/actions). For bugs, questions and discussions use
[GitHub Issues](https://github.com/Labs64/NetLicensingClient-python/issues).

## License

Open-source software under the [Apache License Version 2.0](LICENSE).

---

Visit Labs64 NetLicensing at https://netlicensing.io
