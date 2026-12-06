# NetLicensing Python demo

A small CLI around the client library. Run it from the repository root after `pip install -e .`
(`offline-validate` also needs `pip install -e ".[xmldsig]"`).

Without credentials every command uses the public `demo:demo` account. Other accounts: `--api-key`,
`--username` / `--password`, `--base-url`, or the `NETLICENSING_API_KEY`, `NETLICENSING_USERNAME`,
`NETLICENSING_PASSWORD`, `NETLICENSING_BASE_URL` environment variables.

| Command | What it does |
|---|---|
| `python demo/app.py lifecycle` | Creates a product, module, license template, licensee and license (numbers `DEMO-<kind>-<uuid8>`), validates the licensee, then deletes everything it created, also when a step fails. |
| `python demo/app.py validate LICENSEE [--product-number P] [--module M --node-secret S] [--async]` | Validates a licensee and prints one line per product module. `--async` uses `AsyncNetLicensingClient`. |
| `python demo/app.py shop-token LICENSEE [--product-number P] [--success-url U --cancel-url U]` | Creates a Shop token and prints its checkout URL. |
| `python demo/app.py offline-validate [--file F] [--public-key K]` | Verifies the XML signature of a stored validation response (default `demo/data/Isb-DEMO.xml` with `demo/data/rsa_public.pem`) and prints the result. Needs the `xmldsig` extra. See `demo/data/README.md`. |

The `demo:demo` account is shared and public, and its gateway throttles writes: about five `lifecycle` runs within
ten minutes make every write fail with an HTML 403 (`non-NetLicensing response (gateway/proxy?)`). Wait ten
minutes and retry. If `lifecycle` cannot delete something it names it, so you can remove it by hand.

The commands are importable functions that take a client (`cmd_lifecycle(client, args, out)` and so on), and
`main(argv, client_factory=..., async_client_factory=...)` accepts factories; `tests/test_demo.py` runs every
command against `httpx.MockTransport` this way.
