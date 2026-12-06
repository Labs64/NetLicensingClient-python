from __future__ import annotations

import httpx
import pytest


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(204, request=request)


@pytest.mark.parametrize(
    "attr", ["products", "product_modules", "license_templates", "licensees", "licenses"]
)
def test_force_cascade_sent_where_spec_defines_it(make_client, requests_seen, attr):
    client = make_client(_ok)
    getattr(client, attr).delete("X-1", force_cascade=True)
    assert requests_seen[0].url.params["forceCascade"] == "true"
    requests_seen.clear()
    getattr(client, attr).delete("X-1")
    assert "forceCascade" not in requests_seen[0].url.params


@pytest.mark.parametrize("attr", ["bundles", "tokens", "notifications"])
def test_force_cascade_rejected_elsewhere(make_client, requests_seen, attr):
    client = make_client(_ok)
    with pytest.raises(ValueError, match="force_cascade"):
        getattr(client, attr).delete("X-1", force_cascade=True)
    assert requests_seen == []
    getattr(client, attr).delete("X-1")
    assert "forceCascade" not in requests_seen[0].url.params
