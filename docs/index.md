# Documentation

| Page | Read it to |
|---|---|
| [README](../README.md) | install, quickstarts, configuration |
| [sync-async.md](sync-async.md) | choose between the clients, context managers, share a connection pool, run calls concurrently |
| [errors-and-retries.md](errors-and-retries.md) | the exception tree, what the API returns for errors, retry rules, `Retry-After`, the 403 gateway case |
| [xmldsig.md](xmldsig.md) | verify signed validation responses online and offline (`[xmldsig]` extra) |
| [architecture.md](architecture.md) | how the sync and async clients share one core; how to add an endpoint or a service |
| [testing.md](testing.md) | run the offline suite, the live suite and the safety rules for the shared demo account |
| [spec-coverage.md](spec-coverage.md) | every operation of the OpenAPI spec against the client, with audit findings |
| [mcp-adoption.md](mcp-adoption.md) | what the NetLicensing MCP server can take from this library and what it still needs |
| [../demo/README.md](../demo/README.md) | the demo CLI (`validate`, `shop-token`, `lifecycle`, `offline-validate`) |
| [../CHANGELOG.md](../CHANGELOG.md) | what changed in 1.0.0, including behavior changes |

Code blocks preceded by `<!-- check -->` are compile-checked by `tests/test_doc_snippets.py`; the
architecture and XML-DSig examples are also executed against a mock transport by `tests/test_docs_examples.py`
and `tests/test_xmldsig_docs.py`, so they cannot drift from the code.
