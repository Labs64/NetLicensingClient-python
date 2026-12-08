from __future__ import annotations

import httpx
import pytest

from tests.conftest import page_envelope


def _paged_handler(pages):
    def handler(request: httpx.Request) -> httpx.Response:
        flt = dict(p.split("=", 1) for p in request.url.params.get("filter", "").split(";") if p)
        idx = int(flt.get("page", 0))
        payload = page_envelope("Product", pages[idx])
        payload["items"]["hasnext"] = "true" if idx < len(pages) - 1 else "false"  # type: ignore[index]
        return httpx.Response(200, json=payload, request=request)

    return handler


def test_iterate_walks_all_pages(make_client, requests_seen):
    client = make_client(_paged_handler([[{"number": "P-1"}, {"number": "P-2"}], [{"number": "P-3"}]]))
    numbers = [p.number for p in client.products.iterate(page_size=2)]
    assert numbers == ["P-1", "P-2", "P-3"]
    assert len(requests_seen) == 2
    assert requests_seen[0].url.params["filter"] == "page=0;items=2"
    assert requests_seen[1].url.params["filter"] == "page=1;items=2"


def test_iterate_default_page_size_and_user_filter_merged(make_client, requests_seen):
    client = make_client(_paged_handler([[{"number": "P-1"}]]))
    list(client.products.iterate({"active": True, "page": 7, "items": 3}))
    assert requests_seen[0].url.params["filter"] == "active=True;page=0;items=100"


def test_iterate_with_string_filter(make_client, requests_seen):
    client = make_client(_paged_handler([[{"number": "P-1"}]]))
    list(client.products.iterate("active=true;page=4"))
    assert requests_seen[0].url.params["filter"] == "active=true;page=0;items=100"


def test_list_paging_and_sort_args(make_client, requests_seen):
    client = make_client(_paged_handler([[], [], [{"number": "P-1"}]]))
    client.products.list({"active": True}, page=2, items=5, sort_order="name", sort_direction="DESC")
    assert requests_seen[0].url.params["filter"] == "active=True;page=2;items=5;sortorder=name;sortdirection=DESC"


def test_list_plain_filter_unchanged(make_client, requests_seen):
    client = make_client(_paged_handler([[{"number": "P-1"}]]))
    client.products.list({"active": True})
    assert requests_seen[0].url.params["filter"] == "active=True"


def test_list_invalid_sort_direction(make_client):
    client = make_client(_paged_handler([[]]))
    with pytest.raises(ValueError):
        client.products.list(sort_direction="up")


def test_iterate_stops_on_empty_page_even_if_has_next(make_client, requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = page_envelope("Product", [])
        payload["items"]["hasnext"] = "true"  # type: ignore[index]
        return httpx.Response(200, json=payload, request=request)

    client = make_client(handler)
    assert list(client.products.iterate(page_size=2)) == []
    assert len(requests_seen) == 1


def test_iterate_forwards_sort_args(make_client, requests_seen):
    client = make_client(_paged_handler([[{"number": "P-1"}]]))
    list(client.products.iterate({"active": True}, page_size=10, sort_order="name", sort_direction="DESC"))
    assert requests_seen[0].url.params["filter"] == "active=True;page=0;items=10;sortorder=name;sortdirection=DESC"
