"""Run the examples of docs/xmldsig.md against a mock transport returning the signed Java demo file."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.xmldsig_helpers import FIXTURES, fixture, needs_extra

DOC = Path(__file__).resolve().parents[1] / "docs" / "xmldsig.md"
SEEN: list[httpx.Request] = []


def _examples() -> list[str]:
    section = DOC.read_text(encoding="utf-8").split("## Examples", 1)[1]
    return re.findall(r"```python\n(.*?)```", section, flags=re.DOTALL)


def _handler(request: httpx.Request) -> httpx.Response:
    SEEN.append(request)
    assert request.url.path.endswith("/licensee/CUSTOMER-1/validate")
    return httpx.Response(200, content=fixture("Isb-DEMO.xml"), headers={"Content-Type": "application/xml"})


class _MockClient(httpx.Client):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = httpx.MockTransport(_handler)
        super().__init__(*args, **kwargs)


class _MockAsyncClient(httpx.AsyncClient):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = httpx.MockTransport(_handler)
        super().__init__(*args, **kwargs)


@pytest.fixture(autouse=True)
def _environment(monkeypatch: pytest.MonkeyPatch) -> None:
    SEEN.clear()
    monkeypatch.setattr(httpx, "Client", _MockClient)
    monkeypatch.setattr(httpx, "AsyncClient", _MockAsyncClient)
    monkeypatch.chdir(FIXTURES)  # the examples read rsa_public.pem and Isb-DEMO.xml


def test_doc_has_three_examples():
    assert len(_examples()) == 3


@needs_extra
def test_online_sync_example(capsys):
    exec(_examples()[0], {})
    assert capsys.readouterr().out == "valid: True\n"
    assert SEEN[0].headers["Accept"] == "application/xml"


@needs_extra
def test_online_async_example(capsys):
    exec(_examples()[1], {"__name__": "docs_example"})
    assert capsys.readouterr().out == "valid: True\n"
    assert SEEN[0].headers["Accept"] == "application/xml"


@needs_extra
def test_offline_example(capsys, monkeypatch, tmp_path):
    exec(_examples()[2], {})
    assert capsys.readouterr().out == "valid: True Msb-DEMO\n"
    # The same example with another public key is rejected.
    (tmp_path / "Isb-DEMO.xml").write_bytes(fixture("Isb-DEMO.xml"))
    (tmp_path / "rsa_public.pem").write_bytes(fixture("rsa_public_wrong.pem"))
    monkeypatch.chdir(tmp_path)
    exec(_examples()[2], {})
    assert capsys.readouterr().out.startswith("rejected: Signature does not verify")
