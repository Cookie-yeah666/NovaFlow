from __future__ import annotations

import asyncio

import httpx
import pytest

from app.life.watch.safety import SafeHttpClient, WatchUrlError, validate_public_url


def _resolver_public(_host: str, _port: int | None) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/a",
        "http://10.0.0.1/a",
        "http://[::1]/a",
        "file:///tmp/a",
        "http://user:pass@example.com/a",
        "http://localhost/a",
    ],
)
def test_private_or_non_http_targets_are_rejected(url: str) -> None:
    with pytest.raises(WatchUrlError):
        validate_public_url(url, resolver=_resolver_public)


def test_public_url_accepts_dns_addressed_https() -> None:
    assert (
        validate_public_url("https://example.com/feed", resolver=_resolver_public)
        == "https://example.com/feed"
    )


def test_safe_client_pins_validated_public_ip_and_preserves_host() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["host"] = request.headers["host"]
        return httpx.Response(200, content=b"ok", request=request)

    client = SafeHttpClient(
        transport=httpx.MockTransport(handler),
        resolver=_resolver_public,
    )
    response = client.get_bytes(
        "https://example.com/feed",
        max_bytes=1024,
        timeout=1,
    )

    assert response.content == b"ok"
    assert response.url == "https://example.com/feed"
    assert seen["url"] == "https://93.184.216.34/feed"
    assert seen["host"] == "example.com"


def test_dns_rebinding_to_private_address_is_rejected_before_connect() -> None:
    resolutions = iter(
        [
            ["93.184.216.34"],
            ["127.0.0.1"],
        ]
    )
    called = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called += 1
        return httpx.Response(200, request=request)

    client = SafeHttpClient(
        transport=httpx.MockTransport(handler),
        resolver=lambda _host, _port: next(resolutions),
    )
    with pytest.raises(WatchUrlError):
        client.get_bytes(
            "https://rebind.example/feed",
            max_bytes=1024,
            timeout=1,
        )
    assert called == 0


def test_redirect_to_private_address_is_rejected_before_second_request() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(
            302,
            headers={"Location": "http://127.0.0.1/private"},
        )

    client = SafeHttpClient(
        transport=httpx.MockTransport(handler),
        resolver=_resolver_public,
    )
    with pytest.raises(WatchUrlError):
        client.get_bytes(
            "https://example.com/start",
            max_bytes=1024,
            timeout=5,
        )
    assert calls == ["https://93.184.216.34/start"]


def test_get_bytes_rejects_declared_and_streamed_oversize_body() -> None:
    declared = SafeHttpClient(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                200,
                headers={"Content-Length": "12"},
                content=b"hello world",
            )
        ),
        resolver=_resolver_public,
    )
    with pytest.raises(ValueError, match="响应过大"):
        declared.get_bytes(
            "https://example.com/data",
            max_bytes=10,
            timeout=5,
        )

    streamed = SafeHttpClient(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, content=b"hello world")
        ),
        resolver=_resolver_public,
    )
    with pytest.raises(ValueError, match="响应过大"):
        streamed.get_bytes(
            "https://example.com/data",
            max_bytes=10,
            timeout=5,
        )


def test_async_stream_rejects_oversize_body() -> None:
    class AsyncTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(
            self,
            request: httpx.Request,
        ) -> httpx.Response:
            del request
            return httpx.Response(200, content=b"hello world")

    async def collect() -> bytes:
        client = SafeHttpClient(
            async_transport=AsyncTransport(),
            resolver=_resolver_public,
        )
        chunks = []
        async for chunk in client.stream(
            "https://example.com/data",
            timeout=5,
            max_bytes=10,
        ):
            chunks.append(chunk)
        return b"".join(chunks)

    with pytest.raises(ValueError, match="响应过大"):
        asyncio.run(collect())
