"""错题/题库 SQLite 存储。

设计边界：
- 独立 ``exams.db``，不把老师题库写进 ``learning_data/learning.db``；
- 旧 ``learning_questions`` 只做 additive 扩展，不改旧字段名；
- 导入先进入 ``exam_import_batches/items`` 草稿，校对通过后才提交到
  ``exam_bank_questions``；
- 去重按 ``(owner_id, kind, fingerprint)``，同一批重复行只保留一条。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from app.exambank.errors import (
    ExamBankConflictError,
    ExamBankError,
    ExamBankNotFoundError,
)
from app.exambank.imports import ParsedQuestion, normalize_tag, question_fingerprint
from app.exambank.models import QuestionDraft
from app.exambank.vectors import question_embedding


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _next_review_interval(current_days: int, is_correct: bool) -> int:
    """轻量间隔重复：答错回到 1 天，答对按 1/3/7/14/30/60 天递进。"""
    if not is_correct:
        return 1
    if current_days <= 0:
        return 1
    if current_days < 3:
        return 3
    if current_days < 7:
        return 7
    if current_days < 14:
        return 14
    if current_days < 30:
        return 30
    return 60


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


class ExamBankStore:
    """轻量 SQLite 存储；单进程课程原型足够，复杂查询后续再抽 repository。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.exports_dir = self.path.parent / "exam_exports"
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    # ------------------------------------------------------------------
    # 初始化
    # ------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS exam_import_batches (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    format TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'preview',
                    total_count INTEGER NOT NULL DEFAULT 0,
                    valid_count INTEGER NOT NULL DEFAULT 0,
                    invalid_count INTEGER NOT NULL DEFAULT 0,
                    duplicate_count INTEGER NOT NULL DEFAULT 0,
                    created_count INTEGER NOT NULL DEFAULT 0,
                    skipped_count INTEGER NOT NULL DEFAULT 0,
                    mapping_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    committed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_exam_import_batches_owner
                    ON exam_import_batches(owner_id, created_at);

                CREATE TABLE IF NOT EXISTS exam_import_items (
                    id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL,
                    row_number INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'valid',
                    payload_json TEXT NOT NULL,
                    raw_json TEXT NOT NULL DEFAULT '{}',
                    errors_json TEXT NOT NULL DEFAULT '[]',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    fingerprint TEXT NOT NULL DEFAULT '',
                    duplicate_of TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(batch_id) REFERENCES exam_import_batches(id)
                );
                CREATE INDEX IF NOT EXISTS idx_exam_import_items_batch
                    ON exam_import_items(batch_id, row_number);

                CREATE TABLE IF NOT EXISTS exam_bank_questions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'published',
                    question_text TEXT NOT NULL,
                    options_json TEXT NOT NULL DEFAULT '[]',
                    reference_answer TEXT NOT NULL DEFAULT '',
                    analysis TEXT NOT NULL DEFAULT '',
                    knowledge_points_json TEXT NOT NULL DEFAULT '[]',
                    error_types_json TEXT NOT NULL DEFAULT '[]',
                    difficulty TEXT NOT NULL DEFAULT 'medium',
                    question_type TEXT NOT NULL DEFAULT 'other',
                    source TEXT NOT NULL DEFAULT '',
                    source_page TEXT NOT NULL DEFAULT '',
                    source_question_no TEXT NOT NULL DEFAULT '',
                    source_doc_id TEXT NOT NULL DEFAULT '',
                    source_chunk_id TEXT NOT NULL DEFAULT '',
                    source_quote TEXT NOT NULL DEFAULT '',
                    fingerprint TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    media_json TEXT NOT NULL DEFAULT '[]',
                    embedding_json TEXT NOT NULL DEFAULT '[]',
                    review_reason TEXT NOT NULL DEFAULT '',
                    reviewed_by TEXT NOT NULL DEFAULT '',
                    reviewed_at TEXT,
                    review_interval_days INTEGER NOT NULL DEFAULT 0,
                    review_count INTEGER NOT NULL DEFAULT 0,
                    next_review_at TEXT,
                    last_reviewed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    deleted_at TEXT,
                    purge_at TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_exam_bank_unique
                    ON exam_bank_questions(owner_id, kind, fingerprint)
                    WHERE deleted_at IS NULL;
                CREATE INDEX IF NOT EXISTS idx_exam_bank_owner
                    ON exam_bank_questions(owner_id, kind, status, created_at);

                CREATE TABLE IF NOT EXISTS exam_tag_defs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    tag_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(owner_id, tag_type, name)
                );
                CREATE INDEX IF NOT EXISTS idx_exam_tag_defs_owner
                    ON exam_tag_defs(owner_id, tag_type, name);

                CREATE TABLE IF NOT EXISTS exam_question_tags (
                    question_id TEXT NOT NULL,
                    tag_type TEXT NOT NULL,
                    tag_value TEXT NOT NULL,
                    PRIMARY KEY(question_id, tag_type, tag_value),
                    FOREIGN KEY(question_id) REFERENCES exam_bank_questions(id)
                );
                CREATE INDEX IF NOT EXISTS idx_exam_question_tags_value
                    ON exam_question_tags(tag_type, tag_value);

                -- 以下三张表先冻结契约，D7-D9 的学情/相似题再使用。
                CREATE TABLE IF NOT EXISTS exam_attempt_events (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    question_id TEXT NOT NULL,
                    answer_text TEXT NOT NULL DEFAULT '',
                    is_correct INTEGER NOT NULL DEFAULT 0,
                    score REAL NOT NULL DEFAULT 0,
                    error_type TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_exam_attempt_events_owner
                    ON exam_attempt_events(owner_id, question_id, created_at);

                CREATE TABLE IF NOT EXISTS exam_mastery_snapshots (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    knowledge_point TEXT NOT NULL,
                    sample_size INTEGER NOT NULL DEFAULT 0,
                    correct_rate REAL NOT NULL DEFAULT 0,
                    mastery TEXT NOT NULL DEFAULT 'insufficient_data',
                    algorithm_version TEXT NOT NULL DEFAULT 'v1',
                    computed_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_exam_mastery_owner
                    ON exam_mastery_snapshots(owner_id, knowledge_point);

                CREATE TABLE IF NOT EXISTS exam_similar_candidates (
                    id TEXT PRIMARY KEY,
                    question_id TEXT NOT NULL,
                    candidate_id TEXT NOT NULL,
                    score REAL NOT NULL DEFAULT 0,
                    reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE(question_id, candidate_id)
                );

                CREATE TABLE IF NOT EXISTS exam_matches (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    wrong_question_id TEXT NOT NULL,
                    bank_question_id TEXT NOT NULL,
                    score REAL NOT NULL DEFAULT 0,
                    reason_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    UNIQUE(owner_id, wrong_question_id, bank_question_id)
                );

                CREATE TABLE IF NOT EXISTS exam_exports (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    format TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ready',
                    filename TEXT NOT NULL,
                    question_count INTEGER NOT NULL DEFAULT 0,
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_exam_exports_owner
                    ON exam_exports(owner_id, created_at);

                CREATE TABLE IF NOT EXISTS exam_ocr_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    total_count INTEGER NOT NULL DEFAULT 0,
                    completed_count INTEGER NOT NULL DEFAULT 0,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    batch_id TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_exam_ocr_jobs_owner
                    ON exam_ocr_jobs(owner_id, created_at);

                CREATE TABLE IF NOT EXISTS exam_ocr_job_items (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'queued',
                    draft_json TEXT NOT NULL DEFAULT '{}',
                    fingerprint TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES exam_ocr_jobs(id)
                );
                CREATE INDEX IF NOT EXISTS idx_exam_ocr_job_items_job
                    ON exam_ocr_job_items(job_id);
                """
            )
            self._ensure_columns(db)
            db.commit()

    @staticmethod
    def _ensure_columns(db: sqlite3.Connection) -> None:
        """additive 迁移：旧 exams.db 不需要重建。"""
        existing = {row["name"] for row in db.execute("PRAGMA table_info(exam_bank_questions)")}
        additions = {
            "media_json": "TEXT NOT NULL DEFAULT '[]'",
            "embedding_json": "TEXT NOT NULL DEFAULT '[]'",
            "review_reason": "TEXT NOT NULL DEFAULT ''",
            "reviewed_by": "TEXT NOT NULL DEFAULT ''",
            "reviewed_at": "TEXT",
            "review_interval_days": "INTEGER NOT NULL DEFAULT 0",
            "review_count": "INTEGER NOT NULL DEFAULT 0",
            "next_review_at": "TEXT",
            "last_reviewed_at": "TEXT",
            "purge_at": "TEXT",
            "source_question_no": "TEXT NOT NULL DEFAULT ''",
        }
        for name, ddl in additions.items():
            if name not in existing:
                db.execute(f"ALTER TABLE exam_bank_questions ADD COLUMN {name} {ddl}")

        ocr_items = {row["name"] for row in db.execute("PRAGMA table_info(exam_ocr_job_items)")}
        if "sort_order" not in ocr_items:
            db.execute("ALTER TABLE exam_ocr_job_items ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")

    # ------------------------------------------------------------------
    # 导入批次
    # ------------------------------------------------------------------
    def create_import_batch(
        self,
        *,
        owner_id: str,
        kind: str,
        filename: str,
        format: str,
        items: list[ParsedQuestion],
        mapping: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        batch_id = _id("imp")
        now = _now()
        existing: set[str] = set()
        with self._connect() as db:
            rows = db.execute(
                "SELECT fingerprint FROM exam_bank_questions "
                "WHERE owner_id = ? AND kind = ? AND deleted_at IS NULL",
                (owner_id, kind),
            ).fetchall()
            existing = {row["fingerprint"] for row in rows}

        seen: set[str] = set()
        prepared: list[dict[str, Any]] = []
        valid_count = invalid_count = duplicate_count = 0
        for item in items:
            errors = list(item.errors)
            status = "valid"
            duplicate_of = ""
            fingerprint = item.fingerprint
            if errors:
                status = "invalid"
                invalid_count += 1
            elif fingerprint in existing or fingerprint in seen:
                status = "duplicate"
                duplicate_count += 1
                duplicate_of = "existing" if fingerprint in existing else "本批次重复"
            else:
                valid_count += 1
                seen.add(fingerprint)
            prepared.append(
                {
                    "id": _id("item"),
                    "batch_id": batch_id,
                    "row_number": item.row_number,
                    "status": status,
                    "payload_json": _json(item.draft.model_dump()),
                    "raw_json": _json(item.raw),
                    "errors_json": _json(errors),
                    "warnings_json": _json(item.warnings),
                    "fingerprint": fingerprint,
                    "duplicate_of": duplicate_of,
                    "created_at": now,
                }
            )

        with self._connect() as db:
            db.execute(
                """
                INSERT INTO exam_import_batches
                    (id, owner_id, kind, filename, format, status, total_count,
                     valid_count, invalid_count, duplicate_count, mapping_json, created_at)
                VALUES (?, ?, ?, ?, ?, 'preview', ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    owner_id,
                    kind,
                    filename,
                    format,
                    len(prepared),
                    valid_count,
                    invalid_count,
                    duplicate_count,
                    _json(mapping or {}),
                    now,
                ),
            )
            db.executemany(
                """
                INSERT INTO exam_import_items
                    (id, batch_id, row_number, status, payload_json, raw_json,
                     errors_json, warnings_json, fingerprint, duplicate_of, created_at)
                VALUES
                    (:id, :batch_id, :row_number, :status, :payload_json, :raw_json,
                     :errors_json, :warnings_json, :fingerprint, :duplicate_of, :created_at)
                """,
                prepared,
            )
        return self.get_import_batch(owner_id, batch_id) or {}

    def list_import_batches(self, owner_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_import_batches WHERE owner_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (owner_id, limit),
            ).fetchall()
        return [self._batch_row(row) for row in rows]

    def get_import_batch(self, owner_id: str, batch_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM exam_import_batches WHERE id = ? AND owner_id = ?",
                (batch_id, owner_id),
            ).fetchone()
        return self._batch_row(row) if row is not None else None

    def list_import_items(self, owner_id: str, batch_id: str) -> list[dict[str, Any]]:
        batch = self.get_import_batch(owner_id, batch_id)
        if batch is None:
            raise ExamBankNotFoundError("导入批次不存在")
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_import_items WHERE batch_id = ? ORDER BY row_number",
                (batch_id,),
            ).fetchall()
        return [self._item_row(row) for row in rows]

    def get_import_item(self, owner_id: str, batch_id: str, item_id: str) -> dict[str, Any] | None:
        batch = self.get_import_batch(owner_id, batch_id)
        if batch is None:
            raise ExamBankNotFoundError("导入批次不存在")
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM exam_import_items WHERE id = ? AND batch_id = ?",
                (item_id, batch_id),
            ).fetchone()
        return self._item_row(row) if row is not None else None

    def update_import_item(
        self,
        owner_id: str,
        batch_id: str,
        item_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        batch = self.get_import_batch(owner_id, batch_id)
        if batch is None:
            raise ExamBankNotFoundError("导入批次不存在")
        if batch["status"] != "preview":
            raise ExamBankConflictError("只有预览中的批次可以校对")
        item = self.get_import_item(owner_id, batch_id, item_id)
        if item is None:
            raise ExamBankNotFoundError("导入行不存在")

        payload = dict(item["payload"])
        for key, value in patch.items():
            if value is not None:
                payload[key] = value
        try:
            draft = QuestionDraft.model_validate(payload)
        except Exception as exc:
            raise ExamBankError(f"校对内容不合法: {exc}") from exc

        fingerprint = question_fingerprint(draft)
        errors: list[str] = []
        status = "valid"
        duplicate_of = ""
        with self._connect() as db:
            duplicate = db.execute(
                "SELECT id FROM exam_bank_questions WHERE owner_id = ? AND kind = ? "
                "AND fingerprint = ? AND deleted_at IS NULL",
                (owner_id, batch["kind"], fingerprint),
            ).fetchone()
            if duplicate is not None:
                status = "duplicate"
                duplicate_of = duplicate["id"]
            db.execute(
                "UPDATE exam_import_items SET payload_json = ?, fingerprint = ?, "
                "status = ?, errors_json = ?, duplicate_of = ? WHERE id = ?",
                (_json(draft.model_dump()), fingerprint, status, _json(errors), duplicate_of, item_id),
            )
            self._refresh_batch_counts(db, batch_id)
        refreshed = self.get_import_item(owner_id, batch_id, item_id)
        if refreshed is None:
            raise ExamBankNotFoundError("导入行不存在")
        return refreshed

    def delete_import_item(self, owner_id: str, batch_id: str, item_id: str) -> dict[str, Any]:
        """预览阶段可删除误切/重复行；已提交批次不允许改。"""
        batch = self.get_import_batch(owner_id, batch_id)
        if batch is None:
            raise ExamBankNotFoundError("导入批次不存在")
        if batch["status"] != "preview":
            raise ExamBankConflictError("只有预览中的批次可以删除行")
        item = self.get_import_item(owner_id, batch_id, item_id)
        if item is None:
            raise ExamBankNotFoundError("导入行不存在")
        with self._connect() as db:
            db.execute(
                "DELETE FROM exam_import_items WHERE id = ? AND batch_id = ?",
                (item_id, batch_id),
            )
            self._refresh_batch_counts(db, batch_id)
        return self.get_import_batch(owner_id, batch_id) or batch

    def commit_import_batch(
        self,
        owner_id: str,
        batch_id: str,
        status: str = "published",
        collection_name: str = "",
    ) -> dict[str, Any]:
        batch = self.get_import_batch(owner_id, batch_id)
        if batch is None:
            raise ExamBankNotFoundError("导入批次不存在")
        if batch["status"] != "preview":
            raise ExamBankConflictError("该批次已经提交，不能重复提交")
        items = self.list_import_items(owner_id, batch_id)
        valid_items = [item for item in items if item["status"] == "valid"]
        if not valid_items:
            raise ExamBankError("没有可提交的有效题目；请先修正错误或重复行")

        created_ids: list[str] = []
        skipped = 0
        now = _now()
        with self._connect() as db:
            for item in valid_items:
                payload = item["payload"]
                try:
                    draft = QuestionDraft.model_validate(payload)
                except Exception:
                    skipped += 1
                    continue
                fingerprint = question_fingerprint(draft)
                existing = db.execute(
                    "SELECT id FROM exam_bank_questions WHERE owner_id = ? AND kind = ? "
                    "AND fingerprint = ? AND deleted_at IS NULL",
                    (owner_id, batch["kind"], fingerprint),
                ).fetchone()
                if existing is not None:
                    skipped += 1
                    db.execute(
                        "UPDATE exam_import_items SET status = 'duplicate', duplicate_of = ? "
                        "WHERE id = ?",
                        (existing["id"], item["id"]),
                    )
                    continue
                question_id = _id("q")
                tags = list(draft.tags)
                if collection_name.strip():
                    collection_tag = f"题库:{normalize_tag(collection_name)}"
                    if collection_tag not in tags:
                        tags.append(collection_tag)
                db.execute(
                    """
                    INSERT INTO exam_bank_questions
                        (id, owner_id, kind, status, question_text, options_json,
                         reference_answer, analysis, knowledge_points_json,
                         error_types_json, difficulty, question_type, source,
                         source_page, source_question_no, source_doc_id, source_chunk_id, source_quote,
                         fingerprint, version, tags_json, media_json, embedding_json,
                         created_at, updated_at)
                    VALUES (:id, :owner_id, :kind, :status, :question_text, :options_json,
                            :reference_answer, :analysis, :knowledge_points_json,
                            :error_types_json, :difficulty, :question_type, :source,
                            :source_page, :source_question_no, :source_doc_id, :source_chunk_id,
                            :source_quote, :fingerprint, 1, :tags_json, :media_json,
                            :embedding_json, :created_at, :updated_at)
                    """,
                    {
                        "id": question_id,
                        "owner_id": owner_id,
                        "kind": batch["kind"],
                        "status": status,
                        "question_text": draft.question_text,
                        "options_json": _json(draft.options),
                        "reference_answer": draft.reference_answer,
                        "analysis": draft.analysis,
                        "knowledge_points_json": _json(draft.knowledge_points),
                        "error_types_json": _json(draft.error_types),
                        "difficulty": draft.difficulty,
                        "question_type": draft.question_type,
                        "source": draft.source,
                        "source_page": draft.source_page,
                        "source_question_no": draft.source_question_no,
                        "source_doc_id": draft.source_doc_id,
                        "source_chunk_id": draft.source_chunk_id,
                        "source_quote": draft.source_quote,
                        "fingerprint": fingerprint,
                        "tags_json": _json(tags),
                        "media_json": _json(draft.media),
                        "embedding_json": _json(question_embedding(draft.model_dump())),
                        "created_at": now,
                        "updated_at": now,
                    },
                )
                self._insert_tags(db, owner_id, question_id, draft)
                db.execute(
                    "UPDATE exam_import_items SET status = 'committed' WHERE id = ?",
                    (item["id"],),
                )
                created_ids.append(question_id)

            db.execute(
                "UPDATE exam_import_batches SET status = 'committed', committed_at = ?, "
                "created_count = ?, skipped_count = ? WHERE id = ?",
                (now, len(created_ids), skipped, batch_id),
            )
        result = self.get_import_batch(owner_id, batch_id) or batch
        return {
            "batch": result,
            "created": created_ids,
            "created_count": len(created_ids),
            "skipped_count": skipped,
        }

    # ------------------------------------------------------------------
    # 题库
    # ------------------------------------------------------------------
    def create_question(
        self, owner_id: str, kind: str, draft: QuestionDraft, status: str = "published"
    ) -> dict[str, Any]:
        fingerprint = question_fingerprint(draft)
        question_id = _id("q")
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    """
                    INSERT INTO exam_bank_questions
                        (id, owner_id, kind, status, question_text, options_json,
                         reference_answer, analysis, knowledge_points_json,
                         error_types_json, difficulty, question_type, source,
                         source_page, source_question_no, source_doc_id, source_chunk_id, source_quote,
                         fingerprint, version, tags_json, media_json, embedding_json,
                         created_at, updated_at)
                    VALUES (:id, :owner_id, :kind, :status, :question_text, :options_json,
                            :reference_answer, :analysis, :knowledge_points_json,
                            :error_types_json, :difficulty, :question_type, :source,
                            :source_page, :source_question_no, :source_doc_id, :source_chunk_id,
                            :source_quote, :fingerprint, 1, :tags_json, :media_json,
                            :embedding_json, :created_at, :updated_at)
                    """,
                    {
                        "id": question_id,
                        "owner_id": owner_id,
                        "kind": kind,
                        "status": status,
                        "question_text": draft.question_text,
                        "options_json": _json(draft.options),
                        "reference_answer": draft.reference_answer,
                        "analysis": draft.analysis,
                        "knowledge_points_json": _json(draft.knowledge_points),
                        "error_types_json": _json(draft.error_types),
                        "difficulty": draft.difficulty,
                        "question_type": draft.question_type,
                        "source": draft.source,
                        "source_page": draft.source_page,
                        "source_question_no": draft.source_question_no,
                        "source_doc_id": draft.source_doc_id,
                        "source_chunk_id": draft.source_chunk_id,
                        "source_quote": draft.source_quote,
                        "fingerprint": fingerprint,
                        "tags_json": _json(draft.tags),
                        "media_json": _json(draft.media),
                        "embedding_json": _json(question_embedding(draft.model_dump())),
                        "created_at": now,
                        "updated_at": now,
                    },
                )
                self._insert_tags(db, owner_id, question_id, draft)
        except sqlite3.IntegrityError as exc:
            raise ExamBankConflictError("题库中已存在相同题目") from exc
        return self.get_question(owner_id, question_id) or {}

    def list_questions(
        self,
        owner_id: str,
        *,
        kind: str | None = None,
        status: str | None = None,
        query: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.purge_expired_questions(owner_id)
        where = ["owner_id = ?", "deleted_at IS NULL"]
        params: list[Any] = [owner_id]
        if kind:
            where.append("kind = ?")
            params.append(kind)
        if status:
            where.append("status = ?")
            params.append(status)
        if query:
            where.append("(question_text LIKE ? OR knowledge_points_json LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
        clause = " AND ".join(where)
        with self._connect() as db:
            total = db.execute(
                f"SELECT COUNT(*) AS count FROM exam_bank_questions WHERE {clause}",
                params,
            ).fetchone()["count"]
            rows = db.execute(
                f"SELECT * FROM exam_bank_questions WHERE {clause} "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (*params, max(1, min(limit, 200)), max(0, offset)),
            ).fetchall()
        return {"total": total, "items": [self._question_row(row) for row in rows]}

    def get_question(self, owner_id: str, question_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM exam_bank_questions WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (question_id, owner_id),
            ).fetchone()
        return self._question_row(row) if row is not None else None

    def list_tags(self, owner_id: str, tag_type: str | None = None) -> list[dict[str, Any]]:
        params: list[Any] = [owner_id]
        where = "owner_id = ?"
        if tag_type:
            where += " AND tag_type = ?"
            params.append(tag_type)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM exam_tag_defs WHERE {where} ORDER BY tag_type, name",
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def create_tag(self, owner_id: str, tag_type: str, name: str) -> dict[str, Any]:
        tag_id = _id("tag")
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO exam_tag_defs (id, owner_id, tag_type, name, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (tag_id, owner_id, tag_type, normalize_tag(name), now),
                )
        except sqlite3.IntegrityError:
            with self._connect() as db:
                row = db.execute(
                    "SELECT * FROM exam_tag_defs WHERE owner_id = ? AND tag_type = ? AND name = ?",
                    (owner_id, tag_type, normalize_tag(name)),
                ).fetchone()
                return dict(row) if row is not None else {}
        with self._connect() as db:
            row = db.execute("SELECT * FROM exam_tag_defs WHERE id = ?", (tag_id,)).fetchone()
        return dict(row) if row is not None else {}

    def list_bank_collections(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_tag_defs "
                "WHERE owner_id = ? AND tag_type = 'bank_collection' "
                "ORDER BY created_at",
                (owner_id,),
            ).fetchall()
            collections = []
            for row in rows:
                item = dict(row)
                marker = f"题库:{normalize_tag(item['name'])}"
                item["question_count"] = db.execute(
                    "SELECT COUNT(*) AS count FROM exam_bank_questions "
                    "WHERE owner_id = ? AND kind = 'bank' AND deleted_at IS NULL "
                    "AND tags_json LIKE ?",
                    (owner_id, f'%"{marker}"%'),
                ).fetchone()["count"]
                collections.append(item)
        return collections

    def create_bank_collection(self, owner_id: str, name: str) -> dict[str, Any]:
        return self.create_tag(owner_id, "bank_collection", name)

    def stats(self, owner_id: str) -> dict[str, Any]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT kind, status, COUNT(*) AS count FROM exam_bank_questions "
                "WHERE owner_id = ? AND deleted_at IS NULL GROUP BY kind, status",
                (owner_id,),
            ).fetchall()
            batches = db.execute(
                "SELECT COUNT(*) AS count FROM exam_import_batches WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()["count"]
        by_kind: dict[str, int] = {}
        by_status: dict[str, int] = {}
        for row in rows:
            by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + row["count"]
            by_status[row["status"]] = by_status.get(row["status"], 0) + row["count"]
        return {"total": sum(by_kind.values()), "by_kind": by_kind, "by_status": by_status, "batches": batches}

    # ------------------------------------------------------------------
    # 练习事件 / 学情 / 匹配 / 导出
    # ------------------------------------------------------------------
    def get_questions_by_ids(self, owner_id: str, question_ids: list[str]) -> list[dict[str, Any]]:
        clean = [str(item) for item in question_ids if item][:100]
        if not clean:
            return []
        placeholders = ",".join("?" for _ in clean)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM exam_bank_questions WHERE owner_id = ? AND id IN ({placeholders}) "
                "AND deleted_at IS NULL",
                (owner_id, *clean),
            ).fetchall()
        by_id = {row["id"]: self._question_row(row) for row in rows}
        return [by_id[item] for item in clean if item in by_id]

    def update_question_status(
        self,
        owner_id: str,
        question_id: str,
        status: str,
        *,
        reason: str = "",
        reviewed_by: str = "",
    ) -> dict[str, Any] | None:
        now = _now()
        with self._connect() as db:
            db.execute(
                "UPDATE exam_bank_questions SET status = ?, review_reason = ?, "
                "reviewed_by = ?, reviewed_at = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (status, reason[:300], reviewed_by[:80], now, now, question_id, owner_id),
            )
        return self.get_question(owner_id, question_id)

    def update_question(
        self, owner_id: str, question_id: str, draft: QuestionDraft
    ) -> dict[str, Any] | None:
        """修改已提交题目；版本号 +1，并重建标签/向量。"""
        existing = self.get_question(owner_id, question_id)
        if existing is None:
            raise ExamBankNotFoundError("题目不存在")
        fingerprint = question_fingerprint(draft)
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    """
                    UPDATE exam_bank_questions SET
                        question_text = :question_text,
                        options_json = :options_json,
                        reference_answer = :reference_answer,
                        analysis = :analysis,
                        knowledge_points_json = :knowledge_points_json,
                        error_types_json = :error_types_json,
                        difficulty = :difficulty,
                        question_type = :question_type,
                        source = :source,
                        source_page = :source_page,
                        source_question_no = :source_question_no,
                        source_doc_id = :source_doc_id,
                        source_chunk_id = :source_chunk_id,
                        source_quote = :source_quote,
                        fingerprint = :fingerprint,
                        version = version + 1,
                        tags_json = :tags_json,
                        media_json = :media_json,
                        embedding_json = :embedding_json,
                        updated_at = :updated_at
                    WHERE id = :id AND owner_id = :owner_id AND deleted_at IS NULL
                    """,
                    {
                        "id": question_id,
                        "owner_id": owner_id,
                        "question_text": draft.question_text,
                        "options_json": _json(draft.options),
                        "reference_answer": draft.reference_answer,
                        "analysis": draft.analysis,
                        "knowledge_points_json": _json(draft.knowledge_points),
                        "error_types_json": _json(draft.error_types),
                        "difficulty": draft.difficulty,
                        "question_type": draft.question_type,
                        "source": draft.source,
                        "source_page": draft.source_page,
                        "source_question_no": draft.source_question_no,
                        "source_doc_id": draft.source_doc_id,
                        "source_chunk_id": draft.source_chunk_id,
                        "source_quote": draft.source_quote,
                        "fingerprint": fingerprint,
                        "tags_json": _json(draft.tags),
                        "media_json": _json(draft.media),
                        "embedding_json": _json(question_embedding(draft.model_dump())),
                        "updated_at": now,
                    },
                )
                db.execute("DELETE FROM exam_question_tags WHERE question_id = ?", (question_id,))
                self._insert_tags(db, owner_id, question_id, draft)
        except sqlite3.IntegrityError as exc:
            raise ExamBankConflictError("题库中已存在相同题目") from exc
        return self.get_question(owner_id, question_id)

    def update_question_answer(
        self,
        owner_id: str,
        question_id: str,
        reference_answer: str,
        analysis: str,
    ) -> dict[str, Any] | None:
        """写回 AI 生成/复核后的答案与解析，不动题干和图片。"""
        now = _now()
        with self._connect() as db:
            db.execute(
                "UPDATE exam_bank_questions SET reference_answer = ?, analysis = ?, "
                "version = version + 1, updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (reference_answer, analysis, now, question_id, owner_id),
            )
        return self.get_question(owner_id, question_id)

    def delete_question(self, owner_id: str, question_id: str) -> dict[str, Any] | None:
        """软删除，七天内可恢复。"""
        question = self.get_question(owner_id, question_id)
        if question is None:
            raise ExamBankNotFoundError("题目不存在")
        now = datetime.now(timezone.utc)
        purge_at = (now + timedelta(days=7)).isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute(
                "UPDATE exam_bank_questions SET deleted_at = ?, purge_at = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now.isoformat(timespec="seconds"), purge_at, now.isoformat(timespec="seconds"),
                 question_id, owner_id),
            )
            self._refresh_mastery_for_owner(db, owner_id)
        return {**question, "deleted_at": now.isoformat(timespec="seconds"), "purge_at": purge_at}

    def list_trash(self, owner_id: str, limit: int = 100) -> dict[str, Any]:
        self.purge_expired_questions(owner_id)
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_bank_questions WHERE owner_id = ? "
                "AND deleted_at IS NOT NULL ORDER BY deleted_at DESC LIMIT ?",
                (owner_id, max(1, min(limit, 200))),
            ).fetchall()
        return {"total": len(rows), "items": [self._question_row(row) for row in rows]}

    def restore_question(self, owner_id: str, question_id: str) -> dict[str, Any] | None:
        question = None
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM exam_bank_questions WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (question_id, owner_id),
            ).fetchone()
            if row is not None:
                question = self._question_row(row)
        if question is None:
            raise ExamBankNotFoundError("回收站中没有这道题")
        try:
            with self._connect() as db:
                db.execute(
                    "UPDATE exam_bank_questions SET deleted_at = NULL, purge_at = NULL, "
                    "updated_at = ? WHERE id = ? AND owner_id = ?",
                    (_now(), question_id, owner_id),
                )
                self._refresh_mastery_for_owner(db, owner_id)
        except sqlite3.IntegrityError as exc:
            raise ExamBankConflictError("题库中已有相同题目，无法恢复") from exc
        return self.get_question(owner_id, question_id)

    def purge_question(self, owner_id: str, question_id: str) -> bool:
        with self._connect() as db:
            row = db.execute(
                "SELECT id FROM exam_bank_questions WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (question_id, owner_id),
            ).fetchone()
            if row is None:
                return False
            db.execute("DELETE FROM exam_question_tags WHERE question_id = ?", (question_id,))
            db.execute("DELETE FROM exam_bank_questions WHERE id = ? AND owner_id = ?", (question_id, owner_id))
            self._refresh_mastery_for_owner(db, owner_id)
        return True

    def purge_expired_questions(self, owner_id: str | None = None) -> int:
        now = _now()
        with self._connect() as db:
            if owner_id:
                rows = db.execute(
                    "SELECT id FROM exam_bank_questions WHERE owner_id = ? "
                    "AND deleted_at IS NOT NULL AND purge_at IS NOT NULL AND purge_at <= ?",
                    (owner_id, now),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT id FROM exam_bank_questions WHERE deleted_at IS NOT NULL "
                    "AND purge_at IS NOT NULL AND purge_at <= ?",
                    (now,),
                ).fetchall()
        count = 0
        for row in rows:
            owner = owner_id
            if not owner:
                with self._connect() as db:
                    owner_row = db.execute("SELECT owner_id FROM exam_bank_questions WHERE id = ?", (row["id"],)).fetchone()
                owner = owner_row["owner_id"] if owner_row else None
            if owner and self.purge_question(owner, row["id"]):
                count += 1
        return count

    def _refresh_mastery_for_owner(self, db: sqlite3.Connection, owner_id: str) -> None:
        # 掌握度缓存删除后由接口按需重算，避免这里反向依赖 analytics。
        db.execute("DELETE FROM exam_mastery_snapshots WHERE owner_id = ?", (owner_id,))

    def review_queue(self, owner_id: str) -> dict[str, Any]:
        """老师待审核/已撤回题目；published 不进入默认队列。"""
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_bank_questions WHERE owner_id = ? "
                "AND deleted_at IS NULL AND status IN ('draft', 'withdrawn') "
                "ORDER BY updated_at DESC LIMIT 100",
                (owner_id,),
            ).fetchall()
        return {"total": len(rows), "items": [self._question_row(row) for row in rows]}

    def create_attempt(
        self,
        *,
        owner_id: str,
        question_id: str,
        answer_text: str = "",
        is_correct: bool = False,
        score: float = 0.0,
        error_type: str = "",
        source: str = "practice",
        event_id: str | None = None,
    ) -> dict[str, Any]:
        event_id = event_id or _id("evt")
        with self._connect() as db:
            existing = db.execute(
                "SELECT * FROM exam_attempt_events WHERE id = ? AND owner_id = ?",
                (event_id, owner_id),
            ).fetchone()
            if existing is not None:
                return {**dict(existing), "duplicate": True}
            db.execute(
                "INSERT INTO exam_attempt_events "
                "(id, owner_id, question_id, answer_text, is_correct, score, error_type, source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event_id,
                    owner_id,
                    question_id,
                    answer_text[:4000],
                    1 if is_correct else 0,
                    max(0.0, min(1.0, float(score))),
                    normalize_tag(error_type),
                    source[:40],
                    _now(),
                ),
            )
            now = _now()
            question = db.execute(
                "SELECT review_interval_days FROM exam_bank_questions "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (question_id, owner_id),
            ).fetchone()
            current_days = int(question["review_interval_days"] or 0) if question else 0
            interval = _next_review_interval(current_days, is_correct)
            next_review = (
                datetime.now(timezone.utc) + timedelta(days=interval)
            ).isoformat(timespec="seconds")
            db.execute(
                "UPDATE exam_bank_questions SET review_interval_days = ?, "
                "review_count = review_count + 1, next_review_at = ?, "
                "last_reviewed_at = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (interval, next_review, now, now, question_id, owner_id),
            )
            row = db.execute(
                "SELECT * FROM exam_attempt_events WHERE id = ?", (event_id,)
            ).fetchone()
        return {**dict(row), "duplicate": False}

    def list_attempts(
        self, owner_id: str, *, question_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        params: list[Any] = [owner_id]
        clause = "owner_id = ?"
        if question_id:
            clause += " AND question_id = ?"
            params.append(question_id)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM exam_attempt_events WHERE {clause} "
                "ORDER BY created_at DESC LIMIT ?",
                (*params, max(1, min(limit, 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_due_questions(self, owner_id: str, *, limit: int = 30) -> dict[str, Any]:
        """只返回已经练过、到达复习时间的题；新题不自动塞进复习队列。"""
        now = _now()
        capped = max(1, min(limit, 100))
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_bank_questions WHERE owner_id = ? "
                "AND deleted_at IS NULL AND review_count > 0 "
                "AND (next_review_at IS NULL OR next_review_at <= ?) "
                "ORDER BY next_review_at ASC, updated_at ASC LIMIT ?",
                (owner_id, now, capped),
            ).fetchall()
        return {"total": len(rows), "items": [self._question_row(row) for row in rows]}

    def replace_mastery(self, owner_id: str, rows: list[dict[str, Any]]) -> None:
        now = _now()
        with self._connect() as db:
            db.execute("DELETE FROM exam_mastery_snapshots WHERE owner_id = ?", (owner_id,))
            for item in rows:
                db.execute(
                    "INSERT INTO exam_mastery_snapshots "
                    "(id, owner_id, knowledge_point, sample_size, correct_rate, mastery, algorithm_version, computed_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        _id("mastery"),
                        owner_id,
                        item["knowledge_point"],
                        int(item.get("sample_size", 0)),
                        float(item.get("correct_rate", 0.0)),
                        item.get("mastery", "insufficient_data"),
                        "v1",
                        now,
                    ),
                )

    def list_mastery(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_mastery_snapshots WHERE owner_id = ? "
                "ORDER BY correct_rate ASC, sample_size DESC",
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def replace_matches(
        self, owner_id: str, wrong_question_id: str, matches: list[dict[str, Any]]
    ) -> None:
        with self._connect() as db:
            db.execute(
                "DELETE FROM exam_matches WHERE owner_id = ? AND wrong_question_id = ?",
                (owner_id, wrong_question_id),
            )
            for item in matches:
                db.execute(
                    "INSERT INTO exam_matches "
                    "(id, owner_id, wrong_question_id, bank_question_id, score, reason_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        _id("match"),
                        owner_id,
                        wrong_question_id,
                        item["bank_question_id"],
                        float(item.get("score", 0.0)),
                        _json(item.get("reasons", [])),
                        _now(),
                    ),
                )

    def list_matches(self, owner_id: str, wrong_question_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_matches WHERE owner_id = ? AND wrong_question_id = ? "
                "ORDER BY score DESC",
                (owner_id, wrong_question_id),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["reasons"] = _loads(item.pop("reason_json", "[]"), [])
            result.append(item)
        return result

    def create_export(
        self,
        *,
        owner_id: str,
        fmt: str,
        filename: str,
        content: bytes,
        question_count: int,
    ) -> dict[str, Any]:
        export_id = _id("exp")
        path = self.exports_dir / f"{export_id}.{fmt}"
        try:
            path.write_bytes(content)
        except OSError as exc:
            raise ExamBankError("导出文件写入失败") from exc
        with self._connect() as db:
            db.execute(
                "INSERT INTO exam_exports "
                "(id, owner_id, format, status, filename, question_count, error, created_at) "
                "VALUES (?, ?, ?, 'ready', ?, ?, '', ?)",
                (export_id, owner_id, fmt, filename, question_count, _now()),
            )
        return {
            "export_id": export_id,
            "format": fmt,
            "status": "ready",
            "filename": filename,
            "question_count": question_count,
            "download_url": f"/api/v1/exam/exports/{export_id}/download",
        }

    def get_export(self, owner_id: str, export_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM exam_exports WHERE id = ? AND owner_id = ?",
                (export_id, owner_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def export_path(self, export_id: str, fmt: str) -> Path:
        return self.exports_dir / f"{export_id}.{fmt}"

    # ------------------------------------------------------------------
    # 批量图片识别任务
    # ------------------------------------------------------------------
    def create_ocr_job(self, *, owner_id: str, kind: str, filenames: list[str]) -> dict[str, Any]:
        job_id = _id("ocr")
        now = _now()
        with self._connect() as db:
            db.execute(
                "INSERT INTO exam_ocr_jobs "
                "(id, owner_id, kind, status, total_count, completed_count, failed_count, "
                "batch_id, error, created_at, updated_at) "
                "VALUES (?, ?, ?, 'queued', ?, 0, 0, '', '', ?, ?)",
                (job_id, owner_id, kind, len(filenames), now, now),
            )
            for index, filename in enumerate(filenames):
                db.execute(
                    "INSERT INTO exam_ocr_job_items "
                    "(id, job_id, filename, sort_order, status, draft_json, fingerprint, error, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'queued', '{}', '', '', ?, ?)",
                    (_id("ocri"), job_id, filename[:240], index, now, now),
                )
        return self.get_ocr_job(owner_id, job_id) or {}

    def fail_interrupted_ocr_jobs(self) -> int:
        """把因服务重启而中断的 OCR 任务标成失败，避免前端永远显示识别中。"""
        with self._connect() as db:
            jobs = db.execute(
                "SELECT id, total_count, completed_count FROM exam_ocr_jobs "
                "WHERE status IN ('queued', 'running')"
            ).fetchall()
            if not jobs:
                return 0
            ids = [job["id"] for job in jobs]
            placeholders = ",".join("?" for _ in ids)
            db.execute(
                f"UPDATE exam_ocr_jobs SET status = 'failed', "
                f"failed_count = MAX(total_count - completed_count, 0), "
                f"error = ? WHERE id IN ({placeholders})",
                ("服务重启，识别任务中断，请重新上传或重试", *ids),
            )
            db.execute(
                f"UPDATE exam_ocr_job_items SET status = 'failed', "
                f"error = CASE WHEN error = '' THEN ? ELSE error END "
                f"WHERE job_id IN ({placeholders}) "
                f"AND status IN ('queued', 'running')",
                ("服务重启，识别任务中断，请重新上传或重试", *ids),
            )
            db.commit()
            return len(jobs)

    def list_ocr_jobs(self, owner_id: str, *, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM exam_ocr_jobs WHERE owner_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (owner_id, max(1, min(limit, 30))),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_ocr_job(self, owner_id: str, job_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            job = db.execute(
                "SELECT * FROM exam_ocr_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            if job is None:
                return None
            items = db.execute(
                "SELECT * FROM exam_ocr_job_items WHERE job_id = ? "
                "ORDER BY sort_order, created_at, id",
                (job_id,),
            ).fetchall()
        data = dict(job)
        data["items"] = [self._ocr_item_row(item) for item in items]
        return data

    def update_ocr_item(
        self,
        item_id: str,
        *,
        status: str,
        draft: dict[str, Any] | None = None,
        fingerprint: str = "",
        error: str = "",
    ) -> None:
        now = _now()
        with self._connect() as db:
            if draft is None:
                db.execute(
                    "UPDATE exam_ocr_job_items SET status = ?, error = ?, updated_at = ? "
                    "WHERE id = ?",
                    (status, error[:500], now, item_id),
                )
            else:
                db.execute(
                    "UPDATE exam_ocr_job_items SET status = ?, draft_json = ?, "
                    "fingerprint = ?, error = ?, updated_at = ? WHERE id = ?",
                    (status, _json(draft), fingerprint, error[:500], now, item_id),
                )

    def add_ocr_item(
        self,
        job_id: str,
        filename: str,
        *,
        draft: dict[str, Any],
        fingerprint: str = "",
        status: str = "succeeded",
        error: str = "",
        after_item_id: str = "",
    ) -> str:
        """一张图被 AI 切成多题时，追加同一 job 的额外题目行。

        ``after_item_id`` 用当前锚点而不是全局尾部，保证第二张图的题
        不会插到第一张图的第二题前面。
        """
        item_id = _id("ocri")
        now = _now()
        with self._connect() as db:
            anchor = None
            if after_item_id:
                anchor = db.execute(
                    "SELECT sort_order FROM exam_ocr_job_items "
                    "WHERE id = ? AND job_id = ?",
                    (after_item_id, job_id),
                ).fetchone()
            if anchor is None:
                anchor = db.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) AS sort_order "
                    "FROM exam_ocr_job_items WHERE job_id = ?",
                    (job_id,),
                ).fetchone()
            sort_order = int(anchor["sort_order"] if anchor is not None else -1) + 1
            db.execute(
                "UPDATE exam_ocr_job_items SET sort_order = sort_order + 1 "
                "WHERE job_id = ? AND sort_order >= ?",
                (job_id, sort_order),
            )
            db.execute(
                "INSERT INTO exam_ocr_job_items "
                "(id, job_id, filename, sort_order, status, draft_json, fingerprint, error, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item_id,
                    job_id,
                    filename[:240],
                    sort_order,
                    status,
                    _json(draft),
                    fingerprint,
                    error[:500],
                    now,
                    now,
                ),
            )
        return item_id

    def update_ocr_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        completed_count: int | None = None,
        failed_count: int | None = None,
        batch_id: str | None = None,
        error: str | None = None,
    ) -> None:
        fields: list[str] = []
        params: list[Any] = []
        for name, value in (
            ("status", status),
            ("completed_count", completed_count),
            ("failed_count", failed_count),
            ("batch_id", batch_id),
            ("error", error[:500] if error is not None else None),
        ):
            if value is not None:
                fields.append(f"{name} = ?")
                params.append(value)
        if not fields:
            return
        fields.append("updated_at = ?")
        params.extend([_now(), job_id])
        with self._connect() as db:
            db.execute(
                f"UPDATE exam_ocr_jobs SET {', '.join(fields)} WHERE id = ?",
                tuple(params),
            )

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _refresh_batch_counts(self, db: sqlite3.Connection, batch_id: str) -> None:
        rows = db.execute(
            "SELECT status, COUNT(*) AS count FROM exam_import_items "
            "WHERE batch_id = ? GROUP BY status",
            (batch_id,),
        ).fetchall()
        counts = {row["status"]: row["count"] for row in rows}
        total = sum(counts.values())
        db.execute(
            "UPDATE exam_import_batches SET total_count = ?, valid_count = ?, "
            "invalid_count = ?, duplicate_count = ? WHERE id = ?",
            (
                total,
                counts.get("valid", 0),
                counts.get("invalid", 0),
                counts.get("duplicate", 0),
                batch_id,
            ),
        )

    def _insert_tags(
        self, db: sqlite3.Connection, owner_id: str, question_id: str, draft: QuestionDraft
    ) -> None:
        tags: list[tuple[str, str]] = []
        tags.extend(("knowledge_point", tag) for tag in draft.knowledge_points)
        tags.extend(("error_type", tag) for tag in draft.error_types)
        tags.append(("difficulty", draft.difficulty))
        tags.extend(("custom", tag) for tag in draft.tags)
        for tag_type, raw_value in tags:
            value = normalize_tag(raw_value)
            if not value:
                continue
            db.execute(
                "INSERT OR IGNORE INTO exam_tag_defs (id, owner_id, tag_type, name, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (_id("tag"), owner_id, tag_type, value, _now()),
            )
            db.execute(
                "INSERT OR IGNORE INTO exam_question_tags (question_id, tag_type, tag_value) "
                "VALUES (?, ?, ?)",
                (question_id, tag_type, value),
            )

    def _batch_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["mapping"] = _loads(data.pop("mapping_json", "{}"), {})
        return data

    def _item_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["payload"] = _loads(data.pop("payload_json", "{}"), {})
        data["raw"] = _loads(data.pop("raw_json", "{}"), {})
        data["errors"] = _loads(data.pop("errors_json", "[]"), [])
        data["warnings"] = _loads(data.pop("warnings_json", "[]"), [])
        return data

    def _ocr_item_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["draft"] = _loads(data.pop("draft_json", "{}"), {})
        return data

    def _question_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for source, target, fallback in (
            ("options_json", "options", []),
            ("knowledge_points_json", "knowledge_points", []),
            ("error_types_json", "error_types", []),
            ("tags_json", "tags", []),
            ("media_json", "media", []),
            ("embedding_json", "embedding", []),
        ):
            data[target] = _loads(data.pop(source, ""), fallback)
        return data
