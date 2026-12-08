"""MODEL-6..11 and ENUM-3/5: typed fields and service kwargs match the spec form schemas."""

from __future__ import annotations

import httpx
import pytest

from netlicensing import (
    ApiKeyRole,
    DiscountType,
    License,
    LicenseTemplate,
    NodeSecretMode,
    NotificationEvent,
    NotificationProtocol,
    Product,
    ProductDiscount,
    ProductModule,
    Token,
    TokenType,
    VatMode,
)
from netlicensing.models import TimeVolumePeriod
from tests.conftest import envelope, form_body

# yaml ProductModuleForm 1486-1521
PM = {"max_checkout_validity": 3600, "yellow_threshold": 10, "red_threshold": 5, "node_secret_mode": "CLIENT"}
PM_FORM = {"maxCheckoutValidity": "3600", "yellowThreshold": "10", "redThreshold": "5", "nodeSecretMode": "CLIENT"}
# yaml LicenseTemplateForm 1523-1593
LT = {
    "time_volume": 30,
    "time_volume_period": TimeVolumePeriod.MONTH,
    "max_sessions": 4,
    "quantity": 7,
    "grace_period": True,
    "promo_code": "PROMO",
    "discount_type": DiscountType.FIX,
    "discount_amount": "5.00",
    "discount_currency": "EUR",
    "min_cart_total": "10.00",
    "start_date": "2024-01-01T00:00:00Z",
    "end_date": "2024-02-01T00:00:00Z",
}
LT_FORM = {
    "timeVolume": "30",
    "timeVolumePeriod": "MONTH",
    "maxSessions": "4",
    "quantity": "7",
    "gracePeriod": "true",
    "promoCode": "PROMO",
    "discountType": "FIX",
    "discountAmount": "5.00",
    "discountCurrency": "EUR",
    "minCartTotal": "10.00",
    "startDate": "2024-01-01T00:00:00Z",
    "endDate": "2024-02-01T00:00:00Z",
}
# yaml LicenseForm 1613-1656
LIC = {
    "time_volume": 30,
    "time_volume_period": "DAY",
    "max_sessions": 4,
    "quantity": 7,
    "used_quantity": 2,
    "parent_feature": "L-0",
    "grace_period": False,
    "transaction_number": "T-1",
}
LIC_FORM = {
    "timeVolume": "30",
    "timeVolumePeriod": "DAY",
    "maxSessions": "4",
    "quantity": "7",
    "usedQuantity": "2",
    "parentFeature": "L-0",
    "gracePeriod": "false",
    "transactionNumber": "T-1",
}
# yaml ProductForm 1477-1484
PROD = {"licensee_secret_mode": "CLIENT", "vat_mode": VatMode.NET}
PROD_FORM = {"licenseeSecretMode": "CLIENT", "vatMode": "NET"}
# yaml TokenForm 1690-1745
TOK = {
    "bundle_number": "B-1",
    "bundle_price": "9.99",
    "predefined_shopping_item": "Item",
    "action": "licenseeLogin",
    "expiration_time": "2030-01-01T00:00:00Z",
    "success_url_title": "ok",
    "cancel_url_title": "no",
    "private_key": "KEY",
}
TOK_FORM = {
    "bundleNumber": "B-1",
    "bundlePrice": "9.99",
    "predefinedShoppingItem": "Item",
    "action": "licenseeLogin",
    "expirationTime": "2030-01-01T00:00:00Z",
    "successURLTitle": "ok",
    "cancelURLTitle": "no",
    "privateKey": "KEY",
}


def _ok(item_type):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=envelope(item_type, {"number": "X-1"}), request=request)

    return handler


@pytest.mark.parametrize(
    ("attr", "item_type", "kwargs", "expected", "create_extra"),
    [
        ("product_modules", "ProductModule", PM, PM_FORM, {}),
        ("license_templates", "LicenseTemplate", LT, LT_FORM, {}),
        ("licenses", "License", LIC, LIC_FORM, {}),
        ("products", "Product", PROD, PROD_FORM, {}),
        (
            "tokens",
            "Token",
            {k: v for k, v in TOK.items() if k != "private_key"},
            {k: v for k, v in TOK_FORM.items() if k != "privateKey"},
            {},
        ),
    ],
)
@pytest.mark.parametrize("method", ["create", "update"])
def test_kwargs_reach_form_with_spec_names(
    make_client, requests_seen, attr, item_type, kwargs, expected, create_extra, method
):
    client = make_client(_ok(item_type))
    service = getattr(client, attr)
    if method == "create":
        service.create(**kwargs)
    elif attr == "tokens":
        pytest.skip("tokens have no update")
    else:
        service.update("X-1", **kwargs)
    body = form_body(requests_seen[0])
    for key, value in expected.items():
        assert body[key] == value, key


def test_product_discount_kwarg(make_client, requests_seen):
    client = make_client(_ok("Product"))
    client.products.create(
        discount=[ProductDiscount(total_price="100.00", currency="EUR", amount_percent="10"), "50.00;USD;5.00"]
    )
    assert requests_seen[0].content.decode().count("discount=") == 2
    assert "100.00%3BEUR%3B10%25" in requests_seen[0].content.decode()


def test_typed_fields_parse_and_roundtrip():
    pm = ProductModule.model_validate(
        {"maxCheckoutValidity": "3600", "yellowThreshold": "10", "redThreshold": "5", "nodeSecretMode": "CLIENT"}
    )
    assert pm.max_checkout_validity == 3600
    assert pm.node_secret_mode == NodeSecretMode.CLIENT
    assert pm.to_form() == PM_FORM
    lt = LicenseTemplate.model_validate(LT_FORM)
    assert lt.discount_type == DiscountType.FIX and lt.time_volume_period == TimeVolumePeriod.MONTH
    assert lt.to_form()["timeVolume"] == "30"
    lic = License.model_validate(LIC_FORM)
    assert lic.used_quantity == 2
    assert lic.to_form()["parentFeature"] == "L-0"
    tok = Token.model_validate(TOK_FORM)
    assert tok.private_key == "KEY"
    assert "KEY" not in repr(tok) and "KEY" not in str(tok)
    assert tok.to_form()["privateKey"] == "KEY"
    assert Product.model_validate({"vatMode": "GROSS"}).vat_mode == VatMode.GROSS


def test_enums():
    assert [e.value for e in TimeVolumePeriod] == ["DAY", "WEEK", "MONTH", "YEAR"]
    assert [e.value for e in VatMode] == ["GROSS", "NET"]
    assert [e.value for e in DiscountType] == ["PERCENT", "FIX"]
    assert [e.value for e in NodeSecretMode] == ["PREDEFINED", "CLIENT"]
    assert NotificationEvent.WARNING_LEVEL_CHANGED.value == "WARNING_LEVEL_CHANGED"
    assert NotificationEvent.PAYMENT_TRANSACTION_PROCESSED.value == "PAYMENT_TRANSACTION_PROCESSED"
    assert str(VatMode.NET) == "NET"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("6.5", "6.5"), ("10", "10"), ("", None), ("null", None), ("abc", "abc")],
)
def test_lenient_threshold_and_price_never_raise(raw, expected):
    from decimal import Decimal

    pm = ProductModule.model_validate({"yellowThreshold": raw})
    lic = License.model_validate({"price": raw, "timeVolume": raw, "quantity": raw})
    if expected is None:
        assert pm.yellow_threshold is None and lic.price is None and lic.time_volume is None
    elif expected == "abc":
        assert pm.yellow_threshold == "abc" and lic.price == "abc" and lic.time_volume == "abc"
        assert pm.to_form()["yellowThreshold"] == "abc"
        assert LicenseTemplate.model_validate({"price": raw}).to_form()["price"] == "abc"
    else:
        assert pm.yellow_threshold == Decimal(expected)
        assert lic.price == Decimal(expected)
        assert pm.to_form()["yellowThreshold"] == expected


def test_lenient_valid_ints_stay_int_and_roundtrip():
    lic = License.model_validate({"timeVolume": "30", "quantity": 7})
    assert lic.time_volume == 30 and isinstance(lic.time_volume, int)
    assert lic.to_form() == {"timeVolume": "30", "quantity": "7"}
    assert License.model_validate({"timeVolume": "x1"}).time_volume == "x1"
    assert Token.model_validate({"expirationTime": "garbage"}).expiration_time == "garbage"
    assert Token.model_validate({"expirationTime": ""}).expiration_time is None
    assert LicenseTemplate.model_validate({"startDate": "", "endDate": "null"}).start_date is None
    assert LicenseTemplate.model_validate({"startDate": "", "endDate": "null"}).end_date is None
    assert License.model_validate({"startDate": "null"}).start_date is None


def test_remaining_camel_case_and_typed_service_kwargs(make_client, requests_seen):
    def router(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        for suffix, item_type in [
            ("/licensetemplate", "LicenseTemplate"),
            ("/transaction", "Transaction"),
            ("/token", "Token"),
            ("/licensee", "Licensee"),
            ("/notification", "Notification"),
            ("/bundle", "Bundle"),
        ]:
            if suffix in path:
                return httpx.Response(200, json=envelope(item_type, {"number": "X-1"}), request=request)
        raise AssertionError(f"unexpected {request.url}")

    client = make_client(router)

    client.license_templates.create(
        product_module_number="M-1",
        name="T",
        license_type="FEATURE",
        automatic=True,
        hidden=False,
        hide_licenses=True,
    )
    client.license_templates.update("X-1", automatic=False, hidden=True, hide_licenses=False)
    assert form_body(requests_seen[0])["hideLicenses"] == "true"
    assert form_body(requests_seen[0])["automatic"] == "true"
    assert form_body(requests_seen[1])["hideLicenses"] == "false"

    client.transactions.create(grand_total="49.90", discount="5.00", currency="EUR")
    client.transactions.update("X-1", grand_total="59.90", discount="0", currency="USD")
    assert form_body(requests_seen[2]) == {"grandTotal": "49.90", "discount": "5.00", "currency": "EUR"}
    assert form_body(requests_seen[3]) == {"grandTotal": "59.90", "discount": "0", "currency": "USD"}

    client.tokens.create(
        number="T-1",
        active=True,
        token_type=TokenType.APIKEY,
        api_key_role=ApiKeyRole.ADMIN,
        private_key="PRIV",
        product_number="P-1",
        license_template_number="LT-1",
        success_url="https://ok",
        cancel_url="https://cancel",
    )
    assert form_body(requests_seen[4]) == {
        "number": "T-1",
        "active": "true",
        "tokenType": "APIKEY",
        "apiKeyRole": "ROLE_APIKEY_ADMIN",
        "privateKey": "PRIV",
        "productNumber": "P-1",
        "licenseTemplateNumber": "LT-1",
        "successURL": "https://ok",
        "cancelURL": "https://cancel",
    }

    client.licensees.create(product_number="P-1", aliases=["A", "B"], marked_for_transfer=True)
    client.licensees.update("X-1", aliases=["C"])
    assert form_body(requests_seen[5])["aliases"] == "A,B"
    assert form_body(requests_seen[5])["markedForTransfer"] == "true"
    assert form_body(requests_seen[6])["aliases"] == "C"

    client.notifications.create(
        number="N-1",
        active=True,
        name="Hook",
        protocol=NotificationProtocol.WEBHOOK,
        events=[NotificationEvent.LICENSE_CREATED, NotificationEvent.LICENSEE_CREATED],
        endpoint="https://hook.test",
        payload="data",
    )
    client.notifications.update("X-1", events=[NotificationEvent.WARNING_LEVEL_CHANGED])
    assert form_body(requests_seen[7]) == {
        "number": "N-1",
        "active": "true",
        "name": "Hook",
        "protocol": "WEBHOOK",
        "events": "LICENSE_CREATED,LICENSEE_CREATED",
        "endpoint": "https://hook.test",
        "payload": "data",
    }
    assert form_body(requests_seen[8]) == {"events": "WARNING_LEVEL_CHANGED"}

    client.bundles.create(name="B", price="19.99", currency="EUR", description="bundle desc")
    client.bundles.update("X-1", price="29.99", currency="USD", description="new desc")
    assert form_body(requests_seen[9]) == {
        "name": "B",
        "price": "19.99",
        "currency": "EUR",
        "description": "bundle desc",
    }
    assert form_body(requests_seen[10]) == {"price": "29.99", "currency": "USD", "description": "new desc"}


@pytest.mark.parametrize(
    ("service", "item_type", "kwargs", "expected"),
    [
        (
            "product_modules",
            "ProductModule",
            {"product_number": "P-1", "licensing_model": "Subscription"},
            {"productNumber": "P-1", "licensingModel": "Subscription"},
        ),
        (
            "license_templates",
            "LicenseTemplate",
            {"product_module_number": "M-1"},
            {"productModuleNumber": "M-1"},
        ),
        ("licensees", "Licensee", {"product_number": "P-1"}, {"productNumber": "P-1"}),
        (
            "licenses",
            "License",
            {"licensee_number": "C-1", "license_template_number": "LT-1"},
            {"licenseeNumber": "C-1", "licenseTemplateNumber": "LT-1"},
        ),
        ("transactions", "Transaction", {"source": "SHOP"}, {"source": "SHOP"}),
    ],
)
def test_update_maps_parent_references(make_client, requests_seen, service, item_type, kwargs, expected):
    client = make_client(lambda r: httpx.Response(200, json=envelope(item_type, {"number": "X-1"}), request=r))
    getattr(client, service).update("X-1", **kwargs)
    assert form_body(requests_seen[0]) == expected
