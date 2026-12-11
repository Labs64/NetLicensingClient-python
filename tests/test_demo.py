"""Run every subcommand of demo/app.py against a mock transport (no network)."""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from netlicensing import AsyncNetLicensingClient, NetLicensingClient
from tests.conftest import envelope, validation_envelope
from tests.xmldsig_helpers import needs_extra, sign, signing_key_pem, unsigned_nlic

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("demo_app", ROOT / "demo" / "app.py")
assert _spec and _spec.loader
demo = importlib.util.module_from_spec(_spec)
sys.modules["demo_app"] = demo
_spec.loader.exec_module(demo)

BASE = "https://example.test/core/v2/rest"


def run(argv: list[str], handler: Any = None, *, async_handler: Any = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = demo.main(
        argv,
        client_factory=lambda cfg: NetLicensingClient(
            config=cfg.__class__(**{**_fields(cfg), "base_url": BASE, "retry_backoff": 0}),
            transport=httpx.MockTransport(handler),
        ),
        async_client_factory=lambda cfg: AsyncNetLicensingClient(
            config=cfg.__class__(**{**_fields(cfg), "base_url": BASE, "retry_backoff": 0}),
            transport=httpx.MockTransport(async_handler or handler),
        ),
        out=out,
        err=err,
    )
    return code, out.getvalue(), err.getvalue()


def _fields(cfg: Any) -> dict[str, Any]:
    import dataclasses

    return {f.name: getattr(cfg, f.name) for f in dataclasses.fields(cfg)}


def lifecycle_handler(seen: list[tuple[str, str]], fail_on: str | None = None, fail_delete: str | None = None) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/core/v2/rest/")
        seen.append((request.method, path))
        if request.method == "DELETE":
            if fail_delete and path.startswith(fail_delete):
                return httpx.Response(500, text="boom", request=request)
            return httpx.Response(204, request=request)
        if path.endswith("/validate"):
            return httpx.Response(200, json=validation_envelope(True), request=request)
        if fail_on and path == fail_on:
            return httpx.Response(
                400,
                json={"infos": {"info": [{"id": "X", "type": "ERROR", "value": "nope"}]}},
                request=request,
            )
        item = {
            "product": "Product",
            "productmodule": "ProductModule",
            "licensetemplate": "LicenseTemplate",
            "licensee": "Licensee",
            "license": "License",
        }[path]
        return httpx.Response(200, json=envelope(item, {"number": "X-1"}), request=request)

    return handler


def test_default_credentials_are_the_demo_account(monkeypatch):
    for name in ("API_KEY", "USERNAME", "PASSWORD"):
        monkeypatch.delenv(f"NETLICENSING_{name}", raising=False)
    auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth.append(request.headers["Authorization"])
        return httpx.Response(200, json=validation_envelope(True), request=request)

    code, out, err = run(["validate", "C-1"], handler)
    assert code == 0 and "demo:demo" in err
    assert auth[0].startswith("Basic ")
    import base64

    assert base64.b64decode(auth[0].split()[1]) == b"demo:demo"


def test_validate_prints_modules():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=validation_envelope(True), request=request)

    code, out, _ = run(
        ["validate", "C-1", "--product-number", "P-1", "--module", "MOD-1", "--node-secret", "n"], handler
    )
    assert code == 0
    assert "overall: VALID" in out and "module MOD-1" in out and "ttl: 1440" in out
    assert b"nodeSecret0=n" in seen[0].content


def test_validate_async():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=validation_envelope(False), request=request)

    code, out, _ = run(["validate", "C-1", "--async"], handler)
    assert code == 0 and "overall: NOT VALID" in out


def test_api_error_exit_code():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"infos": {"info": [{"id": "NotFoundException", "type": "ERROR", "value": "gone"}]}},
            request=request,
        )

    code, _, err = run(["validate", "C-1"], handler)
    assert code == 1 and "NetLicensingNotFoundError" in err


def test_shop_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=envelope("Token", {"number": "T-1", "shopURL": "https://shop.test/x"}), request=request
        )

    code, out, _ = run(["shop-token", "C-1", "--product-number", "P-1"], handler)
    assert code == 0 and "https://shop.test/x" in out


def test_lifecycle_creates_validates_and_deletes_everything():
    seen: list[tuple[str, str]] = []
    code, out, _ = run(["lifecycle"], lifecycle_handler(seen))
    assert code == 0
    creates = [p for m, p in seen if m == "POST" and not p.endswith("/validate")]
    assert creates == ["product", "productmodule", "licensetemplate", "licensee", "license"]
    deletes = [p.split("/")[0] for m, p in seen if m == "DELETE"]
    assert deletes == ["license", "licensee", "licensetemplate", "productmodule", "product"]
    assert "overall: VALID" in out
    assert all(p.split("/")[-1].startswith("DEMO-") for m, p in seen if m == "DELETE")


def test_lifecycle_cleans_up_when_a_step_fails():
    seen: list[tuple[str, str]] = []
    code, out, _ = run(["lifecycle"], lifecycle_handler(seen, fail_on="licensee"))
    assert code == 1 and "lifecycle failed" in out
    deletes = [p.split("/")[0] for m, p in seen if m == "DELETE"]
    assert deletes == ["licensetemplate", "productmodule", "product"]


def test_lifecycle_reports_incomplete_cleanup():
    seen: list[tuple[str, str]] = []
    code, out, _ = run(["lifecycle"], lifecycle_handler(seen, fail_delete="licensee/"))
    assert code == 1 and "CLEANUP INCOMPLETE" in out and "licensee DEMO-L-" in out
    assert [p.split("/")[0] for m, p in seen if m == "DELETE"][-1] == "product"  # kept deleting the rest


@needs_extra
def test_offline_validate_reports_signature_and_stale_ttl():
    code, out, _ = run(["offline-validate"])
    assert code == 0
    assert "signature OK" in out and "overall: VALID" in out and "EXPIRED" in out


@needs_extra
def test_offline_validate_rejects_wrong_key():
    wrong = ROOT / "tests" / "fixtures" / "xmldsig" / "rsa_public_wrong.pem"
    code, out, _ = run(["offline-validate", "--public-key", str(wrong)])
    assert code == 1 and "REJECTED" in out


def signed_handler(seen: list[httpx.Request]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/core/v2/rest/")
        seen.append(request)
        if request.method == "DELETE":
            return httpx.Response(204, request=request)
        if path == "token":
            return httpx.Response(
                200, json=envelope("Token", {"number": "AK-1", "tokenType": "APIKEY"}), request=request
            )
        if path.endswith("/validate"):
            assert request.headers["Accept"] == "application/xml"
            signed = sign(unsigned_nlic())  # with the key the test passes as --private-key
            return httpx.Response(200, content=signed, headers={"Content-Type": "application/xml"}, request=request)
        item = {
            "product": "Product",
            "productmodule": "ProductModule",
            "licensetemplate": "LicenseTemplate",
            "licensee": "Licensee",
            "license": "License",
        }[path]
        return httpx.Response(200, json=envelope(item, {"number": "X-1"}), request=request)

    return handler


@needs_extra
def test_signed_validate_verifies_online_and_cleans_up(tmp_path):
    from tests.conftest import form_body

    seen: list[httpx.Request] = []
    private_key = tmp_path / "private.pem"
    private_key.write_bytes(signing_key_pem())
    code, out, _ = run(["signed-validate", "--private-key", str(private_key)], signed_handler(seen))
    assert code == 0
    assert "signature OK" in out and "overall: VALID" in out
    assert "a different public key is refused as expected" in out

    token_request = next(request for request in seen if request.url.path.endswith("/token"))
    assert form_body(token_request)["privateKey"] == private_key.read_text()

    deletes = [request.url.path.split("/")[-2] for request in seen if request.method == "DELETE"]
    assert deletes == ["token", "license", "licensee", "licensetemplate", "productmodule", "product"]
    chain = [request.url.path.split("/")[-1] for request in seen if request.method == "DELETE"][1:]
    assert all(number.startswith("DEMO-") for number in chain)


def test_signed_validate_says_when_the_extra_is_missing(monkeypatch):
    def missing() -> None:
        raise ImportError('install "netlicensing-client[xmldsig]"')

    monkeypatch.setattr(demo, "_new_key_pair", missing)
    code, out, _ = run(["signed-validate"], signed_handler([]))
    assert code == 2 and "xmldsig extra" in out


def test_signed_validate_reports_an_unreadable_key(tmp_path):
    code, out, _ = run(["signed-validate", "--private-key", str(tmp_path / "nope.pem")], signed_handler([]))
    assert code == 2 and "cannot read the key pair" in out


@needs_extra
def test_signed_validate_reports_an_encrypted_key(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    path = tmp_path / "encrypted.pem"
    path.write_bytes(
        rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(b"test-passphrase"),
        )
    )
    seen: list[httpx.Request] = []
    code, out, _ = run(["signed-validate", "--private-key", str(path)], signed_handler(seen))
    assert code == 2 and "cannot read the key pair" in out
    assert seen == []


def test_offline_validate_says_when_the_extra_is_missing(monkeypatch):
    def missing(*args: Any) -> None:
        raise ImportError('install "netlicensing-client[xmldsig]"')

    monkeypatch.setattr(demo, "verify_validation_file", missing)
    code, out, _ = run(["offline-validate"])
    assert code == 2 and "xmldsig extra" in out


def test_offline_validate_missing_file(tmp_path):
    code, out, _ = run(["offline-validate", "--file", str(tmp_path / "nope.xml")])
    assert code == 2 and "cannot read" in out


def test_describe_ttl_variants():
    from datetime import UTC, datetime, timedelta

    assert demo.describe_ttl(None) == "none"
    assert demo.describe_ttl(60) == "60"
    assert "still valid" in demo.describe_ttl(datetime.now(UTC) + timedelta(days=1))


def test_parser_requires_a_command():
    with pytest.raises(SystemExit):
        demo.build_parser().parse_args([])
