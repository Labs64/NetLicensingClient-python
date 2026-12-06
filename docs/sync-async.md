# Synchronous and asynchronous clients

`NetLicensingClient` and `AsyncNetLicensingClient` take the same constructor arguments and expose the same
services (`products`, `licensees`, `licenses`, ...) with the same method names and parameters. A test
(`tests/test_async_parity.py`) enforces that. The only difference: every async method is a coroutine, and
`iterate()` is an async generator. How that works: [architecture.md](architecture.md).

| | Sync | Async |
|---|---|---|
| Class | `NetLicensingClient` | `AsyncNetLicensingClient` |
| Close | `close()` / `with` | `await aclose()` / `async with` |
| Call | `client.products.get("P-1")` | `await client.products.get("P-1")` |
| Iterate | `for p in client.products.iterate(): ...` | `async for p in client.products.iterate(): ...` |
| HTTP | `httpx.Client` | `httpx.AsyncClient` |
| Backoff sleep | `time.sleep` | `asyncio.sleep` |

## Context managers

Use the client as a context manager so the connection pool is closed. The client closes only what it created:

<!-- check -->
```python
import asyncio

from netlicensing import AsyncNetLicensingClient, NetLicensingClient

with NetLicensingClient(api_key="YOUR_API_KEY") as client:
    page = client.products.list(page=0, items=20, sort_order="name", sort_direction="ASC")
    print(len(page), "of", page.total_items)


async def main() -> None:
    async with AsyncNetLicensingClient(api_key="YOUR_API_KEY") as client:
        async for product in client.products.iterate({"active": True}):
            print(product.number)


asyncio.run(main())
```

## Injecting an `http_client`

Pass `http_client=` (an `httpx.Client` or `httpx.AsyncClient`) to share one connection pool between several
library clients, or `transport=` to replace only the transport (tests use `httpx.MockTransport`).

An injected client is used as is and is never closed by the library. The library does **not** configure it: base
URL, authentication, default headers and timeouts come from the `httpx` client you pass, and the library's own
`base_url`, `api_key`, `timeout`, `headers` and `verify` settings are ignored for requests (the retry settings
still apply). Build the pool the way `netlicensing._core.http_client_options` would:

<!-- check -->
```python
import asyncio

import httpx

from netlicensing import AsyncNetLicensingClient

pool = httpx.AsyncClient(
    base_url="https://go.netlicensing.io/core/v2/rest/",  # note the trailing slash
    auth=httpx.BasicAuth("apiKey", "YOUR_API_KEY"),
    headers={"Accept": "application/json"},
    limits=httpx.Limits(max_connections=20),
)


async def main() -> None:
    client = AsyncNetLicensingClient(http_client=pool)
    page = await client.products.list()
    print([product.number for product in page])
    await pool.aclose()  # the pool is yours to close


asyncio.run(main())
```

Because credentials live on the `httpx` client, one injected client serves one API key. A server that picks the
key per request needs one `AsyncNetLicensingClient` (with its own `api_key=`) per tenant or key, or a follow-up in
the library; see [mcp-adoption.md](mcp-adoption.md).

## Concurrency

The async client is safe to share between tasks: each call builds its own request and `httpx.AsyncClient` handles
concurrent requests on its pool. Use `asyncio.gather` for independent reads:

<!-- check -->
```python
import asyncio

from netlicensing import AsyncNetLicensingClient


async def main() -> None:
    async with AsyncNetLicensingClient(api_key="YOUR_API_KEY") as client:
        licensees = await asyncio.gather(*(client.licensees.get(n) for n in ["CUSTOMER-1", "CUSTOMER-2"]))
        print([licensee.number for licensee in licensees])


asyncio.run(main())
```

Limits to keep in mind: the pool size of the `httpx` client bounds real parallelism, and the NetLicensing gateway
throttles writes (see [errors-and-retries.md](errors-and-retries.md)), so do not fan out writes. The sync client
holds one `httpx.Client`, which is thread-safe for requests, but start with one client per thread if you are
unsure. Never call the sync client from inside a running event loop: it blocks the loop; use the async client.
