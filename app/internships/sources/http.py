from __future__ import annotations

import json
import time
from urllib.parse import urlparse

import httpx

from app.internships.sources.base import SourceFetchError


class AllowlistedHttpClient:
    """Small outbound client restricted to configured public source hosts."""

    def __init__(
        self,
        allowed_hosts: set[str],
        *,
        client: httpx.Client | None = None,
        timeout_seconds: float = 20.0,
        max_response_bytes: int = 4 * 1024 * 1024,
        attempts: int = 2,
    ) -> None:
        self.allowed_hosts = {host.casefold() for host in allowed_hosts}
        self.deadline_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.attempts = max(1, attempts)
        self._owns_client = client is None
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=8.0),
            follow_redirects=False,
            headers={"User-Agent": "NovaFlow internship catalog/1.0"},
        )

    def get_json(self, url: str) -> object:
        return self._json("GET", url)

    def post_json(
        self,
        url: str,
        payload: dict,
        *,
        headers: dict[str, str] | None = None,
    ) -> object:
        return self._json("POST", url, json=payload, headers=headers)

    def _json(self, method: str, url: str, **kwargs: object) -> object:
        host = (urlparse(url).hostname or "").casefold()
        if host not in self.allowed_hosts:
            raise SourceFetchError(
                "host_not_allowed",
                f"来源域名不在允许列表：{host or 'unknown'}",
                retryable=False,
            )
        for attempt in range(self.attempts):
            try:
                return self._request_json(method, url, **kwargs)
            except SourceFetchError as exc:
                if not exc.retryable or attempt + 1 >= self.attempts:
                    raise
                time.sleep(0.4 * (attempt + 1))
        raise AssertionError("unreachable")

    def _request_json(self, method: str, url: str, **kwargs: object) -> object:
        started_at = time.monotonic()
        try:
            with self.client.stream(method, url, **kwargs) as response:
                self._raise_for_status(response)
                content_length = response.headers.get("content-length")
                try:
                    declared_bytes = int(content_length) if content_length else 0
                except ValueError:
                    declared_bytes = 0
                if declared_bytes > self.max_response_bytes:
                    raise SourceFetchError(
                        "response_too_large",
                        "招聘来源响应超过允许大小",
                        retryable=True,
                    )
                chunks: list[bytes] = []
                total_bytes = 0
                for chunk in response.iter_bytes():
                    if time.monotonic() - started_at > self.deadline_seconds:
                        raise SourceFetchError(
                            "timeout",
                            "招聘来源请求超过总时限",
                            retryable=True,
                        )
                    total_bytes += len(chunk)
                    if total_bytes > self.max_response_bytes:
                        raise SourceFetchError(
                            "response_too_large",
                            "招聘来源响应超过允许大小",
                            retryable=True,
                        )
                    chunks.append(chunk)
                body = b"".join(chunks)
        except SourceFetchError:
            raise
        except httpx.TimeoutException as exc:
            raise SourceFetchError("timeout", "招聘来源请求超时", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise SourceFetchError(
                "network_error",
                f"招聘来源请求失败：{exc.__class__.__name__}: {exc}",
                retryable=True,
            ) from exc
        try:
            return json.loads(body)
        except ValueError as exc:
            raise SourceFetchError(
                "invalid_json",
                "招聘来源返回了无效 JSON",
                retryable=False,
            ) from exc

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if 300 <= response.status_code < 400:
            raise SourceFetchError(
                "unexpected_redirect", "招聘来源返回了未授权重定向", retryable=False
            )
        if response.status_code == 429:
            raise SourceFetchError("rate_limited", "招聘来源限流", retryable=True)
        if response.status_code in {408, 425} or response.status_code >= 500:
            raise SourceFetchError(
                "temporary_failure",
                f"招聘来源暂时失败：HTTP {response.status_code}",
                retryable=True,
            )
        if response.status_code == 404:
            raise SourceFetchError("not_found", "招聘来源或 board 不存在", retryable=False)
        if response.status_code >= 400:
            raise SourceFetchError(
                "http_error",
                f"招聘来源返回 HTTP {response.status_code}",
                retryable=False,
            )

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "AllowlistedHttpClient":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
