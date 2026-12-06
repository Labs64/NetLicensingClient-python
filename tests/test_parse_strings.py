from __future__ import annotations

from netlicensing import Licensee, Product
from netlicensing.models.response import item_to_dict, model_from_response
from tests.conftest import envelope


def test_string_fields_stay_strings():
    payload = envelope("Product", {"number": "null", "name": "true"})
    product = model_from_response(payload, model=Product, item_type="Product")
    assert product.number == "null"
    assert product.name == "true"


def test_bool_field_still_parses_from_string():
    payload = envelope("Licensee", {"number": "L", "active": "true"})
    licensee = model_from_response(payload, model=Licensee, item_type="Licensee")
    assert licensee.active is True


def test_extra_property_stays_string():
    payload = envelope("Product", {"number": "P", "custom": "true", "blob": '{"a": 1}'})
    product = model_from_response(payload, model=Product, item_type="Product")
    assert product.model_extra == {"custom": "true", "blob": '{"a": 1}'}


def test_item_to_dict_does_not_cast_by_default():
    item = {"property": [{"name": "a", "value": "false"}, {"name": "b", "value": "null"}]}
    assert item_to_dict(item) == {"a": "false", "b": "null"}
    assert item_to_dict(item, cast=True) == {"a": False, "b": None}
