"""The demo repeats only requests the gateway rejected with an HTML 403."""

from __future__ import annotations

import httpx
import pytest
from demo.app import ThrottleRetryTransport


@pytest.mark.parametrize(("content_type", "calls", "status"), [("text/html", 2, 200), ("application/json", 1, 403)])
def test_only_the_gateway_403_is_retried(content_type, calls, status):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(403, headers={"content-type": content_type})
        return httpx.Response(200)

    waits: list[float] = []
    transport = ThrottleRetryTransport(httpx.MockTransport(handler), sleep=waits.append)
    with httpx.Client(transport=transport) as client:
        response = client.post("https://example.com", data={"name": "n"})

    assert (len(seen), response.status_code, len(waits)) == (calls, status, calls - 1)
    assert seen[-1].read() == b"name=n"
