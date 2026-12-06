"""Run the usage examples of docs/architecture.md against a mock transport."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.conftest import envelope, page_envelope, validation_envelope

DOC = Path(__file__).resolve().parents[1] / "docs" / "architecture.md"


def _usage_examples() -> list[str]:
    usage = DOC.read_text(encoding="utf-8").split("## Usage", 1)[1]
    return re.findall(r"```python\n(.*?)```", usage, flags=re.DOTALL)


def _handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/validate"):
        return httpx.Response(200, json=validation_envelope(True), request=request)
    if path.endswith("/product"):
        return httpx.Response(200, json=page_envelope("Product", [{"number": "P-1", "name": "One"}]), request=request)
    if "/licensee/" in path:
        return httpx.Response(200, json=envelope("Licensee", {"number": path.rsplit("/", 1)[1]}), request=request)
    raise AssertionError(f"unexpected {request.method} {request.url}")


class _MockClient(httpx.Client):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = httpx.MockTransport(_handler)
        super().__init__(*args, **kwargs)


class _MockAsyncClient(httpx.AsyncClient):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = httpx.MockTransport(_handler)
        super().__init__(*args, **kwargs)


@pytest.fixture(autouse=True)
def _mock_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "Client", _MockClient)
    monkeypatch.setattr(httpx, "AsyncClient", _MockAsyncClient)


def test_doc_has_three_usage_examples():
    assert len(_usage_examples()) == 3


def test_sync_example(capsys):
    exec(_usage_examples()[0], {})
    assert capsys.readouterr().out == "valid: True\nP-1\n"


def test_async_example(capsys):
    exec(_usage_examples()[1], {"__name__": "docs_example"})
    assert capsys.readouterr().out == "valid: True\nP-1\n['CUSTOMER-1', 'CUSTOMER-2']\n"


async def test_shared_pool_example():
    namespace: dict[str, Any] = {}
    exec(_usage_examples()[2], namespace)
    pool = namespace["pool"]
    try:
        assert await namespace["product_names"]() == ["One"]
        assert not pool.is_closed
    finally:
        await pool.aclose()
