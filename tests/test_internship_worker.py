from __future__ import annotations

from pathlib import Path
from datetime import UTC, datetime

from app.internships.catalog import SourceDefinition
from app.internships.service import InternshipService
from app.internships.sources.base import FetchBatch, RawPosting, SourceFetchError
from app.internships.store import InternshipStore
from app.internships.worker import run_if_stale, run_loop, source_is_stale


def source(source_id: str, host: str) -> SourceDefinition:
    return SourceDefinition(
        source_id=source_id,
        display_name=source_id,
        source_kind="official_api",
        allowed_hosts={host},
        boards=["example"],
    )


def raw(source_id: str, job_id: str = "1") -> RawPosting:
    return RawPosting(
        source_id=source_id,
        source_job_id=job_id,
        company="星河智算",
        title="AI 应用开发实习生",
        source_url=f"https://example.com/{source_id}/{job_id}",
        apply_url=f"https://example.com/{source_id}/{job_id}",
        location_raw="上海 / 远程",
        salary_raw="260-350元/天",
        requirements_text="熟悉 Python；RAG 项目经验优先。",
        description_excerpt="参与知识库问答产品。",
    )


class FakeConnector:
    def __init__(self, result: FetchBatch | Exception) -> None:
        self.result = result

    def fetch(self) -> FetchBatch:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def service(
    tmp_path: Path,
    sources: list[SourceDefinition],
    connectors: dict[str, FakeConnector],
) -> InternshipService:
    return InternshipService(
        InternshipStore(tmp_path / "internships.db"),
        sources=sources,
        connector_factory=lambda item: connectors[item.source_id],
    )


def test_one_source_failure_does_not_stop_other_sources(tmp_path: Path) -> None:
    sources = [source("good", "good.example"), source("bad", "bad.example")]
    svc = service(
        tmp_path,
        sources,
        {
            "good": FakeConnector(FetchBatch(postings=[raw("good")])),
            "bad": FakeConnector(
                SourceFetchError("timeout", "timed out", retryable=True)
            ),
        },
    )

    summary = svc.sync_all()

    assert summary.ok == 1
    assert summary.failed == 1
    assert summary.results["good"].status == "ok"
    assert summary.results["bad"].status == "failed"


def test_two_successes_mark_source_healthy(tmp_path: Path) -> None:
    item = raw("source")
    svc = service(
        tmp_path,
        [source("source", "source.example")],
        {"source": FakeConnector(FetchBatch(postings=[item]))},
    )

    svc.sync_source("source")

    assert svc.source_health()["source"]["state"] == "healthy"

    svc.sync_source("source")

    health = svc.source_health()["source"]
    assert health["state"] == "healthy"
    assert health["consecutive_failures"] == 0


def test_truncated_scan_never_closes_jobs(tmp_path: Path) -> None:
    item = raw("source")
    source_def = source("source", "source.example")
    store = InternshipStore(tmp_path / "internships.db")
    first = FakeConnector(FetchBatch(postings=[item]))
    second = FakeConnector(
        FetchBatch(postings=[], complete=False, truncated_reason="page_failure")
    )
    svc = InternshipService(
        store,
        sources=[source_def],
        connector_factory=lambda _: first,
    )
    svc.sync_source("source")
    job_id = svc.store.search(
        __import__("app.internships.models", fromlist=["JobFilters"]).JobFilters(),
        limit=10,
        offset=0,
    ).items[0]["job_id"]
    svc.connector_factory = lambda _: second

    svc.sync_source("source")

    assert store.get_job(job_id)["status"] == "live"
    assert svc.source_health()["source"]["state"] == "degraded"


def test_catalog_metrics_report_real_counts(tmp_path: Path) -> None:
    svc = service(
        tmp_path,
        [source("source", "source.example")],
        {"source": FakeConnector(FetchBatch(postings=[raw("source")]))},
    )
    svc.sync_source("source")

    metrics = svc.catalog_metrics()

    assert metrics["active_jobs"] == 1
    assert metrics["official_link_completeness"] == 1.0
    assert metrics["salary_completeness"] == 1.0
    assert metrics["requirements_completeness"] == 1.0


def test_non_internship_jobs_are_not_inserted(tmp_path: Path) -> None:
    intern = raw("source", "intern")
    full_time = raw("source", "full-time").model_copy(
        update={"title": "Senior Software Engineer", "employment_type": "FULL_TIME"}
    )
    international = raw("source", "international").model_copy(
        update={
            "title": "Manager, International Partnership",
            "employment_type": "FULL_TIME",
        }
    )
    internship_commitment = raw("source", "internship-commitment").model_copy(
        update={
            "title": "Software Developer",
            "employment_type": "Internship",
        }
    )
    marketing = raw("source", "marketing").model_copy(
        update={
            "title": "Marketing Intern",
            "employment_type": "Internship",
        }
    )
    finance = raw("source", "finance").model_copy(
        update={
            "title": "Financial Data Intern",
            "employment_type": "Internship",
        }
    )
    design = raw("source", "design").model_copy(
        update={
            "title": "Visual Design Intern",
            "employment_type": "Internship",
        }
    )
    svc = service(
        tmp_path,
        [source("source", "source.example")],
        {
            "source": FakeConnector(
                FetchBatch(
                    postings=[
                        intern,
                        full_time,
                        international,
                        internship_commitment,
                        marketing,
                        finance,
                        design,
                    ]
                )
            )
        },
    )

    svc.sync_source("source")

    jobs = svc.store.search(
        __import__("app.internships.models", fromlist=["JobFilters"]).JobFilters(
            category_id="computer"
        ),
        limit=20,
        offset=0,
    )

    assert svc.catalog_metrics()["total_jobs"] == 5
    assert jobs.total == 2


def test_same_apply_url_across_sources_creates_one_canonical_job(
    tmp_path: Path,
) -> None:
    first = raw("source-a", "1")
    second = raw("source-b", "2").model_copy(
        update={"source_url": first.source_url, "apply_url": first.apply_url}
    )
    svc = service(
        tmp_path,
        [source("source-a", "a.example"), source("source-b", "b.example")],
        {
            "source-a": FakeConnector(FetchBatch(postings=[first])),
            "source-b": FakeConnector(FetchBatch(postings=[second])),
        },
    )

    svc.sync_all()

    assert svc.catalog_metrics()["total_jobs"] == 1
    listed = svc.store.search(
        __import__("app.internships.models", fromlist=["JobFilters"]).JobFilters(),
        limit=10,
        offset=0,
    ).items[0]
    assert len(listed["source_links"]) == 2


def test_same_company_title_and_city_across_sources_merges(
    tmp_path: Path,
) -> None:
    first = raw("source-a", "1")
    second = raw("source-b", "2")
    svc = service(
        tmp_path,
        [source("source-a", "a.example"), source("source-b", "b.example")],
        {
            "source-a": FakeConnector(FetchBatch(postings=[first])),
            "source-b": FakeConnector(FetchBatch(postings=[second])),
        },
    )

    svc.sync_all()

    assert svc.catalog_metrics()["total_jobs"] == 1
    listed = svc.store.search(
        __import__("app.internships.models", fromlist=["JobFilters"]).JobFilters(),
        limit=10,
        offset=0,
    ).items[0]
    assert len(listed["source_links"]) == 2


def test_source_lease_prevents_two_workers_from_syncing_it_at_once(
    tmp_path: Path,
) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    store.upsert_source("source", "Source", "official_api")

    assert store.claim_source_lease("source", "worker-a", lease_seconds=60)
    assert not store.claim_source_lease("source", "worker-b", lease_seconds=60)
    assert store.release_source_lease("source", "worker-a")
    assert store.claim_source_lease("source", "worker-b", lease_seconds=60)


def test_sync_skips_source_while_another_worker_holds_its_lease(
    tmp_path: Path,
) -> None:
    connector = FakeConnector(FetchBatch(postings=[raw("source")]))
    svc = service(
        tmp_path,
        [source("source", "source.example")],
        {"source": connector},
    )
    svc.store.claim_source_lease("source", "another-worker", lease_seconds=60)

    result = svc.sync_source("source")

    assert result.status == "skipped"
    assert result.error == "source_busy"


def test_worker_processes_queued_source_even_when_it_is_still_fresh(
    tmp_path: Path,
) -> None:
    connector = FakeConnector(FetchBatch(postings=[raw("source")]))
    svc = service(
        tmp_path,
        [source("source", "source.example")],
        {"source": connector},
    )
    svc.sync_source("source")
    svc.enqueue_sync_all(requested_by="admin")

    result = run_if_stale(12, service=svc)

    assert result["results"]["source"]["status"] == "ok"
    assert result["skipped"] == []


def test_worker_loop_runs_one_cycle_without_waiting(monkeypatch) -> None:
    calls: list[float] = []

    def fake_run_if_stale(max_age_hours: float):
        calls.append(max_age_hours)
        return {"ok": 0, "failed": 0, "skipped": [], "results": {}}

    monkeypatch.setattr("app.internships.worker.run_if_stale", fake_run_if_stale)

    run_loop(12, interval_minutes=30, max_cycles=1)

    assert calls == [12]


def test_sync_staleness_uses_per_source_success_time() -> None:
    now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)

    assert source_is_stale(None, max_age_hours=12, now=now)
    assert source_is_stale(
        "2026-12-01T22:00:00+00:00",
        max_age_hours=12,
        now=now,
    )
    assert not source_is_stale(
        "2026-12-02T03:00:00+00:00",
        max_age_hours=12,
        now=now,
    )


def test_reopening_store_recovers_interrupted_sync(tmp_path: Path) -> None:
    path = tmp_path / "internships.db"
    store = InternshipStore(path)
    store.start_sync_run("source", "run-1")
    with store._connect() as db:
        db.execute(
            """
            UPDATE internship_source_health
            SET updated_at='2026-01-01T00:00:00+00:00'
            WHERE source_id='source'
            """
        )
        db.execute(
            """
            UPDATE internship_sync_runs
            SET started_at='2026-01-01T00:00:00+00:00'
            WHERE run_id='run-1'
            """
        )

    reopened = InternshipStore(path)

    assert reopened.source_health()["source"]["state"] == "unknown"
    with reopened._connect() as db:
        run = db.execute(
            "SELECT status, error FROM internship_sync_runs WHERE run_id='run-1'"
        ).fetchone()
    assert run["status"] == "failed"
    assert run["error"] == "sync_interrupted"


def test_category_opens_only_after_coverage_threshold(tmp_path: Path) -> None:
    sources = [
        source("source-a", "a.example"),
        source("source-b", "b.example"),
        source("source-c", "c.example"),
    ]
    store = InternshipStore(tmp_path / "internships.db")
    for index in range(30):
        job = raw(f"source-{index % 3}", str(index)).model_dump()
        job.update(
            {
                "job_id": f"finance-{index}",
                "category_id": "finance",
                "company": f"\u91d1\u878d\u4f01\u4e1a{index % 5}",
                "title": "\u91d1\u878d\u5206\u6790\u5b9e\u4e60\u751f",
                "requirements_text": "\u719f\u6089 Excel \u548c\u98ce\u9669\u5206\u6790",
            }
        )
        store.upsert_job(
            job,
            {
                "source_id": f"source-{index % 3}",
                "source_job_id": str(index),
                "source_kind": "official_api",
                "source_url": f"https://example.com/{index}",
                "apply_url": f"https://example.com/{index}",
                "last_seen_at": "2026-12-03T00:00:00+00:00",
            },
        )
    svc = InternshipService(store, sources=sources)

    categories = {item["id"]: item for item in svc.categories()}

    assert categories["finance"]["minimum_coverage_reached"] is True
    assert categories["finance"]["enabled"] is True


def test_public_crawler_challenge_degrades_only_its_source(
    tmp_path: Path,
) -> None:
    svc = service(
        tmp_path,
        [source("shixiseng", "www.shixiseng.com")],
        {
            "shixiseng": FakeConnector(
                SourceFetchError(
                    "anti_bot_challenge",
                    "challenge",
                    retryable=True,
                )
            )
        },
    )

    result = svc.sync_source("shixiseng")

    assert result.status == "failed"
    assert svc.source_health()["shixiseng"]["state"] == "degraded"


def test_long_source_lease_covers_slow_crawls(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source_def = source("slow", "slow.example").model_copy(
        update={"config": {"lease_seconds": "900"}}
    )
    svc = service(
        tmp_path,
        [source_def],
        {"slow": FakeConnector(FetchBatch(postings=[raw("slow")]))},
    )

    captured: list[int] = []
    original_claim = svc.store.claim_source_lease

    def claim(source_id, owner, *, lease_seconds=300):
        captured.append(lease_seconds)
        return original_claim(
            source_id,
            owner,
            lease_seconds=lease_seconds,
        )

    monkeypatch.setattr(svc.store, "claim_source_lease", claim)

    svc.sync_source("slow")

    assert captured == [900]
