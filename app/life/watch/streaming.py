"""Safe same-origin point-video and live-stream proxying."""

from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import quote, urljoin, urlparse

import httpx
from starlette.responses import Response, StreamingResponse

from app.life.watch.safety import Resolver, pin_public_request


URI_ATTRIBUTE_RE = re.compile(r'URI="([^"]+)"', re.IGNORECASE)
ALLOWED_REQUEST_HEADERS = {
    "accept",
    "accept-language",
    "if-modified-since",
    "if-none-match",
    "if-range",
    "range",
    "referer",
    "user-agent",
}
ALLOWED_RESPONSE_HEADERS = {
    "accept-ranges",
    "cache-control",
    "content-disposition",
    "content-length",
    "content-range",
    "content-type",
    "etag",
    "last-modified",
}


class WatchStreamProxy:
    def __init__(
        self,
        *,
        allow_private: bool = False,
        timeout: float = 30,
        max_redirects: int = 5,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver | None = None,
    ) -> None:
        self.allow_private = allow_private
        self.timeout = timeout
        self.max_redirects = max_redirects
        self.transport = transport
        self.resolver = resolver

    def _validate(self, url: str) -> str:
        pinned, _headers, _extensions = pin_public_request(
            url,
            allow_private=self.allow_private,
            resolver=self.resolver,
        )
        return url.strip() if pinned else url

    @staticmethod
    def _request_headers(headers: Mapping[str, str]) -> dict[str, str]:
        return {
            key: value
            for key, value in headers.items()
            if key.lower() in ALLOWED_REQUEST_HEADERS
        }

    @staticmethod
    def _response_headers(headers: Mapping[str, str]) -> dict[str, str]:
        return {
            key: value
            for key, value in headers.items()
            if key.lower() in ALLOWED_RESPONSE_HEADERS
        }

    @staticmethod
    def _proxy_path(kind: str) -> str:
        return (
            "/api/v1/life/watch/live/stream"
            if kind == "live"
            else "/api/v1/life/watch/proxy"
        )

    def rewrite_m3u8(
        self,
        content: str,
        base_url: str,
        *,
        kind: str = "point",
    ) -> str:
        endpoint = self._proxy_path(kind)

        def proxied(value: str) -> str:
            absolute = urljoin(base_url, value.strip())
            return f"{endpoint}?url={quote(absolute, safe='')}"

        output: list[str] = []
        for line in content.splitlines():
            stripped = line.strip()
            if not stripped:
                output.append(line)
                continue
            if stripped.startswith("#"):
                output.append(
                    URI_ATTRIBUTE_RE.sub(
                        lambda match: f'URI="{proxied(match.group(1))}"',
                        line,
                    )
                )
                continue
            output.append(proxied(stripped))
        return "\n".join(output) + ("\n" if content.endswith("\n") else "")

    async def open(
        self,
        target_url: str,
        request_headers: Mapping[str, str],
        *,
        kind: str = "point",
    ) -> Response:
        current = self._validate(target_url)
        headers = self._request_headers(request_headers)
        host = (urlparse(current).hostname or "").lower()
        if host.endswith("doubanio.com"):
            headers["referer"] = "https://movie.douban.com/"
            headers["user-agent"] = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            )
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                self.timeout,
                connect=min(15, self.timeout),
            ),
            follow_redirects=False,
            transport=self.transport,
            trust_env=False,
        )
        response: httpx.Response | None = None
        try:
            for redirect_count in range(self.max_redirects + 1):
                pinned, host_header, extensions = pin_public_request(
                    current,
                    allow_private=self.allow_private,
                    resolver=self.resolver,
                )
                pinned_headers = dict(headers)
                if not any(
                    key.lower() == "host" for key in pinned_headers
                ):
                    pinned_headers.update(host_header)
                request = client.build_request(
                    "GET",
                    pinned,
                    headers=pinned_headers,
                    extensions=extensions,
                )
                response = await client.send(request, stream=True)
                if response.is_redirect:
                    location = response.headers.get("location", "")
                    await response.aclose()
                    response = None
                    if not location or redirect_count >= self.max_redirects:
                        raise ValueError("媒体重定向次数过多")
                    current = self._validate(urljoin(current, location))
                    continue
                break
            else:
                raise ValueError("媒体重定向次数过多")

            content_type = response.headers.get(
                "content-type",
                "application/octet-stream",
            )
            is_hls = (
                "mpegurl" in content_type.lower()
                or current.split("?", 1)[0].lower().endswith(".m3u8")
            )
            if is_hls:
                content = (await response.aread()).decode(
                    "utf-8",
                    errors="replace",
                )
                await response.aclose()
                response = None
                await client.aclose()
                rewritten = self.rewrite_m3u8(
                    content,
                    current,
                    kind=kind,
                ).encode("utf-8")
                return Response(
                    rewritten,
                    status_code=200,
                    media_type="application/vnd.apple.mpegurl",
                    headers={
                        "Cache-Control": "no-store",
                        "Content-Type": "application/vnd.apple.mpegurl",
                    },
                )

            upstream = response
            response_headers = self._response_headers(upstream.headers)
            response_headers["Cache-Control"] = "no-store"

            async def chunks():
                try:
                    async for chunk in upstream.aiter_raw():
                        if chunk:
                            yield chunk
                finally:
                    await upstream.aclose()
                    await client.aclose()

            return StreamingResponse(
                chunks(),
                status_code=upstream.status_code,
                headers=response_headers,
            )
        except Exception:
            if response is not None:
                await response.aclose()
            await client.aclose()
            raise
