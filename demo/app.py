"""Command-line demo of the NetLicensing Python client.

Subcommands: ``validate``, ``shop-token``, ``lifecycle``, ``signed-validate`` and ``offline-validate``. Without
credentials (flags or ``NETLICENSING_*`` environment variables) the public ``demo:demo`` account is used.

The steps link to the RESTful API wiki, so the code can be read next to the docs:

- products           https://netlicensing.io/wiki/product-services#create-product
- product modules    https://netlicensing.io/wiki/product-module-services#create-product-module
- license templates  https://netlicensing.io/wiki/license-template-services#create-license-template
- licensees          https://netlicensing.io/wiki/licensee-services#create-licensee
- licenses           https://netlicensing.io/wiki/license-services#create-license
- validate           https://netlicensing.io/wiki/licensee-services#validate-licensee
- tokens             https://netlicensing.io/wiki/token-services#create-token
- signing            https://netlicensing.io/wiki/signing-the-response
- authentication     https://netlicensing.io/wiki/security

Every command is a function that takes a client, so tests can run them against a mock transport; ``main`` accepts
``client_factory`` / ``async_client_factory`` hooks for the same purpose.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

import httpx

from netlicensing import (
    ApiKeyRole,
    AsyncNetLicensingClient,
    LicenseType,
    LicensingModel,
    NetLicensingClient,
    NetLicensingConfig,
    NetLicensingError,
    NetLicensingNotFoundError,
    NetLicensingSignatureError,
    ValidationResult,
    verify_validation_file,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
DEMO_USER = "demo"

ClientFactory = Callable[[NetLicensingConfig], NetLicensingClient]
AsyncClientFactory = Callable[[NetLicensingConfig], AsyncNetLicensingClient]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NetLicensing Python client demo")
    # https://netlicensing.io/wiki/security#authentication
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

    signed = sub.add_parser(
        "signed-validate", help="validate online with a signed response (needs [xmldsig]); creates and deletes data"
    )
    signed.add_argument(
        "--private-key",
        type=Path,
        help="PEM file with the vendor private key to attach to the API key (default: a fresh 2048-bit key pair)",
    )
    signed.add_argument(
        "--public-key", type=Path, help="PEM file with the vendor public key to verify against (default: from the pair)"
    )

    offline = sub.add_parser("offline-validate", help="verify a signed validation file offline (needs [xmldsig])")
    offline.add_argument("--file", type=Path, default=DATA_DIR / "Isb-DEMO.xml")
    offline.add_argument("--public-key", type=Path, default=DATA_DIR / "rsa_public.pem")
    return parser


# A 403 without a NetLicensing message is taken to come from the gateway in front of NetLicensing, which
# throttles frequent writes to the shared demo account. The assumption, not verified, is that the gateway
# rejects such a request before NetLicensing handles it, so that repeating it duplicates nothing.
# A permission error carries a message and is not retried. The waits add up to eleven and a half minutes.
class ThrottleRetryClient(httpx.Client):
    """Overrides ``send`` rather than the transport, so that ``verify`` and the proxy variables still apply."""

    def __init__(self, *, sleep: Callable[[float], None] = time.sleep, **options: Any) -> None:
        super().__init__(**options)
        self._sleep = sleep

    def send(self, request: httpx.Request, **options: Any) -> httpx.Response:
        for seconds in [30, 60, 120, 240, 240]:
            response = super().send(request, **options)
            if response.status_code != 403 or "html" not in response.headers.get("content-type", ""):
                return response
            response.close()
            print(f"Throttled by the gateway, retrying in {seconds} s", file=sys.stderr)
            self._sleep(seconds)
        return super().send(request, **options)


def throttle_retry_client(config: NetLicensingConfig) -> httpx.Client:
    timeout = httpx.Timeout(config.timeout, connect=config.connect_timeout)
    return ThrottleRetryClient(verify=config.verify, timeout=timeout)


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
    """``POST /licensee/{number}/validate`` — https://netlicensing.io/wiki/licensee-services#validate-licensee.

    ``--module`` adds module-scoped parameters (``nodeSecret`` for NodeLocked, ``sessionId``/``action`` for
    Floating): https://netlicensing.io/wiki/licensee-services#product-module-parameters.
    """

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
    """``POST /token`` with ``tokenType=SHOP`` — https://netlicensing.io/wiki/token-services#create-token."""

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


def _create_chain(
    client: NetLicensingClient, out: TextIO, created: list[tuple[str, Any, str, bool]]
) -> tuple[str, str, str, str, str]:
    """Create product → module → template → licensee → license, recording each entity for clean-up.

    The order and the required fields are the ones the wiki describes for each create call; ``created`` keeps
    partial progress, so a failed step still cleans up everything before it.
    """

    suffix = uuid.uuid4().hex[:8]
    product, module, template, licensee, lic = (f"DEMO-{kind}-{suffix}" for kind in "PMTLX")

    # https://netlicensing.io/wiki/product-services#create-product
    client.products.create(number=product, name="Demo product", active=True)
    created.append(("product", client.products, product, True))
    print(f"created product {product}", file=out)

    # https://netlicensing.io/wiki/product-module-services#create-product-module
    client.product_modules.create(
        product_number=product,
        number=module,
        name="Demo module",
        licensing_model=LicensingModel.TRY_AND_BUY,
        active=True,
    )
    created.append(("module", client.product_modules, module, False))
    print(f"created module {module}", file=out)

    # https://netlicensing.io/wiki/license-template-services#create-license-template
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

    # https://netlicensing.io/wiki/licensee-services#create-licensee
    client.licensees.create(product_number=product, number=licensee, name="Demo licensee")
    created.append(("licensee", client.licensees, licensee, True))
    print(f"created licensee {licensee}", file=out)

    # https://netlicensing.io/wiki/license-services#create-license
    client.licenses.create(licensee_number=licensee, license_template_number=template, number=lic, active=True)
    created.append(("license", client.licenses, lic, True))
    print(f"created license {lic}", file=out)

    return product, module, template, licensee, lic


def cmd_lifecycle(client: NetLicensingClient, args: argparse.Namespace, out: TextIO) -> int:
    """Create the whole chain, validate it, and delete everything created, even on failure."""

    created: list[tuple[str, Any, str, bool]] = []  # (label, service, number, force_cascade)
    exit_code = 0
    try:
        product, _module, _template, licensee, _license = _create_chain(client, out, created)
        # https://netlicensing.io/wiki/licensee-services#validate-licensee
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


def _new_key_pair() -> tuple[str, bytes]:
    """A fresh 2048-bit RSA vendor key pair: PKCS#8 PEM private key, SubjectPublicKeyInfo PEM public key.

    https://netlicensing.io/wiki/signing-the-response#1-create-public-private-rsa-key-pair
    """

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private_pem, public_pem


def _key_pair(private_path: Path | None, public_path: Path | None) -> tuple[str, bytes]:
    """The vendor key pair from files when given, otherwise a fresh one; the public key follows the private one."""

    from cryptography.hazmat.primitives import serialization

    if private_path is None:
        private_pem, generated_public = _new_key_pair()
    else:
        private_pem = private_path.read_text()
        key = serialization.load_pem_private_key(private_pem.encode(), None)
        generated_public = key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    return private_pem, (public_path.read_bytes() if public_path else generated_public)


def cmd_signed_validate(
    client: NetLicensingClient,
    args: argparse.Namespace,
    out: TextIO,
    *,
    client_factory: ClientFactory,
) -> int:
    """The signed-response flow of https://netlicensing.io/wiki/signing-the-response, end to end and online.

    1. create a product, module, template, licensee and license to have something to validate;
    2. create an API key with the private key attached (``privateKey``);
    3. validate with that API key and the public key: the client asks for XML and verifies the signature;
    4. show that another public key is refused, then delete everything created.
    """

    try:
        private_pem, public_pem = _key_pair(args.private_key, args.public_key)
    except ImportError as error:
        print(f"signed-validate needs the xmldsig extra: {error}", file=out)
        return 2
    except (OSError, TypeError, ValueError) as error:  # TypeError: passphrase-protected key
        print(f"cannot read the key pair: {error}", file=out)
        return 2

    created: list[tuple[str, Any, str, bool]] = []
    exit_code = 0
    try:
        product, _module, _template, licensee, _license = _create_chain(client, out, created)

        # https://netlicensing.io/wiki/token-services#create-token (tokenType=APIKEY, privateKey attached)
        token = client.tokens.create_api_key_token(api_key_role=ApiKeyRole.LICENSEE, private_key=private_pem)
        if token.number is None:
            raise NetLicensingError("the API returned no API key number")
        created.append(("api key", client.tokens, token.number, False))
        print(f"created API key {token.number} with the private key attached", file=out)

        # https://netlicensing.io/wiki/security#api-key-identification — the API key now authenticates the client
        key_config = dataclasses.replace(client.config, api_key=token.number, username=None, password=None)
        with client_factory(key_config) as api_client:
            # https://netlicensing.io/wiki/licensee-services#validate-licensee with a signed XML response
            result = api_client.licensees.validate(licensee, product_number=product, public_key=public_pem)
            print("signature OK, validated with the public key:", file=out)
            print_validation(result, out)

            # A response signed with the vendor key must not verify against another key.
            try:
                api_client.licensees.validate(licensee, product_number=product, public_key=_new_key_pair()[1])
            except NetLicensingSignatureError as error:
                print(f"a different public key is refused as expected: {error}", file=out)
            else:
                print("ERROR: a different public key was accepted", file=out)
                exit_code = 1
    except ImportError as error:
        print(f"signed-validate needs the xmldsig extra: {error}", file=out)
        exit_code = 2
    except NetLicensingError as error:
        print(f"signed-validate failed: {error}", file=out)
        exit_code = 1
    finally:
        failures = _cleanup(created, out)
    if failures:
        print(f"CLEANUP INCOMPLETE, delete by hand: {', '.join(failures)}", file=out)
        exit_code = 1
    return exit_code


def cmd_offline_validate(args: argparse.Namespace, out: TextIO) -> int:
    """Verify a stored signed response with ``verify_validation_file`` — https://netlicensing.io/wiki/signing-the-response."""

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
        factory = client_factory or (lambda cfg: NetLicensingClient(config=cfg, http_client=throttle_retry_client(cfg)))
        with factory(config) as client:
            if args.command == "validate":
                return cmd_validate(client, args, out)
            if args.command == "shop-token":
                return cmd_shop_token(client, args, out)
            if args.command == "signed-validate":
                return cmd_signed_validate(client, args, out, client_factory=factory)
            return cmd_lifecycle(client, args, out)
    except NetLicensingError as error:
        print(f"error: {type(error).__name__}: {error}", file=err)
        return 1


if __name__ == "__main__":
    sys.exit(main())
