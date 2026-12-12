"""The demo's HTTP client repeats only requests the gateway rejected with an HTML 403."""

from __future__ import annotations

import httpx
import pytest
from demo.app import ThrottleRetryClient, throttle_retry_client

from netlicensing import NetLicensingConfig


@pytest.mark.parametrize(("content_type", "calls", "status"), [("text/html", 2, 200), ("application/json", 1, 403)])
def test_only_the_gateway_403_is_retried(content_type, calls, status):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(403, headers={"content-type": content_type})
        return httpx.Response(200)

    waits: list[float] = []
    with ThrottleRetryClient(transport=httpx.MockTransport(handler), sleep=waits.append) as client:
        response = client.post("https://example.com", data={"name": "n"})

    assert (len(seen), response.status_code, len(waits)) == (calls, status, calls - 1)
    assert seen[-1].read() == b"name=n"


def test_proxy_variables_and_timeouts_still_apply(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.com:3128")

    with throttle_retry_client(NetLicensingConfig(timeout=7, connect_timeout=3)) as client:
        assert client._mounts
        assert client.timeout == httpx.Timeout(7, connect=3)
