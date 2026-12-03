from __future__ import annotations

from pathlib import Path

from app.internships.store import InternshipStore


def insert(
    store: InternshipStore,
    job_id: str,
    source_job_id: str,
) -> None:
    job = {
        "job_id": job_id,
        "company": "星河智算",
        "title": "AI 应用开发实习生",
        "location_raw": "上海",
        "remote_mode": "onsite_or_remote",
        "salary_raw": "260-350元/天",
        "salary_min": 260,
        "required_skills": ["Python"],
        "status": "live",
    }
    link = {
        "source_id": "greenhouse",
        "source_job_id": source_job_id,
        "source_kind": "official_api",
        "source_url": f"https://example.com/{source_job_id}",
        "apply_url": f"https://example.com/{source_job_id}",
        "last_seen_at": "2026-12-02T00:00:00+00:00",
    }
    store.upsert_job(job, link)


def test_incomplete_scan_does_not_change_lifecycle(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert(store, "job-1", "1")

    result = store.finish_source_scan("greenhouse", set(), complete=False)

    assert result.changed == 0
    assert store.get_job("job-1")["status"] == "live"


def test_two_complete_misses_mark_link_stale(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert(store, "job-1", "1")

    first = store.finish_source_scan("greenhouse", set(), complete=True)
    second = store.finish_source_scan("greenhouse", set(), complete=True)

    assert first.changed == 1
    assert second.stale == 1
    job = store.get_job("job-1")
    assert job["status"] == "stale"
    assert job["source_links"][0]["verification_status"] == "stale"


def test_third_complete_miss_closes_job_but_keeps_save(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert(store, "job-1", "1")
    store.save_job("user-a", "job-1")

    store.finish_source_scan("greenhouse", set(), complete=True)
    store.finish_source_scan("greenhouse", set(), complete=True)
    result = store.finish_source_scan("greenhouse", set(), complete=True)

    assert result.closed == 1
    assert store.get_job("job-1")["status"] == "closed"
    assert store.list_saved_jobs("user-a")[0]["status"] == "closed"


def test_seen_job_becomes_live_again(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert(store, "job-1", "1")
    store.finish_source_scan("greenhouse", set(), complete=True)
    store.finish_source_scan("greenhouse", set(), complete=True)

    store.finish_source_scan("greenhouse", {"1"}, complete=True)

    assert store.get_job("job-1")["status"] == "live"
    assert store.get_job("job-1")["source_links"][0]["verification_status"] == "live"
