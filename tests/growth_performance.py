from __future__ import annotations

import argparse
from contextlib import closing
import json
import sqlite3
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.growth.service import GrowthService
from app.growth.store import GrowthStore
from app.learning.store import LearningStore


def measure(counts: dict[str, float]) -> dict[str, float]:
    return {key: round(value, 4) for key, value in counts.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description="Growth archive representative performance")
    parser.add_argument("--events", type=int, default=20_000)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/growth-performance-result.json"),
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(
        prefix="studyforge-growth-perf-",
        ignore_cleanup_errors=True,
    ) as temp:
        root = Path(temp)
        settings = Settings(
            data_dir=root,
            learning_db="learning.db",
            exams_db="exams.db",
            library_db="library.db",
            auth_db="auth.db",
        )
        settings.ensure_directories()
        learning_store = LearningStore(settings.learning_db_path)
        store = GrowthStore(settings.learning_db_path)
        service = GrowthService(settings, store, learning_store)
        owner = "growth-performance-owner"
        now = datetime.now(timezone.utc)
        rows = []
        for index in range(max(1, args.events)):
            moment = now - timedelta(days=index % 365, seconds=index % 86400)
            rows.append(
                (
                    f"ev-{index}",
                    owner,
                    "note_created",
                    "future_module",
                    f"record-{index}",
                    f"future_module:note_created:record-{index}",
                    f"性能测试笔记 {index}",
                    "代表性大事件量测试",
                    moment.isoformat(),
                    moment.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
                    json.dumps({"subject": f"领域-{index % 12}"}, ensure_ascii=False),
                    1,
                    0,
                    moment.isoformat(),
                    moment.isoformat(),
                )
            )
        with closing(sqlite3.connect(store.path)) as db:
            db.executemany(
                """
                INSERT INTO learning_events(
                    id, owner_id, event_type, source_module, source_record_id,
                    source_key, title, description, occurred_at, local_date,
                    metadata_json, valid, source_deleted, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            db.commit()
        timings: dict[str, float] = {}
        started = time.perf_counter()
        dashboard = service.dashboard(owner, range_key="90")
        timings["dashboard"] = time.perf_counter() - started
        started = time.perf_counter()
        metrics = service.metric_drilldown(owner, "exercises_completed", preset="all")
        timings["metric_drilldown"] = time.perf_counter() - started
        started = time.perf_counter()
        calendar = service.calendar(owner, date.today().year)
        timings["calendar"] = time.perf_counter() - started
        started = time.perf_counter()
        report_page = store.list_reports_page(owner, limit=20, offset=0)
        timings["report_page_empty"] = time.perf_counter() - started
        started = time.perf_counter()
        event_page = store.list_events(owner, limit=50, offset=0)
        timings["event_page"] = time.perf_counter() - started
        result = {
            "events": args.events,
            "timings_seconds": measure(timings),
            "dashboard_trend_points": len(dashboard["trend"]),
            "metric_items": len(metrics["items"]),
            "calendar_active_days": calendar["active_days"],
            "report_page_total": report_page["total"],
            "event_page_total": event_page["total"],
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
