# Architecture

The library has one synchronous client (`NetLicensingClient`) and one asynchronous client
(`AsyncNetLicensingClient`). They share everything except the line that performs I/O.

```
                 NetLicensingClient                    AsyncNetLicensingClient
                 client.products.get("P-1")            await client.products.get("P-1")
                          |                                       |
 public method   ProductService.get  (sync_method)     AsyncProductService.get  (async_method)
                          \                                     /
 shared, no I/O            ProductCalls._prepare_get("P-1") -> Call[Product]
                           = RequestSpec(GET product/P-1) + parse(payload) -> Product
                          /                                     \
 executor        client._execute(call)                 await client._execute(call)
                 _send: httpx.Client.request           _send: await httpx.AsyncClient.request
                        time.sleep                            await asyncio.sleep
                          \                                     /
 shared core      _core: build_request, check_response, RetryPolicy, next_action
```

## Shared core (`netlicensing/_core.py`)

Pure functions and frozen dataclasses, no network and no sleeping:

| Name | Role |
|---|---|
| `RequestSpec`, `build_request()` | Method, path, params, form data, per-call headers, expected status, `retry` flag, `raw_body` flag (the parser gets the response bytes, used to verify XML signatures). `None` values are dropped; form bodies get `Content-Type: application/x-www-form-urlencoded`. |
| `http_client_options()` | `base_url`, default headers, Basic auth, timeouts, `verify` for `httpx.Client` / `httpx.AsyncClient`. |
| `check_response()` | Parses the payload (JSON, or a NetLicensing XML envelope converted to the same dict shape) and raises the typed error (`NotFound`, `Auth`, `PaymentRequired`, `RateLimit`, `HTTPError`). |
| `RetryPolicy`, `next_action()` | Whether to retry, how long to wait (`Retry-After` or bounded exponential backoff), or which error to raise. |
| `Call[T]`, `make_call()` | One API operation: a `RequestSpec` plus `parse: Callable[[Any], T]`. |

Each client's `_send(spec)` is a short loop: send, ask `next_action`, then sleep, raise or return
`check_response(...)`. That loop is the only code written twice, because one version calls
`httpx.Client.request` and `time.sleep` and the other awaits `httpx.AsyncClient.request` and
`asyncio.sleep`.

Backoff is bounded: the exponent is capped at 30 and the delay at `max(max_retry_after, backoff)`, so
any attempt number gives a finite wait.

## The `Call` mechanism

Every operation is written once, as a method on a shared `*Calls` class
(`netlicensing/services/<resource>.py`):

```python
class ProductCalls(ResourceCalls[Product]):
    def _prepare_resolve_discount(
        self, /, product_number: str, promo_code: str, *, cart_total: Decimal | str | None = None
    ) -> Call[LicenseTemplate]:
        """Resolve a promo code to its discount license template."""
        ...
        return make_call(_license_template, "POST", self._item_path(...), data=data)
```

Each flavor exposes it with one line:

```python
class ProductService(ProductCalls, ResourceService[Product]):            # services/product.py
    resolve_discount = sync_method(ProductCalls._prepare_resolve_discount)

class AsyncProductService(ProductCalls, AsyncResourceService[Product]):  # aio/services/product.py
    resolve_discount = async_method(ProductCalls._prepare_resolve_discount)
```

`sync_method` and `async_method` (`netlicensing/services/_dispatch.py`) return functions typed with
`ParamSpec`, so mypy and IDEs see the full parameter list of `_prepare_resolve_discount` and the return
type `LicenseTemplate` (a coroutine of it for the async flavor). At runtime the generated function:

* looks up `_prepare_<name>` on the instance (an override in a subclass applies to both flavors),
* runs the returned `Call` with `self.client._execute(call)` or `await self.client._execute(call)`,
* carries the prepare method's docstring, an `inspect.Signature` with `-> T` instead of `-> Call[T]`,
  and a `__qualname__` such as `ProductService.resolve_discount` (set by `ServiceCalls.__init_subclass__`).

Rules enforced at import time: a prepare method is named `_prepare_<public name>`, is annotated
`-> Call[...]` (all modules use `from __future__ import annotations`), and the generated method is bound
under `<public name>`. `self` is positional-only (`self, /`) because `Concatenate` requires it.

### Why this design

| Option | Verdict |
|---|---|
| Hand-written sync and async wrappers that forward every argument to `_prepare_*` | Three copies of each signature (up to 20 keyword arguments for licenses and templates). A forgotten optional argument is silently dropped and neither mypy nor a signature test catches it. |
| Code generation (`unasync`) | A build step and generated files to keep in sync; the whole service layer would be duplicated in the wheel. |
| Async-only core with sync wrappers (`asyncio.run`) | Breaks callers that already run an event loop and adds overhead to every sync call. |
| Sync-only core run in a thread pool for async | Not real async I/O; threads per request in the MCP server. |
| **Pure `Call` + generated thin wrappers (chosen)** | One signature and one body per operation, fully typed under mypy strict without `type: ignore`, no I/O in the shared layer, and the result is easy to test without a transport. |

The parity test (`tests/test_async_parity.py`) checks that every public sync method has an async twin
with identical parameter names, kinds, defaults and annotations (return types compared after unwrapping
coroutines and `Iterator`/`AsyncIterator`), with no extra methods on either side, for every service and
for the client shortcuts.

### Pagination

`iterate()` is a generator in `ResourceService` and an async generator in `AsyncResourceService`. Both
build each page with `ResourceCalls._prepare_page(...)` and advance with the pure `next_page(page, result)`,
which stops on an empty page or when `has_next` is false.

## Adding an endpoint

1. Add `_prepare_<name>(self, /, ...) -> Call[T]` to the shared `*Calls` class of the resource. Build the
   request with `make_call(parse, method, path, params=..., data=..., headers=..., expected_status=...,
   retry=...)`. Use `self._item_path(number, "suffix")` so path segments are percent-encoded. Raise
   `ValueError`/`NotImplementedError` here for invalid input: it happens before any request.
2. Add `<name> = sync_method(XCalls._prepare_<name>)` to the sync service and
   `<name> = async_method(XCalls._prepare_<name>)` to the async service.
3. Test the sync method in `tests/test_services.py` and add a row to `CASES` in
   `tests/test_async_client.py` (`test_table_covers_every_async_service_method` fails until you do).
   `tests/test_async_parity.py` fails if one flavor is missing.

A new service follows the same pattern: `XCalls(ResourceCalls[Model])` (or `ServiceCalls` for
non-CRUD endpoints), `XService(XCalls, ResourceService[Model])` (or `SyncService`) exported from
`netlicensing.services`, `AsyncXService(XCalls, AsyncResourceService[Model])` (or `AsyncService`) exported
from `netlicensing.aio.services`, and one attribute in each client's `_install_services()`.

Subclasses written against the pre-1.0 API keep working: `ResourceService._create_resource()` and
`_update_resource()` still exist and execute `_prepare_create_resource()` / `_prepare_update_resource()`.

## Usage

The examples below are executed by `tests/test_docs_examples.py` against a mock transport.

Synchronous:

```python
from netlicensing import NetLicensingClient

with NetLicensingClient(api_key="YOUR_API_KEY") as client:
    result = client.validate("CUSTOMER-1", {"productNumber": "P-1"})
    print("valid:", result.is_valid())
    for product in client.products.iterate({"active": True}):
        print(product.number)
```

Asynchronous:

```python
import asyncio

from netlicensing import AsyncNetLicensingClient


async def main() -> None:
    async with AsyncNetLicensingClient(api_key="YOUR_API_KEY") as client:
        result = await client.validate("CUSTOMER-1", {"productNumber": "P-1"})
        print("valid:", result.is_valid())
        async for product in client.products.iterate({"active": True}):
            print(product.number)
        licensees = await asyncio.gather(*(client.licensees.get(n) for n in ["CUSTOMER-1", "CUSTOMER-2"]))
        print([licensee.number for licensee in licensees])


asyncio.run(main())
```

### Sharing one `httpx.AsyncClient`

A server (for example the NetLicensing MCP server) can keep one connection pool and create cheap
`AsyncNetLicensingClient` instances on top of it. An injected client is used as is and is never closed by
`aclose()`, so it must carry the base URL and credentials itself:

```python
import httpx

from netlicensing import AsyncNetLicensingClient

pool = httpx.AsyncClient(
    base_url="https://go.netlicensing.io/core/v2/rest/",
    auth=httpx.BasicAuth("apiKey", "YOUR_API_KEY"),
    headers={"Accept": "application/json"},
    limits=httpx.Limits(max_connections=20),
)


async def product_names() -> list[str]:
    client = AsyncNetLicensingClient(http_client=pool)
    page = await client.products.list()
    return [product.name or "" for product in page]
```
