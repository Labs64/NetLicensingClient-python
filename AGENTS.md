# CLAUDE.md — NetLicensing Python Client

This document gives Claude Code everything it needs to navigate, modify, and extend this codebase efficiently.

---

## Project at a Glance

| Item | Value |
|---|---|
| Package name | `netlicensing-client` |
| PyPI import name | `import netlicensing` |
| Python requirement | `>= 3.12` |
| Runtime dependencies | `httpx >= 0.25, < 1` · `pydantic >= 2.5, < 3` |
| Project layout | `src/` layout — library lives in `src/netlicensing/` |
| Entry point | `src/netlicensing/__init__.py` re-exports everything public |
| Type checking | mypy strict mode (`pyproject.toml` `[tool.mypy]`) |
| Formatting | ruff (lint + format), line length 120 |

---

## Repository Layout

```
src/netlicensing/
├── __init__.py          # All public symbols re-exported here
├── _version.py          # __version__ read from installed metadata; the version itself is the git tag (hatch-vcs)
├── _core.py             # Sans-I/O core: RequestSpec, Call[T], RawResponse, check_response, RetryPolicy, next_action, redaction
├── client.py            # NetLicensingClient — the sync client
├── async_client.py      # AsyncNetLicensingClient — the async twin (same kwargs/services, awaitable)
├── config.py            # NetLicensingConfig (frozen dataclass) + env-var helpers
├── exceptions.py        # Full exception hierarchy (incl. NetLicensingSignatureError)
├── xmldsig.py           # XML-DSig verification (extra [xmldsig])
├── _xml.py              # Safe stdlib XML parsing (DOCTYPE/entities refused) for envelopes and xmldsig
├── py.typed             # PEP 561 marker — do not delete
├── models/
│   ├── __init__.py      # Re-exports all entity models, enums, Page
│   ├── base.py          # NetLicensingModel base, serialize_form(), FormValue
│   ├── entities.py      # All entity models + all enums
│   ├── pagination.py    # Page[T] generic model
│   └── response.py      # NetLicensingResponse envelope parser + helpers, xml_to_envelope()
├── aio/
│   ├── __init__.py      # AsyncNetLicensingClient
│   └── services/        # AsyncXService(XCalls, AsyncResourceService) — one-line async_method wrappers
└── services/            # each module: XCalls (shared _prepare_* -> Call[T]) + XService (sync wrappers)
    ├── __init__.py      # Re-exports all service classes
    ├── _dispatch.py     # sync_method()/async_method(): public methods generated from _prepare_*
    ├── base.py          # ResourceCalls[ModelT] shared CRUD, ResourceService[ModelT] sync base, next_page()
    ├── helpers.py       # encode_filter(), join_values(), merge_fields(), merge_payload(), clean_params()
    ├── bundle.py        # BundleService — extra: obtain()
    ├── license.py       # LicenseService
    ├── license_template.py  # LicenseTemplateService
    ├── licensing_model.py   # LicensingModelService — render_pricing_table()
    ├── licensee.py      # LicenseeService — extra: validate(), transfer()
    ├── notification.py  # NotificationService
    ├── payment_method.py # PaymentMethodService
    ├── product.py       # ProductService
    ├── product_module.py # ProductModuleService
    ├── reporting.py     # ReportingService — chart reports (get())
    ├── token.py         # TokenService — extra: create_shop_token(), create_api_key_token()
    ├── transaction.py   # TransactionService
    ├── utility.py       # UtilityService — list_countries(), list_currencies(), list_license_types(), list_licensing_models()
    └── validation.py    # ValidationService — reuses LicenseeCalls._prepare_validate (sync + async)

tests/
├── conftest.py          # Shared fixtures: make_client, envelope helpers, form_body
├── test_client.py       # NetLicensingClient unit tests
├── test_internals.py    # Fine-grained coverage: config, serialize_form, response parsing, helpers
├── test_models.py       # Model + enum unit tests
├── test_services.py     # Service method tests (29 tests, covers all services)
├── test_async_client.py # Async client: table of every async service method, retries, lifecycle, gather
├── test_async_parity.py # Every public sync method has an async twin with the same signature
├── test_dispatch.py     # sync_method/async_method metadata and guards
├── test_transport_requirements.py # No repeated writes, client.request(), secret masking, shared-pool cookies (sync + async)
├── test_new_fields.py   # Typed spec fields and read-only to_form() exclusions
├── test_spec_coverage.py # Every OpenAPI operation maps to a client method
├── test_demo.py         # demo/app.py subcommands against MockTransport (incl. lifecycle)
├── test_version.py      # netlicensing.__version__ equals the installed distribution version
├── test_xml_envelope.py # XML envelope -> JSON-shaped dict, unsafe XML refused
├── test_xmldsig.py      # Java XMLDSigValidatorCustomTest parity + adversarial cases
├── test_xmldsig_online.py # validate(public_key=...) sync/async, fail-closed, XML error mapping
├── xmldsig_helpers.py   # Test signer (test key only) and skip marker for the xmldsig extra
├── fixtures/xmldsig/    # Java client fixtures (Apache-2.0), see its README.md
├── fixtures/netlicensing.yaml # Committed OpenAPI 3.1.1 spec used by test_spec_coverage.py
├── test_doc_snippets.py # Runs the <!-- check --> blocks of the README
└── live/                # Live demo:demo suite; skipped unless NETLICENSING_LIVE_DEMO=1

demo/
└── app.py               # CLI demo: `validate`, `shop-token`, `lifecycle`, `signed-validate`, `offline-validate`
```

---

## Development Setup

```bash
pip install -e ".[dev]"   # editable install with all dev deps (includes the [xmldsig] extra)
pytest                     # run tests + coverage
mypy                       # type-check
python -m build            # build wheel + sdist
twine check dist/*         # verify package metadata
```

---

## Running Tests

```bash
pytest                          # full offline suite (live tests skip)
pytest tests/test_services.py   # only service tests
pytest -k "token"               # filter by name
pytest --no-cov                 # skip coverage (faster)
NETLICENSING_LIVE_DEMO=1 pytest tests/live  # live API tests
```

Coverage is reported automatically (`--cov=src/netlicensing --cov-report=term-missing`).  
The gate is 95% (`fail_under` in `pyproject.toml`); only unreachable lines are excluded with `# pragma: no cover`.

---

## Core Architecture

### 1. `NetLicensingClient` (`client.py`)

The single entry point. Instantiated directly by consumers:

```python
from netlicensing import NetLicensingClient

client = NetLicensingClient(api_key="...", base_url="https://...")
```

Key points:
- Wraps `httpx.Client` — **synchronous only**
- Auth is HTTP Basic: API key → `BasicAuth("apiKey", key)`, username/password → `BasicAuth(username, password)`
- All 14 services are installed as attributes in `_install_services()`
- `_send(spec)` is the **single HTTP gateway**; services build a `Call` (request + parser) and run it via `_execute(call)`; `_request(method, path, ...)` remains as a low-level helper. `AsyncNetLicensingClient` mirrors all of this with `await`
- Retry loop (policy in `_core.RetryPolicy`): max `config.retries + 1` attempts; waits `Retry-After` when present, else `config.retry_backoff * 2^min(attempt, 30)` seconds capped at `max(max_retry_after, retry_backoff)`; a `Retry-After` above `config.max_retry_after` (spec says 300 s) is not waited out: the error is raised at once with `.retry_after` set; idempotent methods (`GET`, `HEAD`, `OPTIONS`) retry on timeout, network errors and `{408, 429, 500, 502, 503, 504}`; other methods only when the request was never sent (`ConnectError`, `ConnectTimeout`, `PoolTimeout`)
- `client.request(method, path, *, params, data, headers, retry)` is the public low-level call: returns `RawResponse(status_code, headers, payload)` with the JSON envelope unchanged; `path` is already percent-encoded
- Requests go through `_core.prepare_request()`: cookies stored on the `httpx` client are never sent and redirects are never followed (safe for a pool shared between tenants)
- `_core.check_response()` raises on non-2xx AND on 2xx responses that contain ERROR-level infos in the envelope
- `NetLicensing` is an alias for `NetLicensingClient` (backwards compat)
- Shortcuts: `client.validate(...)`, `client.get_licensee(...)`, `client.delete_licensee(...)`

### 2. Configuration (`config.py`)

`NetLicensingConfig` is a **frozen dataclass** (`frozen=True, slots=True`). Never mutate it; create a new one.

Environment variables (all optional):

| Env var | Config field | Default |
|---|---|---|
| `NETLICENSING_API_KEY` | `api_key` | `None` |
| `NETLICENSING_USERNAME` | `username` | `None` |
| `NETLICENSING_PASSWORD` | `password` | `None` |
| `NETLICENSING_VENDOR_NUMBER` | `vendor_number` | `None` |
| `NETLICENSING_BASE_URL` | `base_url` | `https://go.netlicensing.io/core/v2/rest` |
| `NETLICENSING_TIMEOUT` | `timeout` | `30.0` |
| `NETLICENSING_CONNECT_TIMEOUT` | `connect_timeout` | `10.0` |
| `NETLICENSING_RETRIES` | `retries` | `2` |
| `NETLICENSING_RETRY_BACKOFF` | `retry_backoff` | `0.25` |
| `NETLICENSING_MAX_RETRY_AFTER` | `max_retry_after` | `60.0` |
| `NETLICENSING_VERIFY` | `verify` | `True` |

`config.has_auth` → `True` if `api_key` is set, or both `username` + `password` are set.

Credentials come from one place: if any of `api_key`, `username` or `password` is passed, none is read from the
environment. An API key together with a username or password is refused.

### 3. Exception Hierarchy (`exceptions.py`)

```
NetLicensingError
├── NetLicensingNetworkError        # DNS, connection refused, etc.
│   └── NetLicensingTimeoutError    # httpx.TimeoutException
├── NetLicensingHTTPError           # Non-2xx HTTP or API-level error info
│   ├── NetLicensingAuthError       # 401 / 403
│   ├── NetLicensingNotFoundError   # first ERROR info id == NotFoundException (any status; spec returns 400)
│   ├── NetLicensingPaymentRequiredError  # 402
│   ├── NetLicensingRateLimitError  # 429
│   └── NetLicensingResponseError   # success status, body is not the expected JSON
└── NetLicensingValidationError     # Client-side parse / missing item
```

`NetLicensingHTTPError` carries: `status_code`, `payload`, `method`, `url`, `request_id`, `error_id` (first ERROR info id), `infos` (`{"id", "type", "value"}` for every info), `retry_after` and `is_netlicensing_response`. A plain 404 is NOT NotFound (it means unknown endpoint). ERROR infos inside a 2xx envelope are mapped the same way.

Exception text must stay safe to show: `str()`, `repr()`, `url` and `infos` mask `/token/<number>` and the request's credentials, and a body that is not a NetLicensing envelope is replaced by a fixed message. Only `payload` and `__cause__` hold raw data.

---

### 4. Models (`models/`)

**`NetLicensingModel`** (base for all entity models):
- Pydantic `BaseModel` with `extra="allow"` — custom (vendor-defined) properties survive round-trips via `model_extra`
- `populate_by_name=True` — use either Python name (`licensee_number`) or API alias (`licenseeNumber`)
- `to_form()` method — serializes the model for `application/x-www-form-urlencoded` POST bodies

**`serialize_form(data, *, exclude)`** (`models/base.py`):
- Converts a `NetLicensingModel` or plain `dict` to `dict[str, str | list[str]]`
- Handles `Enum`, `bool`, `datetime`, `date`, `Decimal`, `Sequence`, JSON fallback
- `FormValue = str | list[str]` type alias

**`Page[T]`** (`models/pagination.py`):
- Generic model: `items`, `page_number`, `items_number`, `total_pages`, `total_items`, `has_next`
- Supports `__iter__`, `__len__`, `__bool__`

**`NetLicensingResponse`** (`models/response.py`):
Parses the NetLicensing JSON envelope:
```json
{
  "infos": {"info": [{"id": "...", "type": "ERROR", "value": "..."}]},
  "items": {
    "pagenumber": "0", "itemsnumber": "1", "totalpages": "1", "totalitems": "1", "hasnext": "false",
    "item": [{"type": "Product", "property": [{"name": "number", "value": "P-1"}], "list": []}]
  },
  "ttl": 1440
}
```

Key helpers:
- `item_to_dict(item)` — flattens `[{"name": k, "value": v}]` property list into `{"k": v}` dict; also handles nested `list` entries
- `_cast_value(v)` — coerces `"true"`/`"false"`/`"null"` strings and valid JSON strings to native Python
- `model_from_response(payload, model, item_type)` — raises `NetLicensingValidationError` if no matching items
- `page_from_response(payload, model, item_type)` — returns `Page[ModelT]`
- `validation_from_response(payload)` — returns `ValidationResult`

### 5. Services (`services/`)

Each operation is written once as `XCalls._prepare_<name>(self, /, ...) -> Call[T]` (no I/O); `XService` and `AsyncXService` expose it with `<name> = sync_method(...)` / `async_method(...)`.

**`ResourceService[ModelT]`** (`services/base.py`) — generic base for all resource services (shared logic in `ResourceCalls`, async twin `AsyncResourceService`):

| Method | HTTP | Path |
|---|---|---|
| `get(number)` | GET | `/{endpoint}/{number}` |
| `list(filter, *, params, **query)` | GET | `/{endpoint}` |
| `iterate(filter, ...)` | GET | `/{endpoint}` (yields items from every page) |
| `_prepare_create_resource(resource, **props)` | POST | `/{endpoint}` |
| `_prepare_update_resource(number, resource, **props)` | POST | `/{endpoint}/{number}` |
| `delete(number, *, force_cascade)` | DELETE | `/{endpoint}/{number}` |

All concrete `_prepare_create` / `_prepare_update` methods call `_prepare_create_resource` / `_prepare_update_resource` after mapping Python kwargs to API camelCase field names (`_create_resource` / `_update_resource` remain on the sync base for old subclasses).

**Service → endpoint → model mapping:**

| `client.` attribute | Endpoint | Model |
|---|---|---|
| `products` | `product` | `Product` |
| `product_modules` | `productmodule` | `ProductModule` |
| `licensees` | `licensee` | `Licensee` |
| `license_templates` | `licensetemplate` | `LicenseTemplate` |
| `licenses` | `license` | `License` |
| `tokens` | `token` | `Token` |
| `transactions` | `transaction` | `Transaction` |
| `payment_methods` | `paymentmethod` | `PaymentMethod` |
| `bundles` | `bundle` | `Bundle` |
| `notifications` | `notification` | `Notification` |
| `utility` | — | various |
| `licensing_models` | — | `str` (rendered pricing-table HTML) |
| `reporting` | — | `Chart` |
| `validation` | — | `ValidationResult` (reuses `LicenseeCalls._prepare_validate`) |

**Service helpers** (`services/helpers.py`):
- `encode_filter(filter_)` — `{"active": True}` → `"active=true"` (semicolon-separated; a `;` or `=` in a key or value is refused)
- `join_values(values)` — comma-joins aliases, events and template numbers; strings pass through
- `merge_fields(extra, **typed)` — use in every `_prepare_create`/`_prepare_update`, so callers may still pass API names in `**kwargs`
- `merge_payload(resource, **properties)` — calls `resource.to_form()` then merges serialized kwargs
- `clean_params(params, **extra)` — merges dict + kwargs into serialized form dict

---

## Adding a New Service

1. Create `src/netlicensing/services/myresource.py`:
   ```python
   from netlicensing._core import Call
   from netlicensing.models import MyModel  # or add to entities.py first
   from netlicensing.services._dispatch import sync_method
   from netlicensing.services.base import ResourceCalls, ResourceService
   from netlicensing.services.helpers import merge_fields


   class MyResourceCalls(ResourceCalls[MyModel]):
       endpoint = "myresource"
       item_type = "MyResource"
       model = MyModel

       def _prepare_create(self, /, *, number: str | None = None, **props: Any) -> Call[MyModel]:
           return self._prepare_create_resource(None, **merge_fields(props, number=number))


   class MyResourceService(MyResourceCalls, ResourceService[MyModel]):
       create = sync_method(MyResourceCalls._prepare_create)
   ```

2. Create `src/netlicensing/aio/services/myresource.py` with
   `class AsyncMyResourceService(MyResourceCalls, AsyncResourceService[MyModel])` and
   `create = async_method(MyResourceCalls._prepare_create)`.

3. Export from `services/__init__.py` and `aio/services/__init__.py`; install in both clients'
   `_install_services()`: `self.myresources = MyResourceService(self)` / `AsyncMyResourceService(self)`.

4. Export `MyResourceService` + `MyModel` from `src/netlicensing/__init__.py` and add to `__all__`.

5. Add model to `src/netlicensing/models/__init__.py`.

---

## Adding a New Entity Model

Add to `src/netlicensing/models/entities.py`:

```python
class MyEntity(NetLicensingModel):
    active: bool | None = None
    number: str | None = None
    name: str | None = None
    some_field: str | None = Field(default=None, alias="someField")  # camelCase API name

    def to_form(self, *, exclude: set[str] | None = None) -> dict[str, FormValue]:
        # override only if you need to exclude read-only fields or transform values
        return serialize_form(self, exclude=(exclude or set()) | {"read_only_field"})
```

Rules:
- All fields `| None = None` (partial updates are the norm)
- Use `Field(alias="camelCase")` for any API field that differs from the Python name
- `in_use` is always excluded from `to_form()` — it's a read-only computed field
- Enums: subclass `_StrEnum` so `str(enum_value)` gives the raw string

---

## Writing Tests

All tests use `httpx.MockTransport` — **no real network calls**.

### Fixtures (`conftest.py`)

```python
# Build a client wired to a custom handler
def test_something(make_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=envelope("Product", {"number": "P-1"}), request=request)

    client = make_client(handler)
    product = client.products.get("P-1")
    assert product.number == "P-1"
    assert requests_seen[0].method == "GET"
```

### Envelope helpers

```python
# Single-item response
envelope("Product", {"number": "P-1", "active": True})

# Paginated response
page_envelope("Licensee", [{"number": "C-1"}, {"number": "C-2"}])

# Validation response
validation_envelope(valid=True)  # includes one ProductModuleValidation item

# Parse form body sent in a POST
form_body(requests_seen[0])  # -> {"number": "P-1", "active": "true"}
```

### Common patterns

```python
# Test a 4xx error raises NetLicensingHTTPError
with pytest.raises(NetLicensingHTTPError) as exc_info:
    ...
assert exc_info.value.status_code == 404

# Test an auth error
with pytest.raises(NetLicensingAuthError):
    ...

# Test retry behaviour (use retry_backoff=0 in make_client — it already does)
call_count = 0


def handler(request):
    nonlocal call_count
    call_count += 1
    if call_count < 3:
        return httpx.Response(503, request=request)
    return httpx.Response(200, json=envelope(...), request=request)


# Test sleep is called
with unittest.mock.patch("netlicensing.client.time.sleep") as mock_sleep:
    ...
    assert mock_sleep.call_count == 2
```

---

## API Field Name Conventions

NetLicensing REST API uses camelCase in JSON/form bodies. Pydantic aliases map between camelCase (API) and snake_case (Python):

| Python | API |
|---|---|
| `licensee_number` | `licenseeNumber` |
| `product_number` | `productNumber` |
| `product_module_number` | `productModuleNumber` |
| `license_template_number` | `licenseTemplateNumber` |
| `licensee_auto_create` | `licenseeAutoCreate` |
| `marked_for_transfer` | `markedForTransfer` |
| `start_date` | `startDate` |
| `date_created` | `dateCreated` |
| `token_type` | `tokenType` |
| `api_key_role` | `apiKeyRole` |
| `shop_url` | `shopURL` |
| `success_url` | `successURL` |

Always use the Python snake_case name in service method kwargs; these are translated to camelCase when passed to `_prepare_create_resource`/`_prepare_update_resource`.

---

## Common Gotchas

1. **`to_form()` must exclude read-only fields** — `in_use`, `shop_url`, `vendor_number`, etc. are returned by the API but must not be sent back. Always add them to the `exclude` set.

2. **`model_extra` for custom properties** — NetLicensing supports vendor-defined custom properties. They are stored in `model_extra` after parsing and included in `to_form()` automatically via `extra="allow"`.

3. **`filter` parameter encoding** — a mapping is encoded as `key=value` pairs with booleans in lowercase; the API has no escaping, so `;` and `=` are refused. A string filter is sent as written.

4. **`Transaction.date_created`/`date_closed` have `AliasChoices`** — the API returns both `dateCreated` and `datecreated` (lowercase) depending on the endpoint. Both are handled.

5. **`Bundle.license_template_numbers` serialises as a comma-joined string** — `"LT-1,LT-2"` not a list, because that's what the API expects. The `to_form()` override handles this.

6. **`Notification.events` serialises as comma-joined string** — same pattern as bundles.

7. **`ValidationParameters.to_form()`** is the most complex serializer — it inlines `licensee_properties` at the top level and emits `productModuleNumber{i}` / `{key}{i}` indexed fields for `product_module_parameters`.

8. **Writes are not repeated** — a `POST`/`DELETE` is retried only when it was never sent (`ConnectError`, `ConnectTimeout`, `PoolTimeout`); status-code retries (`408`, `429`, `5xx`) apply only to `GET`, `HEAD`, `OPTIONS`. `Retry-After` is parsed as seconds or HTTP-date; invalid values fall back to exponential backoff.

9. **`_parse_payload()` tries JSON even without `Content-Type: application/json`** — some NetLicensing error responses omit the content type header; the fallback attempt ensures they're still parsed.

10. **`py.typed` must not be deleted** — it's a PEP 561 marker. Without it, mypy reports `Package 'netlicensing' cannot be type checked due to missing py.typed marker`.

---

## CI / GitHub Actions

| Workflow | Trigger | What it does |
|---|---|---|
| `netlicensing-python-ci.yml` | push / PR to master, weekly schedule, manual | ruff (lint + format), mypy, test matrix 3.12–3.15, wheel import check, Codecov upload; scheduled live demo suite |
| `netlicensing-publish-pypi.yml` | by hand on `master`, with the version | lint/mypy/tests → build → PyPI via OIDC Trusted Publisher → tag and GitHub release; "dry run" (default) publishes nothing |

All workflows use `FORCE_JAVASCRIPT_ACTIONS_TO_NODE24=true` to silence Node.js 20 deprecation warnings (remove once action versions ship native Node 24 support).

Both workflows require `permissions: contents: read` at the workflow level (CodeQL requirement). The publish job additionally needs `id-token: write` for OIDC.

Dependabot (`.github/dependabot.yml`) opens weekly grouped pull requests for pip and GitHub Actions updates.
