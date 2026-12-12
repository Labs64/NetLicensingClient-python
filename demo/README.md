# NetLicensing Python demo

A small CLI around the client library. Run it from the repository root after `pip install -e .`
(`signed-validate` and `offline-validate` also need `pip install -e ".[xmldsig]"`).

Without credentials every command uses the public `demo:demo` account. Other accounts: `--api-key`,
`--username` / `--password`, `--base-url`, or the `NETLICENSING_API_KEY`, `NETLICENSING_USERNAME`,
`NETLICENSING_PASSWORD`, `NETLICENSING_BASE_URL` environment variables.

| Command | What it does |
|---|---|
| `python demo/app.py lifecycle` | Creates a product, module, license template, licensee and license (numbers `DEMO-<kind>-<uuid8>`), validates the licensee, then deletes everything it created, also when a step fails. |
| `python demo/app.py validate LICENSEE [--product-number P] [--module M --node-secret S] [--async]` | Validates a licensee online and prints one line per product module. `--async` uses `AsyncNetLicensingClient`. |
| `python demo/app.py shop-token LICENSEE [--product-number P] [--success-url U --cancel-url U]` | Creates a Shop token and prints its checkout URL. |
| `python demo/app.py signed-validate [--private-key PEM] [--public-key PEM]` | The full signing flow online: creates the product chain, creates an API key with the private key attached, validates with the public key (the client asks for XML and verifies the signature), shows that another key is refused, then deletes everything. Without `--private-key` it generates a fresh 2048-bit pair. |
| `python demo/app.py offline-validate [--file F] [--public-key K]` | Verifies the XML signature of a stored validation response (default `demo/data/Isb-DEMO.xml` with `demo/data/rsa_public.pem`) and prints the result. See `demo/data/README.md`. |

Every step in `demo/app.py` links to the API wiki page it demonstrates:

- [Products](https://netlicensing.io/wiki/product-services#create-product),
  [product modules](https://netlicensing.io/wiki/product-module-services#create-product-module),
  [license templates](https://netlicensing.io/wiki/license-template-services#create-license-template),
  [licensees](https://netlicensing.io/wiki/licensee-services#create-licensee),
  [licenses](https://netlicensing.io/wiki/license-services#create-license)
- [Validate licensee](https://netlicensing.io/wiki/licensee-services#validate-licensee) and
  [product module parameters](https://netlicensing.io/wiki/licensee-services#product-module-parameters)
- [Tokens](https://netlicensing.io/wiki/token-services#create-token),
  [authentication](https://netlicensing.io/wiki/security#authentication),
  [API key identification](https://netlicensing.io/wiki/security#api-key-identification)
- [Signing the response](https://netlicensing.io/wiki/signing-the-response)

The `demo:demo` account is shared and public, and its gateway throttles writes: about five `lifecycle` runs within
ten minutes make every write fail with an HTML 403 (`non-NetLicensing response (gateway/proxy?)`).
`signed-validate` creates six entities, so run it sparingly. The demo waits and repeats such a request (up to about
eleven and a half minutes in total; not with `async`); use your own account to avoid the limit. If a command cannot
delete something it names it, so you can remove it by hand.

The commands are importable functions that take a client (`cmd_lifecycle(client, args, out)` and so on), and
`main(argv, client_factory=..., async_client_factory=...)` accepts factories; `tests/test_demo.py` runs every
command against `httpx.MockTransport` this way.
