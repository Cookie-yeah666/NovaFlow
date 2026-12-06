from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import httpx

from app.life.watch.safety import WatchUrlError
from app.life.watch.streaming import WatchStreamProxy


class _Handler(BaseHTTPRequestHandler):
    seen_headers: list[dict[str, str]] = []

    def do_GET(self):
        type(self).seen_headers.append(dict(self.headers))
        if self.path.startswith("/playlist.m3u8"):
            body = (
                b"#EXTM3U\n"
                b"#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\n"
                b"#EXTINF:4,\nsegment.ts\n"
            )
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "application/vnd.apple.mpegurl",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/video.mp4":
            body = b"0123456789"
            header = self.headers.get("Range", "")
            if header == "bytes=0-3":
                self.send_response(206)
                self.send_header("Content-Range", "bytes 0-3/10")
                body = body[:4]
            else:
                self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, _format, *_args):
        return


async def _body(response) -> bytes:
    if hasattr(response, "body"):
        return response.body
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk)
    return b"".join(chunks)


def test_proxy_forwards_range_and_content_range() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/video.mp4"
        proxy = WatchStreamProxy(allow_private=True)

        async def run():
            response = await proxy.open(
                url,
                {
                    "range": "bytes=0-3",
                    "cookie": "novaflow-session=secret",
                },
                kind="point",
            )
            body = await _body(response)
            return response, body

        response, body = asyncio.run(run())
        assert response.status_code == 206
        assert response.headers["content-range"] == "bytes 0-3/10"
        assert body == b"0123"
        assert "cookie" not in {
            key.lower() for key in _Handler.seen_headers[-1]
        }
    finally:
        server.shutdown()
        server.server_close()


def test_proxy_rewrites_hls_uris_through_novaflow() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/playlist.m3u8"
        proxy = WatchStreamProxy(allow_private=True)

        async def run():
            response = await proxy.open(url, {}, kind="point")
            return response, await _body(response)

        response, body = asyncio.run(run())
        text = body.decode()
        assert response.status_code == 200
        assert "/api/v1/life/watch/proxy?url=" in text
        assert "key.bin" not in text.split("/api/v1/life/watch/proxy?url=")[0]
        rewritten_key = text.split("URI=\"", 1)[1].split("\"", 1)[0]
        assert rewritten_key.startswith("/api/v1/life/watch/proxy?url=")
    finally:
        server.shutdown()
        server.server_close()


def test_proxy_rejects_private_url_without_explicit_permission() -> None:
    proxy = WatchStreamProxy()
    with pytest.raises(WatchUrlError):
        asyncio.run(
            proxy.open(
                "http://127.0.0.1/video.mp4",
                {},
                kind="point",
            )
        )


def test_stream_proxy_pins_public_ip_and_preserves_upstream_url() -> None:
    seen: dict[str, str] = {}

    class MediaStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"media"

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["host"] = request.headers["host"]
        return httpx.Response(
            200,
            headers={"content-type": "video/mp4"},
            stream=MediaStream(),
            request=request,
        )

    proxy = WatchStreamProxy(
        transport=httpx.MockTransport(handler),
        resolver=lambda _host, _port: ["93.184.216.34"],
    )

    async def run():
        response = await proxy.open(
            "https://media.example/video.mp4",
            {},
            kind="point",
        )
        return response, await _body(response)

    response, body = asyncio.run(run())
    assert response.status_code == 200
    assert body == b"media"
    assert seen["url"] == "https://93.184.216.34/video.mp4"
    assert seen["host"] == "media.example"
