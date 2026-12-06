"""Command-line demo of the NetLicensing Python client.

Subcommands: ``validate``, ``shop-token``, ``lifecycle`` and ``offline-validate``. Without credentials (flags or
``NETLICENSING_*`` environment variables) the public ``demo:demo`` account is used.

Every command is a function that takes a client, so tests can run them against a mock transport; ``main`` accepts
``client_factory`` / ``async_client_factory`` hooks for the same purpose.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from netlicensing import (
    AsyncNetLicensingClient,
    LicenseType,
    LicensingModel,
    NetLicensingClient,
    NetLicensingConfig,
    NetLicensingError,
    NetLicensingNotFoundError,
    ValidationResult,
    verify_validation_file,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
DEMO_USER = "demo"

ClientFactory = Callable[[NetLicensingConfig], NetLicensingClient]
AsyncClientFactory = Callable[[NetLicensingConfig], AsyncNetLicensingClient]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NetLicensing Python client demo")
    auth = parser.add_argument_group("connection (default: the public demo:demo account)")
    auth.add_argument("--api-key", help="API key (env: NETLICENSING_API_KEY)")
    auth.add_argument("--username", help="username (env: NETLICENSING_USERNAME)")
    auth.add_argument("--password", help="password (env: NETLICENSING_PASSWORD)")
    auth.add_argument("--base-url", help="API base URL (env: NETLICENSING_BASE_URL)")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="validate a licensee")
    validate.add_argument("licensee_number")
    validate.add_argument("--product-number")
    validate.add_argument("--module", dest="product_module_number")
    validate.add_argument("--node-secret")
    validate.add_argument("--session-id")
    validate.add_argument("--action")
    validate.add_argument("--async", dest="use_async", action="store_true", help="use AsyncNetLicensingClient")

    shop = sub.add_parser("shop-token", help="create a NetLicensing Shop token and print its URL")
    shop.add_argument("licensee_number")
    shop.add_argument("--product-number")
    shop.add_argument("--license-template-number")
    shop.add_argument("--success-url")
    shop.add_argument("--cancel-url")

    sub.add_parser("lifecycle", help="create product, module, template, licensee and license, validate, clean up")

    offline = sub.add_parser("offline-validate", help="verify a signed validation file offline (needs [xmldsig])")
    offline.add_argument("--file", type=Path, default=DATA_DIR / "Isb-DEMO.xml")
    offline.add_argument("--public-key", type=Path, default=DATA_DIR / "rsa_public.pem")
    return parser


def make_config(args: argparse.Namespace, err: TextIO) -> NetLicensingConfig:
    """Flags, then environment, then the public demo account when nothing identifies a vendor."""

    config = NetLicensingConfig.from_env(
        api_key=args.api_key, username=args.username, password=args.password, base_url=args.base_url
    )
    if not config.has_auth:
        print("No credentials given: using the public demo:demo account.", file=err)
        config = dataclasses.replace(config, username=DEMO_USER, password=DEMO_USER)
    return config


def describe_ttl(ttl: object, now: datetime | None = None) -> str:
    """``ttl`` is an ``int``, an aware ``datetime``, a ``str`` or ``None``."""

    if isinstance(ttl, datetime):
        stale = ttl < (now or datetime.now(UTC))
        return f"{ttl.isoformat()} ({'EXPIRED' if stale else 'still valid'})"
    return "none" if ttl is None else str(ttl)


def print_validation(result: ValidationResult, out: TextIO) -> None:
    print(f"overall: {'VALID' if result.is_valid() else 'NOT VALID'}", file=out)
    for item in result.validations:
        print(
            f"  module {item.product_module_number}: valid={item.valid} "
            f"model={item.licensing_model} type={item.license_type}",
            file=out,
        )
    print(f"ttl: {describe_ttl(result.ttl)}", file=out)


def module_parameters(args: argparse.Namespace) -> dict[str, dict[str, Any] | None] | None:
    if not args.product_module_number:
        return None
    values = {"nodeSecret": args.node_secret, "sessionId": args.session_id, "action": args.action}
    return {args.product_module_number: {k: v for k, v in values.items() if v is not None}}


def cmd_validate(client: NetLicensingClient, args: argparse.Namespace, out: TextIO) -> int:
    result = client.licensees.validate(
        args.licensee_number,
        product_number=args.product_number,
        product_module_parameters=module_parameters(args),
    )
    print_validation(result, out)
    return 0


async def cmd_validate_async(client: AsyncNetLicensingClient, args: argparse.Namespace, out: TextIO) -> int:
    async with client:
        result = await client.licensees.validate(
            args.licensee_number,
            product_number=args.product_number,
            product_module_parameters=module_parameters(args),
        )
    print_validation(result, out)
    return 0


def cmd_shop_token(client: NetLicensingClient, args: argparse.Namespace, out: TextIO) -> int:
    token = client.tokens.create_shop_token(
        args.licensee_number,
        product_number=args.product_number,
        license_template_number=args.license_template_number,
        success_url=args.success_url,
        cancel_url=args.cancel_url,
    )
    print(f"shop token {token.number}", file=out)
    print(f"shop URL: {token.shop_url}", file=out)
    return 0


def cmd_lifecycle(client: NetLicensingClient, args: argparse.Namespace, out: TextIO) -> int:
    """Create the whole chain, validate it, and delete everything created, even on failure."""

    suffix = uuid.uuid4().hex[:8]
    product, module, template, licensee, lic = (f"DEMO-{kind}-{suffix}" for kind in "PMTLX")
    created: list[tuple[str, Any, str, bool]] = []  # (label, service, number, force_cascade)
    exit_code = 0
    try:
        client.products.create(number=product, name="Demo product", active=True)
        created.append(("product", client.products, product, True))
        print(f"created product {product}", file=out)

        client.product_modules.create(
            product_number=product,
            number=module,
            name="Demo module",
            licensing_model=LicensingModel.TRY_AND_BUY,
            active=True,
        )
        created.append(("module", client.product_modules, module, False))
        print(f"created module {module}", file=out)

        client.license_templates.create(
            product_module_number=module,
            number=template,
            name="Demo template",
            license_type=LicenseType.FEATURE,
            price="0",
            currency="EUR",
            active=True,
        )
        created.append(("template", client.license_templates, template, True))
        print(f"created license template {template}", file=out)

        client.licensees.create(product_number=product, number=licensee, name="Demo licensee")
        created.append(("licensee", client.licensees, licensee, True))
        print(f"created licensee {licensee}", file=out)

        client.licenses.create(licensee_number=licensee, license_template_number=template, number=lic, active=True)
        created.append(("license", client.licenses, lic, True))
        print(f"created license {lic}", file=out)

        print_validation(client.licensees.validate(licensee, product_number=product), out)
    except NetLicensingError as error:
        print(f"lifecycle failed: {error}", file=out)
        exit_code = 1
    finally:
        failures = _cleanup(created, out)
    if failures:
        print(f"CLEANUP INCOMPLETE, delete by hand: {', '.join(failures)}", file=out)
        exit_code = 1
    return exit_code


def _cleanup(created: list[tuple[str, Any, str, bool]], out: TextIO) -> list[str]:
    failures: list[str] = []
    for label, service, number, cascade in reversed(created):
        try:
            service.delete(number, force_cascade=cascade)
            print(f"deleted {label} {number}", file=out)
        except NetLicensingNotFoundError:
            print(f"{label} {number} was already gone", file=out)
        except Exception as error:  # keep deleting the rest; report what is left
            print(f"could not delete {label} {number}: {error}", file=out)
            failures.append(f"{label} {number}")
    return failures


def cmd_offline_validate(args: argparse.Namespace, out: TextIO) -> int:
    try:
        result = verify_validation_file(args.file.read_bytes(), args.public_key.read_bytes())
    except ImportError as error:
        print(f"offline-validate needs the xmldsig extra: {error}", file=out)
        return 2
    except OSError as error:
        print(f"cannot read input: {error}", file=out)
        return 2
    except NetLicensingError as error:
        print(f"REJECTED: {error}", file=out)
        return 1
    print(f"signature OK ({args.file.name})", file=out)
    print_validation(result, out)
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    client_factory: ClientFactory | None = None,
    async_client_factory: AsyncClientFactory | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = out or sys.stdout, err or sys.stderr
    args = build_parser().parse_args(argv)
    if args.command == "offline-validate":
        return cmd_offline_validate(args, out)
    config = make_config(args, err)
    try:
        if args.command == "validate" and args.use_async:
            async_factory = async_client_factory or (lambda cfg: AsyncNetLicensingClient(config=cfg))
            return asyncio.run(cmd_validate_async(async_factory(config), args, out))
        factory = client_factory or (lambda cfg: NetLicensingClient(config=cfg))
        with factory(config) as client:
            if args.command == "validate":
                return cmd_validate(client, args, out)
            if args.command == "shop-token":
                return cmd_shop_token(client, args, out)
            return cmd_lifecycle(client, args, out)
    except NetLicensingError as error:
        print(f"error: {type(error).__name__}: {error}", file=err)
        return 1


if __name__ == "__main__":
    sys.exit(main())
