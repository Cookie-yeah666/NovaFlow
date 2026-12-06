"""Bounded network access for user-supplied watch sources."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx


Resolver = Callable[[str, int | None], list[str]]


class WatchUrlError(ValueError):
    """Raised when a user supplied URL targets a forbidden destination."""


class WatchHttpError(RuntimeError):
    """Raised when a safe upstream request returns an error status."""


@dataclass(frozen=True, slots=True)
class SafeResponse:
    status_code: int
    url: str
    headers: dict[str, str]
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


def _system_resolver(host: str, port: int | None) -> list[str]:
    infos = socket.getaddrinfo(
        host,
        port or 443,
        type=socket.SOCK_STREAM,
    )
    addresses: list[str] = []
    for info in infos:
        address = info[4][0]
        if address not in addresses:
            addresses.append(address)
    return addresses


def _is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global


def validate_public_url(
    url: str,
    *,
    allow_private: bool = False,
    resolver: Resolver | None = None,
) -> str:
    """Validate a source URL and every hostname resolved for it."""

    try:
        parsed = urlsplit(str(url or "").strip())
    except ValueError as exc:
        raise WatchUrlError("链接格式无效") from exc
    if parsed.scheme not in {"http", "https"}:
        raise WatchUrlError("只允许 HTTP 或 HTTPS 链接")
    if parsed.username is not None or parsed.password is not None:
        raise WatchUrlError("链接不能包含用户名或密码")
    host = (parsed.hostname or "").strip().rstrip(".").lower()
    if not host:
        raise WatchUrlError("链接缺少主机名")
    if host == "localhost" or host.endswith(".localhost"):
        if not allow_private:
            raise WatchUrlError("不允许访问本机地址")
        return str(url).strip()
    if allow_private:
        return str(url).strip()

    addresses: list[str]
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        lookup = resolver or _system_resolver
        try:
            raw = lookup(host, parsed.port)
        except OSError as exc:
            raise WatchUrlError("来源域名无法解析") from exc
        addresses = []
        for item in raw:
            if isinstance(item, str):
                addresses.append(item)
            elif isinstance(item, tuple) and item:
                addresses.append(str(item[0]))
    else:
        addresses = [str(literal)]
    if not addresses:
        raise WatchUrlError("来源域名没有可用地址")
    if any(not _is_public(address) for address in addresses):
        raise WatchUrlError("不允许访问私网、环回或保留地址")
    return str(url).strip()


def pin_public_request(
    url: str,
    *,
    allow_private: bool = False,
    resolver: Resolver | None = None,
) -> tuple[str, dict[str, str], dict[str, str]]:
    """Validate a URL and return a request pinned to a public IP address."""

    current = validate_public_url(
        url,
        allow_private=allow_private,
        resolver=resolver,
    )
    if allow_private:
        return current, {}, {}
    parsed = urlsplit(current)
    host = (parsed.hostname or "").rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        lookup = resolver or _system_resolver
        try:
            raw = lookup(host, parsed.port)
        except OSError as exc:
            raise WatchUrlError("来源域名无法解析") from exc
        addresses = []
        for item in raw:
            address = (
                item
                if isinstance(item, str)
                else str(item[0])
                if isinstance(item, tuple) and item
                else ""
            )
            if address and address not in addresses:
                addresses.append(address)
        if not addresses:
            raise WatchUrlError("来源域名没有可用地址")
        if any(not _is_public(address) for address in addresses):
            raise WatchUrlError("不允许访问私网、环回或保留地址")
        address = addresses[0]
    else:
        address = str(literal)
    host_for_url = f"[{address}]" if ":" in address else address
    port = f":{parsed.port}" if parsed.port is not None else ""
    pinned = urlunsplit(
        (
            parsed.scheme,
            f"{host_for_url}{port}",
            parsed.path or "/",
            parsed.query,
            "",
        )
    )
    return (
        pinned,
        {"Host": parsed.netloc},
        {"sni_hostname": host},
    )


class SafeHttpClient:
    """Small HTTP boundary with redirect, size and destination checks."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        async_transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver | None = None,
        allow_private: bool = False,
        max_redirects: int = 5,
    ) -> None:
        self.transport = transport
        self.async_transport = async_transport
        self.resolver = resolver
        self.allow_private = allow_private
        self.max_redirects = max(0, int(max_redirects))

    def _validate(self, url: str) -> str:
        return validate_public_url(
            url,
            allow_private=self.allow_private,
            resolver=self.resolver,
        )

    def _pinned_request(
        self,
        url: str,
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        return pin_public_request(
            url,
            allow_private=self.allow_private,
            resolver=self.resolver,
        )

    def get_bytes(
        self,
        url: str,
        *,
        max_bytes: int,
        timeout: float,
        headers: dict[str, str] | None = None,
    ) -> SafeResponse:
        current = self._validate(url)
        request_headers = dict(headers or {})
        for redirect_count in range(self.max_redirects + 1):
            pinned, host_header, extensions = self._pinned_request(current)
            pinned_headers = dict(request_headers)
            if not any(key.lower() == "host" for key in pinned_headers):
                pinned_headers.update(host_header)
            with httpx.Client(
                transport=self.transport,
                timeout=httpx.Timeout(timeout, connect=min(timeout, 15.0)),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                with client.stream(
                    "GET",
                    pinned,
                    headers=pinned_headers,
                    extensions=extensions,
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location", "")
                        if not location:
                            raise WatchHttpError("来源返回了无目标重定向")
                        if redirect_count >= self.max_redirects:
                            raise WatchHttpError("来源重定向次数过多")
                        current = self._validate(urljoin(current, location))
                        continue
                    if response.status_code >= 400:
                        raise WatchHttpError(
                            f"来源返回 HTTP {response.status_code}"
                        )
                    declared = response.headers.get("content-length")
                    if declared:
                        try:
                            declared_size = int(declared)
                        except ValueError:
                            declared_size = 0
                        if declared_size > max_bytes:
                            raise ValueError("响应过大")
                    content = bytearray()
                    for chunk in response.iter_bytes():
                        content.extend(chunk)
                        if len(content) > max_bytes:
                            raise ValueError("响应过大")
                    return SafeResponse(
                        status_code=response.status_code,
                        url=current,
                        headers={
                            key.lower(): value
                            for key, value in response.headers.items()
                        },
                        content=bytes(content),
                    )
        raise WatchHttpError("来源重定向次数过多")

    async def stream(
        self,
        url: str,
        *,
        timeout: float,
        headers: dict[str, str] | None = None,
        max_bytes: int = 64 * 1024 * 1024,
    ) -> AsyncIterator[bytes]:
        current = self._validate(url)
        request_headers = dict(headers or {})
        for redirect_count in range(self.max_redirects + 1):
            pinned, host_header, extensions = self._pinned_request(current)
            pinned_headers = dict(request_headers)
            if not any(key.lower() == "host" for key in pinned_headers):
                pinned_headers.update(host_header)
            async with httpx.AsyncClient(
                transport=self.async_transport,
                timeout=httpx.Timeout(timeout, connect=min(timeout, 15.0)),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "GET",
                    pinned,
                    headers=pinned_headers,
                    extensions=extensions,
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location", "")
                        if not location:
                            raise WatchHttpError("来源返回了无目标重定向")
                        if redirect_count >= self.max_redirects:
                            raise WatchHttpError("来源重定向次数过多")
                        current = self._validate(urljoin(current, location))
                        continue
                    if response.status_code >= 400:
                        raise WatchHttpError(
                            f"来源返回 HTTP {response.status_code}"
                        )
                    declared = response.headers.get("content-length")
                    if declared:
                        try:
                            declared_size = int(declared)
                        except ValueError:
                            declared_size = 0
                        if declared_size > max_bytes:
                            raise ValueError("响应过大")
                    sent = 0
                    async for chunk in response.aiter_bytes():
                        sent += len(chunk)
                        if sent > max_bytes:
                            raise ValueError("响应过大")
                        yield chunk
                    return
        raise WatchHttpError("来源重定向次数过多")
