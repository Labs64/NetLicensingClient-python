"""MODEL-6..11 and ENUM-3/5: typed fields and service kwargs match the spec form schemas."""

from __future__ import annotations

import httpx
import pytest

from netlicensing import (
    DiscountType,
    License,
    LicenseTemplate,
    NodeSecretMode,
    NotificationEvent,
    Product,
    ProductDiscount,
    ProductModule,
    Token,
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
