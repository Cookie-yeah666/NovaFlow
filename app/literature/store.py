"""SQLite-backed literature state independent from ``GuestDemoState``."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from app.literature.catalog import PAPER_BY_ID
from app.literature.errors import (
    LiteratureHighlightNotFoundError,
    LiteratureInputError,
    LiteratureNoteNotFoundError,
    LiteraturePaperNotFoundError,
    LiteratureStoreError,
    LiteratureTranslationCapacityError,
    LiteratureTranslationJobConflictError,
)


SEED_PAPER_ID = "paper-1"
SEED_NOTE_ID = "paper-note-seed-1"
NOTE_SECTIONS = frozenset({"question", "method", "evidence", "limitation"})
TRANSLATION_JOB_STATUSES = frozenset(
    {"queued", "running", "completed", "failed", "cancelled"}
)
TRANSLATION_TERMINAL_STATUSES = frozenset(
    {"completed", "failed", "cancelled"}
)
TRANSLATION_ACTIVE_STATUSES = frozenset({"queued", "running"})
SCHEMA_VERSION = 7
BUILTIN_PAPER_IDS = tuple(f"paper-{index}" for index in range(1, 7))


def normalize_doi(value: Any) -> str:
    normalized = str(value or "").strip().casefold()
    normalized = re.sub(
        r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)",
        "",
        normalized,
    ).rstrip(" .;,")
    return normalized if re.match(r"^10\.\d{4,9}/\S+$", normalized) else ""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _note_id() -> str:
    return f"paper-note-{uuid.uuid4().hex[:12]}"


def _local_id() -> str:
    return f"local-paper-{uuid.uuid4().hex[:12]}"


def _translation_job_id() -> str:
    return f"translation-job-{uuid.uuid4().hex[:16]}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


class LiteratureStore:
    """Persistent, owner-scoped literature state.

    A separate database keeps paper saves and notes out of the legacy demo
    state.  The legacy importer is explicit so integration can copy anonymous
    state once without making this store depend on CYQ's implementation.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _init_schema(self) -> None:
        try:
            with self._connect() as db:
                current_version = int(
                    db.execute("PRAGMA user_version").fetchone()[0]
                )
                if current_version < SCHEMA_VERSION:
                    self._backup_before_migration(
                        db,
                        current_version,
                    )
                db.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS literature_owner_state (
                        owner_id TEXT PRIMARY KEY,
                        initialized_at TEXT NOT NULL,
                        initialized_from TEXT NOT NULL DEFAULT 'seed'
                    );

                    CREATE TABLE IF NOT EXISTS literature_saved (
                        owner_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, paper_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_saved_owner
                        ON literature_saved(owner_id, created_at DESC);

                    CREATE TABLE IF NOT EXISTS literature_notes (
                        owner_id TEXT NOT NULL,
                        note_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        section TEXT NOT NULL,
                        content TEXT NOT NULL,
                        source_url TEXT NOT NULL,
                        source_year INTEGER,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, note_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_notes_owner
                        ON literature_notes(owner_id, paper_id, created_at DESC);

                    CREATE TABLE IF NOT EXISTS literature_highlights (
                        owner_id TEXT NOT NULL,
                        highlight_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        quote TEXT NOT NULL,
                        start_offset INTEGER,
                        end_offset INTEGER,
                        color TEXT NOT NULL DEFAULT 'yellow',
                        note TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, highlight_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_highlights_owner
                        ON literature_highlights(owner_id, paper_id, created_at);

                    CREATE TABLE IF NOT EXISTS literature_pdf_annotations (
                        owner_id TEXT NOT NULL,
                        annotation_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        page_number INTEGER NOT NULL,
                        annotation_type TEXT NOT NULL CHECK (
                            annotation_type IN ('highlight', 'marker')
                        ),
                        color TEXT NOT NULL,
                        stroke_width REAL NOT NULL DEFAULT 2,
                        bbox_json TEXT NOT NULL DEFAULT '{}',
                        rects_json TEXT NOT NULL DEFAULT '[]',
                        path_json TEXT NOT NULL DEFAULT '[]',
                        selected_text TEXT NOT NULL DEFAULT '',
                        source_sha256 TEXT NOT NULL DEFAULT '',
                        coordinate_space TEXT NOT NULL DEFAULT 'pdf_page',
                        anchor_json TEXT NOT NULL DEFAULT '{}',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, annotation_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_pdf_annotations
                        ON literature_pdf_annotations(
                            owner_id, paper_id, page_number, created_at
                        );

                    CREATE TABLE IF NOT EXISTS literature_reading_progress (
                        owner_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        position_percent REAL NOT NULL DEFAULT 0,
                        anchor_text TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, paper_id)
                    );

                    CREATE TABLE IF NOT EXISTS literature_screening (
                        owner_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending',
                        reason TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, paper_id)
                    );

                    CREATE TABLE IF NOT EXISTS literature_collections (
                        owner_id TEXT NOT NULL,
                        collection_id TEXT NOT NULL,
                        name TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, collection_id)
                    );

                    CREATE TABLE IF NOT EXISTS literature_collection_items (
                        owner_id TEXT NOT NULL,
                        collection_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, collection_id, paper_id)
                    );

                    CREATE TABLE IF NOT EXISTS literature_local_papers (
                        owner_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        title TEXT NOT NULL,
                        authors_json TEXT NOT NULL DEFAULT '[]',
                        year INTEGER,
                        venue TEXT NOT NULL DEFAULT '',
                        citations INTEGER NOT NULL DEFAULT 0,
                        abstract TEXT NOT NULL DEFAULT '',
                        tags_json TEXT NOT NULL DEFAULT '[]',
                        method TEXT NOT NULL DEFAULT '',
                        evidence TEXT NOT NULL DEFAULT '',
                        limitation TEXT NOT NULL DEFAULT '',
                        domain TEXT NOT NULL DEFAULT '',
                        extension TEXT NOT NULL DEFAULT '',
                        full_text TEXT NOT NULL,
                        page_count INTEGER NOT NULL DEFAULT 1,
                        file_name TEXT NOT NULL,
                        file_type TEXT NOT NULL,
                        file_size INTEGER NOT NULL DEFAULT 0,
                        source_url TEXT NOT NULL DEFAULT '',
                        source_status TEXT NOT NULL DEFAULT 'local_file',
                        source_note TEXT NOT NULL DEFAULT '',
                        content_sha256 TEXT NOT NULL,
                        doi TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, paper_id),
                        UNIQUE(owner_id, content_sha256)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_local_owner
                        ON literature_local_papers(owner_id, created_at DESC);

                    CREATE TABLE IF NOT EXISTS literature_documents (
                        owner_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        original_path TEXT NOT NULL,
                        original_mime_type TEXT NOT NULL,
                        original_filename TEXT NOT NULL,
                        layout_json TEXT NOT NULL,
                        analysis_json TEXT NOT NULL DEFAULT '{}',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, paper_id)
                    );

                    CREATE TABLE IF NOT EXISTS literature_document_assets (
                        owner_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        asset_id TEXT NOT NULL,
                        relative_path TEXT NOT NULL,
                        mime_type TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        page_number INTEGER NOT NULL DEFAULT 1,
                        bbox_json TEXT NOT NULL DEFAULT '[]',
                        caption_block_id TEXT,
                        content_sha256 TEXT NOT NULL DEFAULT '',
                        width INTEGER NOT NULL DEFAULT 0,
                        height INTEGER NOT NULL DEFAULT 0,
                        is_decorative INTEGER NOT NULL DEFAULT 0,
                        placement TEXT NOT NULL DEFAULT 'embedded',
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, paper_id, asset_id)
                    );

                    CREATE TABLE IF NOT EXISTS literature_image_vision_cache (
                        owner_id TEXT NOT NULL,
                        image_sha256 TEXT NOT NULL,
                        prompt_version TEXT NOT NULL,
                        model_name TEXT NOT NULL,
                        analysis_json TEXT NOT NULL,
                        confidence REAL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (
                            owner_id, image_sha256, prompt_version, model_name
                        )
                    );

                    CREATE TABLE IF NOT EXISTS literature_translations (
                        owner_id TEXT NOT NULL,
                        translation_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        scope TEXT NOT NULL,
                        target_language TEXT NOT NULL,
                        source_sha256 TEXT NOT NULL,
                        translated_text TEXT NOT NULL,
                        chunk_count INTEGER NOT NULL DEFAULT 1,
                        provider TEXT NOT NULL DEFAULT '',
                        model_name TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (owner_id, translation_id),
                        UNIQUE(owner_id, paper_id, scope, target_language, source_sha256)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_translations_owner
                        ON literature_translations(owner_id, paper_id, updated_at DESC);

                    CREATE TABLE IF NOT EXISTS literature_translation_jobs (
                        owner_id TEXT NOT NULL,
                        job_id TEXT NOT NULL,
                        paper_id TEXT NOT NULL,
                        scope TEXT NOT NULL,
                        target_language TEXT NOT NULL,
                        source_sha256 TEXT NOT NULL,
                        source_text TEXT NOT NULL,
                        request_key TEXT NOT NULL,
                        worker_id TEXT,
                        status TEXT NOT NULL CHECK (
                            status IN (
                                'queued', 'running', 'completed',
                                'failed', 'cancelled'
                            )
                        ),
                        progress INTEGER NOT NULL DEFAULT 0,
                        chunk_count INTEGER NOT NULL DEFAULT 0,
                        completed_chunks INTEGER NOT NULL DEFAULT 0,
                        translated_chunks_json TEXT NOT NULL DEFAULT '{}',
                        translation_id TEXT,
                        error_code TEXT NOT NULL DEFAULT '',
                        error_message TEXT NOT NULL DEFAULT '',
                        attempt_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        started_at TEXT,
                        updated_at TEXT NOT NULL,
                        completed_at TEXT,
                        PRIMARY KEY (owner_id, job_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_literature_translation_jobs_owner
                        ON literature_translation_jobs(
                            owner_id, paper_id, updated_at DESC
                        );
                    CREATE UNIQUE INDEX IF NOT EXISTS
                        idx_literature_translation_jobs_active
                        ON literature_translation_jobs(owner_id, request_key)
                        WHERE status IN ('queued', 'running');

                    CREATE TABLE IF NOT EXISTS literature_translation_workers (
                        worker_id TEXT PRIMARY KEY,
                        started_at TEXT NOT NULL,
                        heartbeat_at TEXT NOT NULL
                    );
                    """
                )
                job_columns = {
                    row["name"]
                    for row in db.execute(
                        "PRAGMA table_info(literature_translation_jobs)"
                    ).fetchall()
                }
                if "worker_id" not in job_columns:
                    db.execute(
                        "ALTER TABLE literature_translation_jobs "
                        "ADD COLUMN worker_id TEXT"
                    )
                paper_columns = {
                    row["name"]
                    for row in db.execute(
                        "PRAGMA table_info(literature_local_papers)"
                    ).fetchall()
                }
                if "doi" not in paper_columns:
                    db.execute(
                        "ALTER TABLE literature_local_papers "
                        "ADD COLUMN doi TEXT NOT NULL DEFAULT ''"
                    )
                for row in db.execute(
                    "SELECT rowid, doi, source_url "
                    "FROM literature_local_papers"
                ).fetchall():
                    canonical = normalize_doi(row["doi"] or row["source_url"])
                    if canonical and canonical != row["doi"]:
                        db.execute(
                            "UPDATE literature_local_papers SET doi = ? "
                            "WHERE rowid = ?",
                            (canonical, row["rowid"]),
                        )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS idx_literature_local_doi "
                    "ON literature_local_papers(owner_id, doi)"
                )
                asset_columns = {
                    row["name"]
                    for row in db.execute(
                        "PRAGMA table_info(literature_document_assets)"
                    ).fetchall()
                }
                asset_column_definitions = {
                    "content_sha256": "TEXT NOT NULL DEFAULT ''",
                    "width": "INTEGER NOT NULL DEFAULT 0",
                    "height": "INTEGER NOT NULL DEFAULT 0",
                    "is_decorative": "INTEGER NOT NULL DEFAULT 0",
                    "placement": "TEXT NOT NULL DEFAULT 'embedded'",
                }
                for column_name, definition in asset_column_definitions.items():
                    if column_name in asset_columns:
                        continue
                    db.execute(
                        "ALTER TABLE literature_document_assets "
                        f"ADD COLUMN {column_name} {definition}"
                    )
                annotation_columns = {
                    row["name"]
                    for row in db.execute(
                        "PRAGMA table_info(literature_pdf_annotations)"
                    ).fetchall()
                }
                if "coordinate_space" not in annotation_columns:
                    db.execute(
                        "ALTER TABLE literature_pdf_annotations "
                        "ADD COLUMN coordinate_space TEXT NOT NULL "
                        "DEFAULT 'pdf_page'"
                    )
                if "anchor_json" not in annotation_columns:
                    db.execute(
                        "ALTER TABLE literature_pdf_annotations "
                        "ADD COLUMN anchor_json TEXT NOT NULL DEFAULT '{}'"
                    )
                db.execute(
                    "UPDATE literature_translation_jobs SET status = 'queued' "
                    "WHERE status = 'retrying'"
                )
                db.execute(
                    "DROP INDEX IF EXISTS idx_literature_translation_jobs_active"
                )
                db.execute(
                    "CREATE UNIQUE INDEX idx_literature_translation_jobs_active "
                    "ON literature_translation_jobs(owner_id, request_key) "
                    "WHERE status IN ('queued', 'running')"
                )
                db.executescript(
                    """
                    CREATE TRIGGER IF NOT EXISTS
                        trg_literature_translation_job_insert
                    BEFORE INSERT ON literature_translation_jobs
                    WHEN NEW.status <> 'queued'
                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'invalid_initial_translation_job_status'
                        );
                    END;

                    CREATE TRIGGER IF NOT EXISTS
                        trg_literature_translation_job_transition
                    BEFORE UPDATE OF status ON literature_translation_jobs
                    WHEN NEW.status <> OLD.status
                    AND NOT (
                        (OLD.status = 'queued' AND NEW.status IN (
                            'running', 'cancelled'
                        ))
                        OR (OLD.status = 'running' AND NEW.status IN (
                            'completed', 'failed', 'cancelled'
                        ))
                        OR (OLD.status = 'failed' AND NEW.status = 'queued')
                    )
                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'invalid_translation_job_transition'
                        );
                    END;
                    """
                )
                try:
                    self._create_full_text_index(db)
                except sqlite3.OperationalError:
                    # Search falls back to owner-scoped application scanning
                    # when this SQLite build lacks FTS5/trigram support.
                    pass
                if current_version < 7:
                    db.execute(
                        "DELETE FROM literature_saved WHERE paper_id IN "
                        f"({','.join('?' for _ in BUILTIN_PAPER_IDS)})",
                        BUILTIN_PAPER_IDS,
                    )
                    db.execute(
                        "DELETE FROM literature_notes WHERE paper_id IN "
                        f"({','.join('?' for _ in BUILTIN_PAPER_IDS)})",
                        BUILTIN_PAPER_IDS,
                    )
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                db.commit()
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "initialize"}) from exc

    def _backup_before_migration(
        self,
        db: sqlite3.Connection,
        current_version: int,
    ) -> None:
        backup_path = self.path.with_name(
            f"{self.path.stem}.pre-v{current_version}.bak{self.path.suffix}"
        )
        if backup_path.exists():
            return
        with sqlite3.connect(backup_path) as backup:
            db.backup(backup)
            backup.commit()

    @staticmethod
    def _create_full_text_index(db: sqlite3.Connection) -> None:
        db.executescript(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS literature_paper_fts USING fts5(
                title,
                abstract,
                authors_json,
                full_text,
                tags_json,
                domain,
                content='literature_local_papers',
                content_rowid='rowid',
                tokenize='trigram'
            );

            CREATE TRIGGER IF NOT EXISTS literature_paper_fts_insert
            AFTER INSERT ON literature_local_papers BEGIN
                INSERT INTO literature_paper_fts(
                    rowid, title, abstract, authors_json,
                    full_text, tags_json, domain
                ) VALUES (
                    new.rowid, new.title, new.abstract, new.authors_json,
                    new.full_text, new.tags_json, new.domain
                );
            END;

            CREATE TRIGGER IF NOT EXISTS literature_paper_fts_delete
            AFTER DELETE ON literature_local_papers BEGIN
                INSERT INTO literature_paper_fts(
                    literature_paper_fts, rowid, title, abstract,
                    authors_json, full_text, tags_json, domain
                ) VALUES (
                    'delete', old.rowid, old.title, old.abstract,
                    old.authors_json, old.full_text, old.tags_json, old.domain
                );
            END;

            CREATE TRIGGER IF NOT EXISTS literature_paper_fts_update
            AFTER UPDATE ON literature_local_papers BEGIN
                INSERT INTO literature_paper_fts(
                    literature_paper_fts, rowid, title, abstract,
                    authors_json, full_text, tags_json, domain
                ) VALUES (
                    'delete', old.rowid, old.title, old.abstract,
                    old.authors_json, old.full_text, old.tags_json, old.domain
                );
                INSERT INTO literature_paper_fts(
                    rowid, title, abstract, authors_json,
                    full_text, tags_json, domain
                ) VALUES (
                    new.rowid, new.title, new.abstract, new.authors_json,
                    new.full_text, new.tags_json, new.domain
                );
            END;
            """
        )
        local_rows = int(
            db.execute(
                "SELECT COUNT(*) FROM literature_local_papers"
            ).fetchone()[0]
        )
        try:
            indexed_rows = int(
                db.execute(
                    "SELECT COUNT(*) FROM literature_paper_fts_docsize"
                ).fetchone()[0]
            )
        except sqlite3.OperationalError:
            indexed_rows = -1
        if indexed_rows != local_rows:
            db.execute(
                "INSERT INTO literature_paper_fts(literature_paper_fts) "
                "VALUES ('rebuild')"
            )

    def initialize_owner(self, owner_id: str, *, seed: bool = False) -> bool:
        """Initialize an owner once and optionally apply the legacy seed state."""
        now = _now()
        try:
            with self._connect() as db:
                inserted = db.execute(
                    "INSERT OR IGNORE INTO literature_owner_state "
                    "(owner_id, initialized_at, initialized_from) VALUES (?, ?, ?)",
                    (owner_id, now, "seed" if seed else "legacy"),
                )
                if inserted.rowcount == 0:
                    return False
                if seed:
                    paper = PAPER_BY_ID[SEED_PAPER_ID]
                    db.execute(
                        "INSERT OR IGNORE INTO literature_saved "
                        "(owner_id, paper_id, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?)",
                        (owner_id, SEED_PAPER_ID, now, now),
                    )
                    db.execute(
                        "INSERT OR IGNORE INTO literature_notes "
                        "(owner_id, note_id, paper_id, section, content, "
                        "source_url, source_year, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            owner_id,
                            SEED_NOTE_ID,
                            SEED_PAPER_ID,
                            "question",
                            "开头先区分编码器、解码器和自注意力三种结构。",
                            paper["url"],
                            paper["year"],
                            now,
                            now,
                        ),
                    )
                db.commit()
                return True
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "initialize_owner"}) from exc

    def list_saved(self, owner_id: str) -> list[dict[str, Any]]:
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT paper_id, created_at, updated_at FROM literature_saved "
                    "WHERE owner_id = ? ORDER BY created_at DESC, paper_id",
                    (owner_id,),
                ).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "list_saved"}) from exc

    def is_saved(self, owner_id: str, paper_id: str) -> bool:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT 1 FROM literature_saved "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                ).fetchone()
            return row is not None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "is_saved"}) from exc

    def create_local_paper(self, owner_id: str, paper: dict[str, Any]) -> dict[str, Any]:
        self.initialize_owner(owner_id)
        now = _now()
        doi = normalize_doi(paper.get("doi") or paper.get("source_url"))
        existing = self.get_local_paper(
            owner_id,
            paper_id="",
            content_sha256=paper["content_sha256"],
        )
        if existing is None and doi:
            existing = self.get_local_paper(owner_id, paper_id="", doi=doi)
        if existing is not None:
            with self._connect() as db:
                db.execute(
                    "INSERT OR IGNORE INTO literature_saved "
                    "(owner_id, paper_id, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (owner_id, existing["paper_id"], now, now),
                )
            return {**existing, "duplicate": True}
        paper_id = paper.get("paper_id") or _local_id()
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_local_papers "
                    "(owner_id, paper_id, title, authors_json, year, venue, citations, "
                    "abstract, tags_json, method, evidence, limitation, domain, extension, "
                    "full_text, page_count, file_name, file_type, file_size, source_url, "
                    "source_status, source_note, content_sha256, doi, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        owner_id,
                        paper_id,
                        paper["title"],
                        _json(paper.get("authors", [])),
                        paper.get("year"),
                        paper.get("venue", ""),
                        int(paper.get("citations", 0)),
                        paper.get("abstract", ""),
                        _json(paper.get("tags", [])),
                        paper.get("method", ""),
                        paper.get("evidence", ""),
                        paper.get("limitation", ""),
                        paper.get("domain", ""),
                        paper.get("extension", ""),
                        paper["full_text"],
                        int(paper.get("page_count", 1)),
                        paper["file_name"],
                        paper["file_type"],
                        int(paper.get("file_size", 0)),
                        paper.get("source_url", ""),
                        paper.get("source_status", "local_file"),
                        paper.get("source_note", ""),
                        paper["content_sha256"],
                        doi,
                        now,
                        now,
                    ),
                )
                db.execute(
                    "INSERT OR IGNORE INTO literature_saved "
                    "(owner_id, paper_id, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (owner_id, paper_id, now, now),
                )
            created = self.get_local_paper(owner_id, paper_id=paper_id)
            if created is None:
                raise LiteratureStoreError(
                    detail={"operation": "read_created_local_paper"}
                )
            return {**created, "duplicate": False}
        except LiteratureStoreError:
            raise
        except sqlite3.IntegrityError as exc:
            raise LiteratureStoreError(
                "数据库拒绝非法翻译任务状态迁移"
            ) from exc
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "create_local_paper"}
            ) from exc

    def list_local_papers(
        self,
        owner_id: str,
        *,
        include_full_text: bool = False,
    ) -> list[dict[str, Any]]:
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT * FROM literature_local_papers "
                    "WHERE owner_id = ? ORDER BY created_at DESC, paper_id",
                    (owner_id,),
                ).fetchall()
            return [
                self._local_paper_row(row, include_full_text=include_full_text)
                for row in rows
            ]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "list_local_papers"}
            ) from exc

    def get_local_paper(
        self,
        owner_id: str,
        *,
        paper_id: str = "",
        content_sha256: str = "",
        doi: str = "",
        include_full_text: bool = True,
    ) -> dict[str, Any] | None:
        lookup_fields = {
            "paper_id": paper_id,
            "content_sha256": content_sha256,
            "doi": normalize_doi(doi),
        }
        active = [
            (field, value)
            for field, value in lookup_fields.items()
            if value
        ]
        if not active:
            return None
        clause = " AND ".join(f"{field} = ?" for field, _value in active)
        values = [value for _field, value in active]
        try:
            with self._connect() as db:
                row = db.execute(
                    f"SELECT * FROM literature_local_papers "
                    f"WHERE owner_id = ? AND {clause}",
                    (owner_id, *values),
                ).fetchone()
            return (
                self._local_paper_row(row, include_full_text=include_full_text)
                if row is not None
                else None
            )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_local_paper"}
            ) from exc

    def search_local_papers(
        self,
        owner_id: str,
        query: str,
        *,
        limit: int = 200,
    ) -> list[dict[str, Any]] | None:
        """Search the compatibility FTS index; ``None`` means scan fallback."""
        clean_query = " ".join(query.split())
        if len(clean_query) < 3:
            return None
        escaped_query = clean_query.replace('"', '""')
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT p.*, "
                    "bm25(literature_paper_fts, 8.0, 4.0, 2.0, 1.0, 2.0, 1.0) "
                    "AS search_rank, "
                    "snippet(literature_paper_fts, -1, '【', '】', ' … ', 36) "
                    "AS search_excerpt "
                    "FROM literature_paper_fts "
                    "JOIN literature_local_papers AS p "
                    "ON p.rowid = literature_paper_fts.rowid "
                    "WHERE literature_paper_fts MATCH ? AND p.owner_id = ? "
                    "ORDER BY search_rank, p.updated_at DESC "
                    "LIMIT ?",
                    (
                        f'"{escaped_query}"',
                        owner_id,
                        max(1, min(limit, 1000)),
                    ),
                ).fetchall()
            return [
                self._local_paper_row(row, include_full_text=False)
                for row in rows
            ]
        except sqlite3.Error:
            return None

    def get_paper_file(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any] | None:
        document = self.get_document(owner_id, paper_id)
        if document is None:
            return None
        root = self.path.parent.resolve()
        path = (root / document["original_path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        content = path.read_bytes()
        return {
            "owner_id": owner_id,
            "paper_id": paper_id,
            "file_name": document["original_filename"],
            "mime_type": document["original_mime_type"],
            "content_sha256": hashlib.sha256(content).hexdigest(),
            "byte_size": len(content),
            "content": content,
            "created_at": document["created_at"],
            "updated_at": document["updated_at"],
        }

    def save_document(
        self,
        owner_id: str,
        *,
        paper_id: str,
        original_path: str,
        original_mime_type: str,
        original_filename: str,
        layout: dict[str, Any],
        assets: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_documents "
                    "(owner_id, paper_id, original_path, original_mime_type, "
                    "original_filename, layout_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, paper_id) DO UPDATE SET "
                    "original_path = excluded.original_path, "
                    "original_mime_type = excluded.original_mime_type, "
                    "original_filename = excluded.original_filename, "
                    "layout_json = excluded.layout_json, "
                    "updated_at = excluded.updated_at",
                    (
                        owner_id,
                        paper_id,
                        original_path,
                        original_mime_type,
                        original_filename,
                        _json(layout),
                        now,
                        now,
                    ),
                )
                db.execute(
                    "DELETE FROM literature_document_assets "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.executemany(
                    "INSERT INTO literature_document_assets "
                    "(owner_id, paper_id, asset_id, relative_path, mime_type, "
                    "kind, page_number, bbox_json, caption_block_id, "
                    "content_sha256, width, height, is_decorative, placement, "
                    "created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            owner_id,
                            paper_id,
                            item["asset_id"],
                            item["relative_path"],
                            item["mime_type"],
                            item["kind"],
                            int(item.get("page_number") or 1),
                            _json(item.get("bbox") or []),
                            item.get("caption_block_id"),
                            item.get("content_sha256", ""),
                            int(item.get("width") or 0),
                            int(item.get("height") or 0),
                            int(bool(item.get("is_decorative"))),
                            item.get("placement", "embedded"),
                            now,
                        )
                        for item in assets
                    ],
                )
            document = self.get_document(owner_id, paper_id)
            if document is None:
                raise LiteratureStoreError(
                    detail={"operation": "read_saved_document"}
                )
            return document
        except LiteratureStoreError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "save_document"}
            ) from exc

    def update_local_paper_content(
        self,
        owner_id: str,
        paper_id: str,
        fields: dict[str, Any],
    ) -> None:
        allowed = {
            "full_text",
            "page_count",
            "abstract",
            "method",
            "evidence",
            "limitation",
            "file_name",
            "file_type",
            "file_size",
            "source_url",
            "source_status",
            "source_note",
            "doi",
            "content_sha256",
        }
        updates = {
            key: value for key, value in fields.items() if key in allowed
        }
        if not updates:
            return
        assignments = [f"{key} = ?" for key in updates]
        assignments.append("updated_at = ?")
        params = [*updates.values(), _now(), owner_id, paper_id]
        try:
            with self._connect() as db:
                db.execute(
                    f"UPDATE literature_local_papers SET "
                    f"{', '.join(assignments)} "
                    f"WHERE owner_id = ? AND paper_id = ?",
                    tuple(params),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "update_local_paper_content"}
            ) from exc

    def get_document(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT paper_id, original_path, original_mime_type, "
                    "original_filename, layout_json, analysis_json, created_at, "
                    "updated_at FROM literature_documents "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                ).fetchone()
                asset_rows = db.execute(
                    "SELECT asset_id, relative_path, mime_type, kind, "
                    "page_number, bbox_json, caption_block_id, content_sha256, "
                    "width, height, is_decorative, placement "
                    "FROM literature_document_assets "
                    "WHERE owner_id = ? AND paper_id = ? "
                    "ORDER BY page_number, kind, asset_id",
                    (owner_id, paper_id),
                ).fetchall()
            if row is None:
                return None
            data = dict(row)
            data["layout"] = _loads(data.pop("layout_json", "{}"), {})
            data["analysis"] = _loads(data.pop("analysis_json", "{}"), {})
            data["assets"] = {
                item["asset_id"]: {
                    **dict(item),
                    "bbox": _loads(item["bbox_json"], []),
                }
                for item in asset_rows
            }
            for item in data["assets"].values():
                item.pop("bbox_json", None)
                item["is_decorative"] = bool(item.get("is_decorative"))
            return data
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_document"}
            ) from exc

    def save_document_analysis(
        self,
        owner_id: str,
        paper_id: str,
        analysis: dict[str, Any],
        *,
        layout: dict[str, Any] | None = None,
    ) -> None:
        fields = ["analysis_json = ?", "updated_at = ?"]
        params: list[Any] = [_json(analysis), _now()]
        if layout is not None:
            fields.append("layout_json = ?")
            params.append(_json(layout))
        params.extend([owner_id, paper_id])
        try:
            with self._connect() as db:
                db.execute(
                    f"UPDATE literature_documents SET {', '.join(fields)} "
                    f"WHERE owner_id = ? AND paper_id = ?",
                    tuple(params),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "save_document_analysis"}
            ) from exc

    def get_image_vision_cache(
        self,
        owner_id: str,
        *,
        image_sha256: str,
        prompt_version: str,
        model_name: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT analysis_json, confidence, updated_at "
                    "FROM literature_image_vision_cache "
                    "WHERE owner_id = ? AND image_sha256 = ? "
                    "AND prompt_version = ? AND model_name = ?",
                    (
                        owner_id,
                        image_sha256,
                        prompt_version,
                        model_name,
                    ),
                ).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["analysis"] = _loads(data.pop("analysis_json"), {})
            return data
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_image_vision_cache"}
            ) from exc

    def save_image_vision_cache(
        self,
        owner_id: str,
        *,
        image_sha256: str,
        prompt_version: str,
        model_name: str,
        analysis: dict[str, Any],
        confidence: float | None,
    ) -> None:
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_image_vision_cache "
                    "(owner_id, image_sha256, prompt_version, model_name, "
                    "analysis_json, confidence, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, image_sha256, prompt_version, model_name) "
                    "DO UPDATE SET analysis_json = excluded.analysis_json, "
                    "confidence = excluded.confidence, "
                    "updated_at = excluded.updated_at",
                    (
                        owner_id,
                        image_sha256,
                        prompt_version,
                        model_name,
                        _json(analysis),
                        confidence,
                        _now(),
                    ),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "save_image_vision_cache"}
            ) from exc

    def prune_image_vision_cache(
        self,
        *,
        retention_days: int = 30,
    ) -> None:
        cutoff = (
            datetime.now().astimezone()
            - timedelta(days=max(1, retention_days))
        ).isoformat(timespec="seconds")
        try:
            with self._connect() as db:
                db.execute(
                    "DELETE FROM literature_image_vision_cache "
                    "WHERE updated_at < ?",
                    (cutoff,),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "prune_image_vision_cache"}
            ) from exc

    def delete_local_paper(self, owner_id: str, paper_id: str) -> bool:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT 1 FROM literature_local_papers "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                ).fetchone()
                if row is None:
                    return False
                db.execute(
                    "DELETE FROM literature_saved WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_notes WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_translations "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_document_assets "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_documents "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_highlights "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_pdf_annotations "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_reading_progress "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.execute(
                    "DELETE FROM literature_local_papers "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
            return True
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "delete_local_paper"}
            ) from exc

    def toggle_saved(self, owner_id: str, paper_id: str) -> tuple[bool, str]:
        if self._paper_source(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        self.initialize_owner(owner_id)
        now = _now()
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT 1 FROM literature_saved "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                ).fetchone()
                if row is not None:
                    db.execute(
                        "DELETE FROM literature_saved "
                        "WHERE owner_id = ? AND paper_id = ?",
                        (owner_id, paper_id),
                    )
                    db.commit()
                    return False, now
                db.execute(
                    "INSERT INTO literature_saved "
                    "(owner_id, paper_id, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (owner_id, paper_id, now, now),
                )
                db.commit()
                return True, now
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "toggle_saved"}) from exc

    def remove_saved(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        if self._paper_source(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        self.initialize_owner(owner_id)
        now = _now()
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "DELETE FROM literature_saved "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                )
                db.commit()
                return {
                    "paper_id": paper_id,
                    "saved": False,
                    "removed": cursor.rowcount > 0,
                    "updated_at": now,
                }
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "remove_saved"}) from exc

    def add_note(
        self,
        owner_id: str,
        *,
        paper_id: str,
        section: str,
        content: str,
    ) -> dict[str, Any]:
        paper = self._paper_source(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        if section not in NOTE_SECTIONS:
            raise LiteratureInputError("笔记类型不支持")
        clean_content = content.strip()
        if not clean_content:
            raise LiteratureInputError("笔记内容不能为空")
        self.initialize_owner(owner_id)
        now = _now()
        note = {
            "note_id": _note_id(),
            "paper_id": paper_id,
            "section": section,
            "content": clean_content,
            "source_url": paper["url"],
            "source_year": paper["year"],
            "created_at": now,
            "updated_at": now,
        }
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_notes "
                    "(owner_id, note_id, paper_id, section, content, source_url, "
                    "source_year, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        owner_id,
                        note["note_id"],
                        note["paper_id"],
                        note["section"],
                        note["content"],
                        note["source_url"],
                        note["source_year"],
                        note["created_at"],
                        note["updated_at"],
                    ),
                )
                db.commit()
            return note
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "add_note"}) from exc

    def list_notes(
        self,
        owner_id: str,
        *,
        paper_id: str | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = [owner_id]
        clause = "owner_id = ?"
        if paper_id is not None:
            clause += " AND paper_id = ?"
            params.append(paper_id)
        try:
            with self._connect() as db:
                rows = db.execute(
                    f"SELECT note_id, paper_id, section, content, source_url, "
                    f"source_year, created_at, updated_at FROM literature_notes "
                    f"WHERE {clause} ORDER BY created_at DESC, note_id",
                    tuple(params),
                ).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "list_notes"}) from exc

    def delete_note(self, owner_id: str, note_id: str) -> None:
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "DELETE FROM literature_notes "
                    "WHERE owner_id = ? AND note_id = ?",
                    (owner_id, note_id),
                )
                db.commit()
                if cursor.rowcount == 0:
                    raise LiteratureNoteNotFoundError()
        except LiteratureNoteNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "delete_note"}) from exc

    def add_highlight(
        self,
        owner_id: str,
        *,
        paper_id: str,
        quote: str,
        start_offset: int | None,
        end_offset: int | None,
        color: str,
        note: str,
    ) -> dict[str, Any]:
        if self._paper_source(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        now = _now()
        item = {
            "highlight_id": f"highlight-{uuid.uuid4().hex[:12]}",
            "paper_id": paper_id,
            "quote": quote,
            "start_offset": start_offset,
            "end_offset": end_offset,
            "color": color,
            "note": note,
            "created_at": now,
            "updated_at": now,
        }
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_highlights "
                    "(owner_id, highlight_id, paper_id, quote, start_offset, "
                    "end_offset, color, note, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        owner_id,
                        item["highlight_id"],
                        paper_id,
                        quote,
                        start_offset,
                        end_offset,
                        color,
                        note,
                        now,
                        now,
                    ),
                )
            return item
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "add_highlight"}) from exc

    def list_highlights(self, owner_id: str, paper_id: str) -> list[dict[str, Any]]:
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT highlight_id, paper_id, quote, start_offset, "
                    "end_offset, color, note, created_at, updated_at "
                    "FROM literature_highlights "
                    "WHERE owner_id = ? AND paper_id = ? "
                    "ORDER BY COALESCE(start_offset, 2147483647), created_at",
                    (owner_id, paper_id),
                ).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "list_highlights"}
            ) from exc

    def update_highlight(
        self,
        owner_id: str,
        highlight_id: str,
        *,
        color: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        fields: list[str] = []
        params: list[Any] = []
        if color is not None:
            fields.append("color = ?")
            params.append(color)
        if note is not None:
            fields.append("note = ?")
            params.append(note)
        if not fields:
            raise LiteratureInputError("高亮没有需要更新的内容")
        fields.append("updated_at = ?")
        params.extend([_now(), owner_id, highlight_id])
        try:
            with self._connect() as db:
                cursor = db.execute(
                    f"UPDATE literature_highlights SET {', '.join(fields)} "
                    f"WHERE owner_id = ? AND highlight_id = ?",
                    tuple(params),
                )
                if cursor.rowcount == 0:
                    raise LiteratureHighlightNotFoundError()
                row = db.execute(
                    "SELECT highlight_id, paper_id, quote, start_offset, "
                    "end_offset, color, note, created_at, updated_at "
                    "FROM literature_highlights "
                    "WHERE owner_id = ? AND highlight_id = ?",
                    (owner_id, highlight_id),
                ).fetchone()
            if row is None:
                raise LiteratureHighlightNotFoundError()
            return dict(row)
        except LiteratureHighlightNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "update_highlight"}
            ) from exc

    def delete_highlight(self, owner_id: str, highlight_id: str) -> None:
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "DELETE FROM literature_highlights "
                    "WHERE owner_id = ? AND highlight_id = ?",
                    (owner_id, highlight_id),
                )
                if cursor.rowcount == 0:
                    raise LiteratureHighlightNotFoundError()
        except LiteratureHighlightNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "delete_highlight"}
            ) from exc

    @staticmethod
    def _pdf_annotation_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["bbox"] = _loads(item.pop("bbox_json", "{}"), {})
        item["rects"] = _loads(item.pop("rects_json", "[]"), [])
        item["path"] = _loads(item.pop("path_json", "[]"), [])
        item["anchor"] = _loads(item.pop("anchor_json", "{}"), {})
        item.setdefault("coordinate_space", "pdf_page")
        return item

    def list_pdf_annotations(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_number: int | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = [owner_id, paper_id]
        page_clause = ""
        if page_number is not None:
            page_clause = " AND page_number = ?"
            params.append(page_number)
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT owner_id, annotation_id, paper_id, page_number, "
                    "annotation_type, color, stroke_width, bbox_json, "
                    "rects_json, path_json, selected_text, source_sha256, "
                    "coordinate_space, anchor_json, created_at, updated_at "
                    "FROM literature_pdf_annotations "
                    f"WHERE owner_id = ? AND paper_id = ?{page_clause} "
                    "ORDER BY page_number, created_at, annotation_id",
                    tuple(params),
                ).fetchall()
            return [self._pdf_annotation_row(row) for row in rows]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "list_pdf_annotations"}
            ) from exc

    def get_pdf_annotation(
        self,
        owner_id: str,
        annotation_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT owner_id, annotation_id, paper_id, page_number, "
                    "annotation_type, color, stroke_width, bbox_json, "
                    "rects_json, path_json, selected_text, source_sha256, "
                    "coordinate_space, anchor_json, created_at, updated_at "
                    "FROM literature_pdf_annotations "
                    "WHERE owner_id = ? AND annotation_id = ?",
                    (owner_id, annotation_id),
                ).fetchone()
            return self._pdf_annotation_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_pdf_annotation"}
            ) from exc

    def create_pdf_annotation(
        self,
        owner_id: str,
        *,
        annotation_id: str,
        paper_id: str,
        page_number: int,
        annotation_type: str,
        color: str,
        stroke_width: float,
        bbox: dict[str, float],
        rects: list[dict[str, float]],
        path: list[dict[str, float]],
        selected_text: str,
        source_sha256: str,
        coordinate_space: str = "pdf_page",
        anchor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_pdf_annotations "
                    "(owner_id, annotation_id, paper_id, page_number, "
                    "annotation_type, color, stroke_width, bbox_json, "
                    "rects_json, path_json, selected_text, source_sha256, "
                    "coordinate_space, anchor_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, annotation_id) DO UPDATE SET "
                    "paper_id = excluded.paper_id, "
                    "page_number = excluded.page_number, "
                    "annotation_type = excluded.annotation_type, "
                    "color = excluded.color, "
                    "stroke_width = excluded.stroke_width, "
                    "bbox_json = excluded.bbox_json, "
                    "rects_json = excluded.rects_json, "
                    "path_json = excluded.path_json, "
                    "selected_text = excluded.selected_text, "
                    "source_sha256 = excluded.source_sha256, "
                    "coordinate_space = excluded.coordinate_space, "
                    "anchor_json = excluded.anchor_json, "
                    "updated_at = excluded.updated_at",
                    (
                        owner_id,
                        annotation_id,
                        paper_id,
                        page_number,
                        annotation_type,
                        color,
                        stroke_width,
                        _json(bbox),
                        _json(rects),
                        _json(path),
                        selected_text,
                        source_sha256,
                        coordinate_space,
                        _json(anchor or {}),
                        now,
                        now,
                    ),
                )
            row = self.get_pdf_annotation(owner_id, annotation_id)
            if row is None:
                raise LiteratureStoreError(
                    detail={"operation": "read_created_pdf_annotation"}
                )
            return row
        except LiteratureStoreError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "create_pdf_annotation"}
            ) from exc

    def delete_pdf_annotation(
        self,
        owner_id: str,
        paper_id: str,
        annotation_id: str,
    ) -> dict[str, Any] | None:
        item = self.get_pdf_annotation(owner_id, annotation_id)
        if item is None or item.get("paper_id") != paper_id:
            return None
        try:
            with self._connect() as db:
                db.execute(
                    "DELETE FROM literature_pdf_annotations "
                    "WHERE owner_id = ? AND paper_id = ? AND annotation_id = ?",
                    (owner_id, paper_id, annotation_id),
                )
            return item
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "delete_pdf_annotation"}
            ) from exc

    def clear_pdf_annotations(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_number: int | None = None,
    ) -> list[dict[str, Any]]:
        removed = self.list_pdf_annotations(
            owner_id,
            paper_id,
            page_number=page_number,
        )
        try:
            with self._connect() as db:
                if page_number is None:
                    db.execute(
                        "DELETE FROM literature_pdf_annotations "
                        "WHERE owner_id = ? AND paper_id = ?",
                        (owner_id, paper_id),
                    )
                else:
                    db.execute(
                        "DELETE FROM literature_pdf_annotations "
                        "WHERE owner_id = ? AND paper_id = ? "
                        "AND page_number = ?",
                        (owner_id, paper_id, page_number),
                    )
            return removed
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "clear_pdf_annotations"}
            ) from exc

    def save_reading_progress(
        self,
        owner_id: str,
        *,
        paper_id: str,
        position_percent: float,
        anchor_text: str,
    ) -> dict[str, Any]:
        if self._paper_source(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        now = _now()
        capped = round(max(0.0, min(100.0, position_percent)), 2)
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_reading_progress "
                    "(owner_id, paper_id, position_percent, anchor_text, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, paper_id) DO UPDATE SET "
                    "position_percent = excluded.position_percent, "
                    "anchor_text = excluded.anchor_text, "
                    "updated_at = excluded.updated_at",
                    (owner_id, paper_id, capped, anchor_text[:500], now),
                )
            return {
                "paper_id": paper_id,
                "position_percent": capped,
                "anchor_text": anchor_text[:500],
                "updated_at": now,
            }
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "save_reading_progress"}
            ) from exc

    def get_reading_progress(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT paper_id, position_percent, anchor_text, updated_at "
                    "FROM literature_reading_progress "
                    "WHERE owner_id = ? AND paper_id = ?",
                    (owner_id, paper_id),
                ).fetchone()
            return dict(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_reading_progress"}
            ) from exc

    def set_screening(
        self,
        owner_id: str,
        *,
        paper_id: str,
        status: str,
        reason: str,
    ) -> dict[str, Any]:
        if self._paper_source(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_screening "
                    "(owner_id, paper_id, status, reason, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, paper_id) DO UPDATE SET "
                    "status = excluded.status, reason = excluded.reason, "
                    "updated_at = excluded.updated_at",
                    (owner_id, paper_id, status, reason[:2000], now),
                )
            return {
                "paper_id": paper_id,
                "status": status,
                "reason": reason[:2000],
                "updated_at": now,
            }
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "set_screening"}
            ) from exc

    def list_screening(self, owner_id: str) -> list[dict[str, Any]]:
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT paper_id, status, reason, updated_at "
                    "FROM literature_screening WHERE owner_id = ? "
                    "ORDER BY updated_at DESC",
                    (owner_id,),
                ).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "list_screening"}
            ) from exc

    def create_collection(
        self,
        owner_id: str,
        *,
        name: str,
        description: str,
    ) -> dict[str, Any]:
        now = _now()
        collection_id = f"collection-{uuid.uuid4().hex[:12]}"
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_collections "
                    "(owner_id, collection_id, name, description, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (owner_id, collection_id, name, description, now, now),
                )
            return {
                "collection_id": collection_id,
                "name": name,
                "description": description,
                "paper_ids": [],
                "count": 0,
                "created_at": now,
                "updated_at": now,
            }
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "create_collection"}
            ) from exc

    def list_collections(self, owner_id: str) -> list[dict[str, Any]]:
        try:
            with self._connect() as db:
                collections = db.execute(
                    "SELECT collection_id, name, description, created_at, updated_at "
                    "FROM literature_collections WHERE owner_id = ? "
                    "ORDER BY updated_at DESC",
                    (owner_id,),
                ).fetchall()
                items = db.execute(
                    "SELECT collection_id, paper_id FROM literature_collection_items "
                    "WHERE owner_id = ? ORDER BY created_at",
                    (owner_id,),
                ).fetchall()
            by_collection: dict[str, list[str]] = {}
            for item in items:
                by_collection.setdefault(item["collection_id"], []).append(
                    item["paper_id"]
                )
            return [
                {
                    **dict(collection),
                    "paper_ids": by_collection.get(
                        collection["collection_id"],
                        [],
                    ),
                    "count": len(
                        by_collection.get(collection["collection_id"], [])
                    ),
                }
                for collection in collections
            ]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "list_collections"}
            ) from exc

    def add_to_collection(
        self,
        owner_id: str,
        collection_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        if self._paper_source(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        try:
            with self._connect() as db:
                collection = db.execute(
                    "SELECT 1 FROM literature_collections "
                    "WHERE owner_id = ? AND collection_id = ?",
                    (owner_id, collection_id),
                ).fetchone()
                if collection is None:
                    raise LiteratureInputError("文献集合不存在")
                db.execute(
                    "INSERT OR IGNORE INTO literature_collection_items "
                    "(owner_id, collection_id, paper_id, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (owner_id, collection_id, paper_id, _now()),
                )
                db.execute(
                    "UPDATE literature_collections SET updated_at = ? "
                    "WHERE owner_id = ? AND collection_id = ?",
                    (_now(), owner_id, collection_id),
                )
            return {
                "collection_id": collection_id,
                "paper_id": paper_id,
                "added": True,
            }
        except LiteratureInputError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "add_to_collection"}
            ) from exc

    def remove_from_collection(
        self,
        owner_id: str,
        collection_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "DELETE FROM literature_collection_items "
                    "WHERE owner_id = ? AND collection_id = ? AND paper_id = ?",
                    (owner_id, collection_id, paper_id),
                )
            return {
                "collection_id": collection_id,
                "paper_id": paper_id,
                "removed": cursor.rowcount > 0,
            }
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "remove_from_collection"}
            ) from exc

    def delete_collection(self, owner_id: str, collection_id: str) -> bool:
        try:
            with self._connect() as db:
                db.execute(
                    "DELETE FROM literature_collection_items "
                    "WHERE owner_id = ? AND collection_id = ?",
                    (owner_id, collection_id),
                )
                cursor = db.execute(
                    "DELETE FROM literature_collections "
                    "WHERE owner_id = ? AND collection_id = ?",
                    (owner_id, collection_id),
                )
            return cursor.rowcount > 0
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "delete_collection"}
            ) from exc

    @staticmethod
    def _owner_count(
        db: sqlite3.Connection,
        table: str,
        owner_id: str,
    ) -> int:
        allowed = {
            "literature_saved",
            "literature_local_papers",
            "literature_notes",
            "literature_highlights",
            "literature_pdf_annotations",
            "literature_reading_progress",
            "literature_screening",
            "literature_collections",
            "literature_collection_items",
            "literature_translations",
            "literature_translation_jobs",
            "literature_documents",
            "literature_document_assets",
            "literature_image_vision_cache",
        }
        if table not in allowed:
            raise ValueError("unsupported literature count table")
        return int(
            db.execute(
                f"SELECT COUNT(*) FROM {table} WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()[0]
        )

    def data_health(self, owner_id: str) -> dict[str, Any]:
        """Return owner-scoped database diagnostics without exposing content."""
        try:
            with self._connect() as db:
                schema_version = int(
                    db.execute("PRAGMA user_version").fetchone()[0]
                )
                journal_mode = str(
                    db.execute("PRAGMA journal_mode").fetchone()[0]
                ).casefold()
                quick_check = str(
                    db.execute("PRAGMA quick_check").fetchone()[0]
                )
                table_counts = {
                    "saved": self._owner_count(
                        db, "literature_saved", owner_id
                    ),
                    "local_papers": self._owner_count(
                        db, "literature_local_papers", owner_id
                    ),
                    "notes": self._owner_count(
                        db, "literature_notes", owner_id
                    ),
                    "highlights": self._owner_count(
                        db, "literature_highlights", owner_id
                    ),
                    "pdf_annotations": self._owner_count(
                        db, "literature_pdf_annotations", owner_id
                    ),
                    "translations": self._owner_count(
                        db, "literature_translations", owner_id
                    ),
                    "translation_jobs": self._owner_count(
                        db, "literature_translation_jobs", owner_id
                    ),
                    "documents": self._owner_count(
                        db, "literature_documents", owner_id
                    ),
                    "document_assets": self._owner_count(
                        db, "literature_document_assets", owner_id
                    ),
                    "collections": self._owner_count(
                        db, "literature_collections", owner_id
                    ),
                    "screening": self._owner_count(
                        db, "literature_screening", owner_id
                    ),
                }
                try:
                    indexed_rows = int(
                        db.execute(
                            "SELECT COUNT(*) FROM literature_paper_fts_docsize"
                        ).fetchone()[0]
                    )
                    source_rows = int(
                        db.execute(
                            "SELECT COUNT(*) FROM literature_local_papers"
                        ).fetchone()[0]
                    )
                    search_index = {
                        "engine": "sqlite_fts5_trigram",
                        "status": (
                            "ready"
                            if indexed_rows == source_rows
                            else "stale"
                        ),
                        "indexed_rows": indexed_rows,
                        "source_rows": source_rows,
                    }
                except sqlite3.OperationalError:
                    search_index = {
                        "engine": "sqlite_scan",
                        "status": "available",
                        "fallback": "owner_scoped application scan",
                    }
                page_count = int(
                    db.execute("PRAGMA page_count").fetchone()[0]
                )
                page_size = int(
                    db.execute("PRAGMA page_size").fetchone()[0]
                )
            sidecar_bytes = sum(
                candidate.stat().st_size
                for candidate in (
                    self.path,
                    Path(f"{self.path}-wal"),
                    Path(f"{self.path}-shm"),
                )
                if candidate.exists()
            )
            return {
                "status": "healthy" if quick_check == "ok" else "degraded",
                "database": {
                    "schema_version": schema_version,
                    "journal_mode": journal_mode,
                    "wal_enabled": journal_mode == "wal",
                    "quick_check": quick_check,
                    "file_bytes": sidecar_bytes,
                    "logical_bytes": page_count * page_size,
                },
                "counts": table_counts,
                "search_index": search_index,
            }
        except (OSError, sqlite3.Error) as exc:
            raise LiteratureStoreError(
                detail={"operation": "data_health"}
            ) from exc

    def export_workspace(self, owner_id: str) -> dict[str, Any]:
        """Export owner-scoped literature records and preserved source files."""
        exported_at = _now()
        root = self.path.parent.resolve()
        try:
            with self._connect() as db:
                data: dict[str, list[dict[str, Any]]] = {
                    "saved": [
                        dict(row)
                        for row in db.execute(
                            "SELECT paper_id, created_at, updated_at "
                            "FROM literature_saved WHERE owner_id = ? "
                            "ORDER BY created_at, paper_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "local_papers": [
                        self._local_paper_row(
                            row,
                            include_full_text=True,
                        )
                        for row in db.execute(
                            "SELECT * FROM literature_local_papers "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, paper_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "notes": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_notes "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, note_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "highlights": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_highlights "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, highlight_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "pdf_annotations": [
                        self._pdf_annotation_row(row)
                        for row in db.execute(
                            "SELECT owner_id, annotation_id, paper_id, "
                            "page_number, annotation_type, color, stroke_width, "
                            "bbox_json, rects_json, path_json, selected_text, "
                            "source_sha256, coordinate_space, anchor_json, "
                            "created_at, updated_at "
                            "FROM literature_pdf_annotations "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, annotation_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "reading_progress": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_reading_progress "
                            "WHERE owner_id = ? ORDER BY paper_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "screening": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_screening "
                            "WHERE owner_id = ? ORDER BY updated_at, paper_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "collections": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_collections "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, collection_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "collection_items": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_collection_items "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, collection_id, paper_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "translations": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM literature_translations "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, translation_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "translation_jobs": [
                        self._translation_job_row(row)
                        for row in db.execute(
                            "SELECT * FROM literature_translation_jobs "
                            "WHERE owner_id = ? "
                            "ORDER BY created_at, job_id",
                            (owner_id,),
                        ).fetchall()
                    ],
                    "documents": [],
                }
                document_rows = db.execute(
                    "SELECT * FROM literature_documents "
                    "WHERE owner_id = ? ORDER BY created_at, paper_id",
                    (owner_id,),
                ).fetchall()
                for row in document_rows:
                    document = dict(row)
                    original_path = (
                        root / str(document.pop("original_path", ""))
                    ).resolve()
                    original = {
                        "file_name": document.get("original_filename", ""),
                        "mime_type": document.get(
                            "original_mime_type",
                            "application/octet-stream",
                        ),
                        "content_sha256": "",
                        "content_base64": "",
                    }
                    if (
                        original_path.is_relative_to(root)
                        and original_path.is_file()
                    ):
                        content = original_path.read_bytes()
                        original["content_sha256"] = hashlib.sha256(
                            content
                        ).hexdigest()
                        original["content_base64"] = base64.b64encode(
                            content
                        ).decode("ascii")
                    document["layout"] = _loads(
                        document.pop("layout_json", "{}"),
                        {},
                    )
                    document["analysis"] = _loads(
                        document.pop("analysis_json", "{}"),
                        {},
                    )
                    document["original_file"] = original
                    document["assets"] = [
                        {
                            **{
                                key: value
                                for key, value in dict(asset).items()
                                if key != "relative_path"
                            },
                            "bbox": _loads(asset["bbox_json"], []),
                        }
                        for asset in db.execute(
                            "SELECT * FROM literature_document_assets "
                            "WHERE owner_id = ? AND paper_id = ? "
                            "ORDER BY page_number, asset_id",
                            (owner_id, row["paper_id"]),
                        ).fetchall()
                    ]
                    data["documents"].append(document)
        except (OSError, sqlite3.Error) as exc:
            raise LiteratureStoreError(
                detail={"operation": "export_workspace"}
            ) from exc
        checksum = hashlib.sha256(
            json.dumps(
                data,
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            ).encode("utf-8")
        ).hexdigest()
        return {
            "manifest": {
                "format": "studyforge-literature-workspace",
                "version": 2,
                "schema_version": 1,
                "exported_at": exported_at,
                "sha256": checksum,
                "record_counts": {
                    key: len(value) for key, value in data.items()
                },
            },
            "data": data,
        }

    def find_translation(
        self,
        owner_id: str,
        *,
        paper_id: str,
        scope: str,
        target_language: str,
        source_sha256: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT translation_id, paper_id, scope, target_language, "
                    "source_sha256, translated_text, chunk_count, provider, "
                    "model_name, created_at, updated_at "
                    "FROM literature_translations "
                    "WHERE owner_id = ? AND paper_id = ? AND scope = ? "
                    "AND target_language = ? AND source_sha256 = ?",
                    (
                        owner_id,
                        paper_id,
                        scope,
                        target_language,
                        source_sha256,
                    ),
                ).fetchone()
            return dict(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "find_translation"}
            ) from exc

    def save_translation(
        self,
        owner_id: str,
        *,
        paper_id: str,
        scope: str,
        target_language: str,
        source_sha256: str,
        translated_text: str,
        chunk_count: int,
        provider: str,
        model_name: str,
    ) -> dict[str, Any]:
        now = _now()
        translation_id = f"translation-{uuid.uuid4().hex[:12]}"
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_translations "
                    "(owner_id, translation_id, paper_id, scope, target_language, "
                    "source_sha256, translated_text, chunk_count, provider, "
                    "model_name, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, paper_id, scope, target_language, source_sha256) "
                    "DO UPDATE SET translation_id = excluded.translation_id, "
                    "translated_text = excluded.translated_text, "
                    "chunk_count = excluded.chunk_count, provider = excluded.provider, "
                    "model_name = excluded.model_name, updated_at = excluded.updated_at",
                    (
                        owner_id,
                        translation_id,
                        paper_id,
                        scope,
                        target_language,
                        source_sha256,
                        translated_text,
                        chunk_count,
                        provider,
                        model_name,
                        now,
                        now,
                    ),
                )
                row = db.execute(
                    "SELECT translation_id, paper_id, scope, target_language, "
                    "source_sha256, translated_text, chunk_count, provider, "
                    "model_name, created_at, updated_at "
                    "FROM literature_translations "
                    "WHERE owner_id = ? AND paper_id = ? AND scope = ? "
                    "AND target_language = ? AND source_sha256 = ?",
                    (
                        owner_id,
                        paper_id,
                        scope,
                        target_language,
                        source_sha256,
                    ),
                ).fetchone()
            if row is None:
                raise LiteratureStoreError(
                    detail={"operation": "read_saved_translation"}
                )
            return dict(row)
        except LiteratureStoreError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "save_translation"}
            ) from exc

    def complete_translation_job(
        self,
        owner_id: str,
        job_id: str,
        *,
        worker_id: str,
        translated_text: str,
        chunk_count: int,
        provider: str,
        model_name: str,
    ) -> dict[str, Any]:
        now = _now()
        translation_id = f"translation-{uuid.uuid4().hex[:12]}"
        try:
            with self._connect() as db:
                job = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
                if job is None:
                    raise LiteratureTranslationJobConflictError(
                        "翻译任务不存在"
                    )
                if job["status"] != "running":
                    raise LiteratureTranslationJobConflictError(
                        f"任务当前为 {job['status']}，不能完成"
                    )
                if job["worker_id"] != worker_id:
                    raise LiteratureTranslationJobConflictError(
                        "翻译任务已由其他执行器接管"
                    )
                db.execute(
                    "INSERT INTO literature_translations "
                    "(owner_id, translation_id, paper_id, scope, target_language, "
                    "source_sha256, translated_text, chunk_count, provider, "
                    "model_name, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(owner_id, paper_id, scope, target_language, source_sha256) "
                    "DO UPDATE SET translation_id = excluded.translation_id, "
                    "translated_text = excluded.translated_text, "
                    "chunk_count = excluded.chunk_count, provider = excluded.provider, "
                    "model_name = excluded.model_name, updated_at = excluded.updated_at",
                    (
                        owner_id,
                        translation_id,
                        job["paper_id"],
                        job["scope"],
                        job["target_language"],
                        job["source_sha256"],
                        translated_text,
                        chunk_count,
                        provider,
                        model_name,
                        now,
                        now,
                    ),
                )
                translation = db.execute(
                    "SELECT translation_id, paper_id, scope, target_language, "
                    "source_sha256, translated_text, chunk_count, provider, "
                    "model_name, created_at, updated_at "
                    "FROM literature_translations "
                    "WHERE owner_id = ? AND paper_id = ? AND scope = ? "
                    "AND target_language = ? AND source_sha256 = ?",
                    (
                        owner_id,
                        job["paper_id"],
                        job["scope"],
                        job["target_language"],
                        job["source_sha256"],
                    ),
                ).fetchone()
                if translation is None:
                    raise LiteratureStoreError(
                        detail={"operation": "read_completed_translation"}
                    )
                cursor = db.execute(
                    "UPDATE literature_translation_jobs SET "
                    "status = 'completed', worker_id = NULL, progress = 100, "
                    "chunk_count = ?, completed_chunks = ?, "
                    "translation_id = ?, error_code = '', error_message = '', "
                    "updated_at = ?, completed_at = ? "
                    "WHERE owner_id = ? AND job_id = ? AND status = 'running' "
                    "AND worker_id = ?",
                    (
                        chunk_count,
                        chunk_count,
                        translation["translation_id"],
                        now,
                        now,
                        owner_id,
                        job_id,
                        worker_id,
                    ),
                )
                if cursor.rowcount != 1:
                    raise LiteratureTranslationJobConflictError()
            return {
                "translation": dict(translation),
                "job_id": job_id,
                "status": "completed",
                "completed_at": now,
            }
        except (LiteratureStoreError, LiteratureTranslationJobConflictError):
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "complete_translation_job"}
            ) from exc

    def create_translation_job(
        self,
        owner_id: str,
        *,
        paper_id: str,
        scope: str,
        target_language: str,
        source_sha256: str,
        source_text: str,
        request_key: str,
        max_active_jobs: int = 4,
        max_active_jobs_per_owner: int = 2,
        reuse_completed_job: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        now = _now()
        job_id = _translation_job_id()
        try:
            with self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                active = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND request_key = ? "
                    "AND status IN ('queued', 'running')",
                    (owner_id, request_key),
                ).fetchone()
                if active is not None:
                    return self._translation_job_row(active), True
                if reuse_completed_job:
                    completed = db.execute(
                        "SELECT * FROM literature_translation_jobs "
                        "WHERE owner_id = ? AND request_key = ? "
                        "AND status = 'completed' AND translation_id IS NOT NULL "
                        "ORDER BY updated_at DESC, created_at DESC LIMIT 1",
                        (owner_id, request_key),
                    ).fetchone()
                    if completed is not None:
                        return self._translation_job_row(completed), True
                owner_active = db.execute(
                    "SELECT COUNT(*) AS count FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND status IN ('queued', 'running')",
                    (owner_id,),
                ).fetchone()["count"]
                if owner_active >= max_active_jobs_per_owner:
                    raise LiteratureTranslationCapacityError(
                        "同一用户同时等待或运行的翻译任务已达上限"
                    )
                global_active = db.execute(
                    "SELECT COUNT(*) AS count FROM literature_translation_jobs "
                    "WHERE status IN ('queued', 'running')"
                ).fetchone()["count"]
                if global_active >= max_active_jobs:
                    raise LiteratureTranslationCapacityError()
                db.execute(
                    "INSERT INTO literature_translation_jobs "
                    "(owner_id, job_id, paper_id, scope, target_language, "
                    "source_sha256, source_text, request_key, status, progress, "
                    "created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', 0, ?, ?)",
                    (
                        owner_id,
                        job_id,
                        paper_id,
                        scope,
                        target_language,
                        source_sha256,
                        source_text,
                        request_key,
                        now,
                        now,
                    ),
                )
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
            if row is None:
                raise LiteratureStoreError(
                    detail={"operation": "read_created_translation_job"}
                )
            return self._translation_job_row(row), False
        except LiteratureStoreError:
            raise
        except LiteratureTranslationCapacityError:
            raise
        except sqlite3.IntegrityError:
            existing = self.find_active_translation_job(
                owner_id,
                request_key=request_key,
            )
            if existing is None:
                raise LiteratureStoreError(
                    detail={"operation": "deduplicate_translation_job"}
                )
            return existing, True
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "create_translation_job"}
            ) from exc

    def find_active_translation_job(
        self,
        owner_id: str,
        *,
        request_key: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND request_key = ? "
                    "AND status IN ('queued', 'running')",
                    (owner_id, request_key),
                ).fetchone()
            return self._translation_job_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "find_active_translation_job"}
            ) from exc

    def get_translation_job(
        self,
        owner_id: str,
        *,
        job_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
            return self._translation_job_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_translation_job"}
            ) from exc

    def get_latest_translation_job(
        self,
        owner_id: str,
        *,
        paper_id: str,
        scope: str = "full_text",
        target_language: str = "zh-CN",
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND paper_id = ? AND scope = ? "
                    "AND target_language = ? "
                    "ORDER BY updated_at DESC, created_at DESC LIMIT 1",
                    (owner_id, paper_id, scope, target_language),
                ).fetchone()
            return self._translation_job_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_latest_translation_job"}
            ) from exc

    def get_translation_job_by_request_key(
        self,
        owner_id: str,
        *,
        request_key: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND request_key = ? "
                    "ORDER BY updated_at DESC, created_at DESC LIMIT 1",
                    (owner_id, request_key),
                ).fetchone()
            return self._translation_job_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_translation_job_by_request_key"}
            ) from exc

    def list_recoverable_translation_jobs(self) -> list[dict[str, Any]]:
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE status IN ('queued', 'running') "
                    "ORDER BY created_at"
                ).fetchall()
            return [self._translation_job_row(row) for row in rows]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "list_recoverable_translation_jobs"}
            ) from exc

    def register_translation_worker(self, worker_id: str) -> None:
        now = _now()
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO literature_translation_workers "
                    "(worker_id, started_at, heartbeat_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(worker_id) DO UPDATE SET "
                    "heartbeat_at = excluded.heartbeat_at",
                    (worker_id, now, now),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "register_translation_worker"}
            ) from exc

    def heartbeat_translation_worker(self, worker_id: str) -> None:
        try:
            with self._connect() as db:
                db.execute(
                    "UPDATE literature_translation_workers SET heartbeat_at = ? "
                    "WHERE worker_id = ?",
                    (_now(), worker_id),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "heartbeat_translation_worker"}
            ) from exc

    def unregister_translation_worker(self, worker_id: str) -> None:
        try:
            with self._connect() as db:
                db.execute(
                    "DELETE FROM literature_translation_workers WHERE worker_id = ?",
                    (worker_id,),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "unregister_translation_worker"}
            ) from exc

    def recover_translation_jobs(
        self,
        *,
        stale_after_seconds: int = 45,
    ) -> list[dict[str, Any]]:
        now = _now()
        now_value = datetime.now().astimezone()
        cutoff = now_value.timestamp() - stale_after_seconds
        try:
            with self._connect() as db:
                workers = db.execute(
                    "SELECT worker_id, heartbeat_at "
                    "FROM literature_translation_workers"
                ).fetchall()
                active_workers: list[str] = []
                expired_workers: list[str] = []
                for worker in workers:
                    try:
                        heartbeat = datetime.fromisoformat(worker["heartbeat_at"])
                    except (TypeError, ValueError):
                        heartbeat = None
                    if heartbeat is None or heartbeat.timestamp() < cutoff:
                        expired_workers.append(worker["worker_id"])
                    else:
                        active_workers.append(worker["worker_id"])
                if expired_workers:
                    placeholders = ",".join("?" for _ in expired_workers)
                    db.execute(
                        f"DELETE FROM literature_translation_workers "
                        f"WHERE worker_id IN ({placeholders})",
                        tuple(expired_workers),
                    )
                running = db.execute(
                    "SELECT owner_id, job_id, worker_id, attempt_count "
                    "FROM literature_translation_jobs WHERE status = 'running'"
                ).fetchall()
                for job in running:
                    if job["worker_id"] in active_workers:
                        continue
                    db.execute(
                        "UPDATE literature_translation_jobs SET "
                        "status = 'failed', worker_id = NULL, updated_at = ?, "
                        "completed_at = ?, "
                        "error_code = 'translation_worker_interrupted', "
                        "error_message = 'Previous worker stopped before completion' "
                        "WHERE owner_id = ? AND job_id = ? AND status = 'running'",
                        (now, now, job["owner_id"], job["job_id"]),
                    )
                    if int(job["attempt_count"] or 0) < 2:
                        db.execute(
                            "UPDATE literature_translation_jobs SET "
                            "status = 'queued', worker_id = NULL, "
                            "error_code = 'translation_worker_interrupted', "
                            "error_message = 'Interrupted job restored to queue', "
                            "completed_at = NULL, updated_at = ? "
                            "WHERE owner_id = ? AND job_id = ? "
                            "AND status = 'failed'",
                            (now, job["owner_id"], job["job_id"]),
                        )
            return [
                job
                for job in self.list_recoverable_translation_jobs()
                if job["status"] == "queued"
            ]
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "recover_translation_jobs"}
            ) from exc

    def claim_translation_job(
        self,
        owner_id: str,
        job_id: str,
        *,
        worker_id: str,
    ) -> dict[str, Any] | None:
        now = _now()
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "UPDATE literature_translation_jobs SET status = 'running', "
                    "worker_id = ?, started_at = ?, updated_at = ?, error_code = '', "
                    "error_message = '', attempt_count = attempt_count + 1 "
                    "WHERE owner_id = ? AND job_id = ? "
                    "AND status = 'queued'",
                    (worker_id, now, now, owner_id, job_id),
                )
                if cursor.rowcount == 0:
                    return None
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
            return self._translation_job_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "claim_translation_job"}
            ) from exc

    def save_translation_job_chunk(
        self,
        owner_id: str,
        job_id: str,
        *,
        chunk_index: int,
        chunk_count: int,
        translated_text: str,
        fingerprint: str,
        chunk_sha256: str,
        worker_id: str,
    ) -> dict[str, Any]:
        now = _now()
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT status, worker_id, translated_chunks_json "
                    "FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
                if (
                    row is None
                    or row["status"] != "running"
                    or row["worker_id"] != worker_id
                ):
                    raise LiteratureStoreError(
                        detail={"operation": "save_translation_job_chunk_state"}
                    )
                chunks = _loads(row["translated_chunks_json"], {})
                if not isinstance(chunks, dict):
                    chunks = {}
                chunks[str(chunk_index)] = {
                    "text": translated_text,
                    "fingerprint": fingerprint,
                    "chunk_sha256": chunk_sha256,
                }
                completed = len(chunks)
                progress = min(95, round(completed / max(1, chunk_count) * 95))
                db.execute(
                    "UPDATE literature_translation_jobs SET "
                    "translated_chunks_json = ?, chunk_count = ?, "
                    "completed_chunks = ?, progress = ?, updated_at = ? "
                    "WHERE owner_id = ? AND job_id = ? AND worker_id = ?",
                    (
                        _json(chunks),
                        chunk_count,
                        completed,
                        progress,
                        now,
                        owner_id,
                        job_id,
                        worker_id,
                    ),
                )
            return {
                "job_id": job_id,
                "completed_chunks": completed,
                "chunk_count": chunk_count,
                "progress": progress,
                "updated_at": now,
            }
        except LiteratureStoreError:
            raise
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "save_translation_job_chunk"}
            ) from exc

    def reset_translation_job_chunks(self, owner_id: str, job_id: str) -> None:
        try:
            with self._connect() as db:
                db.execute(
                    "UPDATE literature_translation_jobs SET "
                    "translated_chunks_json = '{}', completed_chunks = 0, "
                    "progress = 0, chunk_count = 0, updated_at = ? "
                    "WHERE owner_id = ? AND job_id = ?",
                    (_now(), owner_id, job_id),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "reset_translation_job_chunks"}
            ) from exc

    def update_translation_job(
        self,
        owner_id: str,
        job_id: str,
        *,
        status: str,
        translation_id: str | None = None,
        error_code: str = "",
        error_message: str = "",
        progress: int | None = None,
        chunk_count: int | None = None,
    ) -> dict[str, Any]:
        if status not in TRANSLATION_JOB_STATUSES:
            raise LiteratureTranslationJobConflictError("非法翻译任务状态")
        now = _now()
        fields = [
            "status = ?",
            "translation_id = COALESCE(?, translation_id)",
            "error_code = ?",
            "error_message = ?",
            "updated_at = ?",
        ]
        params: list[Any] = [
            status,
            translation_id,
            error_code[:120],
            error_message[:2000],
            now,
        ]
        if progress is not None:
            fields.append("progress = ?")
            params.append(max(0, min(100, int(progress))))
        if chunk_count is not None:
            fields.append("chunk_count = ?")
            params.append(max(0, int(chunk_count)))
        if status in {"completed", "failed", "cancelled"}:
            fields.append("completed_at = ?")
            params.append(now)
        allowed_sources = {
            "queued": ("queued",),
            "running": ("queued", "running"),
            "completed": ("running",),
            "failed": ("running",),
            "cancelled": ("queued", "running"),
        }[status]
        source_placeholders = ", ".join("?" for _ in allowed_sources)
        params.extend([owner_id, job_id, *allowed_sources])
        try:
            with self._connect() as db:
                cursor = db.execute(
                    f"UPDATE literature_translation_jobs SET "
                    f"{', '.join(fields)} "
                    f"WHERE owner_id = ? AND job_id = ? "
                    f"AND status IN ({source_placeholders})",
                    tuple(params),
                )
                if cursor.rowcount == 0:
                    raise LiteratureTranslationJobConflictError()
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
            if row is None:
                raise LiteratureStoreError(
                    detail={"operation": "read_updated_translation_job"}
                )
            return self._translation_job_row(row)
        except LiteratureStoreError:
            raise
        except sqlite3.IntegrityError as exc:
            raise LiteratureTranslationJobConflictError(
                "database rejected translation job transition"
            ) from exc
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "update_translation_job"}
            ) from exc

    def retry_translation_job(
        self,
        owner_id: str,
        job_id: str,
    ) -> dict[str, Any] | None:
        now = _now()
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "UPDATE literature_translation_jobs SET "
                    "status = 'queued', error_code = '', error_message = '', "
                    "worker_id = NULL, completed_at = NULL, updated_at = ? "
                    "WHERE owner_id = ? AND job_id = ? "
                    "AND status = 'failed'",
                    (now, owner_id, job_id),
                )
                if cursor.rowcount == 0:
                    return None
                row = db.execute(
                    "SELECT * FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND job_id = ?",
                    (owner_id, job_id),
                ).fetchone()
            return self._translation_job_row(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "retry_translation_job"}
            ) from exc

    def queue_stale_translation_jobs(
        self,
        *,
        stale_after_seconds: int = 120,
    ) -> list[dict[str, Any]]:
        return self.recover_translation_jobs(
            stale_after_seconds=stale_after_seconds
        )

    def get_translation_by_id(
        self,
        owner_id: str,
        translation_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as db:
                row = db.execute(
                    "SELECT translation_id, paper_id, scope, target_language, "
                    "source_sha256, translated_text, chunk_count, provider, "
                    "model_name, created_at, updated_at "
                    "FROM literature_translations "
                    "WHERE owner_id = ? AND translation_id = ?",
                    (owner_id, translation_id),
                ).fetchone()
            return dict(row) if row is not None else None
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "get_translation_by_id"}
            ) from exc

    def prune_translation_jobs(
        self,
        owner_id: str,
        *,
        keep: int = 20,
    ) -> None:
        try:
            with self._connect() as db:
                db.execute(
                    "DELETE FROM literature_translation_jobs "
                    "WHERE owner_id = ? AND status IN ('completed', 'failed', 'cancelled') "
                    "AND job_id NOT IN ("
                    "SELECT job_id FROM literature_translation_jobs "
                    "WHERE owner_id = ? ORDER BY updated_at DESC LIMIT ?"
                    ")",
                    (owner_id, owner_id, max(1, keep)),
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "prune_translation_jobs"}
            ) from exc

    def prune_all_translation_jobs(
        self,
        *,
        retention_days: int = 7,
        keep_per_owner: int = 20,
    ) -> None:
        cutoff = (
            datetime.now().astimezone()
            - timedelta(days=max(1, retention_days))
        ).isoformat(timespec="seconds")
        try:
            with self._connect() as db:
                db.execute(
                    "DELETE FROM literature_translation_jobs "
                    "WHERE status IN ('completed', 'failed', 'cancelled') "
                    "AND updated_at < ?",
                    (cutoff,),
                )
                owners = db.execute(
                    "SELECT DISTINCT owner_id FROM literature_translation_jobs"
                ).fetchall()
            for owner in owners:
                self.prune_translation_jobs(
                    owner["owner_id"],
                    keep=keep_per_owner,
                )
        except sqlite3.Error as exc:
            raise LiteratureStoreError(
                detail={"operation": "prune_all_translation_jobs"}
            ) from exc

    def import_legacy_state(
        self,
        owner_id: str,
        *,
        saved_papers: set[str] | list[str],
        notes: list[dict[str, Any]],
    ) -> bool:
        """Copy legacy anonymous state once without depending on ``DemoService``."""
        now = _now()
        valid_saved = [
            paper_id for paper_id in dict.fromkeys(saved_papers) if paper_id in PAPER_BY_ID
        ]
        prepared_notes: list[tuple[Any, ...]] = []
        for index, item in enumerate(notes):
            paper_id = str(item.get("paper_id", ""))
            paper = PAPER_BY_ID.get(paper_id)
            content = str(item.get("content", "")).strip()
            section = str(item.get("section", "method"))
            if paper is None or not content or section not in NOTE_SECTIONS:
                continue
            note_id = str(item.get("note_id") or f"legacy-paper-note-{index + 1}")
            prepared_notes.append(
                (
                    owner_id,
                    note_id,
                    paper_id,
                    section,
                    content,
                    paper["url"],
                    paper["year"],
                    str(item.get("created_at") or now),
                    now,
                )
            )
        try:
            with self._connect() as db:
                existing = db.execute(
                    "SELECT 1 FROM literature_owner_state WHERE owner_id = ?",
                    (owner_id,),
                ).fetchone()
                if existing is not None:
                    return False
                db.execute(
                    "INSERT INTO literature_owner_state "
                    "(owner_id, initialized_at, initialized_from) VALUES (?, ?, 'legacy')",
                    (owner_id, now),
                )
                db.executemany(
                    "INSERT OR IGNORE INTO literature_saved "
                    "(owner_id, paper_id, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    [(owner_id, paper_id, now, now) for paper_id in valid_saved],
                )
                db.executemany(
                    "INSERT OR IGNORE INTO literature_notes "
                    "(owner_id, note_id, paper_id, section, content, source_url, "
                    "source_year, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    prepared_notes,
                )
                db.commit()
            return True
        except sqlite3.Error as exc:
            raise LiteratureStoreError(detail={"operation": "import_legacy"}) from exc

    def _paper_source(self, owner_id: str, paper_id: str) -> dict[str, Any] | None:
        paper = PAPER_BY_ID.get(paper_id)
        if paper is not None:
            return paper
        return self.get_local_paper(
            owner_id,
            paper_id=paper_id,
            include_full_text=False,
        )

    @staticmethod
    def _translation_job_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        chunks = _loads(data.pop("translated_chunks_json", "{}"), {})
        data["translated_chunks"] = chunks if isinstance(chunks, dict) else {}
        return data

    @staticmethod
    def _local_paper_row(
        row: sqlite3.Row,
        *,
        include_full_text: bool,
    ) -> dict[str, Any]:
        data = dict(row)
        data["authors"] = _loads(data.pop("authors_json", "[]"), [])
        data["tags"] = _loads(data.pop("tags_json", "[]"), [])
        data["url"] = data.pop("source_url", "")
        data["source_url"] = data["url"]
        data["external"] = data.get("file_type") == "external"
        data["is_external"] = data["external"]
        data["is_local"] = not data["external"]
        if data["external"]:
            data["external_id"] = data.get("file_name", "")
            if data["external_id"].startswith("openalex:"):
                data["openalex_id"] = data["external_id"].split(":", 1)[1]
        data["has_full_text"] = bool(data.get("full_text"))
        data["saved"] = True
        if not include_full_text:
            data.pop("full_text", None)
        return data
