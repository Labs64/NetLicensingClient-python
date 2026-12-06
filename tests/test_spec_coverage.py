"""Check that every operation in the OpenAPI spec has a client method."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

SPEC_PATH = Path(__file__).parent / "fixtures" / "netlicensing.yaml"

# (METHOD, spec path) -> dotted attribute path on NetLicensingClient. Hand-maintained.
IMPLEMENTED: dict[tuple[str, str], str] = {}
for _attr, _path, _param in [
    ("products", "/product", "productNumber"),
    ("product_modules", "/productmodule", "productModuleNumber"),
    ("license_templates", "/licensetemplate", "licenseTemplateNumber"),
    ("licensees", "/licensee", "licenseeNumber"),
    ("licenses", "/license", "licenseNumber"),
    ("bundles", "/bundle", "bundleNumber"),
    ("notifications", "/notification", "notificationNumber"),
]:
    IMPLEMENTED[("GET", _path)] = f"{_attr}.list"
    IMPLEMENTED[("POST", _path)] = f"{_attr}.create"
    IMPLEMENTED[("GET", f"{_path}/{{{_param}}}")] = f"{_attr}.get"
    IMPLEMENTED[("POST", f"{_path}/{{{_param}}}")] = f"{_attr}.update"
    IMPLEMENTED[("DELETE", f"{_path}/{{{_param}}}")] = f"{_attr}.delete"
IMPLEMENTED.update(
    {
        ("GET", "/transaction"): "transactions.list",
        ("POST", "/transaction"): "transactions.create",
        ("GET", "/transaction/{transactionNumber}"): "transactions.get",
        ("POST", "/transaction/{transactionNumber}"): "transactions.update",
        ("GET", "/token"): "tokens.list",
        ("POST", "/token"): "tokens.create",
        ("GET", "/token/{tokenNumber}"): "tokens.get",
        ("DELETE", "/token/{tokenNumber}"): "tokens.delete",
        ("GET", "/paymentmethod"): "payment_methods.list",
        ("GET", "/paymentmethod/{paymentMethodNumber}"): "payment_methods.get",
        ("POST", "/paymentmethod/{paymentMethodNumber}"): "payment_methods.update",
        ("POST", "/licensee/{licenseeNumber}/validate"): "licensees.validate",
        ("POST", "/licensee/{licenseeNumber}/transfer"): "licensees.transfer",
        ("POST", "/bundle/{bundleNumber}/obtain"): "bundles.obtain",
        ("GET", "/utility/licensingModels"): "utility.list_licensing_models",
        ("GET", "/utility/licenseTypes"): "utility.list_license_types",
        ("GET", "/utility/countries"): "utility.list_countries",
        ("GET", "/utility/currencies"): "utility.list_currencies",
        ("POST", "/product/{productNumber}/discount/{promoCode}/resolve"): "products.resolve_discount",
        ("GET", "/transaction/{transactionNumber}/sendorderconfirmation"): "transactions.send_order_confirmation",
        ("GET", "/licensingmodel/PricingTable/render"): "licensing_models.render_pricing_table",
        ("GET", "/reporting/{reportName}"): "reporting.get",
    }
)

# Deliberately not implemented, with the reason.
INTENTIONALLY_SKIPPED: dict[tuple[str, str], str] = {
    ("GET", "/licensee/{licenseeNumber}/validate"): "deprecated GET form of validate; POST is implemented",
}


def spec_operations() -> set[tuple[str, str]]:
    spec: dict[str, Any] = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    return {
        (method.upper(), path)
        for path, item in spec["paths"].items()
        for method in ("get", "post", "put", "delete", "patch")
        if method in item
    }


def test_every_spec_operation_is_implemented() -> None:
    missing = sorted(spec_operations() - set(IMPLEMENTED) - set(INTENTIONALLY_SKIPPED))
    assert not missing, f"spec operations without a client method: {missing}"


def test_implemented_map_matches_spec_and_client(make_client: Any) -> None:
    ops = spec_operations()
    assert set(IMPLEMENTED) <= ops, f"IMPLEMENTED has operations not in the spec: {sorted(set(IMPLEMENTED) - ops)}"
    assert set(INTENTIONALLY_SKIPPED) <= ops
    assert not set(IMPLEMENTED) & set(INTENTIONALLY_SKIPPED)
    client = make_client(lambda request: None)
    for dotted in IMPLEMENTED.values():
        target: Any = client
        for part in dotted.split("."):
            target = getattr(target, part)
        assert callable(target), dotted
