"""Regressions for the findings of the master branch review."""

import httpx
import pytest

from netlicensing import NetLicensingClient, NetLicensingConfig
from netlicensing.exceptions import NetLicensingHTTPError, NetLicensingSignatureError, NetLicensingValidationError
from netlicensing.models.entities import LicenseeSecretMode, NotificationEvent, NotificationProtocol
from netlicensing.services.helpers import encode_filter
from netlicensing.xmldsig import verify_and_parse, verify_signature
from tests.live.conftest import is_throttled
from tests.xmldsig_helpers import fixture

ENV = ("NETLICENSING_API_KEY", "NETLICENSING_USERNAME", "NETLICENSING_PASSWORD")


@pytest.fixture(autouse=True)
def no_credentials_in_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def test_explicit_username_and_password_ignore_the_api_key_of_the_environment(monkeypatch):
    monkeypatch.setenv("NETLICENSING_API_KEY", "from-env")

    config = NetLicensingConfig.from_env(username="me", password="secret")

    assert (config.api_key, config.username, config.password) == (None, "me", "secret")


def test_explicit_username_does_not_take_the_password_of_the_environment(monkeypatch):
    monkeypatch.setenv("NETLICENSING_PASSWORD", "from-env")

    assert NetLicensingConfig.from_env(username="me").password is None


def test_explicit_api_key_reads_no_other_credential(monkeypatch):
    monkeypatch.setenv("NETLICENSING_USERNAME", "from-env")
    monkeypatch.setenv("NETLICENSING_PASSWORD", "from-env")

    config = NetLicensingConfig.from_env(api_key="mine")

    assert (config.api_key, config.username, config.password) == ("mine", None, None)


@pytest.mark.parametrize("login", [{"username": "me"}, {"password": "secret"}])
def test_api_key_together_with_a_login_is_refused(login):
    with pytest.raises(NetLicensingValidationError, match="not both"):
        NetLicensingClient(api_key="key", **login)


@pytest.mark.parametrize("verify", [verify_signature, verify_and_parse])
def test_verification_without_a_key_fails_closed(verify):
    document = fixture("xml-signed-inline-01.xml")
    with pytest.raises(TypeError):
        verify(document)
    with pytest.raises(NetLicensingSignatureError, match="public_key"):
        verify(document, None)


@pytest.mark.parametrize("service", ["licensees", "validation"])
def test_signed_validation_with_a_password_is_refused_before_sending(service):
    sent = []
    transport = httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(500))
    client = NetLicensingClient(username="me", password="secret", transport=transport)

    with pytest.raises(NetLicensingSignatureError, match="API key"):
        getattr(client, service).validate("L1", public_key=fixture("rsa_public.pem"))

    assert sent == []


@pytest.mark.parametrize("filter_", [{"productNumber": "P1;page=9"}, {"name": "a=b"}, {"a;b": "c"}])
def test_filter_separators_are_refused(filter_):
    with pytest.raises(NetLicensingValidationError, match="filter"):
        encode_filter(filter_)


def test_filter_booleans_are_lowercase():
    assert encode_filter({"active": True, "hidden": False}) == "active=true;hidden=false"


def test_string_filter_keeps_its_values_when_paging_is_added():
    seen = []

    def answer(request):
        seen.append(request.url.params["filter"])
        return httpx.Response(200, json={"items": {"item": []}})

    client = NetLicensingClient(api_key="k", transport=httpx.MockTransport(answer))
    client.products.list("name=a=b;page=7", page=1)

    assert seen == ["name=a=b;page=1"]


def test_enums_offer_only_what_the_api_accepts():
    assert [member.value for member in LicenseeSecretMode] == ["PREDEFINED", "CLIENT"]
    assert [member.value for member in NotificationProtocol] == ["WEBHOOK"]
    assert {member.value for member in NotificationEvent} == {
        "LICENSEE_CREATED",
        "LICENSE_CREATED",
        "WARNING_LEVEL_CHANGED",
        "PAYMENT_TRANSACTION_PROCESSED",
    }


@pytest.mark.parametrize(
    ("status", "from_netlicensing", "throttled"), [(403, False, True), (403, True, False), (500, False, False)]
)
def test_live_suite_skips_only_for_gateway_throttling(status, from_netlicensing, throttled):
    error = NetLicensingHTTPError("x", status_code=status, is_netlicensing_response=from_netlicensing)

    assert is_throttled(error) is throttled
