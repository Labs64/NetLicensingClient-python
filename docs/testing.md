# Testing

## Unit tests (default, offline)

`pytest` (or `scripts/test-all.sh` for Python 3.12-3.16) runs everything under `tests/` except the live suite. All
HTTP goes through `httpx.MockTransport`; no network is used. CI runs this suite on every push and pull
request, and the live suite on a weekly schedule and on manual dispatch.

## Live tests (opt-in)

`tests/live/` talks to the real NetLicensing service using the public `demo:demo` vendor account. They are skipped
unless `NETLICENSING_LIVE_DEMO=1`:

```bash
NETLICENSING_LIVE_DEMO=1 uv run --with-editable ".[dev]" pytest tests/live --no-cov -s
```

| Env var | Meaning | Default |
|---|---|---|
| `NETLICENSING_LIVE_DEMO` | `1` enables the live suite | unset (skipped) |
| `NETLICENSING_DEMO_USERNAME` / `NETLICENSING_DEMO_PASSWORD` | vendor credentials | `demo` / `demo` |
| `NETLICENSING_LIVE_WRITE_DELAY` | minimum seconds between write (POST/DELETE) requests | `0.5` |
| `NETLICENSING_LIVE_SWEEP_MAX_AGE_SECONDS` | the sweep only deletes `PYTEST-` entities older than this | `7200` |
| `NETLICENSING_BASE_URL` | API base URL | `https://go.netlicensing.io/core/v2/rest` |

If the service cannot be reached (DNS failure, timeout), the affected tests skip with the reason instead of failing.

### Safety rules for the shared demo account

The demo vendor is public: other people use it at the same time.

- Every entity a test creates has a number starting with `PYTEST-<utc-epoch-seconds-base36>-<uuid8>-` (one prefix per
  session, from the `live_prefix` fixture; `CleanupRegistry.number(kind)` builds the numbers).
- Tests never modify or delete entities without the `PYTEST-` prefix. `CleanupRegistry.register` refuses other
  numbers. The one exception is tokens: their numbers are server-generated UUIDs, so a test deletes only the tokens it
  created itself (and the sweep removes tokens attached to a `PYTEST-` licensee).
- Do not widen the sweep or the stray check beyond the prefix.

### Cleanup guarantees

- `cleanup_registry` records each `(service, number, force_cascade)` right when a test creates it, and its teardown
  deletes in reverse creation order, with `force_cascade` for product, productmodule, licensetemplate, licensee and
  license. Teardown runs even when the test body fails or is interrupted by an assertion.
- Already-deleted entities (`NetLicensingNotFoundError`) are tolerated. Other failures do not stop the loop: every
  deletion is attempted, then the test fails once with a message listing the strays.
- A session-start sweep (autouse, live tests only) deletes entities left by crashed runs: every `PYTEST-` licenses,
  licensees, templates, modules, bundles, notifications and products (children first, `force_cascade` where allowed)
  plus tokens of such licensees, but only when the embedded timestamp is older than two hours. Entities of a
  concurrent run (young stamp) and numbers with an unparsable stamp are never touched. If the sweep fails (network,
  throttling, auth), the live tests skip with the reason instead of erroring.
- `test_cleanup_leaves_no_strays` runs last and asserts that no `PYTEST-` product, module, template, licensee or
  license remains. The helper `find_strays` in `tests/live/conftest.py` is shared with the sweep.
- An entity is only guaranteed to be cleaned if the test registers it. Register before the call that might fail
  halfway when a create can succeed server-side and still raise.

Findings where the live API differs from `tests/fixtures/netlicensing.yaml` are recorded as `LIVE-n` entries in
`docs/spec-coverage.md`; confirmed and unverified operations are listed there too.

### Throttling (LIVE-1)

The demo gateway throttles writes. About five full live runs within a few minutes made every `POST`/`DELETE` return
an HTML `403 Forbidden` (served by the load balancer, not NetLicensing) while `GET` kept working; the lock lasted about
10 minutes. The client raises a generic `NetLicensingHTTPError` ("non-NetLicensing response (gateway/proxy?)") for it.

- Do not run the live suite repeatedly in a row: one run is about 40 writes. Writes are paced
  (`NETLICENSING_LIVE_WRITE_DELAY`).
- If you hit the lock, the sweep fails and the live tests skip. Wait about 10-15 minutes, then check with
  `curl -s -o /dev/null -w "%{http_code}" -u demo:demo -H "Accept: application/json" "$BASE/product"` (GET still works
  while locked, so probe with a harmless write only if you have to) and re-run once.
- Entities left behind by an aborted run are swept by the next run once they are two hours old.
