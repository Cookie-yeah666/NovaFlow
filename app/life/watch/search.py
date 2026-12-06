"""Source availability and future aggregation helpers."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import datetime, timezone
from time import monotonic
from typing import Any

from app.life.watch.models import (
    SearchFailure,
    SearchPage,
    SearchResult,
    WatchSource,
)
from app.life.watch.sources import (
    CmsSourceAdapter,
    is_adult_content,
    is_relevant,
    normalize_title,
)
from app.life.watch.store import WatchStore


def source_available(
    store: WatchStore,
    owner: str,
    source: WatchSource,
    *,
    now: datetime | None = None,
) -> bool:
    if not source.enabled or not source.selected:
        return False
    health = store.sources.health(owner, source.id)
    if health is None:
        return True
    if health.manual_disabled or health.permanent:
        return False
    if not health.disabled_until:
        return True
    try:
        disabled_until = datetime.fromisoformat(health.disabled_until)
    except ValueError:
        return False
    if disabled_until.tzinfo is None:
        disabled_until = disabled_until.replace(tzinfo=timezone.utc)
    return disabled_until <= (now or datetime.now(timezone.utc))


def available_sources(
    store: WatchStore,
    owner: str,
    *,
    now: datetime | None = None,
) -> list[WatchSource]:
    return [
        source
        for source in store.sources.list(owner)
        if source_available(store, owner, source, now=now)
    ]


def _result_key(item: SearchResult) -> tuple[str, str]:
    return item.source_id, item.vod_id


class WatchSearchService:
    """Aggregate source searches without letting one source fail the page."""

    def __init__(
        self,
        store: WatchStore,
        adapter: CmsSourceAdapter,
    ) -> None:
        self.store = store
        self.adapter = adapter

    def _sources(
        self,
        owner: str,
        source_ids: list[str],
    ) -> list[WatchSource]:
        requested = set(source_ids)
        return [
            source
            for source in available_sources(self.store, owner)
            if not requested or source.id in requested
        ]

    def _search_one(
        self,
        owner: str,
        source: WatchSource,
        query: str,
        max_pages: int,
    ) -> tuple[list[SearchResult], SearchFailure | None]:
        started = monotonic()
        try:
            results = self.adapter.search(
                source,
                query,
                limit=200,
                max_pages=max_pages,
            )
            latency = max(0, round((monotonic() - started) * 1000))
            self.store.sources.record_health(
                owner,
                source.id,
                True,
                latency,
                "",
            )
            return results, None
        except Exception as exc:  # noqa: BLE001
            latency = max(0, round((monotonic() - started) * 1000))
            timed_out = isinstance(exc, (TimeoutError, asyncio.TimeoutError))
            error = str(exc)[:500] or type(exc).__name__
            self.store.sources.record_health(
                owner,
                source.id,
                False,
                latency,
                error,
            )
            return [], SearchFailure(
                source_id=source.id,
                source_name=source.name,
                error=error,
                timed_out=timed_out,
            )

    @staticmethod
    def _merge(
        query: str,
        results: list[SearchResult],
        failures: list[SearchFailure],
        searched_sources: int,
        adult_filter: bool,
    ) -> SearchPage:
        seen: set[tuple[str, str]] = set()
        merged: list[SearchResult] = []
        for result in results:
            key = _result_key(result)
            if key in seen:
                continue
            seen.add(key)
            if not is_relevant(query, result.name):
                continue
            if adult_filter and (
                result.adult or is_adult_content(result.type_name)
            ):
                continue
            merged.append(result)

        def rank(item: SearchResult) -> tuple[int, str, str]:
            normalized = normalize_title(item.name)
            query_text = normalize_title(query)
            if normalized == query_text:
                priority = 0
            elif normalized.startswith(query_text):
                priority = 1
            else:
                priority = 2
            return priority, normalized, item.source_id

        merged.sort(key=rank)
        return SearchPage(
            query=query,
            results=merged,
            failures=failures,
            searched_sources=searched_sources,
        )

    def search(
        self,
        owner: str,
        query: str,
        source_ids: list[str] | None = None,
        adult_filter: bool = True,
        *,
        max_pages: int = 5,
    ) -> SearchPage:
        clean_query = str(query or "").strip()
        if not clean_query:
            raise ValueError("搜索关键词不能为空")
        self.store.record_search(owner, clean_query)
        sources = self._sources(owner, list(source_ids or []))
        results: list[SearchResult] = []
        failures: list[SearchFailure] = []
        if sources:
            workers = min(6, len(sources))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {
                    pool.submit(
                        self._search_one,
                        owner,
                        source,
                        clean_query,
                        max_pages,
                    ): source
                    for source in sources
                }
                for future in as_completed(futures):
                    source_results, failure = future.result()
                    results.extend(source_results)
                    if failure:
                        failures.append(failure)
        failures.sort(key=lambda failure: failure.source_name)
        return self._merge(
            clean_query,
            results,
            failures,
            len(sources),
            adult_filter,
        )

    async def stream(
        self,
        owner: str,
        query: str,
        source_ids: list[str] | None = None,
        adult_filter: bool = True,
        *,
        max_pages: int = 5,
    ) -> Any:
        clean_query = str(query or "").strip()
        if not clean_query:
            raise ValueError("搜索关键词不能为空")
        self.store.record_search(owner, clean_query)
        sources = self._sources(owner, list(source_ids or []))
        tasks = {
            asyncio.create_task(
                asyncio.to_thread(
                    self._search_one,
                    owner,
                    source,
                    clean_query,
                    max_pages,
                )
            ): source
            for source in sources
        }
        results: list[SearchResult] = []
        failures: list[SearchFailure] = []
        try:
            for completed in asyncio.as_completed(tasks):
                source_results, failure = await completed
                results.extend(source_results)
                if failure:
                    failures.append(failure)
                yield {
                    "type": "source",
                    "source_id": (
                        failure.source_id
                        if failure
                        else source_results[0].source_id
                        if source_results
                        else ""
                    ),
                    "ok": failure is None,
                    "results": [asdict(item) for item in source_results],
                    "failure": asdict(failure) if failure else None,
                }
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
        page = self._merge(
            clean_query,
            results,
            failures,
            len(sources),
            adult_filter,
        )
        yield {
            "type": "done",
            "results": [asdict(item) for item in page.results],
            "failures": [asdict(failure) for failure in page.failures],
            "searched_sources": page.searched_sources,
        }
