#!/usr/bin/env python
"""Offline audit of the NetLicensing client against the OpenAPI spec.

Reads ``tests/fixtures/netlicensing.yaml`` and the installed ``netlicensing`` package and prints (or writes
with ``--write``) the Markdown report ``docs/spec-coverage.md``. Deterministic: no network, no timestamps.

Usage:
    uv run --with pyyaml python scripts/audit_spec.py            # print to stdout
    uv run --with pyyaml python scripts/audit_spec.py --write    # regenerate docs/spec-coverage.md
"""

from __future__ import annotations

import re
import sys
import warnings
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "tests" / "fixtures" / "netlicensing.yaml"
DOC_PATH = ROOT / "docs" / "spec-coverage.md"
FINDINGS_MARKER = "<!-- audit-findings: hand-written below, preserved by --write -->"
HTTP_METHODS = ("get", "post", "put", "delete", "patch")

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from netlicensing import models as m  # noqa: E402
from netlicensing.models.base import NetLicensingModel  # noqa: E402

# entity -> (response item schema, request form schema, model class)
ENTITIES: dict[str, tuple[str, str | None, type[NetLicensingModel]]] = {
    "Product": ("ProductItem", "ProductForm", m.Product),
    "ProductModule": ("ProductModuleItem", "ProductModuleForm", m.ProductModule),
    "LicenseTemplate": ("LicenseTemplateItem", "LicenseTemplateForm", m.LicenseTemplate),
    "Licensee": ("LicenseeItem", "LicenseeForm", m.Licensee),
    "License": ("LicenseItem", "LicenseForm", m.License),
    "Transaction": ("TransactionItem", "TransactionForm", m.Transaction),
    "Token": ("TokenItem", "TokenForm", m.Token),
    "PaymentMethod": ("PaymentMethodItem", None, m.PaymentMethod),
    "Bundle": ("BundleItem", "BundleForm", m.Bundle),
    "Notification": ("NotificationItem", "NotificationForm", m.Notification),
}

# spec enum schema (or (schema, property)) -> client enum class (None = client has no enum, uses str)
ENUMS: dict[str, Any] = {
    "Currency": None,
    "LicenseType": m.LicenseType,
    "LicensingModel": m.LicensingModel,
    "TokenType": m.TokenType,
    "ApiKeyRole": m.ApiKeyRole,
    "TransactionStatus": m.TransactionStatus,
    "TransactionSource": m.TransactionSource,
    "PaymentMethodEnum": m.PaymentMethodType,
    "TimeVolumePeriod": m.TimeVolumePeriod,
    "ProductForm.licenseeSecretMode": m.LicenseeSecretMode,
    "ProductForm.vatMode": m.VatMode,
    "ProductModuleForm.nodeSecretMode": m.NodeSecretMode,
    "LicenseTemplateForm.discountType": m.DiscountType,
    "NotificationForm.protocol": m.NotificationProtocol,
    "TokenForm.action": None,
    "ValidationForm.action": None,
}


def load_spec() -> dict[str, Any]:
    with SPEC_PATH.open(encoding="utf-8") as fh:
        spec: dict[str, Any] = yaml.safe_load(fh)
    return spec


def operations(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Every spec operation as ``{operationId, method, path, deprecated, success}`` sorted by path then method."""
    out: list[dict[str, Any]] = []
    for path, item in spec["paths"].items():
        for method in HTTP_METHODS:
            op = item.get(method)
            if op is None:
                continue
            success = sorted(code for code in op["responses"] if str(code).startswith("2"))
            out.append(
                {
                    "operationId": op["operationId"],
                    "method": method.upper(),
                    "path": path,
                    "deprecated": bool(op.get("deprecated")),
                    "success": [str(c) for c in success],
                }
            )
    return sorted(out, key=lambda o: (o["path"], o["method"]))


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """Flatten ``$ref``/``allOf`` into one dict with merged ``properties``."""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return _resolve(spec, spec["components"]["schemas"][name])
    merged: dict[str, Any] = {k: v for k, v in schema.items() if k != "allOf"}
    props: dict[str, Any] = dict(schema.get("properties", {}))
    for part in schema.get("allOf", []):
        resolved = _resolve(spec, part)
        props.update(resolved.get("properties", {}))
    merged["properties"] = props
    return merged


def form_properties(spec: dict[str, Any], schema_name: str) -> list[str]:
    return sorted(_resolve(spec, {"$ref": f"#/components/schemas/{schema_name}"})["properties"])


def response_properties(spec: dict[str, Any], schema_name: str) -> list[str]:
    return list(spec["components"]["schemas"][schema_name]["x-netlicensing-properties"])


def _dummy(model: type[NetLicensingModel], field: str) -> Any:
    ann = str(model.model_fields[field].annotation)
    if field == "discounts":
        return [m.ProductDiscount(total_price=1, currency="EUR", amount_fix=1)]
    if "list[" in ann:
        return ["x"]
    return "x"


def sent_keys(model: type[NetLicensingModel]) -> tuple[dict[str, str], list[str]]:
    """For each model field: the form key it is sent under (or none when ``to_form`` drops it)."""
    sent: dict[str, str] = {}
    dropped: list[str] = []
    for name, info in model.model_fields.items():
        alias = info.alias or name
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            instance = model.model_construct(**{name: _dummy(model, name)})
            form = instance.to_form()
        if alias in form:
            sent[alias] = alias
        elif form:
            sent[alias] = ",".join(sorted(form))
        else:
            dropped.append(alias)
    return sent, sorted(dropped)


def model_aliases(model: type[NetLicensingModel]) -> set[str]:
    out: set[str] = set()
    for name, info in model.model_fields.items():
        out.add(info.alias or name)
        choices = getattr(info.validation_alias, "choices", None)
        if choices:
            out.update(str(c) for c in choices)
    return out


def enum_values(spec: dict[str, Any], key: str) -> list[str]:
    if "." in key:
        schema_name, prop = key.split(".")
        props = _resolve(spec, {"$ref": f"#/components/schemas/{schema_name}"})["properties"]
        node = props[prop]
        if "enum" not in node:
            for part in node.get("allOf", []):
                if "enum" in part:
                    node = part
        return [str(v) for v in node["enum"]]
    return [str(v) for v in spec["components"]["schemas"][key]["enum"]]


def spec_notification_events(spec: dict[str, Any]) -> list[str]:
    desc = spec["components"]["schemas"]["NotificationForm"]["allOf"][1]["properties"]["events"]["description"]
    return re.findall(r"[A-Z][A-Z_]+[A-Z]", desc.split("Values:", 1)[1])


def render(spec: dict[str, Any], implemented: dict[tuple[str, str], str], skipped: dict[tuple[str, str], str]) -> str:
    ops = operations(spec)
    lines: list[str] = ["# NetLicensing spec coverage", ""]
    lines += [
        "Generated by `scripts/audit_spec.py` from `tests/fixtures/netlicensing.yaml`. Do not edit by hand;",
        "re-run `uv run --with pyyaml python scripts/audit_spec.py --write`. The `IMPLEMENTED` map lives in",
        '`tests/test_spec_coverage.py`. Everything above the findings marker is generated; the "Audit findings"',
        "section below it is hand-written and preserved.",
        "",
        "## Operations",
        "",
        "| operationId | method | path | success | client method |",
        "|---|---|---|---|---|",
    ]
    missing = 0
    for op in ops:
        key = (op["method"], op["path"])
        if key in implemented:
            where = f"`{implemented[key]}`"
        elif key in skipped:
            where = f"SKIPPED ({skipped[key]})"
        else:
            where = "**MISSING**"
            missing += 1
        lines.append(f"| {op['operationId']} | {op['method']} | `{op['path']}` | {'/'.join(op['success'])} | {where} |")
    lines += ["", f"Operations in spec: {len(ops)}. Missing: {missing}.", ""]

    lines += ["## Properties per entity", ""]
    for entity, (item_schema, form_schema, model) in ENTITIES.items():
        resp = response_properties(spec, item_schema)
        form = form_properties(spec, form_schema) if form_schema else []
        aliases = model_aliases(model)
        sent, dropped = sent_keys(model)
        lines += [f"### {entity}", ""]
        lines.append(f"- response properties (`{item_schema}`): {', '.join(resp)}")
        lines.append(f"- form properties (`{form_schema}`): {', '.join(form) if form else '(no request form in spec)'}")
        lines.append(f"- model fields (aliases): {', '.join(sorted(aliases))}")
        lines.append(f"- response properties not on model (land in `model_extra`): {_fmt(set(resp) - aliases)}")
        lines.append(f"- form properties not on model (only via kwargs/extra): {_fmt(set(form) - aliases)}")
        lines.append(f"- model fields in neither response nor form: {_fmt(aliases - set(resp) - set(form))}")
        lines.append(f"- fields dropped by `to_form()`: {_fmt(set(dropped))}")
        lines.append(f"- dropped but accepted by the form schema: {_fmt(set(dropped) & set(form))}")
        remapped = {k: v for k, v in sent.items() if k != v}
        lines.append(f"- fields sent under a different key: {_fmt_map(remapped)}")
        lines.append("")

    lines += [
        "## Enums",
        "",
        "| spec enum | spec values | client enum | missing in client | extra in client |",
        "|---|---|---|---|---|",
    ]
    for key, cls in ENUMS.items():
        spec_vals = enum_values(spec, key)
        lines.append(_enum_row(key, spec_vals, cls))
    lines.append(
        _enum_row("NotificationForm.events (description)", spec_notification_events(spec), m.NotificationEvent)
    )
    lines.append("")
    return "\n".join(lines)


def _enum_row(key: str, spec_vals: list[str], cls: type[Enum] | None) -> str:
    if cls is None:
        return f"| {key} | {', '.join(spec_vals)} | (none, plain `str`) | n/a | n/a |"
    client_vals = [str(e.value) for e in cls]
    miss = [v for v in spec_vals if v not in client_vals]
    extra = [v for v in client_vals if v not in spec_vals]
    return f"| {key} | {', '.join(spec_vals)} | `{cls.__name__}` | {_fmt(set(miss))} | {_fmt(set(extra))} |"


def _fmt(values: set[str]) -> str:
    return ", ".join(sorted(values)) if values else "none"


def _fmt_map(values: dict[str, str]) -> str:
    return ", ".join(f"{k} -> {v}" for k, v in sorted(values.items())) if values else "none"


def main(argv: list[str]) -> int:
    from tests.test_spec_coverage import IMPLEMENTED, INTENTIONALLY_SKIPPED

    text = render(load_spec(), IMPLEMENTED, INTENTIONALLY_SKIPPED)
    if "--write" in argv:
        if DOC_PATH.exists() and FINDINGS_MARKER in DOC_PATH.read_text(encoding="utf-8"):
            kept = DOC_PATH.read_text(encoding="utf-8").split(FINDINGS_MARKER, 1)[1]
            text = text + "\n" + FINDINGS_MARKER + kept.rstrip("\n")
        DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
        DOC_PATH.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {DOC_PATH.relative_to(ROOT)}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
