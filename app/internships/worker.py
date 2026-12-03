from __future__ import annotations

import argparse
import json
import os
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from app.config import get_settings
from app.internships.service import InternshipService
from app.internships.store import InternshipStore


@contextmanager
def _worker_lock():
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    lock_path = settings.data_dir / "internships.worker.lock"
    handle = open(lock_path, "a+")
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                acquired = True
            except OSError:
                acquired = False
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError:
                acquired = False
        yield acquired
    finally:
        if acquired:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def run_once(source_id: str = "") -> dict:
    service = InternshipService(
        InternshipStore(get_settings().internship_db_path)
    )
    if source_id:
        result = service.sync_source(source_id)
        return {
            "ok": 1 if result.status == "ok" else 0,
            "failed": 1 if result.status != "ok" else 0,
            "results": {source_id: result.__dict__},
        }
    summary = service.sync_all()
    return {
        "ok": summary.ok,
        "failed": summary.failed,
        "results": {
            key: value.__dict__ for key, value in summary.results.items()
        },
    }


def source_is_stale(
    last_success_at: str | None,
    *,
    max_age_hours: float,
    now: datetime | None = None,
) -> bool:
    if not last_success_at:
        return True
    try:
        last_success = datetime.fromisoformat(last_success_at)
    except ValueError:
        return True
    if last_success.tzinfo is None:
        last_success = last_success.replace(tzinfo=UTC)
    reference = now or datetime.now(UTC)
    return last_success < reference - timedelta(hours=max_age_hours)


def run_if_stale(
    max_age_hours: float,
    *,
    service: InternshipService | None = None,
) -> dict:
    service = service or InternshipService(
        InternshipStore(get_settings().internship_db_path)
    )
    health = service.source_health()
    queued_sources = service.store.claim_queued_sources()
    stale_sources = [
        source_id
        for source_id in service.sources
        if source_is_stale(
            (health.get(source_id) or {}).get("last_success_at"),
            max_age_hours=max_age_hours,
        )
    ]
    targets = queued_sources + [
        source_id for source_id in stale_sources if source_id not in queued_sources
    ]
    results = {}
    for source_id in targets:
        results[source_id] = service.sync_source(source_id).__dict__
    return {
        "ok": sum(1 for result in results.values() if result["status"] == "ok"),
        "failed": sum(
            1 for result in results.values() if result["status"] != "ok"
        ),
        "skipped": sorted(set(service.sources) - set(targets)),
        "results": results,
    }


def run_loop(
    max_age_hours: float,
    *,
    interval_minutes: float,
    max_cycles: int | None = None,
) -> None:
    cycle = 0
    while max_cycles is None or cycle < max_cycles:
        print(
            json.dumps(
                run_if_stale(max_age_hours),
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        cycle += 1
        if max_cycles is not None and cycle >= max_cycles:
            break
        time.sleep(max(1.0, interval_minutes * 60))


def recategorize_existing() -> dict[str, int]:
    from app.internships.filters import posting_category
    from app.internships.sources.base import RawPosting

    service = InternshipService(
        InternshipStore(get_settings().internship_db_path),
        sources=[],
    )

    def classify(title: str) -> str:
        posting = RawPosting(
            source_id="maintenance",
            source_job_id="maintenance",
            company="",
            title=title,
            source_url="https://example.com",
            apply_url="https://example.com",
        )
        return posting_category(posting)

    return service.store.recategorize_jobs(classify)


def main() -> None:
    parser = argparse.ArgumentParser(description="NovaFlow internship sync worker")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--source", default="")
    parser.add_argument("--if-stale-hours", type=float, default=None)
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--interval-minutes", type=float, default=30)
    parser.add_argument("--max-cycles", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--recategorize", action="store_true")
    args = parser.parse_args()
    if args.recategorize:
        print(json.dumps(recategorize_existing(), ensure_ascii=False, indent=2))
        return
    if args.if_stale_hours is not None:
        if args.loop:
            with _worker_lock() as acquired:
                if not acquired:
                    print(
                        json.dumps(
                            {"status": "skipped", "reason": "worker_already_running"},
                            ensure_ascii=False,
                        )
                    )
                    return
                run_loop(
                    args.if_stale_hours,
                    interval_minutes=args.interval_minutes,
                    max_cycles=args.max_cycles,
                )
            return
        print(
            json.dumps(
                run_if_stale(args.if_stale_hours),
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if args.once:
        print(json.dumps(run_once(args.source), ensure_ascii=False, indent=2))
        return
    parser.error("Use --once, --source, --if-stale-hours, or --loop")


if __name__ == "__main__":
    main()
