from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Callable

from app.internships.catalog import (
    CATEGORY_DEFINITIONS,
    DEFAULT_SOURCES,
    SourceDefinition,
)
from app.internships.dedupe import match_existing_job
from app.internships.filters import (
    is_internship_posting,
    posting_category,
)
from app.internships.normalize import normalize_posting
from app.internships.sources.base import FetchBatch, SourceFetchError, get_connector
from app.internships.sources.http import AllowlistedHttpClient
from app.internships.store import InternshipStore


@dataclass
class SourceSyncResult:
    source_id: str
    status: str
    discovered: int = 0
    inserted: int = 0
    updated: int = 0
    stale: int = 0
    closed: int = 0
    complete: bool = False
    error: str | None = None


@dataclass
class SyncSummary:
    ok: int = 0
    failed: int = 0
    results: dict[str, SourceSyncResult] = field(default_factory=dict)


class InternshipService:
    def __init__(
        self,
        store: InternshipStore,
        *,
        sources: tuple[SourceDefinition, ...] | list[SourceDefinition] = DEFAULT_SOURCES,
        connector_factory: Callable[[SourceDefinition], object] | None = None,
    ) -> None:
        self.store = store
        self.sources = {source.source_id: source for source in sources}
        self.connector_factory = connector_factory or self._default_connector
        for source in sources:
            self.store.upsert_source(
                source.source_id,
                source.display_name,
                source.source_kind,
            )

    @staticmethod
    def _default_connector(source: SourceDefinition):
        client = AllowlistedHttpClient(source.allowed_hosts)
        return get_connector(source, client)

    def sync_source(self, source_id: str) -> SourceSyncResult:
        source = self.sources.get(source_id)
        if source is None:
            raise KeyError(f"未知实习来源：{source_id}")
        lease_owner = f"internship-{uuid.uuid4().hex}"
        lease_seconds = int(source.config.get("lease_seconds", "900"))
        if not self.store.claim_source_lease(
            source_id,
            lease_owner,
            lease_seconds=lease_seconds,
        ):
            return SourceSyncResult(
                source_id=source_id,
                status="skipped",
                error="source_busy",
            )
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        self.store.start_sync_run(source_id, run_id)
        result = SourceSyncResult(source_id=source_id, status="running")
        try:
            batch = self.connector_factory(source).fetch()
            if not self.store.renew_source_lease(
                source_id,
                lease_owner,
                lease_seconds=lease_seconds,
            ):
                raise SourceFetchError(
                    "lease_lost",
                    "来源同步租约已过期，拒绝写入过期结果",
                )
            if not isinstance(batch, FetchBatch):
                raise TypeError("connector must return FetchBatch")
            result.discovered = len(batch.postings)
            result.complete = batch.complete
            seen_ids: set[str] = set()
            for raw in batch.postings:
                if not is_internship_posting(raw):
                    continue
                categorized = raw.model_copy(
                    update={"category_id": posting_category(raw)}
                )
                normalized = normalize_posting(categorized, source)
                duplicate = match_existing_job(
                    normalized,
                    self.store.list_dedupe_candidates(
                        normalized.job.company,
                        normalized.job.title,
                        normalized.job.city,
                        normalized.source_link.apply_url,
                    ),
                )
                if (
                    duplicate.kind == "merge_candidate"
                    and duplicate.matched_job_id
                ):
                    normalized.job.job_id = duplicate.matched_job_id
                exists = self.store.get_job(normalized.job.job_id) is not None
                self.store.upsert_job(
                    normalized.job.model_dump(mode="json"),
                    normalized.source_link.model_dump(mode="json"),
                )
                if exists:
                    result.updated += 1
                else:
                    result.inserted += 1
                seen_ids.add(raw.source_job_id)
            lifecycle = self.store.finish_source_scan(
                source_id,
                seen_ids,
                complete=batch.complete,
            )
            result.stale = lifecycle.stale
            result.closed = lifecycle.closed
            if batch.complete:
                result.status = "ok"
                self.store.finish_sync_run(
                    run_id,
                    source_id,
                    status="ok",
                    discovered=result.discovered,
                    inserted=result.inserted,
                    updated=result.updated,
                    stale=result.stale,
                    closed=result.closed,
                    complete=True,
                )
            else:
                result.status = "partial"
                result.error = batch.truncated_reason or "partial_scan"
                self.store.finish_sync_run(
                    run_id,
                    source_id,
                    status="partial",
                    discovered=result.discovered,
                    inserted=result.inserted,
                    updated=result.updated,
                    stale=0,
                    closed=0,
                    complete=False,
                    error=result.error,
                )
        except (SourceFetchError, Exception) as exc:
            result.status = "failed"
            result.error = str(exc)[:500]
            self.store.finish_sync_run(
                run_id,
                source_id,
                status="failed",
                discovered=result.discovered,
                inserted=result.inserted,
                updated=result.updated,
                stale=0,
                closed=0,
                complete=False,
                error=result.error,
            )
        finally:
            self.store.release_source_lease(source_id, lease_owner)
        return result

    def sync_all(self) -> SyncSummary:
        summary = SyncSummary()
        for source_id in self.sources:
            result = self.sync_source(source_id)
            summary.results[source_id] = result
            if result.status == "ok":
                summary.ok += 1
            else:
                summary.failed += 1
        return summary

    def source_health(self) -> dict[str, dict]:
        return self.store.source_health()

    def catalog_metrics(self) -> dict:
        return self.store.catalog_metrics()

    def enqueue_sync_all(self, *, requested_by: str) -> list[str]:
        return self.store.enqueue_sync_sources(
            set(self.sources),
            requested_by=requested_by,
        )

    def categories(self) -> list[dict]:
        result = []
        for definition in CATEGORY_DEFINITIONS:
            metrics = self.store.category_metrics(definition.category_id)
            minimum_coverage_reached = (
                metrics["sources"] >= 3
                and metrics["companies"] >= 5
                and metrics["live_jobs"] >= 30
                and metrics["official_link_completeness"] >= 0.95
                and metrics["requirements_completeness"] >= 0.70
            )
            result.append(
                {
                    "id": definition.category_id,
                    "label": definition.label,
                    "enabled": (
                        definition.enabled
                        or minimum_coverage_reached
                    ),
                    **metrics,
                    "minimum_coverage_reached": minimum_coverage_reached,
                }
            )
        return result
