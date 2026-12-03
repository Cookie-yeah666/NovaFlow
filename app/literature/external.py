"""Official-API literature discovery.

Only documented public HTTP APIs are used.  This module does not scrape pages,
bypass paywalls, download restricted full text, or collect credentials.  If the
provider is unavailable, callers expose a stable error and keep local search
available.
"""

from __future__ import annotations

import html
import os
import re
from typing import Any

import httpx

from app.literature.errors import (
    ExternalLiteratureInvalidResponseError,
    ExternalLiteratureUnavailableError,
    LiteratureInputError,
)


SUPPORTED_PROVIDERS = frozenset({"openalex", "crossref"})


def _openalex_abstract(index: Any) -> str:
    if not isinstance(index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, indexes in index.items():
        if not isinstance(indexes, list):
            continue
        for position in indexes:
            if isinstance(position, int):
                positions.append((position, str(word)))
    if not positions:
        return ""
    result = [""] * (max(position for position, _ in positions) + 1)
    for position, word in positions:
        result[position] = word
    return " ".join(word for word in result if word)


def _clean_text(value: Any) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return " ".join(text.split())


def _openalex_result_item(work: dict[str, Any]) -> dict[str, Any] | None:
    title = _clean_text(work.get("title") or work.get("display_name"))
    if not title:
        return None
    source = (work.get("primary_location") or {}).get("source") or {}
    openalex_id = str(work.get("id") or "").rstrip("/").split("/")[-1]
    doi = str(work.get("doi") or "")
    landing_url = (work.get("primary_location") or {}).get("landing_page_url")
    source_url = doi or landing_url or str(work.get("id") or "")
    authors = []
    for authorship in work.get("authorships", []):
        if not isinstance(authorship, dict):
            continue
        name = _clean_text((authorship.get("author") or {}).get("display_name"))
        if name:
            authors.append(name)
    tags = [
        _clean_text(item.get("display_name"))
        for item in work.get("keywords", [])
        if isinstance(item, dict) and item.get("display_name")
    ][:6]
    return {
        "external_id": f"openalex:{openalex_id}",
        "provider": "openalex",
        "paper_id": f"external-openalex-{openalex_id}",
        "title": title,
        "authors": authors[:30],
        "year": work.get("publication_year"),
        "published_at": work.get("publication_date"),
        "venue": _clean_text(source.get("display_name")),
        "citations": int(work.get("cited_by_count") or 0),
        "abstract": _openalex_abstract(work.get("abstract_inverted_index")),
        "tags": tags,
        "method": "",
        "evidence": "",
        "limitation": "",
        "domain": " · ".join(tags[:2]) or "外部论文索引",
        "extension": "外部元数据，需阅读来源后补充研究延伸。",
        "url": source_url,
        "source_url": source_url,
        "source_status": "external_index",
        "source_note": "OpenAlex 官方公开 API 元数据，未下载全文。",
        "doi": doi,
        "openalex_id": openalex_id,
        "is_retracted": bool(work.get("is_retracted")),
        "external": True,
        "is_local": False,
        "saved": False,
    }


class ExternalLiteratureClient:
    """Search official literature metadata APIs without scraping."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 12,
        contact_email: str | None = None,
    ) -> None:
        self.transport = transport
        self.timeout_seconds = timeout_seconds
        self.contact_email = (
            contact_email
            if contact_email is not None
            else os.environ.get("STUDYFORGE_LITERATURE_CONTACT_EMAIL", "")
        ).strip()

    def search(
        self,
        *,
        provider: str,
        query: str,
        limit: int = 20,
        year: int | None = None,
    ) -> dict[str, Any]:
        normalized_provider = provider.strip().casefold()
        if normalized_provider not in SUPPORTED_PROVIDERS:
            raise LiteratureInputError(
                "外部检索只支持 OpenAlex 或 Crossref"
            )
        clean_query = query.strip()
        if len(clean_query) < 2:
            raise LiteratureInputError("外部检索至少需要 2 个字符")
        capped_limit = max(1, min(limit, 50))
        if normalized_provider == "openalex":
            items = self._search_openalex(
                clean_query,
                limit=capped_limit,
                year=year,
            )
        else:
            items = self._search_crossref(
                clean_query,
                limit=capped_limit,
                year=year,
            )
        provider_name = (
            "OpenAlex" if normalized_provider == "openalex" else "Crossref"
        )
        return {
            "status": "ok" if items else "empty",
            "message": (
                f"{provider_name} 返回 {len(items)} 篇论文。"
                if items
                else f"{provider_name} 没有匹配结果，可改用本地检索。"
            ),
            "provider": normalized_provider,
            "provider_name": provider_name,
            "query": clean_query,
            "items": items,
            "result_count": len(items),
            "source": {
                "kind": "official_public_api",
                "status": "available",
                "message": f"通过 {provider_name} 官方公开 API 查询元数据。",
            },
        }

    def _client(self) -> httpx.Client:
        headers = {
            "Accept": "application/json",
            "User-Agent": "NovaFlow-Literature/1.0",
        }
        if self.contact_email:
            headers["User-Agent"] += f" (mailto:{self.contact_email})"
        return httpx.Client(
            timeout=self.timeout_seconds,
            headers=headers,
            transport=self.transport,
            follow_redirects=True,
        )

    def _request_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with self._client() as client:
                response = client.get(url, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise ExternalLiteratureUnavailableError(
                "外部论文数据库响应超时，请改用本地检索"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalLiteratureUnavailableError() from exc
        if not isinstance(payload, dict):
            raise ExternalLiteratureInvalidResponseError()
        return payload

    def _search_openalex(
        self,
        query: str,
        *,
        limit: int,
        year: int | None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "search": query,
            "per-page": limit,
            "sort": "relevance_score:desc",
        }
        if year is not None:
            params["filter"] = f"publication_year:{year}"
        if self.contact_email:
            params["mailto"] = self.contact_email
        payload = self._request_json(
            "https://api.openalex.org/works",
            params,
        )
        results = payload.get("results")
        if not isinstance(results, list):
            raise ExternalLiteratureInvalidResponseError()
        items: list[dict[str, Any]] = []
        for work in results:
            if not isinstance(work, dict):
                continue
            title = _clean_text(work.get("title") or work.get("display_name"))
            if not title:
                continue
            source = (work.get("primary_location") or {}).get("source") or {}
            openalex_id = str(work.get("id") or "").rstrip("/").split("/")[-1]
            doi = str(work.get("doi") or "")
            landing_url = (work.get("primary_location") or {}).get(
                "landing_page_url"
            )
            source_url = doi or landing_url or str(work.get("id") or "")
            authors = [
                _clean_text(
                    (
                        (authorship.get("author") or {}).get("display_name")
                        if isinstance(authorship, dict)
                        else ""
                    )
                )
                for authorship in work.get("authorships", [])
                if isinstance(authorship, dict)
            ]
            tags = [
                _clean_text(item.get("display_name"))
                for item in work.get("keywords", [])
                if isinstance(item, dict) and item.get("display_name")
            ][:6]
            items.append(
                {
                    "external_id": f"openalex:{openalex_id}",
                    "provider": "openalex",
                    "paper_id": f"external-openalex-{openalex_id}",
                    "title": title,
                    "authors": [author for author in authors if author][:30],
                    "year": work.get("publication_year"),
                    "published_at": work.get("publication_date"),
                    "venue": _clean_text(source.get("display_name")),
                    "citations": int(work.get("cited_by_count") or 0),
                    "abstract": _openalex_abstract(
                        work.get("abstract_inverted_index")
                    ),
                    "tags": tags,
                    "method": "",
                    "evidence": "",
                    "limitation": "",
                    "domain": " · ".join(tags[:2]) or "外部论文索引",
                    "extension": "外部元数据，需阅读来源后补充研究延伸。",
                    "url": source_url,
                    "source_url": source_url,
                    "source_status": "external_index",
                    "source_note": "OpenAlex 官方公开 API 元数据，未下载全文。",
                    "doi": doi,
                    "external": True,
                    "is_local": False,
                    "saved": False,
                }
            )
        return items

    def _search_crossref(
        self,
        query: str,
        *,
        limit: int,
        year: int | None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "query.bibliographic": query,
            "rows": limit,
            "sort": "relevance",
            "order": "desc",
        }
        if year is not None:
            params["filter"] = f"from-pub-date:{year}-01-01,until-pub-date:{year}-12-31"
        if self.contact_email:
            params["mailto"] = self.contact_email
        payload = self._request_json(
            "https://api.crossref.org/works",
            params,
        )
        message = payload.get("message")
        results = message.get("items") if isinstance(message, dict) else None
        if not isinstance(results, list):
            raise ExternalLiteratureInvalidResponseError()
        items: list[dict[str, Any]] = []
        for work in results:
            if not isinstance(work, dict):
                continue
            titles = work.get("title") or []
            title = _clean_text(titles[0] if isinstance(titles, list) and titles else titles)
            if not title:
                continue
            doi = _clean_text(work.get("DOI"))
            source_url = (
                _clean_text(work.get("URL"))
                or (f"https://doi.org/{doi}" if doi else "")
            )
            authors = []
            for author in work.get("author", []):
                if not isinstance(author, dict):
                    continue
                name = " ".join(
                    part
                    for part in (
                        _clean_text(author.get("given")),
                        _clean_text(author.get("family")),
                    )
                    if part
                )
                if name:
                    authors.append(name)
            date_parts = (
                (work.get("issued") or {}).get("date-parts")
                if isinstance(work.get("issued"), dict)
                else None
            )
            year_value = None
            if date_parts and isinstance(date_parts, list) and date_parts[0]:
                year_value = date_parts[0][0]
            tags = [
                _clean_text(item)
                for item in work.get("subject", [])
                if _clean_text(item)
            ][:6]
            items.append(
                {
                    "external_id": f"crossref:{doi or source_url}",
                    "provider": "crossref",
                    "paper_id": f"external-crossref-{doi or len(items)}",
                    "title": title,
                    "authors": authors[:30],
                    "year": year_value,
                    "published_at": None,
                    "venue": _clean_text(
                        (work.get("container-title") or [""])[0]
                    ),
                    "citations": int(work.get("is-referenced-by-count") or 0),
                    "abstract": _clean_text(work.get("abstract")),
                    "tags": tags,
                    "method": "",
                    "evidence": "",
                    "limitation": "",
                    "domain": " · ".join(tags[:2]) or "外部论文索引",
                    "extension": "外部元数据，需阅读来源后补充研究延伸。",
                    "url": source_url,
                    "source_url": source_url,
                    "source_status": "external_index",
                    "source_note": "Crossref 官方公开 API 元数据，未下载全文。",
                    "doi": doi,
                    "external": True,
                    "is_local": False,
                    "saved": False,
                }
            )
        return items

    def resolve_openalex_work(
        self,
        *,
        doi: str = "",
        title: str = "",
        openalex_id: str = "",
    ) -> dict[str, Any] | None:
        if openalex_id:
            payload = self._request_json(
                f"https://api.openalex.org/works/{openalex_id}",
                {},
            )
            return payload
        if doi:
            normalized_doi = doi.removeprefix("https://doi.org/")
            payload = self._request_json(
                f"https://api.openalex.org/works/https://doi.org/{normalized_doi}",
                {},
            )
            return payload
        if title:
            payload = self._request_json(
                "https://api.openalex.org/works",
                {"search": title, "per-page": 1},
            )
            results = payload.get("results")
            if isinstance(results, list) and results:
                first = results[0]
                return first if isinstance(first, dict) else None
            return None
        return None

    def citation_graph(
        self,
        *,
        doi: str = "",
        title: str = "",
        openalex_id: str = "",
        direction: str,
        limit: int = 10,
    ) -> dict[str, Any]:
        if direction not in {"references", "citations"}:
            raise LiteratureInputError("引文方向只支持 references 或 citations")
        capped = max(1, min(limit, 30))
        source_work = self.resolve_openalex_work(
            doi=doi,
            title=title,
            openalex_id=openalex_id,
        )
        if source_work is None:
            return {
                "status": "not_found",
                "direction": direction,
                "source_work_id": "",
                "items": [],
                "count": 0,
                "message": "OpenAlex 未找到可建立引文网络的论文记录。",
            }
        source_id = str(source_work.get("id") or "").rstrip("/").split("/")[-1]
        if direction == "references":
            reference_ids = [
                str(value).rstrip("/").split("/")[-1]
                for value in source_work.get("referenced_works", [])
                if value
            ][:capped]
            if reference_ids:
                payload = self._request_json(
                    "https://api.openalex.org/works",
                    {
                        "filter": f"openalex_id:{'|'.join(reference_ids)}",
                        "per-page": capped,
                    },
                )
                works = payload.get("results", [])
            else:
                works = []
        else:
            payload = self._request_json(
                "https://api.openalex.org/works",
                {
                    "filter": f"cites:{source_id}",
                    "per-page": capped,
                    "sort": "cited_by_count:desc",
                },
            )
            works = payload.get("results", [])
        items = [
            item
            for work in works
            if isinstance(work, dict)
            for item in [_openalex_result_item(work)]
            if item is not None
        ]
        return {
            "status": "ok" if items else "empty",
            "direction": direction,
            "source_work_id": source_id,
            "items": items,
            "count": len(items),
            "message": (
                f"从 OpenAlex 获取 {len(items)} 篇"
                f"{'参考文献' if direction == 'references' else '引用文献'}。"
            ),
        }

    def verify_identifier(
        self,
        *,
        doi: str = "",
        title: str = "",
        year: int | None = None,
        openalex_id: str = "",
    ) -> dict[str, Any]:
        work = self.resolve_openalex_work(
            doi=doi,
            title=title,
            openalex_id=openalex_id,
        )
        if work is None:
            return {
                "status": "not_found",
                "message": "OpenAlex 未找到对应论文记录。",
                "retracted": False,
            }
        item = _openalex_result_item(work)
        if item is None:
            return {
                "status": "invalid",
                "message": "OpenAlex 返回的论文元数据不完整。",
                "retracted": False,
            }
        normalized_title = re.sub(r"[^a-z0-9]+", " ", title.casefold()).strip()
        remote_title = re.sub(
            r"[^a-z0-9]+",
            " ",
            item["title"].casefold(),
        ).strip()
        title_matches = bool(
            normalized_title
            and (
                normalized_title == remote_title
                or normalized_title in remote_title
                or remote_title in normalized_title
            )
        )
        year_matches = year is None or item.get("year") is None or int(year) == int(item["year"])
        retracted = bool(item.get("is_retracted"))
        status = (
            "retracted"
            if retracted
            else "verified"
            if title_matches and year_matches
            else "metadata_mismatch"
        )
        return {
            "status": status,
            "retracted": retracted,
            "title_matches": title_matches,
            "year_matches": year_matches,
            "matched_paper": item,
            "message": {
                "verified": "标题和年份与 OpenAlex 元数据一致。",
                "metadata_mismatch": "论文元数据存在差异，引用前需要人工核对。",
                "retracted": "OpenAlex 标记该论文可能已撤稿，请立即查看来源。",
            }[status],
        }
