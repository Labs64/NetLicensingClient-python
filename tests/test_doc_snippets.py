"""Run the ``<!-- check -->`` snippets in the README against a mock transport."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.conftest import envelope, page_envelope, validation_envelope
from tests.xmldsig_helpers import HAVE_EXTRA, fixture

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md"]
BLOCK = re.compile(r"<!-- check -->\n```python\n(.*?)```", re.DOTALL)
NOT_FOUND = {"infos": {"info": [{"id": "NotFoundException", "type": "ERROR", "value": "not found"}]}, "items": {}}


def _snippets() -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    for path in DOCS:
        for index, code in enumerate(BLOCK.findall(path.read_text(encoding="utf-8"))):
            out.append((path.name, index, code))
    return out


def _handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/validate"):
        return httpx.Response(200, json=validation_envelope(True), request=request)
    if path.endswith("/product"):
        return httpx.Response(200, json=page_envelope("Product", [{"number": "P-1", "name": "One"}]), request=request)
    if "/licensee/" in path:
        # The README and errors guide show how a missing licensee is reported; sync-async shows success.
        if request.headers.get("X-doc-snippet") == "missing":
            return httpx.Response(400, json=NOT_FOUND, request=request)
        number = path.rsplit("/", 1)[1]
        return httpx.Response(200, json=envelope("Licensee", {"number": number}), request=request)
    raise AssertionError(f"unexpected {request.method} {request.url}")


def _make_client_classes(missing_licensee: bool) -> tuple[type[httpx.Client], type[httpx.AsyncClient]]:
    def handler(request: httpx.Request) -> httpx.Response:
        if missing_licensee:
            request.headers["X-doc-snippet"] = "missing"
        return _handler(request)

    class MockClient(httpx.Client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    class MockAsyncClient(httpx.AsyncClient):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    return MockClient, MockAsyncClient


@pytest.mark.parametrize(("name", "index", "code"), _snippets(), ids=lambda v: str(v) if isinstance(v, int) else "")
def test_doc_snippet_runs(
    name: str,
    index: int,
    code: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    if "public.pem" in code:
        if not HAVE_EXTRA:
            pytest.skip("netlicensing-client[xmldsig] is not installed")
        # The mock answers unsigned, so the snippet takes its NetLicensingSignatureError branch.
        (tmp_path / "public.pem").write_bytes(fixture("rsa_public.pem"))
        monkeypatch.chdir(tmp_path)
    client_cls, async_client_cls = _make_client_classes(missing_licensee=name != "sync-async.md")
    monkeypatch.setattr(httpx, "Client", client_cls)
    monkeypatch.setattr(httpx, "AsyncClient", async_client_cls)

    namespace: dict[str, Any] = {"__name__": f"doc_{name}_{index}"}
    exec(code, namespace)  # noqa: S102 - the snippets are the repository's own documentation
    capsys.readouterr()

    client = namespace.get("client")
    if isinstance(client, httpx.Client) and not client.is_closed:
        client.close()
    pool = namespace.get("pool")
    if isinstance(pool, httpx.AsyncClient) and not pool.is_closed:
        asyncio.run(pool.aclose())
