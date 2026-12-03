"""Growth archive calculations and source synchronization."""

from __future__ import annotations

import json
import hashlib
import sqlite3
import threading
import time
from copy import deepcopy
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

from app.config import Settings
from app.growth.store import LOCAL_TZ, GrowthStore, local_date, utc_now
from app.learning.experiments import markdown_to_docx, markdown_to_pdf
from app.learning.store import LearningStore


EVENT_LABELS = {
    "resource_read": "阅读资料",
    "note_created": "学习笔记",
    "note_updated": "笔记更新",
    "task_completed": "完成任务",
    "exercise_submitted": "完成练习",
    "mistake_reviewed": "修复错题",
    "focus_session_completed": "完成专注",
    "experiment_completed": "完成实验",
    "analysis_completed": "完成分析",
    "project_completed": "完成成果",
}

SOURCE_VIEWS = {
    "learning": "#/calendar",
    "learning_activity": "#/today",
    "learning_course_materials": "#/calendar",
    "library": "#/knowledge",
    "exams": "#/practice",
    "science": "#/data",
}

GOAL_METRICS = {
    "tasks_completed": ("完成任务", "项"),
    "resources_read": ("阅读资料", "份"),
    "exercises_completed": ("完成练习", "次"),
    "mistakes_fixed": ("修复错题", "道"),
    "active_days": ("学习活跃", "天"),
    "focus_minutes": ("有效专注", "分钟"),
    "knowledge_practice_count": ("知识点练习", "次"),
    "knowledge_review_count": ("知识点复习", "次"),
    "knowledge_mistake_fixes": ("知识点错题修复", "道"),
    "knowledge_accuracy": ("知识点加权正确率", "%"),
}

MASTERY_LABELS = {
    "not_contacted": "未接触",
    "exposed": "已接触",
    "learning": "学习中",
    "review": "待复习",
    "initial": "初步掌握",
    "mastered": "已掌握",
}

SELF_ASSESSMENT_LABELS = {
    "not_mastered": "尚未掌握",
    "learning": "正在学习",
    "basically_mastered": "基本掌握",
    "mastered": "我认为已经掌握",
}

METRIC_DEFINITIONS = {
    "active_days": {
        "title": "有效学习天数",
        "unit": "天",
        "definition": "至少发生一次有效学习事件的本地自然日数量。",
        "source": "learning_events.local_date",
        "deduplication": "同一自然日无论发生多少事件只计一天。",
    },
    "focus_minutes": {
        "title": "有效专注时长",
        "unit": "分钟",
        "definition": "已完成且实际时长至少 5 分钟的专注记录之和。",
        "source": "learning_events.metadata.actual_min",
        "deduplication": "按 learning_focus 原始记录唯一同步，不使用阅读或练习估算时长。",
    },
    "tasks_completed": {
        "title": "完成任务",
        "unit": "项",
        "definition": "来源真实状态为已完成的学习任务数量。",
        "source": "learning_tasks.completed_at",
        "deduplication": "同一任务只计一次有效完成事件。",
    },
    "reading_documents": {
        "title": "阅读资料",
        "unit": "份",
        "definition": "存在实际已读页面记录的独立资料数量。",
        "source": "learning_reading_pages",
        "deduplication": "同一资料最多计一份，不把导入或单纯打开资料计为阅读。",
    },
    "exercises_completed": {
        "title": "完成练习",
        "unit": "次",
        "definition": "有效练习作答与满足错题修复条件的作答之和。",
        "source": "learning_attempts / exam_attempt_events",
        "deduplication": "每次真实作答保留独立事件；XP 仍按题目去重。",
    },
    "achievements_count": {
        "title": "获得成就",
        "unit": "个",
        "definition": "当前用户已经持久化解锁的成就数量。",
        "source": "user_achievements",
        "deduplication": "同一成就只解锁一次。",
    },
}

LEVELS = (
    (0, "学习萌芽"),
    (100, "初步探索"),
    (300, "稳步前进"),
    (700, "持续成长"),
    (1400, "深度探索"),
    (2500, "知识进阶"),
    (4000, "独立学习者"),
    (6000, "卓越探索者"),
)


def _safe_json(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _minutes_between(start: str, end: str) -> int:
    return max(0, int((date.fromisoformat(end) - date.fromisoformat(start)).days) + 1)


class GrowthService:
    def __init__(
        self,
        settings: Settings,
        store: GrowthStore,
        learning_store: LearningStore,
    ) -> None:
        self.settings = settings
        self.store = store
        self.learning_store = learning_store
        self._dashboard_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
        self._dashboard_cache_lock = threading.RLock()

    # Cross-store reads -------------------------------------------------
    def _read(
        self,
        path: Path,
        sql: str,
        params: Iterable[Any] = (),
    ) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            with sqlite3.connect(path, timeout=10) as db:
                db.row_factory = sqlite3.Row
                rows = db.execute(sql, tuple(params)).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.OperationalError:
            return []

    def _library_rows(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        return self._read(self.settings.library_db_path, sql, params)

    def _exam_rows(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        return self._read(self.settings.exams_db_path, sql, params)

    def _learning_rows(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        return self._read(self.settings.learning_db_path, sql, params)

    @staticmethod
    def _source_key(module: str, event_type: str, record_id: str) -> str:
        return f"{module}:{event_type}:{record_id}"

    def ingest_event(
        self,
        owner_id: str,
        *,
        event_type: str,
        source_module: str,
        source_record_id: str,
        title: str,
        description: str,
        occurred_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Single idempotent seam for future modules that emit completed behavior."""
        if event_type not in EVENT_LABELS:
            raise ValueError("不支持的成长事件类型")
        event = self.store.upsert_event(
            owner_id,
            event_type=event_type,
            source_module=source_module,
            source_record_id=source_record_id,
            title=title,
            description=description,
            occurred_at=occurred_at,
            metadata=metadata,
        )
        self.invalidate_dashboard(owner_id)
        self._award_event_xp(owner_id, {event["source_key"]})
        unlocks = self._evaluate_achievements(owner_id)
        self._evaluate_goals(owner_id)
        self._evaluate_learning_actions(owner_id)
        return {
            "event": event,
            "xp_balance": self.store.xp_balance(owner_id),
            "new_unlocks": unlocks,
        }

    # Event synchronization --------------------------------------------
    def refresh(self, owner_id: str) -> dict[str, Any]:
        valid_keys: set[str] = set()
        known_keys: set[str] = set()

        def push(
            event_type: str,
            module: str,
            record_id: str,
            title: str,
            description: str,
            occurred_at: str,
            metadata: dict[str, Any],
        ) -> dict[str, Any]:
            key = self._source_key(module, event_type, record_id)
            valid_keys.add(key)
            known_keys.add(key)
            return self.store.upsert_event(
                owner_id,
                event_type=event_type,
                source_module=module,
                source_record_id=record_id,
                title=title,
                description=description,
                occurred_at=occurred_at,
                metadata=metadata,
            )

        # Completed tasks.
        for task in self._learning_rows(
            """
            SELECT id, title, detail, due_date, actual_min, completed_at
            FROM learning_tasks
            WHERE owner_id = ? AND status = 'completed' AND completed_at IS NOT NULL
            """,
            (owner_id,),
        ):
            push(
                "task_completed",
                "learning",
                task["id"],
                f"完成任务：{task['title']}",
                task.get("detail") or "学习任务已完成，可在计划日历中回查原始记录。",
                task["completed_at"],
                {
                    "task_id": task["id"],
                    "due_date": task.get("due_date") or "",
                    "actual_min": int(task.get("actual_min") or 0),
                    "occurred_local_date": local_date(task["completed_at"]),
                },
            )

        # Focus sessions. Only completed sessions with at least five real minutes count.
        for session in self._learning_rows(
            """
            SELECT id, task_id, planned_min, started_at, ended_at, actual_min
            FROM learning_focus
            WHERE owner_id = ? AND completed = 1 AND ended_at IS NOT NULL
              AND COALESCE(actual_min, 0) >= 5
            """,
            (owner_id,),
        ):
            push(
                "focus_session_completed",
                "learning",
                session["id"],
                f"专注学习 {int(session.get('actual_min') or 0)} 分钟",
                "一次达到有效时长门槛的专注学习已完成。",
                session["ended_at"],
                {
                    "focus_id": session["id"],
                    "task_id": session.get("task_id") or "",
                    "planned_min": int(session.get("planned_min") or 0),
                    "actual_min": int(session.get("actual_min") or 0),
                },
            )

        # Reading is derived from actual viewed pages, not document imports.
        reading_rows = self._learning_rows(
            """
            SELECT document_id, MAX(viewed_at) AS last_viewed_at,
                   COUNT(*) AS page_count, MAX(page) AS last_page,
                   COALESCE(SUM(char_count), 0) AS char_count
            FROM learning_reading_pages
            WHERE owner_id = ?
            GROUP BY document_id
            """,
            (owner_id,),
        )
        library_names = {
            item["id"]: item["filename"]
            for item in self._library_rows(
                "SELECT id, filename FROM library_documents WHERE owner_id = ?",
                (owner_id,),
            )
        }
        for reading in reading_rows:
            document_id = reading["document_id"]
            filename = library_names.get(document_id) or f"资料 {document_id[-8:]}"
            push(
                "resource_read",
                "library",
                document_id,
                f"阅读资料：{filename}",
                f"记录了 {int(reading['page_count'])} 个已读页面，约 {int(reading['char_count'])} 字。",
                reading["last_viewed_at"],
                {
                    "document_id": document_id,
                    "page_count": int(reading["page_count"]),
                    "last_page": int(reading.get("last_page") or 1),
                    "char_count": int(reading["char_count"]),
                    "subject": "",
                    "evidence_note": "基于真实页面阅读记录聚合；同一资料只计为一份阅读。",
                },
            )

        # Wrong-question practice, with the first later correct answer classified as repair.
        attempt_rows = self._learning_rows(
            """
            SELECT a.id, a.question_id, a.correctness, a.score, a.created_at,
                   q.question_text, q.knowledge_points, q.deleted_at,
                   l.subject
            FROM learning_attempts a
            JOIN learning_questions q ON q.id = a.question_id
            LEFT JOIN learning_libraries l ON l.id = q.library_id
            WHERE a.owner_id = ?
            ORDER BY a.created_at, a.rowid
            """,
            (owner_id,),
        )
        seen_wrong: set[str] = set()
        seen_repair: set[str] = set()
        for attempt in attempt_rows:
            if attempt.get("deleted_at"):
                known_keys.add(
                    self._source_key("learning", "exercise_submitted", attempt["id"])
                )
                continue
            is_correct = attempt.get("correctness") == "correct"
            question_id = attempt["question_id"]
            event_type = "exercise_submitted"
            if is_correct and question_id in seen_wrong and question_id not in seen_repair:
                event_type = "mistake_reviewed"
                seen_repair.add(question_id)
            if not is_correct:
                seen_wrong.add(question_id)
            question_text = str(attempt.get("question_text") or "错题练习").strip()
            point_text = str(attempt.get("knowledge_points") or "").replace("、", ",")
            points = [
                item.strip()
                for item in point_text.split(",")
                if item.strip()
            ]
            push(
                event_type,
                "learning",
                attempt["id"],
                (
                    f"修复错题：{question_text[:52]}"
                    if event_type == "mistake_reviewed"
                    else f"完成练习：{question_text[:56]}"
                ),
                (
                    "这次作答正确，且有此前的错误记录，计为一次错题修复。"
                    if event_type == "mistake_reviewed"
                    else f"本次作答结果：{attempt.get('correctness') or '未判定'}。"
                ),
                attempt["created_at"],
                {
                    "attempt_id": attempt["id"],
                    "question_id": question_id,
                    "correctness": attempt.get("correctness"),
                    "score": float(attempt.get("score") or 0),
                    "knowledge_points": points,
                    "subject": attempt.get("subject") or "综合练习",
                    "library_subject": attempt.get("subject") or "",
                },
            )

        # Document annotations are real learning outputs.
        for note in self._library_rows(
            """
            SELECT a.id, a.document_id, a.page, a.quote, a.note, a.created_at,
                   d.filename
            FROM library_annotations a
            JOIN library_documents d ON d.id = a.document_id
            WHERE a.owner_id = ?
            """,
            (owner_id,),
        ):
            body = str(note.get("note") or note.get("quote") or "").strip()
            push(
                "note_created",
                "library",
                note["id"],
                f"新增笔记：{note.get('filename') or note['document_id']}",
                body[:180] or "资料批注已保存。",
                note["created_at"],
                {
                    "annotation_id": note["id"],
                    "document_id": note["document_id"],
                    "page": note.get("page"),
                    "excerpt": body[:500],
                    "preview": body[:120],
                },
            )

        # Course materials are also real authored notes.
        for material in self._learning_rows(
            """
            SELECT m.id, m.course_id, m.title, m.content, m.created_at,
                   c.name AS course_name
            FROM learning_course_materials m
            LEFT JOIN learning_courses c
              ON c.id = m.course_id AND c.owner_id = m.owner_id
            WHERE m.owner_id = ?
            """,
            (owner_id,),
        ):
            push(
                "note_created",
                "learning_course_materials",
                material["id"],
                f"整理课程笔记：{material['title']}",
                str(material.get("content") or "")[:180],
                material["created_at"],
                {
                    "course_id": material["course_id"],
                    "course_name": material.get("course_name") or "",
                    "title": material["title"],
                },
            )

        # Question-bank practice events.
        exam_rows = self._exam_rows(
            """
            SELECT a.id, a.question_id, a.is_correct, a.score, a.created_at,
                   q.question_text, q.knowledge_points_json, q.deleted_at,
                   q.kind
            FROM exam_attempt_events a
            JOIN exam_bank_questions q ON q.id = a.question_id
            WHERE a.owner_id = ?
            ORDER BY a.created_at, a.rowid
            """,
            (owner_id,),
        )
        seen_exam_wrong: set[str] = set()
        seen_exam_repair: set[str] = set()
        for attempt in exam_rows:
            if attempt.get("deleted_at"):
                known_keys.add(
                    self._source_key("exams", "exercise_submitted", attempt["id"])
                )
                continue
            question_id = attempt["question_id"]
            correct = bool(attempt.get("is_correct"))
            event_type = "exercise_submitted"
            if correct and question_id in seen_exam_wrong and question_id not in seen_exam_repair:
                event_type = "mistake_reviewed"
                seen_exam_repair.add(question_id)
            if not correct:
                seen_exam_wrong.add(question_id)
            points = _safe_json(attempt.get("knowledge_points_json"), [])
            if isinstance(points, str):
                points = [points]
            push(
                event_type,
                "exams",
                attempt["id"],
                (
                    f"修复题库错题：{str(attempt.get('question_text') or '')[:48]}"
                    if event_type == "mistake_reviewed"
                    else f"完成题库练习：{str(attempt.get('question_text') or '')[:50]}"
                ),
                "完成一次题库作答。",
                attempt["created_at"],
                {
                    "attempt_id": attempt["id"],
                    "question_id": question_id,
                    "correctness": "correct" if correct else "incorrect",
                    "score": float(attempt.get("score") or 0),
                    "knowledge_points": points,
                    "subject": "题库练习",
                },
            )

        # Completed science analyses and generated reports.
        for run in self._learning_rows(
            """
            SELECT r.id, r.project_id, r.method_id, r.status, r.finished_at,
                   r.created_at, p.name AS project_name, p.subject
            FROM science_analysis_runs r
            LEFT JOIN science_projects p
              ON p.id = r.project_id AND p.owner_id = r.owner_id
            WHERE r.owner_id = ? AND r.status = 'succeeded'
              AND p.deleted_at IS NULL
            """,
            (owner_id,),
        ):
            push(
                "analysis_completed",
                "science",
                run["id"],
                f"完成实验分析：{run.get('project_name') or run['project_id']}",
                f"科学计算方法 {run.get('method_id') or '未记录'} 已完成并保存结果。",
                run.get("finished_at") or run["created_at"],
                {
                    "project_id": run["project_id"],
                    "project_name": run.get("project_name") or "",
                    "method_id": run.get("method_id") or "",
                    "subject": run.get("subject") or "科研实践",
                },
            )
        for report in self._learning_rows(
            """
            SELECT r.id, r.project_id, r.title, r.report_type, r.created_at,
                   p.name AS project_name, p.subject
            FROM science_reports r
            LEFT JOIN science_projects p
              ON p.id = r.project_id AND p.owner_id = r.owner_id
            WHERE r.owner_id = ? AND r.deleted_at IS NULL
              AND p.deleted_at IS NULL
            """,
            (owner_id,),
        ):
            push(
                "project_completed",
                "science",
                report["id"],
                f"沉淀实验成果：{report['title']}",
                f"已完成 {report.get('report_type') or '实验'} 报告，可回查原始项目与计算运行。",
                report["created_at"],
                {
                    "project_id": report["project_id"],
                    "project_name": report.get("project_name") or "",
                    "report_id": report["id"],
                    "report_type": report.get("report_type") or "",
                    "subject": report.get("subject") or "科研实践",
                },
            )

        invalidated = self.store.reconcile_events(
            owner_id,
            valid_keys=valid_keys,
            known_keys=known_keys,
            managed_modules={
                "learning",
                "library",
                "learning_course_materials",
                "exams",
                "science",
            },
        )
        self._reverse_invalidated_xp(owner_id, invalidated)
        self._award_event_xp(owner_id, valid_keys)
        new_unlocks = self._evaluate_achievements(owner_id)
        self._evaluate_goals(owner_id)
        self._evaluate_learning_actions(owner_id)
        return {
            "events_valid": len(valid_keys),
            "invalidated": len(invalidated),
            "new_unlocks": new_unlocks,
            "valid_source_keys": valid_keys,
        }

    def consistency_audit(self, owner_id: str) -> dict[str, Any]:
        """Reconcile source records, normalized events, XP, and goal evidence."""
        sync = self.refresh(owner_id)
        expected_keys = set(sync["valid_source_keys"])
        actual_events = self.store.all_valid_events(owner_id)
        actual_keys = {event["source_key"] for event in actual_events}
        managed_modules = {
            "learning",
            "library",
            "learning_course_materials",
            "exams",
            "science",
        }
        actual_managed = {
            event["source_key"]: event
            for event in actual_events
            if event["source_module"] in managed_modules
        }
        issues: list[dict[str, Any]] = []

        def issue(
            code: str,
            severity: str,
            message: str,
            *,
            source_key: str = "",
            event_id: str = "",
            details: dict[str, Any] | None = None,
        ) -> None:
            issues.append(
                {
                    "code": code,
                    "severity": severity,
                    "message": message,
                    "source_key": source_key,
                    "event_id": event_id,
                    "details": details or {},
                }
            )

        for key in sorted(expected_keys - actual_keys):
            issue(
                "source_event_missing",
                "error",
                "当前原始记录应生成学习事件，但事件表中缺少对应有效记录。",
                source_key=key,
            )
        for key in sorted(set(actual_managed) - expected_keys):
            event = actual_managed[key]
            issue(
                "event_source_missing",
                "error",
                "学习事件仍标记有效，但同步器无法从当前原始记录确认它。",
                source_key=key,
                event_id=event["id"],
                details={
                    "source_module": event["source_module"],
                    "source_record_id": event["source_record_id"],
                    "event_type": event["event_type"],
                },
            )

        source_counts = {
            "tasks_completed": self._learning_rows(
                "SELECT COUNT(*) AS count FROM learning_tasks "
                "WHERE owner_id = ? AND status = 'completed' "
                "AND completed_at IS NOT NULL",
                (owner_id,),
            )[0]["count"],
            "focus_completed": self._learning_rows(
                "SELECT COUNT(*) AS count FROM learning_focus "
                "WHERE owner_id = ? AND completed = 1 "
                "AND ended_at IS NOT NULL AND COALESCE(actual_min, 0) >= 5",
                (owner_id,),
            )[0]["count"],
            "reading_documents": self._learning_rows(
                "SELECT COUNT(DISTINCT document_id) AS count "
                "FROM learning_reading_pages WHERE owner_id = ?",
                (owner_id,),
            )[0]["count"],
            "learning_attempts": self._learning_rows(
                "SELECT COUNT(*) AS count FROM learning_attempts a "
                "JOIN learning_questions q ON q.id = a.question_id "
                "WHERE a.owner_id = ? AND q.deleted_at IS NULL",
                (owner_id,),
            )[0]["count"],
            "library_notes": self._library_rows(
                "SELECT COUNT(*) AS count FROM library_annotations "
                "WHERE owner_id = ?",
                (owner_id,),
            )[0]["count"],
            "course_materials": self._learning_rows(
                "SELECT COUNT(*) AS count FROM learning_course_materials "
                "WHERE owner_id = ?",
                (owner_id,),
            )[0]["count"],
            "exam_attempts": self._exam_rows(
                "SELECT COUNT(*) AS count FROM exam_attempt_events a "
                "JOIN exam_bank_questions q ON q.id = a.question_id "
                "WHERE a.owner_id = ? AND q.deleted_at IS NULL",
                (owner_id,),
            )[0]["count"],
            "science_runs": self._learning_rows(
                "SELECT COUNT(*) AS count FROM science_analysis_runs r "
                "JOIN science_projects p ON p.id = r.project_id "
                "AND p.owner_id = r.owner_id "
                "WHERE r.owner_id = ? AND r.status = 'succeeded' "
                "AND p.deleted_at IS NULL",
                (owner_id,),
            )[0]["count"],
            "science_reports": self._learning_rows(
                "SELECT COUNT(*) AS count FROM science_reports r "
                "JOIN science_projects p ON p.id = r.project_id "
                "AND p.owner_id = r.owner_id "
                "WHERE r.owner_id = ? AND r.deleted_at IS NULL "
                "AND p.deleted_at IS NULL",
                (owner_id,),
            )[0]["count"],
        }
        event_counts: dict[str, int] = {}
        for event in actual_events:
            key = f"{event['source_module']}:{event['event_type']}"
            event_counts[key] = event_counts.get(key, 0) + 1

        transactions = self.store.all_xp_transactions(owner_id)
        xp_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
        xp_by_event: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for transaction in transactions:
            xp_by_source[transaction["source_key"]].append(transaction)
            if transaction.get("event_id"):
                xp_by_event[transaction["event_id"]].append(transaction)
        all_events = self.store.list_events(
            owner_id,
            limit=100,
            offset=0,
            include_invalid=True,
        )
        historical_events = list(all_events["items"])
        while (
            all_events["offset"] + len(all_events["items"])
            < all_events["total"]
        ):
            all_events = self.store.list_events(
                owner_id,
                limit=100,
                offset=all_events["offset"] + len(all_events["items"]),
                include_invalid=True,
            )
            historical_events.extend(all_events["items"])
        for event in historical_events:
            if not event.get("source_deleted"):
                continue
            net = sum(
                int(item["amount"])
                for item in xp_by_event.get(event["id"], [])
            )
            if net > 0:
                issue(
                    "deleted_source_xp_not_reversed",
                    "error",
                    "原始记录已删除，但该事件对应的经验值尚未完整撤销。",
                    source_key=event["source_key"],
                    event_id=event["id"],
                    details={"net_xp": net},
                )

        for event in actual_events:
            amount = self.store.xp_rule(event["event_type"])
            if amount <= 0:
                continue
            xp_key = self._event_xp_key(event)
            source_transactions = xp_by_source.get(xp_key, [])
            positive = [
                item for item in source_transactions if int(item["amount"]) > 0
            ]
            if not positive:
                issue(
                    "valid_source_missing_xp",
                    "error",
                    "有效学习事件符合 XP 规则，但没有对应正向交易。",
                    source_key=event["source_key"],
                    event_id=event["id"],
                    details={"xp_key": xp_key, "expected_xp": amount},
                )

        capabilities = self.capabilities(owner_id, refresh=False)
        available_points = {
            (item["subject"], item["knowledge_point"])
            for item in capabilities["available_points"]
        }
        raw_goals = self.store.list_goals(owner_id)
        for goal in raw_goals:
            if goal.get("goal_kind") not in {"knowledge_process", "knowledge_ability"}:
                continue
            point = (goal.get("subject") or "", goal.get("knowledge_point") or "")
            if point not in available_points:
                issue(
                    "goal_point_without_current_evidence",
                    "warning",
                    "知识点目标关联的领域或知识点已没有当前有效练习证据。",
                    details={"goal_id": goal["id"], "subject": point[0], "knowledge_point": point[1]},
                )

        historical_deleted = sum(
            1 for event in historical_events if event.get("source_deleted")
        )
        errors = sum(item["severity"] == "error" for item in issues)
        warnings = sum(item["severity"] == "warning" for item in issues)
        return {
            "owner_scope": "current_user_only",
            "checked_at": utc_now(),
            "status": "ok" if errors == 0 else "failed",
            "summary": {
                "source_records": source_counts,
                "valid_events": len(actual_events),
                "expected_valid_events": len(expected_keys),
                "historical_deleted_events": historical_deleted,
                "xp_transactions": len(transactions),
                "errors": errors,
                "warnings": warnings,
            },
            "event_counts": event_counts,
            "goal_progress": [
                {
                    "goal_id": goal["id"],
                    "title": goal["title"],
                    "status": payload["status"],
                    "progress_state": payload.get("execution_state")
                    or payload.get("progress_state"),
                    "current_value": payload.get("current_value"),
                    "target_value": payload.get("target_display", payload.get("target_value")),
                    "sample_size": payload.get("sample_size", 0),
                    "unique_question_count": payload.get("unique_question_count", 0),
                }
                for goal in raw_goals
                for payload in [
                    (
                        self._knowledge_goal_payload(owner_id, goal)
                        if goal.get("goal_kind") in {
                            "knowledge_process",
                            "knowledge_ability",
                        }
                        else self.goal_payload(owner_id, goal)
                    )
                ]
            ],
            "issues": issues,
            "deletion_rule": (
                "历史事件保留；原始记录不存在时不进入当前统计、能力趋势或目标进度，"
                "不可深链，已发放 XP 以一笔补偿交易表达，原始奖励流水不删除。"
            ),
        }

    @staticmethod
    def _event_xp_key(event: dict[str, Any]) -> str:
        metadata = event.get("metadata") or {}
        if event["event_type"] in {"exercise_submitted", "mistake_reviewed"}:
            question_id = metadata.get("question_id") or event["source_record_id"]
            suffix = "mistake" if event["event_type"] == "mistake_reviewed" else "practice"
            return f"{event['source_module']}:question:{question_id}:{suffix}"
        if event["event_type"] == "resource_read":
            return (
                "library:read:"
                f"{metadata.get('document_id') or event['source_record_id']}"
            )
        return event["source_key"]

    def _award_event_xp(self, owner_id: str, valid_keys: set[str]) -> None:
        if not valid_keys:
            return
        events = self.store.events_for_source_keys(owner_id, valid_keys)
        for event in events:
            if event["source_key"] not in valid_keys or not event["valid"]:
                continue
            amount = self.store.xp_rule(event["event_type"])
            if amount <= 0:
                continue
            xp_key = self._event_xp_key(event)
            self.store.award_xp(
                owner_id,
                amount=amount,
                transaction_type="award",
                source_key=xp_key,
                rule_key=event["event_type"],
                event_id=event["id"],
                reason=f"成长档案：{event['title']}",
            )

    def _reverse_invalidated_xp(
        self,
        owner_id: str,
        invalidated: list[dict[str, Any]],
    ) -> None:
        for event in invalidated:
            if self.store.has_xp_reversal(owner_id, event["id"]):
                continue
            awards = self.store.positive_xp_for_event(owner_id, event["id"])
            if not awards:
                continue
            amount = sum(int(item["amount"]) for item in awards)
            self.store.award_xp(
                owner_id,
                amount=-amount,
                transaction_type="reversal",
                source_key=f"event:{event['id']}:reversal",
                rule_key="source_reversal",
                event_id=event["id"],
                reason="原始学习记录被删除或不再满足有效条件，撤销对应经验值",
            )

    # Aggregations -------------------------------------------------------
    def _metric_from_events(
        self,
        events: list[dict[str, Any]],
        *,
        mastered_points: int = 0,
    ) -> dict[str, int]:
        counts = Counter(event["event_type"] for event in events)
        active_days = len({event["local_date"] for event in events})
        focus_minutes = sum(
            int((event.get("metadata") or {}).get("actual_min") or 0)
            for event in events
            if event["event_type"] == "focus_session_completed"
        )
        domains = {
            str((event.get("metadata") or {}).get("subject") or "").strip()
            for event in events
        }
        domains.discard("")
        breadth_types = {
            key
            for key in (
                "resource_read",
                "note_created",
                "exercise_submitted",
                "mistake_reviewed",
                "task_completed",
                "analysis_completed",
                "project_completed",
            )
            if counts.get(key, 0) > 0
        }
        return {
            "tasks_completed": counts.get("task_completed", 0),
            "reading_documents": counts.get("resource_read", 0),
            "reading_pages": sum(
                int((event.get("metadata") or {}).get("page_count") or 0)
                for event in events
                if event["event_type"] == "resource_read"
            ),
            "reading_chars": sum(
                int((event.get("metadata") or {}).get("char_count") or 0)
                for event in events
                if event["event_type"] == "resource_read"
            ),
            "exercises_completed": (
                counts.get("exercise_submitted", 0)
                + counts.get("mistake_reviewed", 0)
            ),
            "mistakes_fixed": counts.get("mistake_reviewed", 0),
            "note_count": counts.get("note_created", 0),
            "analyses_completed": counts.get("analysis_completed", 0),
            "projects_completed": counts.get("project_completed", 0),
            "active_days": active_days,
            "focus_minutes": focus_minutes,
            "domain_count": len(domains),
            "exploration_breadth": len(breadth_types),
            "mastered_points": mastered_points,
        }

    def metrics(self, owner_id: str) -> dict[str, Any]:
        events = self.store.events_between(owner_id, "0000-01-01", "9999-12-31")
        capabilities = self.capabilities(owner_id, refresh=False)
        metrics = self._metric_from_events(
            events,
            mastered_points=capabilities["summary"]["mastered_points"],
        )
        summary = self.store.event_summary(owner_id)
        metrics.update(
            {
                "current_streak": summary["current_streak"],
                "longest_streak": summary["longest_streak"],
                "week_active_days": summary["week_active_days"],
                "month_active_days": summary["month_active_days"],
                "year_active_days": summary["year_active_days"],
                "achievements_count": len(self.store.user_achievements(owner_id)),
            }
        )
        return metrics

    def _period_metrics(self, owner_id: str, start: date, end: date) -> dict[str, int]:
        return self._metric_from_events(
            self.store.events_between(owner_id, start.isoformat(), end.isoformat())
        )

    def level(self, xp: int) -> dict[str, Any]:
        index = 0
        for i, (threshold, _name) in enumerate(LEVELS):
            if xp >= threshold:
                index = i
        threshold, name = LEVELS[index]
        next_threshold = LEVELS[index + 1][0] if index + 1 < len(LEVELS) else None
        progress = (
            round((xp - threshold) / (next_threshold - threshold) * 100)
            if next_threshold
            else 100
        )
        return {
            "level": index + 1,
            "name": name,
            "xp": xp,
            "current_threshold": threshold,
            "next_threshold": next_threshold,
            "next_name": LEVELS[index + 1][1] if index + 1 < len(LEVELS) else None,
            "xp_to_next": max(0, next_threshold - xp) if next_threshold else 0,
            "progress": max(0, min(100, progress)),
        }

    def _feedback(self, owner_id: str) -> str:
        today = datetime.now(LOCAL_TZ).date()
        current_start = today - timedelta(days=6)
        previous_end = current_start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=6)
        current = self._period_metrics(owner_id, current_start, today)
        previous = self._period_metrics(owner_id, previous_start, previous_end)
        if not any(current.values()):
            return "本周还没有形成可记录的有效学习行为。完成一次阅读、练习或任务后，成长足迹会从真实记录开始积累。"
        sentences: list[str] = []
        task_delta = current["tasks_completed"] - previous["tasks_completed"]
        if current["tasks_completed"]:
            comparative = (
                f"，比上周多完成 {task_delta} 项"
                if task_delta > 0
                else f"，比上周少完成 {abs(task_delta)} 项"
                if task_delta < 0
                else "，与上周持平"
            )
            sentences.append(
                f"本周你完成了 {current['tasks_completed']} 项学习任务{comparative}。"
            )
        if current["mistakes_fixed"]:
            sentences.append(
                f"本周修复了 {current['mistakes_fixed']} 道有错题记录的问题，学习不只停留在接触新材料。"
            )
        elif current["exercises_completed"]:
            sentences.append(
                f"本周完成了 {current['exercises_completed']} 次练习作答，已形成可复核的练习证据。"
            )
        active_delta = current["active_days"] - previous["active_days"]
        if current["active_days"] >= 3 and active_delta > 0:
            sentences.append(
                f"你本周活跃 {current['active_days']} 天，比上周多 {active_delta} 天，学习节奏正在提升。"
            )
        elif current["active_days"] >= 3:
            sentences.append(
                f"你在本周 {current['active_days']} 天产生了有效学习行为，节奏正在变得稳定。"
            )
        elif current["reading_documents"] or current["note_count"]:
            parts = []
            if current["reading_documents"]:
                parts.append(f"阅读 {current['reading_documents']} 份资料")
            if current["note_count"]:
                parts.append(f"沉淀 {current['note_count']} 份笔记")
            sentences.append("本周" + "、".join(parts) + "，正在把输入转化为可回查的学习材料。")
        completed_goals = [
            goal
            for goal in self.store.list_goals(owner_id)
            if goal.get("completed_at")
            and current_start.isoformat()
            <= local_date(goal["completed_at"])
            <= today.isoformat()
        ]
        if completed_goals:
            sentences.append(
                f"你已完成本周记录中的 {len(completed_goals)} 个成长目标，可以回顾证据并决定下一阶段重点。"
            )
        if not sentences:
            sentences.append("本周已经产生有效学习记录，继续保持真实、可回查的学习节奏。")
        return " ".join(sentences[:3])

    def invalidate_dashboard(self, owner_id: str) -> None:
        with self._dashboard_cache_lock:
            for key in [
                item for item in self._dashboard_cache
                if item[0] == owner_id
            ]:
                self._dashboard_cache.pop(key, None)

    def dashboard(self, owner_id: str, *, range_key: str = "30", year: int | None = None) -> dict[str, Any]:
        key = (owner_id, str(range_key), year, self._source_revision())
        now = time.monotonic()
        with self._dashboard_cache_lock:
            cached = self._dashboard_cache.get(key)
            if cached and cached[0] > now:
                return deepcopy(cached[1])
        data = self._dashboard_uncached(owner_id, range_key=range_key, year=year)
        settled_key = (owner_id, str(range_key), year, self._source_revision())
        with self._dashboard_cache_lock:
            self._dashboard_cache[settled_key] = (now + 30.0, deepcopy(data))
        return data

    def _source_revision(self) -> tuple[tuple[str, int, int], ...]:
        revision = []
        for path in (
            self.settings.learning_db_path,
            self.settings.exams_db_path,
            self.settings.library_db_path,
        ):
            for candidate in (path, Path(str(path) + "-wal")):
                try:
                    stat = candidate.stat()
                    revision.append((candidate.name, stat.st_mtime_ns, stat.st_size))
                except OSError:
                    revision.append((candidate.name, 0, 0))
        return tuple(revision)

    def _dashboard_uncached(self, owner_id: str, *, range_key: str = "30", year: int | None = None) -> dict[str, Any]:
        self.refresh(owner_id)
        today = datetime.now(LOCAL_TZ).date()
        all_events = self.store.events_between(owner_id, "0000-01-01", "9999-12-31")
        capabilities = self.capabilities(owner_id, refresh=False)
        cumulative = self._metric_from_events(
            all_events,
            mastered_points=capabilities["summary"]["mastered_points"],
        )
        summary = self.store.event_summary(owner_id)
        cumulative.update(
            {
                "current_streak": summary["current_streak"],
                "longest_streak": summary["longest_streak"],
                "week_active_days": summary["week_active_days"],
                "month_active_days": summary["month_active_days"],
                "year_active_days": summary["year_active_days"],
                "achievements_count": len(self.store.user_achievements(owner_id)),
            }
        )
        if range_key == "all":
            start = date.fromisoformat(all_events[0]["local_date"]) if all_events else today
        else:
            days = max(7, min(365, int(range_key)))
            start = today - timedelta(days=days - 1)
        period_events = self.store.events_between(owner_id, start.isoformat(), today.isoformat())
        by_date: dict[str, dict[str, int]] = {}
        for event in period_events:
            bucket = by_date.setdefault(
                event["local_date"],
                {
                    "activities": 0,
                    "active": 0,
                    "focus_minutes": 0,
                    "tasks_completed": 0,
                },
            )
            bucket["activities"] += 1
            bucket["active"] = 1
            meta = event.get("metadata") or {}
            if event["event_type"] == "focus_session_completed":
                bucket["focus_minutes"] += int(meta.get("actual_min") or 0)
            if event["event_type"] == "task_completed":
                bucket["tasks_completed"] += 1
        trend = []
        cursor = start
        while cursor <= today:
            key = cursor.isoformat()
            trend.append(
                {
                    "date": key,
                    "activities": 0,
                    "active": 0,
                    "focus_minutes": 0,
                    "tasks_completed": 0,
                    **by_date.get(key, {}),
                }
            )
            cursor += timedelta(days=1)
        xp = self.store.xp_balance(owner_id)
        recent = self.store.list_events(owner_id, limit=8)["items"]
        self._enrich_events(owner_id, recent)
        overview_attempts = self._capability_attempts(owner_id)
        recommendation_preview = self._recommendation_page(
            owner_id,
            overview_attempts,
            limit=3,
        )
        raw_goals = self.store.list_goals(owner_id)
        goal_preview = [
            (
                self._knowledge_goal_payload(
                    owner_id,
                    goal,
                    attempts=overview_attempts,
                )
                if goal.get("goal_kind") in {
                    "knowledge_process",
                    "knowledge_ability",
                }
                else self.goal_payload(owner_id, goal)
            )
            for goal in raw_goals
            if goal.get("status") in {"active", "paused"}
        ][:4]
        recent_works = self.store.list_portfolio(
            owner_id,
            start=(today - timedelta(days=29)).isoformat(),
            end=today.isoformat(),
            limit=3,
        )
        return {
            "generated_at": utc_now(),
            "timezone": "Asia/Shanghai",
            "range": range_key,
            "range_start": start.isoformat(),
            "range_end": today.isoformat(),
            "metrics": cumulative,
            "period_metrics": self._metric_from_events(period_events),
            "level": self.level(xp),
            "feedback": self._feedback(owner_id),
            "trend": trend,
            "recent": recent,
            "site_history": self.learning_store.list_site_history(owner_id, 8),
            "achievement_preview": self.store.user_achievements(owner_id)[:4],
            "recommendations": recommendation_preview,
            "goal_preview": goal_preview,
            "capability_preview": [
                {
                    "subject": subject["name"],
                    "name": point["name"],
                    "status": point["status"],
                    "status_label": point["status_label"],
                    "sample_size": point["sample_size"],
                    "unique_question_count": point["unique_question_count"],
                    "correct_rate": point["correct_rate"],
                    "recent_signal": point["recent_signal"],
                    "last_evidence_at": point["last_evidence_at"],
                    "self_assessment": point["self_assessment"],
                }
                for subject in capabilities["subjects"]
                for point in subject["points"]
            ][:6],
            "recent_works": recent_works["items"],
        }

    def metric_drilldown(
        self,
        owner_id: str,
        metric: str,
        *,
        preset: str = "all",
        start: str | None = None,
        end: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        definition = METRIC_DEFINITIONS.get(metric)
        if definition is None:
            raise ValueError("不支持的成长指标")
        self.refresh(owner_id)
        range_start, range_end = self.resolve_range(preset, start, end)
        all_events = self.store.events_between(owner_id, "0000-01-01", "9999-12-31")
        period_events = self.store.events_between(owner_id, range_start, range_end)
        all_metrics = self._metric_from_events(all_events)
        period_metrics = self._metric_from_events(period_events)
        all_achievements = self.store.user_achievements(owner_id)
        achievements = [
            item
            for item in all_achievements
            if range_start <= local_date(item["unlocked_at"]) <= range_end
        ]
        limit = max(1, min(100, int(limit)))
        offset = max(0, int(offset))

        if metric == "achievements_count":
            items = achievements[offset : offset + limit]
            filtered_total = len(achievements)
            total_value = filtered_total
            card_total = len(all_achievements)
            detail_kind = "achievements"
        elif metric == "active_days":
            by_day: dict[str, dict[str, Any]] = {}
            for event in period_events:
                item = by_day.setdefault(
                    event["local_date"],
                    {
                        "date": event["local_date"],
                        "activities": 0,
                        "tasks_completed": 0,
                        "reading_documents": 0,
                        "exercises_completed": 0,
                        "focus_minutes": 0,
                        "event_ids": [],
                    },
                )
                item["activities"] += 1
                item["event_ids"].append(event["id"])
                if event["event_type"] == "task_completed":
                    item["tasks_completed"] += 1
                elif event["event_type"] == "resource_read":
                    item["reading_documents"] += 1
                elif event["event_type"] in {"exercise_submitted", "mistake_reviewed"}:
                    item["exercises_completed"] += 1
                elif event["event_type"] == "focus_session_completed":
                    item["focus_minutes"] += int(
                        (event.get("metadata") or {}).get("actual_min") or 0
                    )
            day_items = sorted(by_day.values(), key=lambda item: item["date"], reverse=True)
            items = day_items[offset : offset + limit]
            filtered_total = len(day_items)
            total_value = filtered_total
            card_total = self.store.event_summary(owner_id)["active_days"]
            detail_kind = "days"
        else:
            type_map = {
                "focus_minutes": {"focus_session_completed"},
                "tasks_completed": {"task_completed"},
                "reading_documents": {"resource_read"},
                "exercises_completed": {"exercise_submitted", "mistake_reviewed"},
            }
            selected = [
                event
                for event in period_events
                if event["event_type"] in type_map[metric]
            ]
            self._enrich_events(owner_id, selected)
            items = selected[offset : offset + limit]
            filtered_total = len(selected)
            value_key = {
                "focus_minutes": "focus_minutes",
                "tasks_completed": "tasks_completed",
                "reading_documents": "reading_documents",
                "exercises_completed": "exercises_completed",
            }[metric]
            total_value = period_metrics[value_key]
            card_total = all_metrics[value_key]
            detail_kind = "events"
        return {
            "metric": metric,
            "definition": definition,
            "detail_kind": detail_kind,
            "range": preset,
            "range_start": range_start,
            "range_end": range_end,
            "card_total": card_total,
            "filtered_total": filtered_total,
            "total": filtered_total,
            "total_value": total_value,
            "items": items,
            "limit": limit,
            "offset": offset,
        }

    # Calendar and timeline ---------------------------------------------
    def calendar(self, owner_id: str, year: int) -> dict[str, Any]:
        self.refresh(owner_id)
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        events = self.store.events_between(owner_id, start.isoformat(), end.isoformat())
        days: dict[str, dict[str, Any]] = {}
        for event in events:
            item = days.setdefault(
                event["local_date"],
                {
                    "date": event["local_date"],
                    "activities": 0,
                    "tasks_completed": 0,
                    "reading_documents": 0,
                    "exercises_completed": 0,
                    "focus_minutes": 0,
                },
            )
            item["activities"] += 1
            if event["event_type"] == "task_completed":
                item["tasks_completed"] += 1
            elif event["event_type"] == "resource_read":
                item["reading_documents"] += 1
            elif event["event_type"] in {"exercise_submitted", "mistake_reviewed"}:
                item["exercises_completed"] += 1
            elif event["event_type"] == "focus_session_completed":
                item["focus_minutes"] += int(
                    (event.get("metadata") or {}).get("actual_min") or 0
                )
        summary = self.store.event_summary(owner_id)
        return {
            "year": year,
            "days": days,
            "active_days": len(days),
            "current_streak": summary["current_streak"],
            "longest_streak": summary["longest_streak"],
            "week_active_days": summary["week_active_days"],
            "month_active_days": summary["month_active_days"],
            "year_active_days": summary["year_active_days"],
        }

    def events(
        self,
        owner_id: str,
        *,
        preset: str = "30d",
        start: str | None = None,
        end: str | None = None,
        event_types: list[str] | None = None,
        query: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        range_start, range_end = self.resolve_range(preset, start, end)
        result = self.store.list_events(
            owner_id,
            event_types=event_types,
            start=range_start,
            end=range_end,
            query=query,
            limit=limit,
            offset=offset,
            include_invalid=True,
        )
        self._enrich_events(owner_id, result["items"])
        return {
            **result,
            "range_start": range_start,
            "range_end": range_end,
            "event_labels": EVENT_LABELS,
        }

    def event_detail(self, owner_id: str, event_id: str) -> dict[str, Any]:
        event = self.store.get_event(event_id, owner_id)
        if event is None:
            raise LookupError("学习活动不存在")
        self._enrich_events(owner_id, [event])
        return event

    def event_locator(self, owner_id: str, event_id: str) -> dict[str, Any]:
        event = self.store.get_event(event_id, owner_id)
        if event is None:
            raise LookupError("学习活动不存在")
        return self._source_locator(
            owner_id,
            event["source_module"],
            event["source_record_id"],
            event["event_type"],
            event.get("metadata") or {},
        )

    def _enrich_events(self, owner_id: str, events: list[dict[str, Any]]) -> None:
        for event in events:
            event["event_label"] = EVENT_LABELS.get(event["event_type"], event["event_type"])
            locator = self._source_locator(
                owner_id,
                event["source_module"],
                event["source_record_id"],
                event["event_type"],
                event.get("metadata") or {},
            )
            event["locator"] = locator
            event["original_url"] = locator["url"]
            event["source_available"] = locator["available"]
            if not event["source_available"]:
                event["source_message"] = "原始内容已不存在"

    def _source_locator(
        self,
        owner_id: str,
        source_module: str,
        record_id: str,
        event_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        metadata = metadata or {}
        fallback_url = SOURCE_VIEWS.get(source_module, "#/career")
        locator = {
            "supported": False,
            "available": False,
            "source_module": source_module,
            "source_record_id": record_id,
            "record_type": event_type,
            "url": fallback_url,
            "title": "",
        }

        def found(
            *,
            url: str,
            title: str,
            record_type: str | None = None,
        ) -> dict[str, Any]:
            return {
                **locator,
                "supported": True,
                "available": True,
                "url": url,
                "title": title,
                "record_type": record_type or event_type,
            }

        if source_module == "learning":
            if event_type == "task_completed":
                row = next(
                    iter(
                        self._learning_rows(
                            "SELECT id, title FROM learning_tasks "
                            "WHERE id = ? AND owner_id = ?",
                            (record_id, owner_id),
                        )
                    ),
                    None,
                )
                if row:
                    return found(
                        url=f"#/today?task={quote(record_id)}",
                        title=row["title"],
                        record_type="task",
                    )
            elif event_type == "focus_session_completed":
                row = next(
                    iter(
                        self._learning_rows(
                            "SELECT id, actual_min FROM learning_focus "
                            "WHERE id = ? AND owner_id = ? AND ended_at IS NOT NULL",
                            (record_id, owner_id),
                        )
                    ),
                    None,
                )
                if row:
                    return found(
                        url=f"#/today?focus={quote(record_id)}",
                        title=f"专注 {int(row.get('actual_min') or 0)} 分钟",
                        record_type="focus",
                    )
            elif event_type in {"exercise_submitted", "mistake_reviewed"}:
                row = next(
                    iter(
                        self._learning_rows(
                            """
                            SELECT a.id, a.question_id, q.library_id
                            FROM learning_attempts a
                            JOIN learning_questions q ON q.id = a.question_id
                            WHERE a.id = ? AND a.owner_id = ? AND q.deleted_at IS NULL
                            """,
                            (record_id, owner_id),
                        )
                    ),
                    None,
                )
                if row:
                    return found(
                        url=(
                            "#/practice?mode=practice"
                            f"&library={quote(str(row['library_id']))}"
                            f"&question={quote(str(row['question_id']))}"
                            f"&attempt={quote(record_id)}"
                        ),
                        title="错题练习记录",
                        record_type="learning_attempt",
                    )

        if source_module == "library":
            if event_type == "note_created":
                row = next(
                    iter(
                        self._library_rows(
                            """
                            SELECT a.id, a.document_id, a.page, d.filename
                            FROM library_annotations a
                            JOIN library_documents d ON d.id = a.document_id
                            WHERE a.id = ? AND a.owner_id = ?
                            """,
                            (record_id, owner_id),
                        )
                    ),
                    None,
                )
                if row:
                    page = int(row.get("page") or 1)
                    return found(
                        url=(
                            f"#/knowledge?doc={quote(str(row['document_id']))}"
                            f"&page={page}&annotation={quote(record_id)}"
                        ),
                        title=f"{row['filename']} · 第 {page} 页笔记",
                        record_type="annotation",
                    )
            if event_type == "resource_read":
                row = next(
                    iter(
                        self._library_rows(
                            "SELECT id, filename FROM library_documents "
                            "WHERE id = ? AND owner_id = ?",
                            (record_id, owner_id),
                        )
                    ),
                    None,
                )
                if row:
                    page = int(metadata.get("last_page") or 1)
                    return found(
                        url=f"#/knowledge?doc={quote(record_id)}&page={page}",
                        title=row["filename"],
                        record_type="document",
                    )

        if source_module == "learning_course_materials":
            row = next(
                iter(
                    self._learning_rows(
                        """
                        SELECT m.id, m.title, m.course_id, c.name AS course_name
                        FROM learning_course_materials m
                        LEFT JOIN learning_courses c
                          ON c.id = m.course_id AND c.owner_id = m.owner_id
                        WHERE m.id = ? AND m.owner_id = ?
                        """,
                        (record_id, owner_id),
                    )
                ),
                None,
            )
            if row:
                return found(
                    url=(
                        f"#/calendar?course={quote(str(row['course_id']))}"
                        f"&material={quote(record_id)}"
                    ),
                    title=f"{row.get('course_name') or '课程'} · {row['title']}",
                    record_type="course_material",
                )

        if source_module == "exams":
            row = next(
                iter(
                    self._exam_rows(
                        """
                        SELECT a.id, a.question_id
                        FROM exam_attempt_events a
                        JOIN exam_bank_questions q ON q.id = a.question_id
                        WHERE a.id = ? AND a.owner_id = ? AND q.deleted_at IS NULL
                        """,
                        (record_id, owner_id),
                    )
                ),
                None,
            )
            if row:
                return found(
                    url=(
                        "#/practice?mode=questionBank"
                        f"&question={quote(str(row['question_id']))}"
                        f"&attempt={quote(record_id)}"
                    ),
                    title="题库作答记录",
                    record_type="exam_attempt",
                )

        if source_module == "science":
            run = next(
                iter(
                    self._learning_rows(
                        """
                        SELECT r.id, r.project_id, r.method_id
                        FROM science_analysis_runs r
                        JOIN science_projects p
                          ON p.id = r.project_id AND p.owner_id = r.owner_id
                        WHERE r.id = ? AND r.owner_id = ?
                          AND p.deleted_at IS NULL
                        """,
                        (record_id, owner_id),
                    )
                ),
                None,
            )
            if run:
                return found(
                    url=(
                        f"#/data?project={quote(str(run['project_id']))}"
                        f"&run={quote(record_id)}&tab=runs"
                    ),
                    title=f"分析记录 · {run.get('method_id') or record_id}",
                    record_type="science_run",
                )
            report = next(
                iter(
                    self._learning_rows(
                        """
                        SELECT r.id, r.project_id, r.title
                        FROM science_reports r
                        JOIN science_projects p
                          ON p.id = r.project_id AND p.owner_id = r.owner_id
                        WHERE r.id = ? AND r.owner_id = ?
                          AND r.deleted_at IS NULL AND p.deleted_at IS NULL
                        """,
                        (record_id, owner_id),
                    )
                ),
                None,
            )
            if report:
                return found(
                    url=(
                        f"#/data?project={quote(str(report['project_id']))}"
                        f"&report={quote(record_id)}&tab=reports"
                    ),
                    title=report["title"],
                    record_type="science_report",
                )

        locator["available"] = self._source_exists(
            owner_id, source_module, record_id
        )
        return locator

    def _source_exists(self, owner_id: str, module: str, record_id: str) -> bool:
        queries: dict[str, tuple[Path, str, tuple[Any, ...]]] = {
            "learning": (
                self.settings.learning_db_path,
                "SELECT 1 FROM learning_tasks WHERE id = ? AND owner_id = ? "
                "UNION ALL SELECT 1 FROM learning_focus WHERE id = ? AND owner_id = ? "
                "UNION ALL SELECT 1 FROM learning_attempts WHERE id = ? AND owner_id = ? "
                "LIMIT 1",
                (record_id, owner_id, record_id, owner_id, record_id, owner_id),
            ),
            "library": (
                self.settings.library_db_path,
                "SELECT 1 FROM library_documents WHERE id = ? AND owner_id = ? "
                "UNION ALL SELECT 1 FROM library_annotations WHERE id = ? AND owner_id = ? "
                "LIMIT 1",
                (record_id, owner_id, record_id, owner_id),
            ),
            "learning_course_materials": (
                self.settings.learning_db_path,
                "SELECT 1 FROM learning_course_materials WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ),
            "exams": (
                self.settings.exams_db_path,
                "SELECT 1 FROM exam_attempt_events WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ),
            "science": (
                self.settings.learning_db_path,
                "SELECT 1 FROM science_analysis_runs r "
                "JOIN science_projects p ON p.id = r.project_id AND p.owner_id = r.owner_id "
                "WHERE r.id = ? AND r.owner_id = ? AND p.deleted_at IS NULL "
                "UNION ALL SELECT 1 FROM science_reports r "
                "JOIN science_projects p ON p.id = r.project_id AND p.owner_id = r.owner_id "
                "WHERE r.id = ? AND r.owner_id = ? "
                "AND r.deleted_at IS NULL AND p.deleted_at IS NULL "
                "LIMIT 1",
                (record_id, owner_id, record_id, owner_id),
            ),
        }
        entry = queries.get(module)
        if not entry:
            return False
        rows = self._read(entry[0], entry[1], entry[2])
        return bool(rows)

    @staticmethod
    def resolve_range(
        preset: str,
        start: str | None,
        end: str | None,
    ) -> tuple[str, str]:
        today = datetime.now(LOCAL_TZ).date()
        if preset == "custom":
            if not start or not end:
                raise ValueError("自定义范围必须同时提供开始和结束日期")
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
            if end_date < start_date:
                raise ValueError("结束日期不能早于开始日期")
            return start_date.isoformat(), end_date.isoformat()
        if preset == "today":
            return today.isoformat(), today.isoformat()
        if preset == "yesterday":
            day = today - timedelta(days=1)
            return day.isoformat(), day.isoformat()
        if preset == "7d":
            return (today - timedelta(days=6)).isoformat(), today.isoformat()
        if preset == "30d":
            return (today - timedelta(days=29)).isoformat(), today.isoformat()
        if preset == "year":
            return date(today.year, 1, 1).isoformat(), date(today.year, 12, 31).isoformat()
        if preset == "all":
            return "0000-01-01", "9999-12-31"
        return (today - timedelta(days=29)).isoformat(), today.isoformat()

    # Capabilities -------------------------------------------------------
    def capabilities(self, owner_id: str, *, refresh: bool = False) -> dict[str, Any]:
        if refresh:
            self.refresh(owner_id)
        self_history: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for assessment in self.store.list_self_assessments(owner_id, limit=200):
            self_history[(assessment["subject"], assessment["knowledge_point"])].append(
                assessment
            )
        rows = self._learning_rows(
            """
            SELECT a.id AS attempt_id, a.question_id, a.correctness, a.score,
                   a.created_at, q.question_text, q.knowledge_points, q.review_due,
                   q.difficulty, l.subject
            FROM learning_attempts a
            JOIN learning_questions q ON q.id = a.question_id
            LEFT JOIN learning_libraries l ON l.id = q.library_id
            WHERE a.owner_id = ? AND q.deleted_at IS NULL
            ORDER BY a.created_at DESC
            """,
            (owner_id,),
        )
        for row in rows:
            points = str(row.get("knowledge_points") or "").replace("、", ",").split(",")
            row["_points"] = [item.strip() for item in points if item.strip()]
            row["_subject"] = row.get("subject") or "综合练习"
            row["_source_module"] = "learning"
            row["_correct"] = 1.0 if row["correctness"] == "correct" else (
                0.5 if row["correctness"] == "partial" else 0.0
            )
        exam_rows = self._exam_rows(
            """
            SELECT a.id AS attempt_id, a.question_id, a.is_correct,
                   a.score, a.created_at, q.question_text,
                   q.knowledge_points_json, q.kind, q.difficulty
            FROM exam_attempt_events a
            JOIN exam_bank_questions q ON q.id = a.question_id
            WHERE a.owner_id = ? AND q.deleted_at IS NULL
            ORDER BY a.created_at DESC
            """,
            (owner_id,),
        )
        for row in exam_rows:
            resolved = _safe_json(row.get("knowledge_points_json"), [])
            if isinstance(resolved, str):
                resolved = [resolved]
            row["_points"] = [str(item).strip() for item in resolved if str(item).strip()]
            row["_subject"] = "题库练习"
            row["_source_module"] = "exams"
            row["_correct"] = 1.0 if row.get("is_correct") else 0.0
        rows.extend(exam_rows)
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            for point in row["_points"]:
                grouped[(row["_subject"], point)].append(row)
        subjects: dict[str, list[dict[str, Any]]] = defaultdict(list)
        weak_points: list[dict[str, Any]] = []
        mastered = 0
        today = datetime.now(LOCAL_TZ).date()
        for (subject, point), evidence in grouped.items():
            samples = len(evidence)
            unique_questions = len(
                {(item["_source_module"], item["question_id"]) for item in evidence}
            )
            unique_difficulties = len(
                {
                    str(item.get("difficulty") or "").strip()
                    for item in evidence
                    if str(item.get("difficulty") or "").strip()
                }
            )
            correct_rate = sum(item["_correct"] for item in evidence) / samples
            latest = evidence[0]
            reviewed_at = str(latest.get("created_at") or "")
            due = str(latest.get("review_due") or "")
            status, status_label = self._capability_status(
                [
                    {
                        **item,
                        "source_module": item["_source_module"],
                        "weighted_correct": item["_correct"],
                    }
                    for item in evidence
                ]
            )
            if due and due <= today.isoformat():
                status = "review"
                status_label = MASTERY_LABELS[status]
            recent_signal = self._recent_capability_signal(
                [
                    {
                        **item,
                        "source_module": item["_source_module"],
                        "weighted_correct": item["_correct"],
                    }
                    for item in evidence
                ]
            )
            if status == "mastered":
                mastered += 1
            evidence_items = [
                {
                    "attempt_id": item["attempt_id"],
                    "question_id": item["question_id"],
                    "question_text": str(item.get("question_text") or "")[:180],
                    "correct": item["_correct"] >= 1,
                    "score": float(item.get("score") or 0),
                    "difficulty": item.get("difficulty") or "",
                    "occurred_at": item.get("created_at") or "",
                    "source_module": item["_source_module"],
                }
                for item in evidence[:5]
            ]
            for item in evidence_items:
                locator = self._source_locator(
                    owner_id,
                    item["source_module"],
                    item["attempt_id"],
                    "exercise_submitted",
                    {"question_id": item["question_id"]},
                )
                item["source_url"] = locator["url"]
                item["source_available"] = locator["available"]
            assessment_history = self_history.get((subject, point), [])
            point_item = {
                "name": point,
                "status": status,
                "status_label": MASTERY_LABELS[status],
                "sample_size": samples,
                "unique_question_count": unique_questions,
                "unique_difficulty_count": unique_difficulties,
                "correct_rate": round(correct_rate * 100),
                "recent_signal": recent_signal,
                "last_evidence_at": reviewed_at,
                "evidence": evidence_items,
                "self_assessment": (
                    {
                        **assessment_history[0],
                        "label": SELF_ASSESSMENT_LABELS.get(
                            assessment_history[0]["assessment"],
                            assessment_history[0]["assessment"],
                        ),
                    }
                    if assessment_history
                    else None
                ),
                "self_assessment_history": [
                    {
                        **item,
                        "label": SELF_ASSESSMENT_LABELS.get(
                            item["assessment"], item["assessment"]
                        ),
                    }
                    for item in assessment_history[:20]
                ],
                "basis": (
                    f"依据 {samples} 次真实作答和 {unique_questions} 道不同题目；"
                    "完全正确 1 分、部分正确 0.5 分，重复作答不会替代独立题目证据。"
                ),
            }
            subjects[subject].append(point_item)
            if unique_questions and correct_rate < 0.65:
                weak_points.append(
                    {
                        "subject": subject,
                        "point": point,
                        "correct_rate": round(correct_rate * 100),
                        "sample_size": samples,
                        "unique_question_count": unique_questions,
                        "reason": (
                            f"已有 {samples} 次作答、{unique_questions} 道不同题目，"
                            "当前正确率低于 65%。"
                        ),
                        "suggestion": f"建议回看“{point}”相关错题，再完成一次同类练习确认。",
                    }
                )
        for points_in_subject in subjects.values():
            points_in_subject.sort(
                key=lambda item: (
                    list(MASTERY_LABELS).index(item["status"]),
                    -item["sample_size"],
                    item["name"],
                )
            )
        weak_points.sort(key=lambda item: (item["correct_rate"], -item["sample_size"]))
        available_points = [
            {
                "subject": subject,
                "knowledge_point": point["name"],
                "system_status": point["status"],
                "system_status_label": point["status_label"],
                "sample_size": point["sample_size"],
                "unique_question_count": point["unique_question_count"],
                "unique_difficulty_count": point["unique_difficulty_count"],
                "correct_rate": point["correct_rate"],
                "self_assessment": point["self_assessment"],
            }
            for subject in sorted(subjects)
            for point in subjects[subject]
        ]
        return {
            "subjects": [
                {
                    "name": subject,
                    "points": points,
                    "evidence_count": sum(item["sample_size"] for item in points),
                }
                for subject, points in sorted(subjects.items())
            ],
            "weak_points": weak_points[:8],
            "available_points": available_points,
            "self_assessment_labels": SELF_ASSESSMENT_LABELS,
            "summary": {
                "subject_count": len(subjects),
                "point_count": len(grouped),
                "mastered_points": mastered,
                "review_points": sum(
                    1
                    for points in subjects.values()
                    for item in points
                    if item["status"] == "review"
                ),
            },
            "method_note": (
                "掌握状态仅在有真实作答证据时生成；“已掌握”要求至少 3 道不同题目、"
                "加权正确率达到 85%，且近期没有超过 15 个百分点的显著下降。"
            ),
        }

    def _capability_attempts(self, owner_id: str) -> list[dict[str, Any]]:
        attempts: list[dict[str, Any]] = []
        for row in self._learning_rows(
            """
            SELECT a.id AS attempt_id, a.question_id, a.correctness, a.score,
                   a.created_at, q.question_text, q.knowledge_points,
                   q.difficulty, l.subject
            FROM learning_attempts a
            JOIN learning_questions q ON q.id = a.question_id
            LEFT JOIN learning_libraries l ON l.id = q.library_id
            WHERE a.owner_id = ? AND q.deleted_at IS NULL
            ORDER BY a.created_at, a.rowid
            """,
            (owner_id,),
        ):
            points = str(row.get("knowledge_points") or "").replace("、", ",").split(",")
            attempts.append(
                {
                    **row,
                    "source_module": "learning",
                    "subject": row.get("subject") or "综合练习",
                    "knowledge_points": [item.strip() for item in points if item.strip()],
                    "weighted_correct": (
                        1.0
                        if row["correctness"] == "correct"
                        else 0.5 if row["correctness"] == "partial" else 0.0
                    ),
                    "is_correct": row["correctness"] == "correct",
                }
            )
        for row in self._exam_rows(
            """
            SELECT a.id AS attempt_id, a.question_id, a.is_correct, a.score,
                   a.source, a.created_at, q.question_text,
                   q.knowledge_points_json, q.difficulty
            FROM exam_attempt_events a
            JOIN exam_bank_questions q ON q.id = a.question_id
            WHERE a.owner_id = ? AND q.deleted_at IS NULL
            ORDER BY a.created_at, a.rowid
            """,
            (owner_id,),
        ):
            resolved = _safe_json(row.get("knowledge_points_json"), [])
            if isinstance(resolved, str):
                resolved = [resolved]
            attempts.append(
                {
                    **row,
                    "source_module": "exams",
                    "subject": "题库练习",
                    "knowledge_points": [
                        str(item).strip()
                        for item in resolved
                        if str(item).strip()
                    ],
                    "weighted_correct": 1.0 if row.get("is_correct") else 0.0,
                }
            )
        attempts.sort(key=lambda item: str(item.get("created_at") or ""))
        seen_questions: set[str] = set()
        seen_wrong: set[str] = set()
        for item in attempts:
            question_key = f"{item['source_module']}:{item['question_id']}"
            item["is_review"] = question_key in seen_questions
            item["is_repair"] = bool(item.get("is_correct")) and question_key in seen_wrong
            item["local_date"] = local_date(item.get("created_at"))
            if not item.get("is_correct"):
                seen_wrong.add(question_key)
            seen_questions.add(question_key)
        return attempts

    @staticmethod
    def _recent_capability_signal(
        attempts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        ordered = sorted(
            attempts,
            key=lambda item: str(item.get("created_at") or ""),
        )
        recent = ordered[-5:]
        previous = ordered[-10:-5]
        if len(recent) < 3 or len(previous) < 3:
            return {
                "signal": "insufficient",
                "label": "近期对比证据不足",
                "recent_sample_size": len(recent),
                "previous_sample_size": len(previous),
                "recent_correct_rate": None,
                "previous_correct_rate": None,
            }
        recent_rate = round(
            sum(item["weighted_correct"] for item in recent)
            / len(recent)
            * 100
        )
        previous_rate = round(
            sum(item["weighted_correct"] for item in previous)
            / len(previous)
            * 100
        )
        delta = recent_rate - previous_rate
        if delta <= -15:
            signal, label = "declining", "最近表现下降"
        elif delta >= 15:
            signal, label = "improving", "最近表现提升"
        else:
            signal, label = "stable", "近期表现稳定"
        return {
            "signal": signal,
            "label": label,
            "recent_sample_size": len(recent),
            "previous_sample_size": len(previous),
            "recent_correct_rate": recent_rate,
            "previous_correct_rate": previous_rate,
            "delta": delta,
        }

    @staticmethod
    def _capability_status(
        attempts: list[dict[str, Any]],
    ) -> tuple[str, str]:
        samples = len(attempts)
        if not samples:
            return "exposed", MASTERY_LABELS["exposed"]
        unique_questions = len(
            {
                (
                    item.get("source_module") or item.get("_source_module") or "",
                    item.get("question_id") or "",
                )
                for item in attempts
            }
        )
        correct_rate = sum(item["weighted_correct"] for item in attempts) / samples
        recent = GrowthService._recent_capability_signal(attempts)
        if recent["signal"] == "declining":
            return "review", MASTERY_LABELS["review"]
        if unique_questions >= 3 and correct_rate >= 0.85:
            return "mastered", MASTERY_LABELS["mastered"]
        if unique_questions >= 2 and correct_rate >= 0.7:
            return "initial", MASTERY_LABELS["initial"]
        if correct_rate < 0.6:
            return "review", MASTERY_LABELS["review"]
        return "learning", MASTERY_LABELS["learning"]

    def capability_trends(
        self,
        owner_id: str,
        *,
        range_key: str = "30",
        subject: str = "",
        point: str = "",
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        attempts = self._capability_attempts(owner_id)
        available: dict[tuple[str, str], dict[str, Any]] = {}
        for item in attempts:
            for name in item["knowledge_points"]:
                key = (item["subject"], name)
                entry = available.setdefault(
                    key,
                    {
                        "subject": item["subject"],
                        "knowledge_point": name,
                        "sample_size": 0,
                        "unique_question_count": 0,
                        "_questions": set(),
                        "last_evidence_at": item.get("created_at"),
                    },
                )
                entry["sample_size"] += 1
                entry["_questions"].add(
                    (item["source_module"], item["question_id"])
                )
                entry["unique_question_count"] = len(entry["_questions"])
                if str(item.get("created_at") or "") > str(
                    entry["last_evidence_at"] or ""
                ):
                    entry["last_evidence_at"] = item.get("created_at")
        available_points = sorted(
            [
                {
                    key: value
                    for key, value in item.items()
                    if key != "_questions"
                }
                for item in available.values()
            ],
            key=lambda item: (
                str(item["last_evidence_at"] or ""),
                item["sample_size"],
            ),
            reverse=True,
        )
        if not point and available_points:
            subject = available_points[0]["subject"]
            point = available_points[0]["knowledge_point"]
        if not point:
            return {
                "range": range_key,
                "available_points": [],
                "selected": None,
                "series": [],
                "summary": {
                    "sample_size": 0,
                    "correct_rate": 0,
                    "review_count": 0,
                    "mistake_fixes": 0,
                    "system_status": "exposed",
                    "system_status_label": MASTERY_LABELS["exposed"],
                },
                "sample_note": "还没有可用于能力趋势的真实作答证据。",
            }
        today = datetime.now(LOCAL_TZ).date()
        if range_key == "all":
            range_start = "0000-01-01"
        else:
            days = int(str(range_key).removesuffix("d"))
            range_start = (today - timedelta(days=max(1, days) - 1)).isoformat()
        filtered = [
            item
            for item in attempts
            if item["subject"] == subject
            and point in item["knowledge_points"]
            and item["local_date"] >= range_start
            and item["local_date"] <= today.isoformat()
        ]
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in filtered:
            grouped[item["local_date"]].append(item)
        series: list[dict[str, Any]] = []
        cumulative: list[dict[str, Any]] = []
        for day in sorted(grouped):
            daily = grouped[day]
            cumulative.extend(daily)
            status, status_label = self._capability_status(cumulative)
            evidence = []
            for item in daily:
                locator = self._source_locator(
                    owner_id,
                    item["source_module"],
                    item["attempt_id"],
                    "exercise_submitted",
                    {"question_id": item["question_id"]},
                )
                evidence.append(
                    {
                        "attempt_id": item["attempt_id"],
                        "question_id": item["question_id"],
                        "question_text": item.get("question_text") or "",
                        "correct": bool(item.get("is_correct")),
                        "score": float(item.get("score") or 0),
                        "difficulty": item.get("difficulty") or "",
                        "is_review": bool(item.get("is_review")),
                        "is_repair": bool(item.get("is_repair")),
                        "source_url": locator["url"],
                        "source_available": locator["available"],
                    }
                )
            series.append(
                {
                    "date": day,
                    "samples": len(daily),
                    "correct_rate": round(
                        sum(item["weighted_correct"] for item in daily)
                        / len(daily)
                        * 100
                    ),
                    "review_count": sum(
                        1 for item in daily if item.get("is_review")
                    ),
                    "mistake_fixes": sum(
                        1 for item in daily if item.get("is_repair")
                    ),
                    "cumulative_samples": len(cumulative),
                    "cumulative_correct_rate": round(
                        sum(item["weighted_correct"] for item in cumulative)
                        / len(cumulative)
                        * 100
                    ),
                    "system_status": status,
                    "system_status_label": status_label,
                    "evidence": evidence,
                }
            )
        status, status_label = self._capability_status(filtered)
        unique_question_count = len(
            {(item["source_module"], item["question_id"]) for item in filtered}
        )
        return {
            "range": range_key,
            "range_start": range_start,
            "range_end": today.isoformat(),
            "available_points": available_points,
            "selected": {"subject": subject, "knowledge_point": point},
            "series": series,
            "summary": {
                "sample_size": len(filtered),
                "unique_question_count": unique_question_count,
                "correct_rate": (
                    round(
                        sum(item["weighted_correct"] for item in filtered)
                        / len(filtered)
                        * 100
                    )
                    if filtered
                    else 0
                ),
                "review_count": sum(
                    1 for item in filtered if item.get("is_review")
                ),
                "mistake_fixes": sum(
                    1 for item in filtered if item.get("is_repair")
                ),
                "system_status": status,
                "system_status_label": status_label,
            },
            "sample_note": (
                "当前不同题目不足 3 道，趋势只描述已有证据，不给出掌握结论。"
                if unique_question_count < 3
                else "正确率是练习证据，不等同于完整知识掌握度。"
            ),
            "method_note": "复习次数按同一道题的非首次作答推导；错题修复按此前答错后再次答对推导。",
        }

    # Recommendations and learning actions ------------------------------
    @staticmethod
    def _recommendation_key(
        rule_type: str,
        subject: str,
        knowledge_point: str,
        goal_id: str = "",
    ) -> str:
        raw = "\x1f".join((rule_type, subject, knowledge_point, goal_id))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    @staticmethod
    def _moment(value: str) -> datetime | None:
        try:
            parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    def _point_practice_target(
        self,
        owner_id: str,
        attempts: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        ordered = sorted(
            attempts,
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )
        if not ordered:
            return None
        with_mistake = [item for item in ordered if not item.get("is_correct")]
        chosen = (with_mistake or ordered)[0]
        locator = self._source_locator(
            owner_id,
            chosen["source_module"],
            chosen["attempt_id"],
            "exercise_submitted",
            {"question_id": chosen["question_id"]},
        )
        if not locator.get("available"):
            return None
        return {
            "target_module": chosen["source_module"],
            "target_record_id": chosen["attempt_id"],
            "target_url": locator["url"],
            "evidence": [
                {
                    "attempt_id": item["attempt_id"],
                    "question_id": item["question_id"],
                    "occurred_at": item.get("created_at") or "",
                    "correct": bool(item.get("is_correct")),
                    "weighted_correct": item["weighted_correct"],
                    "source_module": item["source_module"],
                }
                for item in ordered[:5]
            ],
        }

    def _generate_recommendations(
        self,
        owner_id: str,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        today = datetime.now(LOCAL_TZ).date()
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for attempt in attempts:
            for point in attempt["knowledge_points"]:
                grouped[(attempt["subject"], point)].append(attempt)
        raw_goals = self.store.list_goals(owner_id)
        goal_payloads = {
            goal["id"]: (
                self._knowledge_goal_payload(owner_id, goal, attempts=attempts)
                if goal.get("goal_kind") in {"knowledge_process", "knowledge_ability"}
                else self.goal_payload(owner_id, goal)
            )
            for goal in raw_goals
        }
        active_goals_by_point: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for goal in goal_payloads.values():
            if goal.get("status") == "active" and goal.get("knowledge_point"):
                active_goals_by_point[
                    (goal.get("subject", ""), goal.get("knowledge_point", ""))
                ].append(goal)
        recommendations: list[dict[str, Any]] = []

        def create(
            rule_type: str,
            title: str,
            reason: str,
            evidence: dict[str, Any],
            *,
            subject: str = "",
            knowledge_point: str = "",
            goal_id: str = "",
            action_title: str,
            target: dict[str, Any],
            completion_condition: str,
            priority: float,
            action_type: str = "practice",
        ) -> None:
            evidence_text = str(evidence.get("summary") or "")
            dedupe_key = self._recommendation_key(
                rule_type,
                subject,
                knowledge_point,
                goal_id,
            )
            recommendations.append(
                {
                    "id": f"growth-rec-{dedupe_key[:16]}",
                    "dedupe_key": dedupe_key,
                    "rule_type": rule_type,
                    "subject": subject,
                    "knowledge_point": knowledge_point,
                    "goal_id": goal_id,
                    "title": title,
                    "reason": reason,
                    "evidence_summary": evidence_text,
                    "evidence": evidence,
                    "action_type": action_type,
                    "action_title": action_title,
                    "target_module": target["target_module"],
                    "target_record_id": target.get("target_record_id", ""),
                    "target_url": target["target_url"],
                    "completion_condition": completion_condition,
                    "priority_score": round(priority, 2),
                }
            )

        for (subject, point), point_attempts in grouped.items():
            samples = len(point_attempts)
            unique_questions = len(
                {
                    (item["source_module"], item["question_id"])
                    for item in point_attempts
                }
            )
            weighted = sum(item["weighted_correct"] for item in point_attempts)
            rate = round(weighted / samples * 100)
            target = self._point_practice_target(owner_id, point_attempts)
            if target is None:
                continue
            latest = max(
                (str(item.get("created_at") or "") for item in point_attempts),
                default="",
            )
            latest_day = date.fromisoformat(local_date(latest)) if latest else today
            days_since = max(0, (today - latest_day).days)
            active_goals = active_goals_by_point.get((subject, point), [])
            ability_goal = next(
                (
                    goal
                    for goal in active_goals
                    if goal.get("goal_kind") == "knowledge_ability"
                ),
                None,
            )
            threshold = (
                int(float(ability_goal.get("target_display") or 0))
                if ability_goal
                else 65
            )
            goal_boost = 24 if active_goals else 0
            shared_evidence = {
                "sample_size": samples,
                "unique_question_count": unique_questions,
                "correct_rate": rate,
                "threshold": threshold,
                "last_evidence_at": latest,
                "last_activity_days": days_since,
                "recent_attempts": target["evidence"],
                "summary": (
                    f"{samples} 次有效作答，加权正确率 {rate}%，"
                    f"{'距上次练习 ' + str(days_since) + ' 天' if days_since else '最近仍有练习'}。"
                ),
            }
            if unique_questions < 3:
                create(
                    "insufficient_samples",
                    f"先补足「{point}」的练习证据",
                    (
                        f"当前有 {samples} 次有效作答，但只覆盖 {unique_questions} 道不同题目；"
                        "系统需要至少 3 道不同题目的证据，不把重复作答当作独立掌握证据。"
                    ),
                    shared_evidence,
                    subject=subject,
                    knowledge_point=point,
                    goal_id=active_goals[0]["id"] if active_goals else "",
                    action_title=f"继续练习「{point}」",
                    target=target,
                    completion_condition="进入行动后，至少新增 1 次该知识点的真实有效作答。",
                    priority=52 + max(0, 3 - samples) * 6 + goal_boost,
                )
            minimum = (
                max(3, int(ability_goal.get("min_samples") or 3))
                if ability_goal
                else 3
            )
            if unique_questions >= minimum and rate < threshold:
                create(
                    "low_accuracy",
                    f"补强「{point}」",
                    (
                        f"最近已有 {samples} 次有效作答、{unique_questions} 道不同题目，"
                        f"加权正确率 {rate}%，"
                        f"低于当前{'目标阈值' if ability_goal else '关注阈值'} {threshold}%。"
                    ),
                    shared_evidence,
                    subject=subject,
                    knowledge_point=point,
                    goal_id=ability_goal["id"] if ability_goal else "",
                    action_title=f"查看错误并练习「{point}」",
                    target=target,
                    completion_condition="进入行动后，至少新增 1 次该知识点的真实有效作答。",
                    priority=88 + (threshold - rate) * 1.4 + min(samples, 10) * 2 + goal_boost,
                    action_type="review_practice",
                )
            if days_since >= 14:
                create(
                    "stale_point",
                    f"巩固「{point}」",
                    f"该知识点已有 {samples} 次作答证据，但已 {days_since} 天没有新的练习或复习记录。",
                    shared_evidence,
                    subject=subject,
                    knowledge_point=point,
                    goal_id=active_goals[0]["id"] if active_goals else "",
                    action_title=f"复习「{point}」",
                    target=target,
                    completion_condition="进入行动后，至少新增 1 次该知识点的真实有效作答。",
                    priority=58 + min(days_since, 60) * 0.7 + goal_boost,
                )
            if samples >= 6:
                recent = [
                    item
                    for item in point_attempts
                    if date.fromisoformat(item["local_date"])
                    >= today - timedelta(days=6)
                ]
                previous = [
                    item
                    for item in point_attempts
                    if today - timedelta(days=27)
                    <= date.fromisoformat(item["local_date"])
                    < today - timedelta(days=6)
                ]
                if len(recent) >= 3 and len(previous) >= 3:
                    recent_rate = round(
                        sum(item["weighted_correct"] for item in recent)
                        / len(recent)
                        * 100
                    )
                    previous_rate = round(
                        sum(item["weighted_correct"] for item in previous)
                        / len(previous)
                        * 100
                    )
                    if recent_rate <= previous_rate - 15:
                        create(
                            "declining_accuracy",
                            f"关注「{point}」的近期下滑",
                            (
                                f"近 7 天加权正确率 {recent_rate}%，"
                                f"较此前样本的 {previous_rate}% 下降明显；两组均有至少 3 次作答。"
                            ),
                            {
                                **shared_evidence,
                                "recent_sample_size": len(recent),
                                "recent_correct_rate": recent_rate,
                                "previous_sample_size": len(previous),
                                "previous_correct_rate": previous_rate,
                                "summary": (
                                    f"近期 {len(recent)} 次作答正确率 {recent_rate}%，"
                                    f"此前 {len(previous)} 次为 {previous_rate}%。"
                                ),
                            },
                            subject=subject,
                            knowledge_point=point,
                            goal_id=ability_goal["id"] if ability_goal else "",
                            action_title=f"回看「{point}」近期错误",
                            target=target,
                            completion_condition="进入行动后，至少新增 1 次该知识点的真实有效作答。",
                            priority=82 + (previous_rate - recent_rate) + goal_boost,
                            action_type="review_mistake",
                        )

        for goal in goal_payloads.values():
            if goal.get("status") not in {"active", "completed"}:
                continue
            payload_state = goal.get("progress_state") or ""
            if goal.get("status") == "completed":
                if goal.get("completed_at") and local_date(goal["completed_at"]) >= (
                    today - timedelta(days=30)
                ).isoformat():
                    create(
                        "goal_achieved",
                        f"目标已达成：{goal['title']}",
                        "目标已达到用户设置的真实证据标准，可以回顾成果并确认下一个目标。",
                        {
                            "goal_id": goal["id"],
                            "current_value": goal.get("current_value"),
                            "target_value": goal.get("target_display", goal.get("target_value")),
                            "completed_at": goal.get("completed_at"),
                            "summary": "目标状态已达到系统记录的标准。",
                        },
                        subject=goal.get("subject") or "",
                        knowledge_point=goal.get("knowledge_point") or "",
                        goal_id=goal["id"],
                        action_title="查看目标并规划下一步",
                        target={
                            "target_module": "growth",
                            "target_record_id": goal["id"],
                            "target_url": "#/growth",
                        },
                        completion_condition="这是回顾建议；系统不会因点击或自述自动判定新目标完成。",
                        priority=34,
                        action_type="goal_review",
                    )
                continue
            target = None
            point_attempts = grouped.get(
                (goal.get("subject", ""), goal.get("knowledge_point", "")),
                [],
            )
            if point_attempts:
                target = self._point_practice_target(owner_id, point_attempts)
            if target is None:
                target = {
                    "target_module": "growth",
                    "target_record_id": goal["id"],
                    "target_url": "#/growth",
                }
            latest_progress = max(
                (
                    str(item.get("created_at") or "")
                    for item in point_attempts
                ),
                default="",
            )
            latest_day = date.fromisoformat(local_date(latest_progress)) if latest_progress else None
            created_day = date.fromisoformat(local_date(goal.get("created_at")))
            stalled_days = (
                max(0, (today - latest_day).days)
                if latest_day
                else max(0, (today - created_day).days)
            )
            if stalled_days >= 14:
                create(
                    "goal_stalled",
                    f"推进长期未更新的目标「{goal['title']}」",
                    (
                        f"目标仍处于进行中，但真实进展已 {stalled_days} 天没有更新；"
                        "系统不会把时间流逝当作失败。"
                    ),
                    {
                        "goal_id": goal["id"],
                        "stalled_days": stalled_days,
                        "current_value": goal.get("current_value"),
                        "target_value": goal.get("target_display", goal.get("target_value")),
                        "summary": f"目标真实进展已有 {stalled_days} 天未更新。",
                    },
                    subject=goal.get("subject") or "",
                    knowledge_point=goal.get("knowledge_point") or "",
                    goal_id=goal["id"],
                    action_title=(
                        f"继续练习「{goal['knowledge_point']}」"
                        if goal.get("knowledge_point")
                        else "查看目标并安排下一步"
                    ),
                    target=target,
                    completion_condition=(
                        "进入行动后，至少新增 1 次该知识点的真实有效作答。"
                        if goal.get("knowledge_point")
                        else "由用户确认下一步；点击本身不改变目标阈值。"
                    ),
                    priority=76 + min(stalled_days, 60) * 0.5,
                )
            if payload_state == "capability_standard_met":
                continue
            if payload_state == "insufficient_evidence":
                continue
            current = float(goal.get("current_value") or 0)
            target_value = float(goal.get("target_display") or goal.get("target_value") or 0)
            days_left = max(
                0,
                (
                    date.fromisoformat(goal["range_end"]) - today
                ).days,
            )
            if (
                goal.get("status") == "active"
                and current < target_value
                and days_left <= 3
            ):
                create(
                    "goal_due_soon",
                    f"目标即将到期：{goal['title']}",
                    (
                        f"目标还剩 {days_left} 天，当前真实进度为 "
                        f"{current:g} / {target_value:g}。"
                    ),
                    {
                        "goal_id": goal["id"],
                        "days_left": days_left,
                        "current_value": current,
                        "target_value": target_value,
                        "summary": f"目标将在 {days_left} 天后结束。",
                    },
                    subject=goal.get("subject") or "",
                    knowledge_point=goal.get("knowledge_point") or "",
                    goal_id=goal["id"],
                    action_title="查看目标并完成下一步",
                    target=target,
                    completion_condition=(
                        "进入行动后，由目标关联的真实学习证据自动更新进度；"
                        "点击或自述不会直接判定目标完成。"
                    ),
                    priority=84 - days_left * 3,
                    action_type="goal_review",
                )
            near = (
                goal.get("goal_kind") == "knowledge_ability"
                and bool(goal.get("criteria", {}).get("sample_sufficient"))
                and current < target_value
                and target_value - current <= 10
            ) or (
                goal.get("goal_kind") != "knowledge_ability"
                and current < target_value
                and target_value - current <= 1
            )
            if near:
                create(
                    "goal_near_completion",
                    f"接近目标：{goal['title']}",
                    "当前结果接近用户设定的标准，继续积累真实过程证据即可完成。",
                    {
                        "goal_id": goal["id"],
                        "current_value": current,
                        "target_value": target_value,
                        "summary": f"当前 {current:g}，目标 {target_value:g}。",
                    },
                    subject=goal.get("subject") or "",
                    knowledge_point=goal.get("knowledge_point") or "",
                    goal_id=goal["id"],
                    action_title="继续完成最后一组真实练习",
                    target=target,
                    completion_condition="进入行动后，至少新增 1 次与目标相关的真实学习记录。",
                    priority=68 + max(0, 10 - (target_value - current)),
                )

        week_start = today - timedelta(days=6)
        active_days = {
            event["local_date"]
            for event in self.store.events_between(
                owner_id,
                week_start.isoformat(),
                today.isoformat(),
            )
        }
        if len(active_days) >= 3:
            create(
                "maintain_rhythm",
                "保持现在的学习节奏",
                f"近 7 天已有 {len(active_days)} 个活跃学习日，当前节奏值得继续保持。",
                {
                    "active_days": len(active_days),
                    "period": f"{week_start.isoformat()} 至 {today.isoformat()}",
                    "summary": f"近 7 天有 {len(active_days)} 个真实有效学习日。",
                },
                action_title="查看本周记录并规划下一步",
                target={
                    "target_module": "growth",
                    "target_record_id": "",
                    "target_url": "#/growth",
                },
                completion_condition="继续保持建议不自动计为完成；用户可单独记录自述结果。",
                priority=30 + min(len(active_days), 7),
                action_type="maintain",
            )
        recommendations.sort(
            key=lambda item: (
                -float(item["priority_score"]),
                item["rule_type"],
                item["knowledge_point"],
            )
        )
        return recommendations

    def _action_baseline(
        self,
        attempts: list[dict[str, Any]],
        subject: str,
        knowledge_point: str,
    ) -> list[str]:
        return [
            f"{item['source_module']}:{item['attempt_id']}"
            for item in attempts
            if item["subject"] == subject
            and knowledge_point in item["knowledge_points"]
        ]

    def _evaluate_learning_actions(
        self,
        owner_id: str,
        *,
        attempts: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        actions = self.store.list_learning_actions(
            owner_id,
            statuses={"in_progress"},
            limit=500,
        )
        if not actions:
            return []
        rows = attempts if attempts is not None else self._capability_attempts(owner_id)
        completed: list[dict[str, Any]] = []
        for action in actions:
            if not action.get("knowledge_point"):
                continue
            baseline = set(action.get("baseline_evidence") or [])
            evidence = [
                item
                for item in rows
                if item["subject"] == action.get("subject")
                and action["knowledge_point"] in item["knowledge_points"]
                and f"{item['source_module']}:{item['attempt_id']}" not in baseline
            ]
            if not evidence:
                continue
            latest = evidence[-1]
            locator = self._source_locator(
                owner_id,
                latest["source_module"],
                latest["attempt_id"],
                "exercise_submitted",
                {"question_id": latest["question_id"]},
            )
            completion_evidence = {
                "evidence_count": len(evidence),
                "latest_attempt": {
                    "attempt_id": latest["attempt_id"],
                    "question_id": latest["question_id"],
                    "occurred_at": latest.get("created_at") or "",
                    "correct": bool(latest.get("is_correct")),
                    "source_module": latest["source_module"],
                },
                "source_url": locator["url"],
                "source_available": locator["available"],
            }
            updated = self.store.update_learning_action(
                owner_id,
                action["id"],
                status="completed",
                completion_source="learning_evidence",
                completion_evidence=completion_evidence,
            )
            self.store.update_recommendation_state(
                owner_id,
                action["recommendation_id"],
                "completed",
            )
            if updated:
                completed.append(updated)
        return completed

    def _recommendation_page(
        self,
        owner_id: str,
        attempts: list[dict[str, Any]],
        *,
        limit: int = 3,
        offset: int = 0,
        include_dismissed: bool = False,
        include_obsolete: bool = False,
    ) -> dict[str, Any]:
        suggestions = self._generate_recommendations(owner_id, attempts)
        self.store.upsert_recommendations(owner_id, suggestions)
        wanted = None if include_dismissed else {
            "new",
            "viewed",
            "accepted",
            "deferred",
        }
        page = self.store.list_recommendations(
            owner_id,
            statuses=wanted,
            dedupe_keys=(
                None
                if include_obsolete
                else {item["dedupe_key"] for item in suggestions}
            ),
            limit=limit,
            offset=offset,
        )
        for item in page["items"]:
            item["action"] = self.store.get_action_by_recommendation(
                owner_id,
                item["id"],
            )
        return {
            **page,
            "top_actions": sum(item["status"] == "accepted" for item in page["items"]),
            "rules": [
                {"key": "low_accuracy", "label": "有效样本足够但正确率低于阈值"},
                {"key": "insufficient_samples", "label": "样本不足，不能判断掌握"},
                {"key": "declining_accuracy", "label": "近期表现明显下降"},
                {"key": "stale_point", "label": "长期没有复习"},
                {"key": "goal_stalled", "label": "目标长期无真实进展"},
                {"key": "goal_due_soon", "label": "目标即将到期"},
                {"key": "goal_near_completion", "label": "接近目标标准"},
                {"key": "goal_achieved", "label": "目标已达成"},
                {"key": "maintain_rhythm", "label": "值得保持的学习行为"},
            ],
        }

    def recommendations(
        self,
        owner_id: str,
        *,
        limit: int = 3,
        offset: int = 0,
        include_dismissed: bool = False,
        include_obsolete: bool = False,
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        attempts = self._capability_attempts(owner_id)
        self._evaluate_learning_actions(owner_id, attempts=attempts)
        return self._recommendation_page(
            owner_id,
            attempts,
            limit=limit,
            offset=offset,
            include_dismissed=include_dismissed,
            include_obsolete=include_obsolete,
        )

    def update_recommendation(
        self,
        owner_id: str,
        recommendation_id: str,
        status: str,
    ) -> dict[str, Any]:
        recommendation = self.store.get_recommendation(
            owner_id,
            recommendation_id,
        )
        if recommendation is None:
            raise LookupError("学习建议不存在")
        if status not in {"viewed", "deferred", "ignored"}:
            raise ValueError("该建议状态只能由用户操作或真实学习证据产生")
        updated = self.store.update_recommendation_state(
            owner_id,
            recommendation_id,
            status,
        )
        return updated or recommendation

    def accept_recommendation(
        self,
        owner_id: str,
        recommendation_id: str,
    ) -> dict[str, Any]:
        recommendation = self.store.get_recommendation(
            owner_id,
            recommendation_id,
        )
        if recommendation is None:
            raise LookupError("学习建议不存在")
        if recommendation["status"] == "ignored":
            raise ValueError("已忽略的建议不能直接开始行动")
        existing = self.store.get_action_by_recommendation(
            owner_id,
            recommendation_id,
        )
        if existing is not None:
            if recommendation["status"] in {"new", "viewed", "deferred"}:
                self.store.update_recommendation_state(
                    owner_id,
                    recommendation_id,
                    "accepted",
                )
            return {
                **existing,
                "recommendation_status": "accepted",
            }
        attempts = self._capability_attempts(owner_id)
        baseline = self._action_baseline(
            attempts,
            recommendation.get("subject") or "",
            recommendation.get("knowledge_point") or "",
        )
        action = self.store.create_learning_action(
            owner_id,
            recommendation,
            baseline_evidence=baseline,
        )
        self.store.update_recommendation_state(
            owner_id,
            recommendation_id,
            "accepted",
        )
        return action

    def actions(
        self,
        owner_id: str,
        *,
        include_completed: bool = True,
        limit: int = 100,
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        attempts = self._capability_attempts(owner_id)
        self._evaluate_learning_actions(owner_id, attempts=attempts)
        statuses = None if include_completed else {"in_progress"}
        items = self.store.list_learning_actions(
            owner_id,
            statuses=statuses,
            limit=limit,
        )
        goals = {
            goal["id"]: goal
            for goal in self.store.list_goals(owner_id)
        }
        for item in items:
            item["goal"] = goals.get(item.get("goal_id") or "")
            item["recommendation"] = self.store.get_recommendation(
                owner_id,
                item["recommendation_id"],
            )
        return {
            "items": items,
            "total": len(items),
            "in_progress": sum(item["status"] == "in_progress" for item in items),
            "completed": sum(item["status"] == "completed" for item in items),
            "completion_rule": (
                "只有行动开始后新增对应知识点的真实作答，才会自动完成；"
                "打开页面、点击按钮或自述完成不会生成系统能力证据。"
            ),
        }

    def self_report_action(
        self,
        owner_id: str,
        action_id: str,
        note: str,
    ) -> dict[str, Any]:
        action = self.store.get_learning_action(owner_id, action_id)
        if action is None:
            raise LookupError("学习行动不存在")
        if action["status"] == "completed":
            raise ValueError("该行动已有真实系统证据，无需再补自述")
        updated = self.store.update_learning_action(
            owner_id,
            action_id,
            status="self_reported",
            completion_source="user_statement",
            completion_evidence={
                "note": note.strip()[:1000],
                "evidence_kind": "user_statement",
                "capability_effect": "none",
            },
        )
        return updated or action

    def save_self_assessment(
        self,
        owner_id: str,
        *,
        subject: str,
        knowledge_point: str,
        assessment: str,
        note: str,
    ) -> dict[str, Any]:
        if assessment not in SELF_ASSESSMENT_LABELS:
            raise ValueError("不支持的自评状态")
        capabilities = self.capabilities(owner_id, refresh=False)
        exists = any(
            item["subject"] == subject
            and item["knowledge_point"] == knowledge_point
            for item in capabilities["available_points"]
        )
        if not exists:
            raise ValueError("知识点不存在或不属于当前用户")
        item = self.store.create_self_assessment(
            owner_id,
            subject=subject,
            knowledge_point=knowledge_point,
            assessment=assessment,
            note=note,
        )
        return {
            **item,
            "label": SELF_ASSESSMENT_LABELS[assessment],
            "history": self.store.list_self_assessments(
                owner_id,
                subject=subject,
                knowledge_point=knowledge_point,
                limit=50,
            ),
        }

    def self_assessments(
        self,
        owner_id: str,
        *,
        subject: str = "",
        knowledge_point: str = "",
    ) -> dict[str, Any]:
        items = self.store.list_self_assessments(
            owner_id,
            subject=subject,
            knowledge_point=knowledge_point,
            limit=100,
        )
        return {
            "items": [
                {
                    **item,
                    "label": SELF_ASSESSMENT_LABELS.get(
                        item["assessment"], item["assessment"]
                    ),
                }
                for item in items
            ],
            "labels": SELF_ASSESSMENT_LABELS,
        }

    # Achievements -------------------------------------------------------
    def _evaluate_achievements(self, owner_id: str) -> list[dict[str, Any]]:
        metrics = self.metrics(owner_id)
        unlocked = {item["achievement_key"] for item in self.store.user_achievements(owner_id)}
        new_items: list[dict[str, Any]] = []
        for definition in self.store.achievement_definitions():
            key = definition["achievement_key"]
            if key in unlocked:
                continue
            value = int(metrics.get(definition["metric"]) or 0)
            if value < int(definition["target_value"]):
                continue
            reward = int(definition["xp_reward"] or 0)
            unlocked_item = self.store.unlock_achievement(
                owner_id,
                achievement_key=key,
                reason=(
                    f"{definition['name']}：当前 {value} {definition['unit']}，"
                    f"达到 {definition['target_value']} {definition['unit']}。"
                ),
                source_event_id=None,
                xp_awarded=reward,
            )
            if unlocked_item is None:
                continue
            if reward:
                self.store.award_xp(
                    owner_id,
                    amount=reward,
                    transaction_type="award",
                    source_key=f"achievement:{key}",
                    rule_key="achievement_unlocked",
                    event_id=None,
                    reason=f"解锁成就：{definition['name']}",
                )
            new_items.append(
                {
                    **unlocked_item,
                    "name": definition["name"],
                    "description": definition["description"],
                    "xp_reward": reward,
                }
            )
        return new_items

    def achievements(self, owner_id: str) -> dict[str, Any]:
        refresh = self.refresh(owner_id)
        metrics = self.metrics(owner_id)
        unlocked = {
            item["achievement_key"]: item
            for item in self.store.user_achievements(owner_id)
        }
        catalog = []
        for definition in self.store.achievement_definitions():
            value = int(metrics.get(definition["metric"]) or 0)
            target = max(1, int(definition["target_value"]))
            user_item = unlocked.get(definition["achievement_key"])
            catalog.append(
                {
                    **definition,
                    "value": min(value, target),
                    "raw_value": value,
                    "progress": min(100, round(value / target * 100)),
                    "unlocked": user_item is not None,
                    "unlocked_at": user_item["unlocked_at"] if user_item else None,
                    "unlock_reason": user_item["reason"] if user_item else "",
                }
            )
        xp = self.store.xp_balance(owner_id)
        return {
            "level": self.level(xp),
            "xp_balance": xp,
            "xp_transactions": self.store.list_xp_transactions(owner_id, 30),
            "items": catalog,
            "unlocked_count": len(unlocked),
            "new_unlocks": refresh["new_unlocks"],
            "rules": {
                "task_completed": 10,
                "exercise_submitted": 3,
                "mistake_reviewed": 5,
                "note_created": 5,
                "focus_session_completed": 5,
                "analysis_completed": 10,
                "resource_read": 5,
                "goal_completed": 15,
            },
            "anti_farming_note": "XP 由后端按来源唯一键发放；重复刷新、重复作答同一题、来源删除或重试不会重复增加。",
        }

    # Goals --------------------------------------------------------------
    @staticmethod
    def _goal_dates(
        period: str,
        range_start: str | None,
        range_end: str | None,
    ) -> tuple[date, date]:
        today = datetime.now(LOCAL_TZ).date()
        if period == "daily":
            return today, today
        if period == "weekly":
            start = today - timedelta(days=today.weekday())
            return start, start + timedelta(days=6)
        if period == "monthly":
            start = today.replace(day=1)
            next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            return start, next_month - timedelta(days=1)
        if period == "custom":
            if not range_start or not range_end:
                raise ValueError("自定义目标必须设置日期范围")
            start = date.fromisoformat(range_start)
            end = date.fromisoformat(range_end)
            if end < start:
                raise ValueError("目标结束日期不能早于开始日期")
            return start, end
        raise ValueError("不支持的目标周期")

    def _knowledge_goal_stats(
        self,
        owner_id: str,
        goal: dict[str, Any],
        *,
        attempts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        rows = attempts if attempts is not None else self._capability_attempts(owner_id)
        subject = str(goal.get("subject") or "")
        point = str(goal.get("knowledge_point") or "")
        relevant = [
            item
            for item in rows
            if item["subject"] == subject
            and point in item["knowledge_points"]
            and goal["range_start"] <= item["local_date"] <= goal["range_end"]
        ]
        sample_size = len(relevant)
        unique_question_count = len(
            {(item["source_module"], item["question_id"]) for item in relevant}
        )
        correct_rate = (
            round(
                sum(item["weighted_correct"] for item in relevant)
                / sample_size
                * 100
            )
            if sample_size
            else 0
        )
        return {
            "sample_size": sample_size,
            "unique_question_count": unique_question_count,
            "correct_rate": correct_rate,
            "practice_count": sample_size,
            "review_count": sum(
                1 for item in relevant if item.get("is_review")
            ),
            "mistake_fixes": sum(
                1 for item in relevant if item.get("is_repair")
            ),
            "evidence": relevant[-20:],
        }

    def _goal_value(
        self,
        owner_id: str,
        metric: str,
        start: str,
        end: str,
    ) -> int:
        events = self.store.events_between(owner_id, start, end)
        return int(self._metric_from_events(events).get(metric) or 0)

    def goal_payload(self, owner_id: str, goal: dict[str, Any]) -> dict[str, Any]:
        if goal.get("goal_kind") in {"knowledge_process", "knowledge_ability"}:
            return self._knowledge_goal_payload(owner_id, goal)
        value = self._goal_value(
            owner_id,
            goal["metric"],
            goal["range_start"],
            goal["range_end"],
        )
        target = max(1, int(goal["target_value"]))
        end = date.fromisoformat(goal["range_end"])
        remaining_days = max(0, (end - datetime.now(LOCAL_TZ).date()).days)
        label, unit = GOAL_METRICS.get(goal["metric"], (goal["metric"], ""))
        return {
            **goal,
            "metric_label": label,
            "unit": unit,
            "current_value": value,
            "target_display": target,
            "progress": min(100, round(value / target * 100)),
            "remaining": max(0, target - value),
            "remaining_days": remaining_days,
            "execution_state": (
                "cancelled"
                if goal["status"] == "archived"
                else "paused"
                if goal["status"] == "paused"
                else "completed"
                if goal["status"] == "completed"
                else "not_started"
                if value == 0
                else "in_progress"
            ),
            "execution_label": {
                "archived": "已取消",
                "paused": "已暂停",
                "completed": "已达标",
            }.get(goal["status"], "未开始" if value == 0 else "进行中"),
        }

    def _knowledge_goal_payload(
        self,
        owner_id: str,
        goal: dict[str, Any],
        *,
        attempts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        stats = self._knowledge_goal_stats(owner_id, goal, attempts=attempts)
        kind = goal["goal_kind"]
        target = float(
            goal.get("capability_target")
            if kind == "knowledge_ability"
            else goal.get("target_value")
        )
        target = max(1.0, target)
        min_samples = max(0, int(goal.get("min_samples") or 0))
        if kind == "knowledge_ability":
            value = float(stats["correct_rate"])
            sample_sufficient = stats["unique_question_count"] >= min_samples
            completion_met = sample_sufficient and value >= target
            if goal["status"] == "completed":
                progress_state = "completed"
                progress_label = "已达到建议能力标准"
            elif not sample_sufficient:
                progress_state = "insufficient_evidence"
                progress_label = "尚缺乏足够证据"
            elif completion_met:
                progress_state = "capability_standard_met"
                progress_label = "已达到建议能力标准"
            else:
                progress_state = "process_requirement_met"
                progress_label = "已达到过程要求"
            unit = "%"
            metric_label = "知识点加权正确率"
            target_value = target
        else:
            key = {
                "knowledge_practice_count": "practice_count",
                "knowledge_review_count": "review_count",
                "knowledge_mistake_fixes": "mistake_fixes",
            }.get(goal["metric"], "practice_count")
            value = float(stats[key])
            completion_met = value >= target
            progress_state = "completed" if goal["status"] == "completed" else (
                "process_requirement_met" if completion_met else "in_progress"
            )
            progress_label = {
                "completed": "目标已完成",
                "process_requirement_met": "已达到过程要求",
                "in_progress": "正在进行",
            }[progress_state]
            label, unit = GOAL_METRICS[goal["metric"]]
            metric_label = label
            target_value = target
        end = date.fromisoformat(goal["range_end"])
        remaining_days = max(0, (end - datetime.now(LOCAL_TZ).date()).days)
        if goal["status"] == "archived":
            execution_state = "cancelled"
            execution_label = "已取消"
        elif goal["status"] == "paused":
            execution_state = "paused"
            execution_label = "已暂停"
        elif goal["status"] == "completed":
            execution_state = (
                "capability_met"
                if kind == "knowledge_ability"
                else "process_met"
            )
            execution_label = (
                "能力标准达标"
                if kind == "knowledge_ability"
                else "过程达标"
            )
        elif stats["sample_size"] == 0:
            execution_state = "not_started"
            execution_label = "未开始"
        elif kind == "knowledge_ability" and not sample_sufficient:
            execution_state = "insufficient_evidence"
            execution_label = "证据不足"
        elif completion_met:
            execution_state = (
                "capability_met"
                if kind == "knowledge_ability"
                else "process_met"
            )
            execution_label = "能力标准达标" if kind == "knowledge_ability" else "过程达标"
        else:
            execution_state = "in_progress"
            execution_label = "进行中"
        return {
            **goal,
            "metric_label": metric_label,
            "unit": unit,
            "current_value": round(value, 1) if unit == "%" else int(value),
            "target_display": round(target_value, 1) if unit == "%" else int(target_value),
            "progress": min(100, round(value / target_value * 100)) if target_value else 0,
            "remaining": max(0, round(target_value - value, 1)) if unit == "%" else max(0, int(target_value - value)),
            "remaining_days": remaining_days,
            "progress_state": progress_state,
            "progress_label": progress_label,
            "completion_met": completion_met,
            "execution_state": execution_state,
            "execution_label": execution_label,
            "sample_size": stats["sample_size"],
            "unique_question_count": stats["unique_question_count"],
            "min_samples": min_samples,
            "correct_rate": stats["correct_rate"],
            "review_count": stats["review_count"],
            "mistake_fixes": stats["mistake_fixes"],
            "criteria": {
                "target": target_value,
                "unit": unit,
                "minimum_samples": min_samples,
                "sample_sufficient": stats["unique_question_count"] >= min_samples,
            },
        }

    def goals(self, owner_id: str) -> dict[str, Any]:
        self.refresh(owner_id)
        raw_goals = self.store.list_goals(owner_id)
        attempts = (
            self._capability_attempts(owner_id)
            if any(
                goal.get("goal_kind") in {"knowledge_process", "knowledge_ability"}
                for goal in raw_goals
            )
            else None
        )
        items = [
            self._knowledge_goal_payload(owner_id, goal, attempts=attempts)
            if goal.get("goal_kind") in {"knowledge_process", "knowledge_ability"}
            else self.goal_payload(owner_id, goal)
            for goal in raw_goals
        ]
        metrics = self.metrics(owner_id)
        suggestions = []
        if metrics["mistakes_fixed"]:
            suggestions.append(
                {
                    "title": "继续修复历史错题",
                    "metric": "mistakes_fixed",
                    "target_value": max(2, min(10, metrics["mistakes_fixed"] + 2)),
                    "reason": f"你已有 {metrics['mistakes_fixed']} 道错题修复记录，可在此基础上继续巩固。",
                }
            )
        if metrics["reading_documents"]:
            suggestions.append(
                {
                    "title": "保持资料输入",
                    "metric": "resources_read",
                    "target_value": max(2, min(10, metrics["reading_documents"] + 1)),
                    "reason": f"你已阅读 {metrics['reading_documents']} 份资料，建议设置一个可完成的本周目标。",
                }
            )
        if not suggestions:
            suggestions.append(
                {
                    "title": "完成第一项学习任务",
                    "metric": "tasks_completed",
                    "target_value": 1,
                    "reason": "先建立一条真实任务完成记录，再根据近期节奏逐步提高目标。",
                }
            )
        return {
            "items": items,
            "active_count": sum(item["status"] == "active" for item in items),
            "metric_options": [
                {"key": key, "label": label, "unit": unit}
                for key, (label, unit) in GOAL_METRICS.items()
            ],
            "knowledge_points": self.capabilities(owner_id, refresh=False)[
                "available_points"
            ],
            "suggestions": suggestions[:2],
        }

    def create_goal(self, owner_id: str, values: dict[str, Any]) -> dict[str, Any]:
        if values["metric"] not in GOAL_METRICS:
            raise ValueError("不支持的目标类型")
        goal_kind = values.get("goal_kind") or "metric"
        if goal_kind in {"knowledge_process", "knowledge_ability"}:
            point = str(values.get("knowledge_point") or "").strip()
            subject = str(values.get("subject") or "").strip()
            if not point or not subject:
                raise ValueError("知识点目标必须选择领域和知识点")
            capabilities = self.capabilities(owner_id, refresh=False)
            if not any(
                item["subject"] == subject
                and item["knowledge_point"] == point
                for item in capabilities["available_points"]
            ):
                raise ValueError("所选知识点没有当前用户的真实作答证据")
            if goal_kind == "knowledge_ability":
                if values["metric"] != "knowledge_accuracy":
                    raise ValueError("能力目标必须使用知识点加权正确率")
                values["capability_target"] = (
                    values.get("capability_target")
                    or values.get("target_value")
                )
                values["min_samples"] = max(
                    3, int(values.get("min_samples") or 0)
                )
            elif values["metric"] == "knowledge_accuracy":
                raise ValueError("正确率目标必须使用能力目标类型")
            values["goal_kind"] = goal_kind
            values["subject"] = subject
            values["knowledge_point"] = point
        period = values["period_type"]
        start, end = self._goal_dates(
            period,
            values.get("range_start"),
            values.get("range_end"),
        )
        goal = self.store.create_goal(
            owner_id,
            {
                **values,
                "range_start": start.isoformat(),
                "range_end": end.isoformat(),
            },
        )
        payload = self.goal_payload(owner_id, goal)
        self.store.record_goal_history(
            owner_id,
            goal["id"],
            "created",
            detail={"title": goal["title"]},
            snapshot=self._goal_history_snapshot(payload),
        )
        return payload

    def update_goal(self, owner_id: str, goal_id: str, values: dict[str, Any]) -> dict[str, Any]:
        goal = self.store.get_goal(goal_id, owner_id)
        if goal is None:
            raise LookupError("目标不存在")
        allowed = {
            "title",
            "metric",
            "goal_kind",
            "subject",
            "knowledge_point",
            "period_type",
            "range_start",
            "range_end",
            "target_value",
            "min_samples",
            "capability_target",
            "status",
        }
        clean = {key: value for key, value in values.items() if key in allowed}
        if clean.get("status") not in {None, "active", "paused", "archived"}:
            raise ValueError("目标状态无效")
        old_status = goal.get("status")
        new_status = clean.get("status")
        if old_status == "completed" and new_status and new_status != "completed":
            raise ValueError("已达标目标不能重新暂停或取消")
        if old_status == "archived" and new_status == "active":
            raise ValueError("已取消目标不能恢复，请创建新的阶段目标")
        if new_status == "paused" and old_status not in {"active", "paused"}:
            raise ValueError("只有进行中的目标可以暂停")
        if new_status == "active" and old_status not in {"active", "paused"}:
            raise ValueError("只有已暂停目标可以恢复")
        merged = {**goal, **clean}
        if merged.get("goal_kind") in {"knowledge_process", "knowledge_ability"}:
            capabilities = self.capabilities(owner_id, refresh=False)
            if not any(
                item["subject"] == merged.get("subject")
                and item["knowledge_point"] == merged.get("knowledge_point")
                for item in capabilities["available_points"]
            ):
                raise ValueError("所选知识点没有当前用户的真实作答证据")
        if "period_type" in clean:
            start, end = self._goal_dates(
                clean["period_type"],
                clean.get("range_start", goal["range_start"]),
                clean.get("range_end", goal["range_end"]),
            )
            clean["range_start"] = start.isoformat()
            clean["range_end"] = end.isoformat()
        if merged.get("goal_kind") == "knowledge_ability":
            clean["capability_target"] = (
                clean.get("capability_target", goal.get("capability_target"))
                or clean.get("target_value", goal.get("target_value"))
            )
            clean["min_samples"] = max(
                3,
                int(clean.get("min_samples", goal.get("min_samples") or 0)),
            )
        updated = self.store.update_goal(goal_id, owner_id, clean)
        payload = self.goal_payload(owner_id, updated or goal)
        changed = {
            key: {"before": goal.get(key), "after": merged.get(key)}
            for key in clean
            if key != "status" and goal.get(key) != merged.get(key)
        }
        if new_status and new_status != old_status:
            event_type = {
                "paused": "paused",
                "active": "resumed",
                "archived": "cancelled",
            }.get(new_status, "modified")
            self.store.record_goal_history(
                owner_id,
                goal_id,
                event_type,
                detail={
                    "from": old_status,
                    "to": new_status,
                    "fields": changed,
                },
                snapshot=self._goal_history_snapshot(payload),
            )
        elif changed:
            self.store.record_goal_history(
                owner_id,
                goal_id,
                "modified",
                detail={"fields": changed},
                snapshot=self._goal_history_snapshot(payload),
            )
        return payload

    def delete_goal(self, owner_id: str, goal_id: str) -> bool:
        return self.store.delete_goal(goal_id, owner_id)

    def goal_history(
        self,
        owner_id: str,
        goal_id: str,
    ) -> dict[str, Any]:
        if self.store.get_goal(goal_id, owner_id) is None:
            raise LookupError("目标不存在")
        return {
            "goal_id": goal_id,
            "items": self.store.list_goal_history(owner_id, goal_id),
        }

    @staticmethod
    def _goal_history_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": payload.get("status"),
            "execution_state": payload.get("execution_state"),
            "current_value": payload.get("current_value"),
            "target_value": payload.get("target_display", payload.get("target_value")),
            "sample_size": payload.get("sample_size", 0),
            "correct_rate": payload.get("correct_rate", 0),
            "range_start": payload.get("range_start"),
            "range_end": payload.get("range_end"),
        }

    def _evaluate_goals(self, owner_id: str) -> None:
        raw_goals = self.store.list_goals(owner_id)
        attempts = (
            self._capability_attempts(owner_id)
            if any(
                goal.get("goal_kind") in {"knowledge_process", "knowledge_ability"}
                for goal in raw_goals
            )
            else None
        )
        for goal in raw_goals:
            if goal["status"] not in {"active", "paused"}:
                continue
            completion_met = False
            if goal.get("goal_kind") in {"knowledge_process", "knowledge_ability"}:
                payload = self._knowledge_goal_payload(
                    owner_id, goal, attempts=attempts
                )
                completion_met = bool(payload["completion_met"])
            else:
                value = self._goal_value(
                    owner_id,
                    goal["metric"],
                    goal["range_start"],
                    goal["range_end"],
                )
                completion_met = value >= int(goal["target_value"])
                payload = self.goal_payload(owner_id, goal)
            snapshot = self._goal_history_snapshot(payload)
            previous = self.store.latest_goal_history(
                owner_id,
                goal["id"],
                event_type="progress_changed",
            )
            if not previous or previous.get("snapshot") != snapshot:
                self.store.record_goal_history(
                    owner_id,
                    goal["id"],
                    "progress_changed",
                    snapshot=snapshot,
                )
            if goal["status"] == "paused":
                continue
            if not completion_met:
                continue
            reward = int(goal.get("reward_xp") or 15)
            self.store.award_xp(
                owner_id,
                amount=reward,
                transaction_type="award",
                source_key=f"goal:{goal['id']}:completed",
                rule_key="goal_completed",
                event_id=None,
                reason=f"完成成长目标：{goal['title']}",
            )
            self.store.update_goal(
                goal["id"],
                owner_id,
                {"status": "completed", "completed_at": utc_now()},
            )
            completed_goal = self.store.get_goal(goal["id"], owner_id)
            if completed_goal:
                completed_payload = self.goal_payload(owner_id, completed_goal)
                self.store.record_goal_history(
                    owner_id,
                    goal["id"],
                    "completed",
                    detail={
                        "reward_xp": reward,
                        "execution_state": completed_payload.get("execution_state"),
                    },
                    snapshot=self._goal_history_snapshot(completed_payload),
                )

    # Portfolio ----------------------------------------------------------
    def _portfolio_candidates(self, owner_id: str) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for note in self._library_rows(
            """
            SELECT a.id, a.document_id, a.page, a.note, a.quote, a.created_at,
                   d.filename
            FROM library_annotations a
            JOIN library_documents d ON d.id = a.document_id
            WHERE a.owner_id = ?
            ORDER BY a.created_at DESC
            """,
            (owner_id,),
        ):
            candidates.append(
                {
                    "source_module": "library",
                    "source_record_id": note["id"],
                    "source_type": "note",
                    "source_title": f"{note['filename']} · 第 {note.get('page') or 1} 页笔记",
                    "description": str(note.get("note") or note.get("quote") or "")[:500],
                    "created_at": note["created_at"],
                    "original_url": "#/knowledge",
                }
            )
        for material in self._learning_rows(
            """
            SELECT m.id, m.title, m.content, m.created_at, c.name AS course_name
            FROM learning_course_materials m
            LEFT JOIN learning_courses c
              ON c.id = m.course_id AND c.owner_id = m.owner_id
            WHERE m.owner_id = ?
            ORDER BY m.created_at DESC
            """,
            (owner_id,),
        ):
            candidates.append(
                {
                    "source_module": "learning_course_materials",
                    "source_record_id": material["id"],
                    "source_type": "course_note",
                    "source_title": f"{material.get('course_name') or '课程'} · {material['title']}",
                    "description": str(material.get("content") or "")[:500],
                    "created_at": material["created_at"],
                    "original_url": "#/calendar",
                }
            )
        for report in self._learning_rows(
            """
            SELECT r.id, r.title, r.report_type, r.created_at, p.name AS project_name
            FROM science_reports r
            LEFT JOIN science_projects p
              ON p.id = r.project_id AND p.owner_id = r.owner_id
            WHERE r.owner_id = ? AND r.deleted_at IS NULL
              AND p.deleted_at IS NULL
            ORDER BY r.created_at DESC
            """,
            (owner_id,),
        ):
            candidates.append(
                {
                    "source_module": "science",
                    "source_record_id": report["id"],
                    "source_type": "experiment_report",
                    "source_title": f"{report.get('project_name') or '科研项目'} · {report['title']}",
                    "description": f"{report.get('report_type') or '实验'}报告，保留原始运行与数据版本引用。",
                    "created_at": report["created_at"],
                    "original_url": "#/data",
                }
            )
        for run in self._learning_rows(
            """
            SELECT r.id, r.method_id, r.finished_at, r.created_at, p.name AS project_name
            FROM science_analysis_runs r
            LEFT JOIN science_projects p
              ON p.id = r.project_id AND p.owner_id = r.owner_id
            WHERE r.owner_id = ? AND r.status = 'succeeded'
              AND p.deleted_at IS NULL
            ORDER BY COALESCE(r.finished_at, r.created_at) DESC
            """,
            (owner_id,),
        ):
            candidates.append(
                {
                    "source_module": "science",
                    "source_record_id": run["id"],
                    "source_type": "analysis_result",
                    "source_title": f"{run.get('project_name') or '科研项目'} · {run.get('method_id') or '分析结果'}",
                    "description": "已完成的科学计算结果，可回到科研工作台查看输入版本和结果。",
                    "created_at": run.get("finished_at") or run["created_at"],
                    "original_url": "#/data",
                }
            )
        for item in candidates:
            locator = self._source_locator(
                owner_id,
                item["source_module"],
                item["source_record_id"],
                (
                    "note_created"
                    if item["source_type"] in {"note", "course_note"}
                    else "project_completed"
                    if item["source_type"] == "experiment_report"
                    else "analysis_completed"
                ),
                {},
            )
            item["locator"] = locator
            item["original_url"] = locator["url"]
            item["source_available"] = locator["available"]
            item["business_created_at"] = item["created_at"]
        return candidates[:100]

    def portfolio(
        self,
        owner_id: str,
        *,
        preset: str = "all",
        start: str | None = None,
        end: str | None = None,
        query: str = "",
        source_type: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        if preset != "all":
            date_start, date_end = self.resolve_range(preset, start, end)
        else:
            date_start, date_end = start, end
        candidates = self._portfolio_candidates(owner_id)
        candidate_map = {
            f"{item['source_module']}:{item['source_record_id']}": item
            for item in candidates
        }
        saved_page = self.store.list_portfolio(
            owner_id,
            query=query,
            source_type=source_type,
            start=date_start,
            end=date_end,
            limit=limit,
            offset=offset,
        )
        saved = saved_page["items"]
        all_saved_page = self.store.list_portfolio(owner_id, limit=200)
        all_saved = all_saved_page["items"]
        tasks = self._learning_rows(
            "SELECT id, title, status, due_date FROM learning_tasks "
            "WHERE owner_id = ? ORDER BY due_date DESC, created_at DESC",
            (owner_id,),
        )
        task_map = {item["id"]: item for item in tasks}
        items = []
        for item in saved:
            candidate = candidate_map.get(
                f"{item['source_module']}:{item['source_record_id']}"
            )
            related_task = task_map.get(item.get("related_task_id") or "")
            items.append(
                {
                    **item,
                    "is_private": bool(item["is_private"]),
                    "is_favorite": bool(item["is_favorite"]),
                    "is_pinned": bool(item["is_pinned"]),
                    "source_available": candidate is not None,
                    "source_message": None if candidate else "原始成果已不存在",
                    "original_url": (
                        candidate["locator"]["url"]
                        if candidate
                        else SOURCE_VIEWS.get(item["source_module"], "#/career")
                    ),
                    "locator": candidate["locator"] if candidate else None,
                    "business_created_at": (
                        candidate["business_created_at"]
                        if candidate
                        else item.get("business_created_at") or item["created_at"]
                    ),
                    "related_task": (
                        {
                            **related_task,
                            "url": f"#/today?task={quote(str(related_task['id']))}",
                        }
                        if related_task
                        else None
                    ),
                }
            )
        saved_keys = {
            f"{item['source_module']}:{item['source_record_id']}"
            for item in all_saved
        }
        return {
            "items": items,
            "total": saved_page["total"],
            "limit": saved_page["limit"],
            "offset": saved_page["offset"],
            "candidates": [
                item
                for item in candidates
                if f"{item['source_module']}:{item['source_record_id']}"
                not in saved_keys
            ],
            "counts": {
                "saved": all_saved_page["total"],
                "favorite": sum(item["is_favorite"] for item in all_saved),
                "available": len(candidates),
            },
            "filters": {
                "preset": preset,
                "start": date_start,
                "end": date_end,
                "query": query,
                "source_type": source_type,
            },
            "tasks": [
                {
                    **task,
                    "url": f"#/today?task={quote(str(task['id']))}",
                }
                for task in tasks
            ],
            "visibility_note": "当前项目没有安全的公开分享机制，因此作品默认仅自己可见；界面不提供公开分享开关。",
        }

    def add_to_portfolio(
        self,
        owner_id: str,
        *,
        source_module: str,
        source_record_id: str,
        display_title: str = "",
        description: str = "",
        related_task_id: str = "",
    ) -> dict[str, Any]:
        candidate = next(
            (
                item
                for item in self._portfolio_candidates(owner_id)
                if item["source_module"] == source_module
                and item["source_record_id"] == source_record_id
            ),
            None,
        )
        if candidate is None:
            raise ValueError("原始成果不存在或不属于当前用户")
        self._validated_task(owner_id, related_task_id)
        item = self.store.add_portfolio(
            owner_id,
            {
                **candidate,
                "display_title": display_title.strip() or candidate["source_title"],
                "description": description.strip() or candidate["description"],
                "related_task_id": related_task_id,
                "is_private": True,
                "business_created_at": candidate["created_at"],
            },
        )
        return item

    def _validated_task(self, owner_id: str, task_id: str) -> dict[str, Any] | None:
        if not task_id:
            return None
        rows = self._learning_rows(
            "SELECT id, title, status, due_date FROM learning_tasks "
            "WHERE id = ? AND owner_id = ?",
            (task_id, owner_id),
        )
        if not rows:
            raise ValueError("关联任务不存在或不属于当前用户")
        return rows[0]

    def update_portfolio(
        self,
        owner_id: str,
        item_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        item = self.store.get_portfolio(item_id, owner_id)
        if item is None:
            raise LookupError("作品不存在")
        if "related_task_id" in values:
            self._validated_task(owner_id, str(values.get("related_task_id") or ""))
        updated = self.store.update_portfolio(item_id, owner_id, values)
        return updated or item

    def remove_portfolio(self, owner_id: str, item_id: str) -> bool:
        return self.store.delete_portfolio(item_id, owner_id)

    def reorder_portfolio(self, owner_id: str, item_ids: list[str]) -> list[str]:
        expected = set(self.store.all_portfolio_ids(owner_id))
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("作品排序列表包含重复条目")
        if set(item_ids) != expected:
            raise ValueError("作品排序必须包含当前用户的全部作品")
        self.store.reorder_portfolio(owner_id, item_ids)
        return item_ids

    # Reports ------------------------------------------------------------
    @staticmethod
    def _capability_period_changes(
        attempts: list[dict[str, Any]],
        start_date: date,
        end_date: date,
        previous_start: date,
        previous_end: date,
    ) -> list[dict[str, Any]]:
        grouped: dict[tuple[str, str], dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: {"current": [], "previous": []}
        )
        for attempt in attempts:
            for point in attempt["knowledge_points"]:
                key = (attempt["subject"], point)
                attempt_day = date.fromisoformat(attempt["local_date"])
                if start_date <= attempt_day <= end_date:
                    grouped[key]["current"].append(attempt)
                elif previous_start <= attempt_day <= previous_end:
                    grouped[key]["previous"].append(attempt)
        changes: list[dict[str, Any]] = []
        for (subject, point), buckets in grouped.items():
            current = buckets["current"]
            previous = buckets["previous"]
            if not current and not previous:
                continue
            current_rate = (
                round(
                    sum(item["weighted_correct"] for item in current)
                    / len(current)
                    * 100
                )
                if current
                else None
            )
            previous_rate = (
                round(
                    sum(item["weighted_correct"] for item in previous)
                    / len(previous)
                    * 100
                )
                if previous
                else None
            )
            delta = (
                current_rate - previous_rate
                if current_rate is not None and previous_rate is not None
                else None
            )
            changes.append(
                {
                    "subject": subject,
                    "knowledge_point": point,
                    "current_samples": len(current),
                    "current_correct_rate": current_rate,
                    "previous_samples": len(previous),
                    "previous_correct_rate": previous_rate,
                    "delta": delta,
                    "direction": (
                        "up"
                        if delta is not None and delta > 0
                        else "down"
                        if delta is not None and delta < 0
                        else "steady"
                        if delta == 0
                        else "new"
                    ),
                    "evidence_note": (
                        "本期样本少于 3 次，仅展示已发生的作答，不给出掌握结论。"
                        if len(current) < 3
                        else "本期正确率来自真实作答，不纳入用户自评。"
                    ),
                }
            )
        changes.sort(
            key=lambda item: (
                item["current_correct_rate"]
                if item["current_correct_rate"] is not None
                else 101,
                -item["current_samples"],
                item["knowledge_point"],
            )
        )
        return changes

    def generate_report(
        self,
        owner_id: str,
        *,
        report_type: str,
        start: str | None = None,
        end: str | None = None,
        title: str = "",
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        today = datetime.now(LOCAL_TZ).date()
        if report_type in {"last_7_days", "last_30_days", "last_90_days"}:
            days = int(report_type.removeprefix("last_").removesuffix("_days"))
            start_date = today - timedelta(days=days - 1)
            end_date = today
        elif report_type == "weekly":
            start_date = today - timedelta(days=today.weekday() + 7)
            end_date = start_date + timedelta(days=6)
        elif report_type == "monthly":
            first = today.replace(day=1)
            previous_end = first - timedelta(days=1)
            start_date = previous_end.replace(day=1)
            end_date = previous_end
        elif report_type == "custom":
            if not start or not end:
                raise ValueError("自定义报告必须设置时间范围")
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
        else:
            raise ValueError("当前支持周报、月报和自定义范围报告")
        if end_date < start_date:
            raise ValueError("报告结束日期不能早于开始日期")
        period_days = (end_date - start_date).days + 1
        previous_end = start_date - timedelta(days=1)
        previous_start = previous_end - timedelta(days=period_days - 1)
        events = self.store.events_between(
            owner_id,
            start_date.isoformat(),
            end_date.isoformat(),
        )
        previous_events = self.store.events_between(
            owner_id,
            previous_start.isoformat(),
            previous_end.isoformat(),
        )
        metrics = self._metric_from_events(events)
        previous_metrics = self._metric_from_events(previous_events)
        capabilities = self.capabilities(owner_id, refresh=False)
        weak = capabilities["weak_points"][:5]
        counts = Counter(event["event_type"] for event in events)
        attempts = self._capability_attempts(owner_id)
        capability_changes = self._capability_period_changes(
            attempts,
            start_date,
            end_date,
            previous_start,
            previous_end,
        )
        raw_goals = self.store.list_goals(owner_id)
        goals = [
            self.goal_payload(owner_id, goal)
            for goal in raw_goals
        ]
        assessments = [
            item
            for item in self.store.list_self_assessments(owner_id, limit=200)
            if start_date.isoformat() <= local_date(item["created_at"]) <= end_date.isoformat()
        ]
        portfolio = self.store.list_portfolio(
            owner_id,
            start=start_date.isoformat(),
            end=end_date.isoformat(),
            limit=100,
        )
        recommendations = self._generate_recommendations(owner_id, attempts)
        maintain = [
            item
            for item in recommendations
            if item["rule_type"] in {"maintain_rhythm"}
        ][:3]
        attention = [
            item
            for item in recommendations
            if item["rule_type"] in {
                "low_accuracy",
                "declining_accuracy",
                "insufficient_samples",
                "stale_point",
                "goal_stalled",
            }
        ][:5]
        default_title = (
            f"{start_date.isoformat()} 至 {end_date.isoformat()} 阶段成长回顾"
        )
        report_title = title.strip()[:160] or default_title
        lines = [
            f"# {report_title}",
            "",
            f"> 时间范围：{start_date.isoformat()} 至 {end_date.isoformat()}  ",
            f"> 生成日期：{today.isoformat()}  ",
            "> 系统统计：以下数字直接来自当前账号在该时间范围内的有效学习事件；未生成 AI 结论。",
            "",
            "## 学习活动概况",
            "",
            f"- 有效学习事件：{len(events)} 条",
            f"- 学习活跃天数：{metrics['active_days']} 天",
            f"- 有效专注时长：{metrics['focus_minutes']} 分钟",
            f"- 完成任务：{metrics['tasks_completed']} 项",
            f"- 阅读资料：{metrics['reading_documents']} 份，共 {metrics['reading_pages']} 个已读页面",
            f"- 练习作答：{metrics['exercises_completed']} 次，其中错题修复 {metrics['mistakes_fixed']} 道",
            f"- 新增笔记：{metrics['note_count']} 份",
            f"- 实验分析：{metrics['analyses_completed']} 次",
            f"- 成果报告：{metrics['projects_completed']} 份",
            "",
            "## 与上一同长度阶段对比",
            "",
            f"- 学习事件：{len(events)} 条（上一阶段 {len(previous_events)} 条）",
            f"- 活跃天数：{metrics['active_days']} 天（上一阶段 {previous_metrics['active_days']} 天）",
            f"- 有效专注：{metrics['focus_minutes']} 分钟（上一阶段 {previous_metrics['focus_minutes']} 分钟）",
            f"- 练习作答：{metrics['exercises_completed']} 次（上一阶段 {previous_metrics['exercises_completed']} 次）",
            "",
            "## 主要学习成果",
            "",
        ]
        if events:
            for event in events[-20:]:
                lines.append(
                    f"- {local_date(event['occurred_at'])} · {event['title']}"
                    f"（{EVENT_LABELS.get(event['event_type'], event['event_type'])}）"
                )
        else:
            lines.append("- 当前时间范围内没有可核验的学习事件。")
        lines.extend(["", "## 系统能力变化（不含用户自评）", ""])
        if capability_changes:
            for item in capability_changes[:12]:
                current = (
                    f"{item['current_correct_rate']}%"
                    if item["current_correct_rate"] is not None
                    else "本期无作答"
                )
                previous = (
                    f"{item['previous_correct_rate']}%"
                    if item["previous_correct_rate"] is not None
                    else "上一阶段无作答"
                )
                lines.append(
                    f"- {item['subject']} / {item['knowledge_point']}："
                    f"本期 {item['current_samples']} 次，加权正确率 {current}；"
                    f"上一阶段 {item['previous_samples']} 次，{previous}。"
                    f"{item['evidence_note']}"
                )
        else:
            lines.append("- 当前范围没有可用于能力评估的练习证据。")
        lines.extend(["", "## 目标进展", ""])
        if goals:
            for goal in goals[:12]:
                lines.append(
                    f"- {goal['title']}：{goal.get('execution_label', goal['status'])}，"
                    f"当前 {goal.get('current_value', 0)} / "
                    f"{goal.get('target_display', goal.get('target_value', 0))} "
                    f"{goal.get('unit', '')}。"
                )
        else:
            lines.append("- 当前没有已保存的成长目标。")
        lines.extend(["", "## 用户自评记录（系统外）", ""])
        if assessments:
            for item in assessments[:12]:
                lines.append(
                    f"- {local_date(item['created_at'])} · "
                    f"{item['subject']} / {item['knowledge_point']}："
                    f"{SELF_ASSESSMENT_LABELS.get(item['assessment'], item['assessment'])}"
                    f"{'；' + item['note'] if item.get('note') else ''}"
                )
        else:
            lines.append("- 当前阶段没有新增用户自评；空值不会推定为“已掌握”。")
        lines.extend(["", "## 作品集新增成果", ""])
        if portfolio["items"]:
            for item in portfolio["items"][:12]:
                lines.append(
                    f"- {item['display_title']}（{item['source_type']}）"
                    f"{'；' + item['description'] if item.get('description') else ''}"
                )
        else:
            lines.append("- 当前阶段没有新加入作品集的成果。")
        lines.extend(["", "## 值得关注的问题", ""])
        if attention:
            for item in attention:
                lines.append(
                    f"- {item['title']}：{item['reason']} 依据：{item['evidence_summary']}"
                )
        elif weak:
            for item in weak:
                lines.append(f"- 建议关注「{item['point']}」：{item['reason']}")
        else:
            lines.append("- 暂未发现满足“低正确率且已有作答证据”的关注项。")
        lines.extend(["", "## 值得继续保持", ""])
        if maintain:
            for item in maintain:
                lines.append(f"- {item['title']}：{item['reason']}")
        elif metrics["active_days"]:
            lines.append(f"- 本期产生了 {metrics['active_days']} 个有效学习日，继续保持。")
        else:
            lines.append("- 本期尚未形成可核验的持续学习行为。")
        lines.extend(
            [
                "",
                "## 下一阶段建议",
                "",
                *[
                    f"- {item['action_title']}：{item['reason']}"
                    for item in (attention or recommendations)[:5]
                ],
                "- 下一阶段目标必须由用户确认后创建；报告不会自动写入新目标。",
                "- 所有建议均需以原始任务、练习、笔记或实验记录为依据。",
                "",
                "## 数据来源说明",
                "",
                "- 任务与专注：计划日历中的已完成任务和有效专注记录。",
                "- 阅读与笔记：资料知识库中的实际阅读页面和批注记录。",
                "- 练习：练习与错题模块中的真实作答记录。",
                "- 科学成果：科研工作台中已完成的分析与报告。",
                "- 本报告没有把资料浏览、创建任务或未提交实验写成已完成成果。",
            ]
        )
        sources = [
            {
                "source_module": event["source_module"],
                "source_type": event["event_type"],
                "source_record_id": event["source_record_id"],
                "title": event["title"],
                "occurred_at": event["occurred_at"],
            }
            for event in events[-100:]
        ]
        sources.extend(
            {
                "source_module": "growth",
                "source_type": "self_assessment",
                "source_record_id": item["id"],
                "title": f"用户自评：{item['subject']} / {item['knowledge_point']}",
                "occurred_at": item["created_at"],
            }
            for item in assessments[:50]
        )
        sources.extend(
            {
                "source_module": "growth",
                "source_type": "goal",
                "source_record_id": item["id"],
                "title": f"成长目标：{item['title']}",
                "occurred_at": item["updated_at"],
            }
            for item in raw_goals[:50]
        )
        sources.extend(
            {
                "source_module": "growth",
                "source_type": "portfolio",
                "source_record_id": item["id"],
                "title": f"作品集新增：{item['display_title']}",
                "occurred_at": item["created_at"],
            }
            for item in portfolio["items"][:50]
        )
        report = self.store.create_report(
            owner_id,
            title=report_title,
            report_type=report_type,
            range_start=start_date.isoformat(),
            range_end=end_date.isoformat(),
            markdown="\n".join(lines),
            stats={
                "metrics": metrics,
                "previous_metrics": previous_metrics,
                "period": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat(),
                    "days": period_days,
                    "previous_start": previous_start.isoformat(),
                    "previous_end": previous_end.isoformat(),
                },
                "capability_changes": capability_changes[:20],
                "goals": goals[:20],
                "self_assessments": assessments[:20],
                "portfolio_additions": portfolio["items"][:20],
                "maintain": maintain,
                "attention": attention,
                "next_actions": recommendations[:5],
                "next_goal_candidates": [
                    {
                        "subject": item["subject"],
                        "knowledge_point": item["knowledge_point"],
                        "suggested_min_samples": 3,
                        "suggested_capability_target": 85,
                        "reason": item["reason"],
                    }
                    for item in attention
                    if item.get("knowledge_point")
                ][:5],
                "system_vs_self": (
                    "系统能力来自真实作答的加权正确率；用户自评独立保存，"
                    "不会覆盖系统证据。"
                ),
            },
            sources=sources,
        )
        return report

    def reports(
        self,
        owner_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.refresh(owner_id)
        page = self.store.list_reports_page(
            owner_id,
            limit=limit,
            offset=offset,
        )
        return {
            **page,
            "supported_types": [
                {"key": "last_7_days", "label": "最近 7 天阶段回顾"},
                {"key": "last_30_days", "label": "最近 30 天阶段回顾"},
                {"key": "last_90_days", "label": "最近 90 天阶段回顾"},
                {"key": "weekly", "label": "上一周学习报告"},
                {"key": "monthly", "label": "上一月学习报告"},
                {"key": "custom", "label": "自定义时间范围"},
            ],
            "export_formats": ["md", "pdf", "docx"],
            "generation_mode": "deterministic_real_data",
        }

    def update_report(self, owner_id: str, report_id: str, values: dict[str, Any]) -> dict[str, Any]:
        report = self.store.get_report(report_id, owner_id)
        if report is None:
            raise LookupError("报告不存在")
        allowed = {
            key: value
            for key, value in values.items()
            if key in {"title", "markdown", "user_reflection"}
        }
        if not allowed:
            return report
        updated = self.store.update_report(report_id, owner_id, allowed)
        return updated or report

    def delete_report(self, owner_id: str, report_id: str) -> bool:
        return self.store.delete_report(report_id, owner_id)

    def export_report(
        self,
        owner_id: str,
        report_id: str,
        output_format: str,
    ) -> tuple[bytes, str, str]:
        report = self.store.get_report(report_id, owner_id)
        if report is None:
            raise LookupError("报告不存在")
        markdown = report["markdown"]
        if report.get("user_reflection"):
            markdown += (
                "\n\n## 个人补充反思\n\n"
                + str(report["user_reflection"]).strip()
                + "\n"
            )
        safe_title = "".join(
            char for char in report["title"] if char not in '\\/:*?"<>|'
        )[:80] or "学习报告"
        if output_format == "md":
            return (
                markdown.encode("utf-8"),
                "text/markdown; charset=utf-8",
                f"{safe_title}.md",
            )
        if output_format == "pdf":
            return (
                markdown_to_pdf(markdown, report["title"]),
                "application/pdf",
                f"{safe_title}.pdf",
            )
        if output_format == "docx":
            return (
                markdown_to_docx(markdown, report["title"]),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                f"{safe_title}.docx",
            )
        raise ValueError("导出格式只支持 md、pdf 和 docx")
