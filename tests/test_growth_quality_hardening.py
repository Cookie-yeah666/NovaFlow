from __future__ import annotations

import base64
import json
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_container
from app.growth.store import GrowthStore, local_date
from app.learning.store import LearningStore
from app.main import create_app
from app.science.backup import create_backup, restore_backup, verify_backup


def _owner(client: TestClient) -> str:
    user = client.get("/api/v1/experience/me").json()
    return user.get("student_id") or user.get("username") or user["user_id"]


def _completed_task(client: TestClient, title: str) -> dict:
    task = client.post(
        "/api/v1/learning/tasks",
        json={
            "tasks": [
                {
                    "title": title,
                    "detail": "第四轮质量加固",
                    "duration_min": 30,
                    "priority": "medium",
                    "start_date": "2026-11-27",
                    "due_date": "2026-11-27",
                }
            ]
        },
    ).json()["items"][0]
    response = client.patch(
        f"/api/v1/learning/tasks/{task['id']}",
        json={"status": "completed"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _question(
    client: TestClient,
    *,
    point: str,
    suffix: str,
    difficulty: str = "medium",
) -> str:
    response = client.post(
        "/api/v1/exam/bank/questions",
        json={
            "kind": "wrong",
            "question_text": f"{point} 独立样本题 {suffix}",
            "reference_answer": "真实证据",
            "analysis": "用于质量加固测试。",
            "knowledge_points": [point],
            "difficulty": difficulty,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["question"]["id"]


def _attempt(
    client: TestClient,
    question_id: str,
    *,
    correct: bool,
    event_id: str,
) -> dict:
    response = client.post(
        "/api/v1/exam/attempts",
        json={
            "question_id": question_id,
            "answer_text": "真实证据" if correct else "错误答案",
            "is_correct": correct,
            "event_id": event_id,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _science_report(client: TestClient, title: str) -> tuple[dict, dict]:
    project = client.post(
        "/api/v1/science/projects",
        json={
            "name": f"项目-{title}",
            "description": "成长档案跨模块一致性",
            "subject": "物理",
            "experiment_type": "physics",
        },
    )
    assert project.status_code == 200, project.text
    project_data = project.json()
    report = client.post(
        f"/api/v1/science/projects/{project_data['id']}/reports",
        json={
            "report_type": "quality",
            "title": title,
            "output_format": "docx",
        },
    )
    assert report.status_code == 200, report.text
    return project_data, report.json()


def _events(client: TestClient) -> list[dict]:
    client.get("/api/v1/growth/dashboard")
    return client.get("/api/v1/growth/events?preset=all&limit=100").json()["items"]


def test_cross_module_sources_reconcile_end_to_end() -> None:
    with TestClient(create_app()) as client:
        task = _completed_task(client, "跨模块一致性任务")
        content = base64.b64encode("# 一致性阅读\n\n真实阅读内容".encode()).decode()
        document = client.post(
            "/api/v1/library/documents",
            json={"filename": "quality.md", "kind": "course", "content_base64": content},
        ).json()
        note = client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={"page": 1, "quote": "真实阅读", "note": "独立笔记", "mode": "note"},
        ).json()
        client.post(
            "/api/v1/learning/activity/reading",
            json={
                "document_id": document["document_id"],
                "page": 1,
                "char_count": 48,
            },
        )
        focus_start = client.post(
            "/api/v1/learning/focus/start",
            json={"planned_min": 10},
        ).json()["item"]
        focus = client.post(
            f"/api/v1/learning/focus/{focus_start['id']}/stop",
            json={"completed": True, "elapsed_seconds": 600},
        ).json()["item"]
        project, science_report = _science_report(client, "一致性科研报告")

        dashboard = client.get("/api/v1/growth/dashboard").json()
        events = _events(client)
        audit = client.get("/api/v1/growth/consistency/audit")

        event_sources = {
            (event["source_module"], event["source_record_id"])
            for event in events
        }
        assert ("learning", task["id"]) in event_sources
        assert ("library", document["document_id"]) in event_sources
        assert ("library", note["annotation_id"]) in event_sources
        assert ("learning", focus["id"]) in event_sources
        assert ("science", science_report["id"]) in event_sources
        assert dashboard["metrics"]["tasks_completed"] >= 1
        assert dashboard["metrics"]["reading_documents"] >= 1
        assert dashboard["metrics"]["note_count"] >= 1
        assert dashboard["metrics"]["focus_minutes"] >= 10
        assert dashboard["metrics"]["projects_completed"] >= 1
        assert audit.status_code == 200, audit.text
        assert audit.json()["status"] == "ok"
        assert audit.json()["summary"]["expected_valid_events"] == audit.json()["summary"]["valid_events"]
        assert audit.json()["summary"]["source_records"]["science_reports"] >= 1


def test_practice_propagates_to_trend_goal_xp_and_report() -> None:
    today = date.fromisoformat(local_date(None))
    range_start = (today - timedelta(days=30)).isoformat()
    range_end = today.isoformat()
    with TestClient(create_app()) as client:
        point = "第四轮独立证据"
        question_ids = [
            _question(client, point=point, suffix=str(index), difficulty="easy" if index % 2 else "hard")
            for index in range(3)
        ]
        for index, question_id in enumerate(question_ids):
            _attempt(client, question_id, correct=True, event_id=f"quality-correct-{index}")

        goal = client.post(
            "/api/v1/growth/goals",
            json={
                "title": "三道不同题目达到能力标准",
                "metric": "knowledge_accuracy",
                "goal_kind": "knowledge_ability",
                "subject": "题库练习",
                "knowledge_point": point,
                "period_type": "custom",
                "range_start": range_start,
                "range_end": range_end,
                "target_value": 85,
                "capability_target": 85,
                "min_samples": 3,
            },
        )
        assert goal.status_code == 200, goal.text
        goals = client.get("/api/v1/growth/goals").json()
        trend = client.get(
            "/api/v1/growth/capabilities/trends",
            params={"range": "30", "subject": "题库练习", "point": point},
        ).json()
        capabilities = client.get("/api/v1/growth/capabilities").json()
        achievements = client.get("/api/v1/growth/achievements").json()
        report = client.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "custom",
                "start": date.today().isoformat(),
                "end": date.today().isoformat(),
                "title": "练习传播报告",
            },
        )

    goal_item = next(item for item in goals["items"] if item["id"] == goal.json()["id"])
    assert goal_item["status"] == "completed"
    assert goal_item["unique_question_count"] == 3
    assert trend["summary"]["unique_question_count"] == 3
    assert trend["summary"]["system_status"] == "mastered"
    capability_point = next(
        item
        for item in capabilities["available_points"]
        if item["knowledge_point"] == point
    )
    assert capability_point["unique_question_count"] == 3
    assert capability_point["unique_difficulty_count"] == 2
    goal_transactions = [
        item
        for item in achievements["xp_transactions"]
        if item["source_key"] == f"goal:{goal.json()['id']}:completed"
    ]
    assert len(goal_transactions) == 1
    assert report.status_code == 200, report.text
    assert any(
        source["source_type"] == "exercise_submitted"
        for source in report.json()["sources"]
    )


def test_repeated_question_does_not_create_mastery() -> None:
    with TestClient(create_app()) as client:
        point = "重复题目不独立"
        question_id = _question(client, point=point, suffix="repeat")
        for index in range(10):
            _attempt(
                client,
                question_id,
                correct=True,
                event_id=f"repeat-correct-{index}",
            )
        capabilities = client.get("/api/v1/growth/capabilities").json()
        selected = next(
            item
            for item in capabilities["available_points"]
            if item["knowledge_point"] == point
        )

    assert selected["sample_size"] == 10
    assert selected["unique_question_count"] == 1
    assert selected["system_status"] != "mastered"


def test_capability_boundary_scenarios() -> None:
    service = get_container().growth

    def attempts(
        *,
        count: int,
        correct: list[float],
        unique_questions: int | None = None,
        recent_count: int = 0,
    ) -> list[dict]:
        now = datetime.now(timezone.utc)
        unique_questions = unique_questions or len(correct)
        return [
            {
                "source_module": "exams",
                "question_id": f"q-{index % max(1, unique_questions)}",
                "weighted_correct": correct[index],
                "created_at": (now - timedelta(hours=count - index)).isoformat(),
                "difficulty": "easy" if index % 2 else "hard",
            }
            for index in range(count)
            if not recent_count or index < count - recent_count or index >= count - recent_count
        ]

    three_correct = attempts(count=3, correct=[1, 1, 1])
    assert service._capability_status(three_correct)[0] == "mastered"
    assert service._capability_status(attempts(count=3, correct=[0, 0, 1]))[0] == "review"
    assert service._capability_status(attempts(count=1, correct=[1]))[0] == "learning"
    assert service._capability_status(attempts(count=2, correct=[1, 1]))[0] == "initial"
    assert service._capability_status(attempts(count=10, correct=[1] * 10, unique_questions=1))[0] == "learning"
    assert service._capability_status(attempts(count=3, correct=[1, 0.5, 1]))[0] == "initial"
    declining = attempts(count=20, correct=[1] * 15 + [0] * 5)
    assert service._capability_status(declining)[0] == "review"
    recent = service._recent_capability_signal(declining)
    assert recent["signal"] == "declining"


def test_self_assessment_never_overrides_system_evidence() -> None:
    with TestClient(create_app()) as client:
        point = "自评与证据分离"
        question_id = _question(client, point=point, suffix="self")
        _attempt(client, question_id, correct=True, event_id="self-one-correct")
        before_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]
        self_assessment = client.post(
            "/api/v1/growth/self-assessments",
            json={
                "subject": "题库练习",
                "knowledge_point": point,
                "assessment": "mastered",
                "note": "我认为自己已经掌握",
            },
        )
        capabilities = client.get("/api/v1/growth/capabilities").json()
        after_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]

    selected = next(
        item
        for item in capabilities["available_points"]
        if item["knowledge_point"] == point
    )
    assert self_assessment.status_code == 200
    assert selected["self_assessment"]["assessment"] == "mastered"
    assert selected["system_status"] != "mastered"
    assert before_xp == after_xp


def test_deletion_rules_are_consistent_and_xp_is_not_deleted() -> None:
    with TestClient(create_app()) as client:
        task = _completed_task(client, "删除规则任务")
        project, report = _science_report(client, "删除规则科研报告")
        client.get("/api/v1/growth/dashboard")
        before = client.get("/api/v1/growth/dashboard").json()
        events_before = client.get("/api/v1/growth/events?preset=all&limit=100").json()["items"]
        task_event = next(item for item in events_before if item["source_record_id"] == task["id"])
        report_event = next(item for item in events_before if item["source_record_id"] == report["id"])

        deleted_task = client.delete(f"/api/v1/learning/tasks/{task['id']}")
        deleted_report = client.delete(
            f"/api/v1/science/projects/{project['id']}/reports/"
            f"{report['id']}?confirm=true"
        )
        client.get("/api/v1/growth/dashboard")
        after = client.get("/api/v1/growth/dashboard").json()
        events_after = client.get("/api/v1/growth/events?preset=all&limit=100").json()["items"]
        tx = client.get("/api/v1/growth/achievements").json()["xp_transactions"]
        audit = client.get("/api/v1/growth/consistency/audit")
        locator = client.get(f"/api/v1/growth/events/{task_event['id']}/locator")
        report_locator = client.get(
            f"/api/v1/growth/events/{report_event['id']}/locator"
        )
        regenerated_report = client.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "custom",
                "start": "2026-11-27",
                "end": "2026-11-27",
                "title": "删除后报告",
            },
        )
        restored_report = client.post(
            f"/api/v1/science/projects/{project['id']}/reports/"
            f"{report['id']}/restore"
        )
        client.get("/api/v1/growth/dashboard")
        restored_events = client.get(
            "/api/v1/growth/events?preset=all&limit=100"
        ).json()["items"]
        restored_tx = client.get("/api/v1/growth/achievements").json()["xp_transactions"]

    assert deleted_task.status_code == 200
    assert deleted_report.status_code == 200, deleted_report.text
    assert after["metrics"]["tasks_completed"] == before["metrics"]["tasks_completed"] - 1
    assert after["metrics"]["projects_completed"] == before["metrics"]["projects_completed"] - 1
    assert after["metrics"]["active_days"] == 0
    task_after = next(item for item in events_after if item["id"] == task_event["id"])
    report_after = next(item for item in events_after if item["id"] == report_event["id"])
    assert task_after["source_deleted"] is True
    assert report_after["source_deleted"] is True
    for event_id in {task_event["id"], report_event["id"]}:
        event_tx = [item for item in tx if item["event_id"] == event_id]
        assert any(item["amount"] > 0 for item in event_tx)
        assert any(item["amount"] < 0 for item in event_tx)
        assert sum(item["amount"] for item in event_tx) == 0
    assert audit.status_code == 200
    assert audit.json()["status"] == "ok"
    assert locator.status_code == 200
    assert locator.json()["available"] is False
    assert report_locator.status_code == 200
    assert report_locator.json()["available"] is False
    assert regenerated_report.status_code == 200
    assert not regenerated_report.json()["sources"]
    assert restored_report.status_code == 200, restored_report.text
    report_restored = next(
        item for item in restored_events if item["id"] == report_event["id"]
    )
    assert report_restored["valid"] is True
    report_net = sum(
        item["amount"]
        for item in restored_tx
        if item["event_id"] == report_event["id"]
    )
    assert report_net == 0


def test_learning_attempt_client_event_is_concurrent_and_idempotent() -> None:
    with TestClient(create_app()) as client:
        owner = _owner(client)
        library = client.post(
            "/api/v1/learning/libraries",
            json={"name": "幂等练习库", "subject": "数学"},
        ).json()
        imported = client.post(
            "/api/v1/learning/questions/batch",
            json={
                "library_id": library["id"],
                "items": [
                    {
                        "question_text": "并发幂等测试题",
                        "reference_answer": "正确答案",
                        "analysis": "测试",
                        "knowledge_points": ["幂等"],
                    }
                ],
            },
        ).json()
        question_id = imported["items"][0]["id"]
        exam_question_id = _question(
            client,
            point="题库并发幂等",
            suffix="duplicate",
        )
        first_exam = _attempt(
            client,
            exam_question_id,
            correct=True,
            event_id="same-exam-attempt",
        )
        duplicate_exam = _attempt(
            client,
            exam_question_id,
            correct=True,
            event_id="same-exam-attempt",
        )
        store = get_container().learning_store

        def create_once(index: int) -> dict:
            return store.create_attempt(
                question_id=question_id,
                owner_id=owner,
                answer_text="正确答案",
                correctness="correct",
                score=1.0,
                feedback={"score": 1.0, "correctness": "correct", "request": index},
                client_event_id="same-learning-attempt",
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(create_once, range(8)))
        service = get_container().growth
        service.refresh(owner)
        service.refresh(owner)
        events = service.store.list_events(owner, query="幂等", limit=100)
        xp = service.store.all_xp_transactions(owner)
        with sqlite3.connect(get_container().settings.learning_db_path) as db:
            count = db.execute(
                "SELECT COUNT(*) FROM learning_attempts "
                "WHERE owner_id = ? AND client_event_id = ?",
                (owner, "same-learning-attempt"),
            ).fetchone()[0]

    assert count == 1
    assert len({item["id"] for item in results}) == 1
    assert sum(bool(item.get("duplicate")) for item in results) == 7
    assert sum(
        item["source_record_id"] == results[0]["id"]
        for item in events["items"]
    ) == 1
    assert sum(
        item["source_record_id"] == first_exam["event"]["id"]
        for item in events["items"]
    ) == 1
    assert sum(
        item["amount"] for item in xp
        if item["source_key"] == f"learning:question:{question_id}:practice"
    ) == 3
    assert duplicate_exam["event"]["duplicate"] is True
    assert duplicate_exam["event"]["id"] == first_exam["event"]["id"]


def test_growth_api_user_isolation_for_new_surfaces() -> None:
    app = create_app()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        task = _completed_task(first, "A 私有任务")
        question_id = _question(first, point="A 私有知识点", suffix="owner")
        _attempt(first, question_id, correct=True, event_id="owner-a-attempt")
        event = next(
            item
            for item in _events(first)
            if item["source_record_id"] == task["id"]
        )
        goal = first.post(
            "/api/v1/growth/goals",
            json={
                "title": "A 的目标",
                "metric": "tasks_completed",
                "period_type": "weekly",
                "target_value": 1,
            },
        ).json()
        self_assessment = first.post(
            "/api/v1/growth/self-assessments",
            json={
                "subject": "题库练习",
                "knowledge_point": "A 私有知识点",
                "assessment": "learning",
                "note": "A",
            },
        )
        assert self_assessment.status_code == 200
        course = first.post(
            "/api/v1/learning/courses",
            json={"name": "A 私有课程", "weekday": 2},
        ).json()
        material = first.post(
            f"/api/v1/learning/courses/{course['id']}/materials",
            json={"title": "A 私有笔记", "content": "只属于 A"},
        ).json()
        portfolio = first.post(
            "/api/v1/growth/portfolio",
            json={
                "source_module": "learning_course_materials",
                "source_record_id": material["id"],
            },
        )
        assert portfolio.status_code == 200, portfolio.text
        growth_report = first.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "custom",
                "start": "2026-11-27",
                "end": "2026-11-27",
                "title": "A 私有报告",
            },
        ).json()
        recs = first.get("/api/v1/growth/recommendations").json()
        rec_id = recs["items"][0]["id"] if recs["items"] else ""

        denied = {
            "locator": second.get(f"/api/v1/growth/events/{event['id']}/locator"),
            "goal": second.patch(
                f"/api/v1/growth/goals/{goal['id']}",
                json={"title": "越权"},
            ),
            "self": second.get(
                "/api/v1/growth/self-assessments",
                params={"subject": "题库练习", "point": "A 私有知识点"},
            ),
            "recommendation": second.patch(
                f"/api/v1/growth/recommendations/{rec_id}",
                json={"status": "ignored"},
            ) if rec_id else None,
            "portfolio": second.patch(
                f"/api/v1/growth/portfolio/{portfolio.json()['id']}",
                json={"description": "越权修改"},
            ),
            "report": second.patch(
                f"/api/v1/growth/reports/{growth_report['id']}",
                json={"title": "越权报告"},
            ),
        }

    assert denied["locator"].status_code == 404
    assert denied["goal"].status_code == 404
    assert denied["self"].json()["items"] == []
    if denied["recommendation"] is not None:
        assert denied["recommendation"].status_code == 404
    assert denied["portfolio"].status_code == 404
    assert denied["report"].status_code == 404


def test_backup_restores_all_growth_source_databases(tmp_path: Path) -> None:
    with TestClient(create_app()) as client:
        task = _completed_task(client, "备份恢复任务")
        document = client.post(
            "/api/v1/library/documents",
            json={
                "filename": "backup.md",
                "kind": "course",
                "content_base64": base64.b64encode(b"# backup").decode(),
            },
        ).json()
        client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={"page": 1, "quote": "backup", "note": "备份笔记", "mode": "note"},
        )
        question_id = _question(client, point="备份练习", suffix="backup")
        _attempt(client, question_id, correct=True, event_id="backup-attempt")
        client.get("/api/v1/growth/dashboard")

        backup_dir = tmp_path / "backup"
        manifest = create_backup(backup_dir)
        assert set(manifest["databases"]) >= {"learning.db", "exams.db", "library.db"}
        assert verify_backup(backup_dir)["integrity_check"] == "ok"
        restored = restore_backup(backup_dir, tmp_path / "restored")
        restored_root = Path(restored["restored_to"])

        with sqlite3.connect(restored_root / "learning.db") as db:
            task_count = db.execute(
                "SELECT COUNT(*) FROM learning_tasks WHERE id = ?",
                (task["id"],),
            ).fetchone()[0]
            event_count = db.execute(
                "SELECT COUNT(*) FROM learning_events "
                "WHERE owner_id = ? AND source_record_id = ?",
                (_owner(client), task["id"]),
            ).fetchone()[0]
        with sqlite3.connect(restored_root / "exams.db") as db:
            attempt_count = db.execute(
                "SELECT COUNT(*) FROM exam_attempt_events WHERE id = 'backup-attempt'"
            ).fetchone()[0]
        with sqlite3.connect(restored_root / "library.db") as db:
            note_count = db.execute(
                "SELECT COUNT(*) FROM library_annotations WHERE note = '备份笔记'"
            ).fetchone()[0]

    assert task_count == 1
    assert event_count == 1
    assert attempt_count == 1
    assert note_count == 1


def test_growth_report_download_is_real_and_readable() -> None:
    with TestClient(create_app()) as client:
        task = _completed_task(client, "报告下载真实来源")
        report = client.post(
            "/api/v1/science/projects",
            json={
                "name": "报告下载项目",
                "description": "真实报告验证",
                "experiment_type": "physics",
            },
        ).json()
        science_report = client.post(
            f"/api/v1/science/projects/{report['id']}/reports",
            json={
                "report_type": "quality",
                "title": "下载报告",
                "output_format": "docx",
            },
        )
        assert science_report.status_code == 200, science_report.text
        download = client.get(
            f"/api/v1/science/projects/{report['id']}/reports/"
            f"{science_report.json()['id']}/download"
        )

    assert download.status_code == 200
    assert len(download.content) > 1_000
    assert download.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument"
    )
    with zipfile.ZipFile(__import__("io").BytesIO(download.content)) as archive:
        document_xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
    assert "下载报告" in document_xml
    assert "报告下载项目" in document_xml


def test_migration_is_repeatable_with_legacy_growth_schema(tmp_path: Path) -> None:
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as db:
        db.executescript(
            """
            CREATE TABLE user_learning_goals (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                title TEXT NOT NULL,
                metric TEXT NOT NULL,
                period_type TEXT NOT NULL,
                range_start TEXT NOT NULL,
                range_end TEXT NOT NULL,
                target_value INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                completed_at TEXT,
                reward_xp INTEGER NOT NULL DEFAULT 15,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE portfolio_items (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                source_module TEXT NOT NULL,
                source_record_id TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_title TEXT NOT NULL,
                display_title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                related_task_id TEXT NOT NULL DEFAULT '',
                is_private INTEGER NOT NULL DEFAULT 1,
                is_favorite INTEGER NOT NULL DEFAULT 0,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(owner_id, source_module, source_record_id)
            );
            """
        )
    first = GrowthStore(path)
    second = GrowthStore(path)
    LearningStore(path)
    with sqlite3.connect(path) as db:
        goal_columns = {row[1] for row in db.execute("PRAGMA table_info(user_learning_goals)")}
        portfolio_columns = {row[1] for row in db.execute("PRAGMA table_info(portfolio_items)")}
        attempt_columns = {row[1] for row in db.execute("PRAGMA table_info(learning_attempts)")}
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert first.path == second.path
    assert {"goal_kind", "subject", "knowledge_point", "min_samples", "capability_target"} <= goal_columns
    assert "business_created_at" in portfolio_columns
    assert "client_event_id" in attempt_columns
    assert {
        "learning_events",
        "knowledge_self_assessments",
        "growth_recommendations",
        "growth_learning_actions",
        "growth_goal_history",
    } <= tables
