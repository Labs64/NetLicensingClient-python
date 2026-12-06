# Errors and retries

## Exception tree

```
NetLicensingError
├── NetLicensingNetworkError              DNS, connection refused, ...
│   └── NetLicensingTimeoutError          httpx timeout
├── NetLicensingHTTPError                 non-success status, or ERROR infos inside a 2xx envelope
│   ├── NetLicensingAuthError             401, and 403 with a NetLicensing body
│   ├── NetLicensingNotFoundError         first ERROR info id is NotFoundException (any status)
│   ├── NetLicensingPaymentRequiredError  402
│   └── NetLicensingRateLimitError        429; .retry_after in seconds (or None)
├── NetLicensingValidationError           client-side: bad argument, unparsable response, no item of the expected type
└── NetLicensingSignatureError            XML-DSig missing, malformed or not verifying (see xmldsig.md)
```

`NetLicensingHTTPError` carries `status_code`, `payload` (parsed body or text), `method`, `url`, `request_id`
(`X-Request-Id` or `X-Correlation-Id`), `error_id` (id of the first ERROR info) and `infos`
(`[{"id", "value"}]` for every ERROR info).

<!-- check -->
```python
from netlicensing import (
    NetLicensingAuthError,
    NetLicensingClient,
    NetLicensingError,
    NetLicensingHTTPError,
    NetLicensingNotFoundError,
    NetLicensingRateLimitError,
)

client = NetLicensingClient(api_key="YOUR_API_KEY")
try:
    client.licensees.get("CUSTOMER-1")
except NetLicensingNotFoundError as error:
    print("no such licensee:", error.error_id)
except NetLicensingAuthError:
    print("check the API key and its role")
except NetLicensingRateLimitError as error:
    print("throttled, retry after", error.retry_after)
except NetLicensingHTTPError as error:
    print(error.status_code, error.error_id, error.request_id, error.infos)
except NetLicensingError as error:
    print("other client error:", error)
```

## Not found is keyed on the error id

The API answers a missing entity with **HTTP 400** and an ERROR info whose `id` is `NotFoundException`, not with
404 (spec: `netlicensing.yaml`, "400 ... also returned if the entity is not found"). The client therefore raises
`NetLicensingNotFoundError` when the first ERROR info has that id, whatever the status. A plain 404 means an unknown
endpoint and is a generic `NetLicensingHTTPError`.

## Status mapping

| Situation | Exception |
|---|---|
| 2xx with an ERROR info in the envelope | mapped like the status table below, by `error_id` first |
| 401 | `NetLicensingAuthError` |
| 403 with a JSON/XML envelope or an empty body | `NetLicensingAuthError` |
| 403 whose body is not a NetLicensing envelope (HTML, text) | `NetLicensingHTTPError` (gateway case, below) |
| 402 | `NetLicensingPaymentRequiredError` |
| 429 | `NetLicensingRateLimitError` (`retry_after` from the `Retry-After` header: seconds or an HTTP date) |
| other non-success | `NetLicensingHTTPError` |
| JSON content type but invalid body | non-2xx: `NetLicensingHTTPError` with the text as payload; 2xx: `NetLicensingValidationError("invalid JSON in response")` |
| timeout / connection failure after the retries | `NetLicensingTimeoutError` / `NetLicensingNetworkError` (`__cause__` is the httpx error) |

### The 403 gateway case

The public demo gateway throttles writes: after about five busy runs in a few minutes every `POST`/`DELETE` returns
an HTML `403 Forbidden` served by the load balancer, not by NetLicensing (finding LIVE-1 in
[spec-coverage.md](spec-coverage.md)). That is not an authorization failure, so it raises a generic
`NetLicensingHTTPError("non-NetLicensing response (gateway/proxy?)")` with an excerpt of at most 200 characters as
`payload`. Do not treat it as "wrong credentials"; wait and retry (the demo account lifted the block after about ten
minutes).

## Retry rules

Per request the client makes at most `retries + 1` attempts (`retries` defaults to 2).

| Failure | GET / HEAD / OPTIONS | POST / DELETE / other |
|---|---|---|
| timeout, connection error | retried | retried |
| 408, 429, 500, 502, 503, 504 | retried | **not retried** (a write must not be duplicated) |
| any other status | not retried | not retried |

Waiting: when the response has `Retry-After`, the client sleeps that long (seconds or HTTP date). Otherwise it
sleeps `retry_backoff * 2**attempt`, with the exponent capped at 30 and the result capped at
`max(max_retry_after, retry_backoff)`. If `Retry-After` is larger than `max_retry_after` (default 60 s; the spec
mentions 300 s) the client does not sleep: it raises the error at once with `.retry_after` set, so you decide.

`retry=False` makes exactly one attempt. It exists on the low-level `client._request(..., retry=False)` and is used
internally by side-effecting calls such as `transactions.send_order_confirmation` (a `GET` with a side effect).

## Configuration knobs

| Constructor argument | Environment variable | Default |
|---|---|---|
| `retries` | `NETLICENSING_RETRIES` | `2` (0 disables retries) |
| `retry_backoff` | `NETLICENSING_RETRY_BACKOFF` | `0.25` seconds (0 means no sleeping) |
| `max_retry_after` | `NETLICENSING_MAX_RETRY_AFTER` | `60.0` seconds, finite and >= 0 |
| `timeout`, `connect_timeout` | `NETLICENSING_TIMEOUT`, `NETLICENSING_CONNECT_TIMEOUT` | `30.0`, `10.0` seconds |

<!-- check -->
```python
from netlicensing import NetLicensingClient

# Fail fast: one attempt, short timeouts, never wait out a long Retry-After.
client = NetLicensingClient(api_key="YOUR_API_KEY", retries=0, timeout=5.0, connect_timeout=2.0, max_retry_after=5.0)
print(client.config.retries, client.config.max_retry_after)
```
