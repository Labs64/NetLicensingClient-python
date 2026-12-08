"""Opt-in live suite against the public demo vendor (``NETLICENSING_LIVE_DEMO=1``)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from netlicensing import (
    ApiKeyRole,
    AsyncNetLicensingClient,
    Chart,
    LicenseType,
    LicensingModel,
    NetLicensingAuthError,
    NetLicensingClient,
    NetLicensingHTTPError,
    NetLicensingNotFoundError,
    NetLicensingSignatureError,
    TimeVolumePeriod,
)
from tests.live.conftest import CleanupRegistry, find_strays, make_live_client
from tests.live.helpers import PREFIX_ROOT
from tests.xmldsig_helpers import needs_extra

pytestmark = pytest.mark.integration


def test_temporary_api_key_roundtrip(live_client: NetLicensingClient, cleanup_registry: CleanupRegistry) -> None:
    token = live_client.tokens.create_api_key_token(api_key_role=ApiKeyRole.ANALYTICS)
    assert token.number
    cleanup_registry.register("tokens", token.number, force_cascade=False)
    with NetLicensingClient(api_key=token.number, base_url=live_client.config.base_url, retries=1) as api_client:
        assert api_client.products.list().items is not None


def test_invalid_api_key_gets_the_netlicensing_error(live_client: NetLicensingClient) -> None:
    key = "00000000-0000-0000-0000-000000000000"
    with NetLicensingClient(api_key=key, base_url=live_client.config.base_url, retries=0) as api_client:
        caught = pytest.raises(NetLicensingAuthError, api_client.products.list)
    assert caught.value.error_id == "401"
    assert caught.value.is_netlicensing_response is True
    assert "Unauthorized" in str(caught.value)


def test_end_to_end_sync(live_client: NetLicensingClient, cleanup_registry: CleanupRegistry) -> None:
    reg, c = cleanup_registry, live_client
    product_number = reg.register("products", reg.number("P"))
    product = c.products.create(number=product_number, name="Live product", active=True)
    assert product.number == product_number

    module_number = reg.register("product_modules", reg.number("M"))
    module = c.product_modules.create(
        product_number=product_number,
        number=module_number,
        name="Live module",
        licensing_model=LicensingModel.TRY_AND_BUY,
        active=True,
    )
    assert module.product_number == product_number

    template_number = reg.register("license_templates", reg.number("T"))
    template = c.license_templates.create(
        product_module_number=module_number,
        number=template_number,
        name="Live template",
        license_type=LicenseType.FEATURE,
        price=Decimal("0"),
        currency="EUR",
        active=True,
    )
    assert template.product_module_number == module_number

    licensee_number = reg.register("licensees", reg.number("L"))
    licensee = c.licensees.create(product_number=product_number, number=licensee_number, name="Live licensee")
    assert licensee.number == licensee_number

    license_number = reg.register("licenses", reg.number("LIC"))
    created = c.licenses.create(
        licensee_number=licensee_number, license_template_number=template_number, number=license_number, active=True
    )
    assert created.number == license_number

    result = c.licensees.validate(licensee_number, product_number=product_number)
    validation = result.by_product_module(module_number)
    assert validation is not None
    assert validation.valid is True
    assert validation.licensing_model == LicensingModel.TRY_AND_BUY

    # get / list / iterate with filters
    assert c.products.get(product_number).name == "Live product"
    listed = c.licensees.list({"productNumber": product_number})
    assert [item.number for item in listed.items] == [licensee_number]
    assert [item.number for item in c.licenses.iterate({"licenseeNumber": licensee_number})] == [license_number]
    assert template_number in {t.number for t in c.license_templates.iterate()}

    # update
    updated = c.products.update(product_number, name="Live product (updated)")
    assert updated.name == "Live product (updated)"
    assert c.products.get(product_number).name == "Live product (updated)"

    # utility lists
    assert c.utility.list_countries().items
    assert "FEATURE" in c.utility.list_license_types()
    assert "TryAndBuy" in c.utility.list_licensing_models()
    assert "EUR" in c.utility.list_currencies()

    # shop token
    shop = c.tokens.create_shop_token(
        licensee_number,
        success_url="https://example.com/ok",
        cancel_url="https://example.com/cancel",
    )
    assert shop.number
    reg.register("tokens", shop.number, force_cascade=False)
    assert shop.shop_url

    # delete + not found
    c.licenses.delete(license_number)
    with pytest.raises(NetLicensingNotFoundError):
        c.licenses.get(license_number)


@needs_extra
def test_signed_validation_end_to_end(live_client: NetLicensingClient, cleanup_registry: CleanupRegistry) -> None:
    """Issue #2: an API key carrying a private key signs validation responses that verify against the public key."""

    reg, c = cleanup_registry, live_client
    product_number = reg.register("products", reg.number("SP"))
    c.products.create(number=product_number, name="Signed product", active=True)
    module_number = reg.register("product_modules", reg.number("SM"))
    c.product_modules.create(
        product_number=product_number,
        number=module_number,
        name="Signed module",
        licensing_model=LicensingModel.TRY_AND_BUY,
        active=True,
    )
    template_number = reg.register("license_templates", reg.number("ST"))
    c.license_templates.create(
        product_module_number=module_number,
        number=template_number,
        name="Signed template",
        license_type=LicenseType.FEATURE,
        price=Decimal("0"),
        currency="EUR",
        active=True,
    )
    licensee_number = reg.register("licensees", reg.number("SL"))
    c.licensees.create(product_number=product_number, number=licensee_number, name="Signed licensee")
    license_number = reg.register("licenses", reg.number("SLIC"))
    c.licenses.create(
        licensee_number=licensee_number, license_template_number=template_number, number=license_number, active=True
    )

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    token = c.tokens.create_api_key_token(api_key_role=ApiKeyRole.LICENSEE, private_key=private_pem)
    reg.register("tokens", token.number, force_cascade=False)

    with NetLicensingClient(api_key=token.number, base_url=c.config.base_url, retries=1) as api_client:
        assert (
            api_client.licensees.validate(licensee_number, product_number=product_number)
            .by_product_module(module_number)
            .valid
        )
        verified = api_client.licensees.validate(licensee_number, product_number=product_number, public_key=public_pem)
        assert verified.by_product_module(module_number).valid is True

        other_pem = (
            rsa.generate_private_key(public_exponent=65537, key_size=2048)
            .public_key()
            .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        )
        with pytest.raises(NetLicensingSignatureError):
            api_client.licensees.validate(licensee_number, product_number=product_number, public_key=other_pem)


def _assert_chart(chart: object) -> None:
    assert isinstance(chart, Chart)
    assert hasattr(chart, "data")


def test_reporting_requests_day(live_client: NetLicensingClient) -> None:
    try:
        chart = live_client.reporting.get("requests-day")
    except NetLicensingHTTPError as exc:
        if exc.status_code in (400, 403):  # the vendor may not be permitted to report: a finding, not a failure
            pytest.skip(f"reporting not available to the demo vendor: HTTP {exc.status_code} {exc.error_id}")
        raise
    _assert_chart(chart)


async def test_reporting_requests_day_async(live_async_client: AsyncNetLicensingClient) -> None:
    try:
        chart = await live_async_client.reporting.get("requests-day")
    except NetLicensingHTTPError as exc:
        if exc.status_code in (400, 403):
            pytest.skip(f"reporting not available to the demo vendor: HTTP {exc.status_code} {exc.error_id}")
        raise
    _assert_chart(chart)


async def test_end_to_end_async(live_async_client: AsyncNetLicensingClient, cleanup_registry: CleanupRegistry) -> None:
    reg, c = cleanup_registry, live_async_client
    product_number = reg.register("products", reg.number("AP"))
    await c.products.create(number=product_number, name="Live async product", active=True)
    module_number = reg.register("product_modules", reg.number("AM"))
    await c.product_modules.create(
        product_number=product_number,
        number=module_number,
        name="Live async module",
        licensing_model=LicensingModel.SUBSCRIPTION,
        active=True,
    )
    template_number = reg.register("license_templates", reg.number("AT"))
    await c.license_templates.create(
        product_module_number=module_number,
        number=template_number,
        name="Live async template",
        license_type=LicenseType.TIMEVOLUME,
        time_volume=30,
        time_volume_period=TimeVolumePeriod.DAY,
        price=Decimal("0"),
        currency="EUR",
        active=True,
    )
    licensee_number = reg.register("licensees", reg.number("AL"))
    await c.licensees.create(product_number=product_number, number=licensee_number, name="Live async licensee")
    license_number = reg.register("licenses", reg.number("ALIC"))
    await c.licenses.create(
        licensee_number=licensee_number, license_template_number=template_number, number=license_number, active=True
    )

    result = await c.licensees.validate(licensee_number, product_number=product_number)
    validation = result.by_product_module(module_number)
    assert validation is not None
    assert validation.valid is True
    assert validation.licensing_model == LicensingModel.SUBSCRIPTION

    page = await c.licensees.list({"productNumber": product_number})
    assert [item.number for item in page.items] == [licensee_number]
    assert [item.number async for item in c.licenses.iterate({"licenseeNumber": licensee_number})] == [license_number]
    updated = await c.licensees.update(licensee_number, name="Renamed")
    assert updated.name == "Renamed"

    assert (await c.utility.list_countries()).items
    assert "TIMEVOLUME" in await c.utility.list_license_types()
    assert "Subscription" in await c.utility.list_licensing_models()
    assert "EUR" in await c.utility.list_currencies()
    shop = await c.tokens.create_shop_token(
        licensee_number, success_url="https://example.com/ok", cancel_url="https://example.com/cancel"
    )
    assert shop.number
    reg.register("tokens", shop.number, force_cascade=False)


@pytest.mark.xfail(
    raises=AssertionError,
    strict=True,
    reason="the server echoes aliases on create but does not return them afterwards",
)
def test_licensee_aliases_survive_fetch_and_update(
    live_client: NetLicensingClient, cleanup_registry: CleanupRegistry
) -> None:
    """``Licensee.to_form()`` sends ``aliases`` back: updating with a fetched object must not change them."""

    reg, c = cleanup_registry, live_client
    product_number = reg.register("products", reg.number("RP"))
    c.products.create(number=product_number, name="Alias product", active=True)
    licensee_number = reg.register("licensees", reg.number("RL"))
    aliases = [reg.number("ALIAS-1"), reg.number("ALIAS-2")]
    c.licensees.create(product_number=product_number, number=licensee_number, name="Alias licensee", aliases=aliases)

    fetched = c.licensees.get(licensee_number)
    assert sorted(fetched.aliases or []) == sorted(aliases)

    fetched.name = "Alias licensee (renamed)"
    c.licensees.update(licensee_number, fetched)

    after = c.licensees.get(licensee_number)
    assert after.name == "Alias licensee (renamed)"
    assert sorted(after.aliases or []) == sorted(aliases)


def test_cleanup_leaves_no_strays(live_prefix: str) -> None:
    """Runs last in the module: every earlier test's registry has deleted its entities by now."""

    assert live_prefix.startswith(PREFIX_ROOT)
    with make_live_client() as client:
        strays = find_strays(client, live_prefix)
    assert not strays, f"entities of this session left on the demo account: {strays}"
