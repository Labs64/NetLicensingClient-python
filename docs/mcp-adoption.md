# Adopting the library in the NetLicensing MCP server

The reference implementation is `__sample_baseline/NetLicensing-MCP` (read-only for this repository).
Its `src/netlicensing_mcp/client.py` is a hand-rolled `httpx.AsyncClient` wrapper; the library now
provides the same transport behaviour with typed services. This page maps each piece and lists what
the MCP server still has to keep.

## Function-by-function map

| MCP `client.py` | Library equivalent | Notes |
|---|---|---|
| `nl_get(path, params)` | `await client.<service>.get/list/iterate(...)` | Typed result (`Model`, `Page[Model]`). There is no public raw-path method; every spec endpoint has a service method. |
| `nl_post(path, data)` | `await client.<service>.create/update(...)` | Keyword arguments (snake_case) are form-encoded automatically, including enums, booleans and `Decimal`. |
| `nl_put(path, data)` | none | Unused by the MCP tools, and the NetLicensing spec has no `PUT` operation. |
| `nl_delete(path)` | `await client.<service>.delete(number, force_cascade=...)` | Returns `True`, not the HTTP status. `force_cascade` is accepted only where the spec allows it. |
| `_headers()` | built into `AsyncNetLicensingClient` | Basic auth from `api_key=` or `username=`/`password=`; `Accept: application/json` and `User-Agent` are defaults. |
| `_raise_on_error()` | `netlicensing.exceptions` | `NetLicensingNotFoundError`, `NetLicensingAuthError`, `NetLicensingPaymentRequiredError`, `NetLicensingRateLimitError.retry_after`, `NetLicensingHTTPError.error_id`/`infos`. A non-NetLicensing 403 page is a generic `NetLicensingHTTPError` with a bounded excerpt. |
| `_validated_path()` | `netlicensing.services.helpers.quote_segment` | The library percent-encodes every caller-supplied path segment instead of rejecting it, so `../token`, `A/B` and `P#1` stay inside the intended endpoint. |
| `_retry_after_seconds()` | `netlicensing._core.parse_retry_after` | Parses seconds and HTTP dates, caps the wait at `max_retry_after`, and leaves the decision to raise when the server asks for longer. |
| `_json_body()` | `_core.check_response` / `parse_payload` | Parses JSON and XML envelopes, maps `204` to `None`, and raises the typed error for non-2xx or an ERROR info in a 2xx envelope. |
| `_apply_client_filter()` | none | The library sends `filter` to the server. NetLicensing ignores some filter fields on some lists, so the MCP server must keep its client-side re-filter (and its "short page does not mean the end" warning). |
| `_log_path()` and `redaction.py` | none | Logging and response redaction are application policy; the MCP server keeps them. `NetLicensingHTTPError.payload` and `.url` are unredacted server data and must not be logged verbatim. |
| `_get_client()` / `close_client()` | `AsyncNetLicensingClient(...)`; `async with` / `await aclose()` | A passed `http_client` is shared and never closed by the library. |
| `api_key_ctx` (per-request key) | no direct equivalent | Credentials live on one client. Create one `AsyncNetLicensingClient` per key/tenant, or keep the context-var transport until the library grows per-request auth. See the gap below. |
| `_allow_demo()` / `is_demo_mode()` | none | The library never falls back to `demo:demo`; a missing credential sends an unauthenticated request. Keep the MCP server's explicit demo opt-in. |
| `base_url_host()`, readiness, safety/confirmation prompts | none | Server policy, not transport. |

## What the MCP server still needs

These are deliberate library boundaries, not missing API operations:

1. **Per-request credentials.** A `contextvars.ContextVar` API key cannot be swapped on a shared
   client. Options are one client per key (correct, costs one pool per key) or a follow-up that
   accepts an auth callback/per-request credentials. The current library documents this in
   `docs/sync-async.md`.
2. **A generic raw-path escape hatch.** The typed services cover all 58 spec operations, but the
   MCP tools are generic (`nl_get("/product/{n}")`). Adopting the library means calling the typed
   service, not forwarding an arbitrary path; keep tool-level path validation for any future
   vendor-specific endpoint.
3. **Client-side filter re-application.** The server may ignore a documented filter; only the MCP
   layer can drop contradictory items and adjust paging metadata.
4. **Redaction and log masking.** Token numbers, `licenseeSecret`, `nodeSecret`, provider
   credentials in payment-method properties, and API keys must still be masked before they reach a
   model or a log.
5. **Raw envelope output.** The library returns typed models. For MCP responses, use
   `model.model_dump(by_alias=True, exclude_none=True)` and `Page` fields; the property-array
   envelope is internal to the parser.
6. **Error-body sanitization.** The MCP `sanitize_detail` truncates Java stack traces and replaces
   internal class names; the library leaves `payload`/`infos` as received.

## Suggested adoption path

1. Add `netlicensing-client>=1.0` and construct one `AsyncNetLicensingClient` for the configured
   key (and one per request key until item 1 is solved).
2. Replace one tool family at a time (start with read-only products/licensees) and run the MCP
   tests against both clients. The library's live suite and `tests/live/` show the expected shapes.
3. Map `NetLicensingError` to the MCP error layer: `status_code`, `error_id`, `infos`, `retry_after`
   and `payload` are available on the library exceptions.
4. Remove the hand-rolled client only after every tool family has a typed equivalent and the
   redaction/filter tests still pass.

Until then, both implementations can coexist; the library is the source of truth for request
paths, retry rules and spec coverage.
