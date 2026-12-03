from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _load(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


class ScienceStore:
    """SQLite persistence for the scientific workbench.

    The database is shared with the learning module by design. Scientific
    records use their own table namespace and every accessor is owner-scoped.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._backup_before_first_migration()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=20)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 20000")
        return connection

    def _backup_before_first_migration(self) -> None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return
        try:
            with self._connect() as db:
                exists = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name='science_projects'"
                ).fetchone()
        except sqlite3.DatabaseError:
            return
        version = 1
        if exists:
            with self._connect() as db:
                try:
                    row = db.execute(
                        "SELECT COALESCE(MAX(version), 0) AS version "
                        "FROM science_schema_migrations"
                    ).fetchone()
                    version = int(row["version"] or 0)
                except sqlite3.DatabaseError:
                    version = 1
            if version >= 2:
                return
        backup_dir = self.path.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        label = "learning-before-science-v2" if exists else "learning-before-science"
        shutil.copy2(self.path, backup_dir / f"{label}-{stamp}.db")

    def _init_schema(self) -> None:
        try:
            with self._connect() as db:
                db.execute("PRAGMA journal_mode = WAL")
                db.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.DatabaseError:
            # The caller still receives busy-timeout behavior; WAL failure is
            # surfaced by the deployment diagnostics instead of hiding schema setup.
            pass
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS science_schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS science_projects (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    subject TEXT NOT NULL DEFAULT '',
                    experiment_type TEXT NOT NULL DEFAULT 'other',
                    objective TEXT NOT NULL DEFAULT '',
                    experiment_date TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_science_projects_owner
                    ON science_projects(owner_id, updated_at);

                CREATE TABLE IF NOT EXISTS science_assets (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    mime_type TEXT NOT NULL DEFAULT '',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    storage_path TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'document',
                    sha256 TEXT NOT NULL,
                    extracted_text TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_assets_project
                    ON science_assets(owner_id, project_id, created_at);

                CREATE TABLE IF NOT EXISTS science_asset_text_versions (
                    id TEXT PRIMARY KEY,
                    asset_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    version_no INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(asset_id) REFERENCES science_assets(id)
                        ON DELETE CASCADE,
                    UNIQUE(asset_id, version_no)
                );
                CREATE INDEX IF NOT EXISTS idx_science_asset_text_versions
                    ON science_asset_text_versions(owner_id, asset_id, version_no);

                CREATE TABLE IF NOT EXISTS science_datasets (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    original_filename TEXT NOT NULL,
                    format TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    row_count INTEGER NOT NULL DEFAULT 0,
                    column_count INTEGER NOT NULL DEFAULT 0,
                    sheet_name TEXT NOT NULL DEFAULT '',
                    current_version_id TEXT NOT NULL,
                    version_count INTEGER NOT NULL DEFAULT 0,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_datasets_project
                    ON science_datasets(owner_id, project_id, updated_at);

                CREATE TABLE IF NOT EXISTS science_dataset_versions (
                    id TEXT PRIMARY KEY,
                    dataset_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    version_no INTEGER NOT NULL,
                    storage_path TEXT NOT NULL,
                    display_filename TEXT NOT NULL,
                    row_count INTEGER NOT NULL DEFAULT 0,
                    column_count INTEGER NOT NULL DEFAULT 0,
                    columns_json TEXT NOT NULL DEFAULT '[]',
                    quality_json TEXT NOT NULL DEFAULT '{}',
                    operation TEXT NOT NULL DEFAULT 'import',
                    parameters_json TEXT NOT NULL DEFAULT '{}',
                    diff_json TEXT NOT NULL DEFAULT '{}',
                    parent_version_id TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(dataset_id) REFERENCES science_datasets(id)
                        ON DELETE CASCADE,
                    UNIQUE(dataset_id, version_no)
                );
                CREATE INDEX IF NOT EXISTS idx_science_versions_dataset
                    ON science_dataset_versions(owner_id, dataset_id, version_no);

                CREATE TABLE IF NOT EXISTS science_protocols (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT,
                    name TEXT NOT NULL,
                    experiment_type TEXT NOT NULL DEFAULT '',
                    goal TEXT NOT NULL DEFAULT '',
                    ai_plan_json TEXT NOT NULL DEFAULT '{}',
                    decisions_json TEXT NOT NULL DEFAULT '{}',
                    confirmed INTEGER NOT NULL DEFAULT 0,
                    version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_protocols_project
                    ON science_protocols(owner_id, project_id, updated_at);

                CREATE TABLE IF NOT EXISTS science_analysis_runs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    dataset_version_id TEXT NOT NULL,
                    protocol_id TEXT,
                    method_id TEXT NOT NULL,
                    method_version TEXT NOT NULL,
                    parameters_json TEXT NOT NULL DEFAULT '{}',
                    units_json TEXT NOT NULL DEFAULT '{}',
                    dependencies_json TEXT NOT NULL DEFAULT '{}',
                    random_seed INTEGER,
                    status TEXT NOT NULL DEFAULT 'queued',
                    results_json TEXT NOT NULL DEFAULT '{}',
                    explanation TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    log_text TEXT NOT NULL DEFAULT '',
                    started_at TEXT,
                    finished_at TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_runs_project
                    ON science_analysis_runs(owner_id, project_id, created_at);

                CREATE TABLE IF NOT EXISTS science_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    dataset_version_id TEXT NOT NULL,
                    protocol_id TEXT,
                    run_id TEXT NOT NULL,
                    method_id TEXT NOT NULL,
                    method_version TEXT NOT NULL,
                    parameters_json TEXT NOT NULL DEFAULT '{}',
                    units_json TEXT NOT NULL DEFAULT '{}',
                    dedupe_key TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    attempt INTEGER NOT NULL DEFAULT 0,
                    worker_id TEXT NOT NULL DEFAULT '',
                    lease_until TEXT,
                    timeout_seconds INTEGER NOT NULL DEFAULT 90,
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY(run_id) REFERENCES science_analysis_runs(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_jobs_queue
                    ON science_jobs(status, created_at);
                CREATE INDEX IF NOT EXISTS idx_science_jobs_owner
                    ON science_jobs(owner_id, project_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_science_jobs_dedupe
                    ON science_jobs(owner_id, dedupe_key, status);

                CREATE TABLE IF NOT EXISTS science_job_events (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    message TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES science_jobs(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_job_events
                    ON science_job_events(owner_id, job_id, created_at);

                CREATE TABLE IF NOT EXISTS science_profile_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    dataset_version_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    result_json TEXT NOT NULL DEFAULT '{}',
                    error TEXT NOT NULL DEFAULT '',
                    worker_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_profile_jobs
                    ON science_profile_jobs(owner_id, project_id, created_at);

                CREATE TABLE IF NOT EXISTS science_analysis_artifacts (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    run_id TEXT,
                    figure_id TEXT,
                    kind TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_artifacts_project
                    ON science_analysis_artifacts(owner_id, project_id, created_at);

                CREATE TABLE IF NOT EXISTS science_figures (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    dataset_version_id TEXT NOT NULL,
                    run_id TEXT,
                    name TEXT NOT NULL,
                    chart_type TEXT NOT NULL,
                    config_json TEXT NOT NULL DEFAULT '{}',
                    plotly_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'ready',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_figures_project
                    ON science_figures(owner_id, project_id, created_at);

                CREATE TABLE IF NOT EXISTS science_completeness_items (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    item_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    basis TEXT NOT NULL DEFAULT '',
                    checked_at TEXT NOT NULL,
                    UNIQUE(owner_id, project_id, item_key),
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS science_reports (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    report_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    markdown TEXT NOT NULL,
                    run_ids_json TEXT NOT NULL DEFAULT '[]',
                    output_format TEXT NOT NULL DEFAULT 'md',
                    storage_path TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES science_projects(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_science_reports_project
                    ON science_reports(owner_id, project_id, created_at);

                CREATE TABLE IF NOT EXISTS science_experiments (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL DEFAULT '',
                    is_builtin INTEGER NOT NULL DEFAULT 0,
                    slug TEXT NOT NULL,
                    title TEXT NOT NULL,
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    category TEXT NOT NULL DEFAULT '',
                    discipline TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    principles_markdown TEXT NOT NULL DEFAULT '',
                    formulas_json TEXT NOT NULL DEFAULT '[]',
                    diagrams_json TEXT NOT NULL DEFAULT '[]',
                    discussion_json TEXT NOT NULL DEFAULT '[]',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    data_requirements_json TEXT NOT NULL DEFAULT '[]',
                    safety_notes_json TEXT NOT NULL DEFAULT '[]',
                    source_meta_json TEXT NOT NULL DEFAULT '{}',
                    source_hash TEXT NOT NULL DEFAULT '',
                    version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'published',
                    visibility TEXT NOT NULL DEFAULT 'private',
                    moderation_status TEXT NOT NULL DEFAULT 'private',
                    reviewed_by TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    reviewed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(owner_id, slug)
                );
                CREATE INDEX IF NOT EXISTS idx_science_experiments_visible
                    ON science_experiments(owner_id, status, category, updated_at);
                CREATE INDEX IF NOT EXISTS idx_science_experiments_slug
                    ON science_experiments(slug, status);

                CREATE TABLE IF NOT EXISTS science_experiment_packs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    experiment_id TEXT NOT NULL,
                    slug TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    source_hash TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_science_experiment_packs_owner
                    ON science_experiment_packs(owner_id, slug, created_at DESC);

                CREATE TABLE IF NOT EXISTS science_textbook_excerpts (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    experiment_slug TEXT NOT NULL,
                    locator TEXT NOT NULL,
                    text TEXT NOT NULL,
                    score REAL NOT NULL DEFAULT 0,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_science_textbook_excerpts
                    ON science_textbook_excerpts(
                        owner_id, asset_id, experiment_slug, score DESC
                    );

                CREATE TABLE IF NOT EXISTS science_report_templates (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    format TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    recognized_json TEXT NOT NULL DEFAULT '{}',
                    fidelity TEXT NOT NULL DEFAULT 'unrecognized',
                    status TEXT NOT NULL DEFAULT 'ready',
                    version INTEGER NOT NULL DEFAULT 1,
                    visibility TEXT NOT NULL DEFAULT 'private',
                    moderation_status TEXT NOT NULL DEFAULT 'private',
                    reviewed_by TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    reviewed_at TEXT,
                    ai_review_json TEXT NOT NULL DEFAULT '{}',
                    download_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_science_report_templates_owner
                    ON science_report_templates(owner_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS science_generation_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    template_id TEXT NOT NULL DEFAULT '',
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    stage TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    max_tokens INTEGER NOT NULL DEFAULT 4096,
                    used_tokens INTEGER NOT NULL DEFAULT 0,
                    target_characters INTEGER NOT NULL DEFAULT 3000,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    output_json TEXT NOT NULL DEFAULT '{}',
                    error TEXT NOT NULL DEFAULT '',
                    cancel_requested INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    finished_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_science_generation_jobs_owner
                    ON science_generation_jobs(owner_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS science_generation_events (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_science_generation_events
                    ON science_generation_events(owner_id, job_id, created_at);
                """
            )
            db.execute(
                "INSERT OR IGNORE INTO science_schema_migrations(version, applied_at) "
                "VALUES (1, ?)",
                (now_iso(),),
            )
            self._ensure_migration_columns(db)
            db.execute(
                "UPDATE science_experiments "
                "SET visibility = 'public', moderation_status = 'approved' "
                "WHERE is_builtin = 1"
            )
            db.execute(
                "INSERT OR IGNORE INTO science_schema_migrations(version, applied_at) "
                "VALUES (2, ?)",
                (now_iso(),),
            )

    @staticmethod
    def _ensure_migration_columns(db: sqlite3.Connection) -> None:
        additions = {
            "science_projects": {
                "deleted_at": "TEXT",
                "deleted_by": "TEXT NOT NULL DEFAULT ''",
                "delete_reason": "TEXT NOT NULL DEFAULT ''",
            },
            "science_assets": {
                "deleted_at": "TEXT",
                "deleted_by": "TEXT NOT NULL DEFAULT ''",
                "delete_reason": "TEXT NOT NULL DEFAULT ''",
            },
            "science_datasets": {
                "deleted_at": "TEXT",
                "deleted_by": "TEXT NOT NULL DEFAULT ''",
                "delete_reason": "TEXT NOT NULL DEFAULT ''",
            },
            "science_dataset_versions": {
                "units_json": "TEXT NOT NULL DEFAULT '{}'",
                "deleted_at": "TEXT",
                "deleted_by": "TEXT NOT NULL DEFAULT ''",
                "source_version_id": "TEXT",
            },
            "science_analysis_runs": {
                "dataset_name_snapshot": "TEXT NOT NULL DEFAULT ''",
                "dataset_filename_snapshot": "TEXT NOT NULL DEFAULT ''",
                "dataset_version_no_snapshot": "INTEGER",
            },
            "science_jobs": {
                "cancel_requested": "INTEGER NOT NULL DEFAULT 0",
                "cancel_requested_at": "TEXT",
                "cancel_requested_by": "TEXT NOT NULL DEFAULT ''",
                "heartbeat_at": "TEXT",
                "timed_out_at": "TEXT",
            },
            "science_figures": {
                "deleted_at": "TEXT",
                "deleted_by": "TEXT NOT NULL DEFAULT ''",
                "delete_reason": "TEXT NOT NULL DEFAULT ''",
            },
            "science_reports": {
                "deleted_at": "TEXT",
                "deleted_by": "TEXT NOT NULL DEFAULT ''",
                "delete_reason": "TEXT NOT NULL DEFAULT ''",
                "scope": "TEXT NOT NULL DEFAULT 'legacy'",
            },
            "science_report_templates": {
                "visibility": "TEXT NOT NULL DEFAULT 'private'",
                "moderation_status": "TEXT NOT NULL DEFAULT 'private'",
                "reviewed_by": "TEXT NOT NULL DEFAULT ''",
                "review_note": "TEXT NOT NULL DEFAULT ''",
                "reviewed_at": "TEXT",
                "ai_review_json": "TEXT NOT NULL DEFAULT '{}'",
                "download_count": "INTEGER NOT NULL DEFAULT 0",
            },
            "science_experiments": {
                "visibility": "TEXT NOT NULL DEFAULT 'private'",
                "moderation_status": "TEXT NOT NULL DEFAULT 'private'",
                "reviewed_by": "TEXT NOT NULL DEFAULT ''",
                "review_note": "TEXT NOT NULL DEFAULT ''",
                "reviewed_at": "TEXT",
            },
        }
        for table, columns in additions.items():
            existing = {
                str(row[1])
                for row in db.execute(f"PRAGMA table_info({table})").fetchall()
            }
            for column, ddl in columns.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_science_projects_deleted "
            "ON science_projects(owner_id, deleted_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_science_datasets_deleted "
            "ON science_datasets(owner_id, project_id, deleted_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_science_reports_deleted "
            "ON science_reports(owner_id, project_id, deleted_at)"
        )

    @staticmethod
    def _public(row: sqlite3.Row | None, json_fields: tuple[str, ...] = ()) -> dict[str, Any] | None:
        if row is None:
            return None
        item = dict(row)
        for field in json_fields:
            item[field.removesuffix("_json")] = _load(item.pop(field, "{}"), {})
        return item

    # Experiment catalog ------------------------------------------------
    EXPERIMENT_JSON_FIELDS = (
        "aliases_json",
        "formulas_json",
        "diagrams_json",
        "discussion_json",
        "keywords_json",
        "data_requirements_json",
        "safety_notes_json",
        "source_meta_json",
    )

    def list_experiments(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM science_experiments
                WHERE status = 'published'
                  AND (
                    owner_id = ''
                    OR owner_id = ?
                    OR (
                      visibility = 'public'
                      AND moderation_status = 'approved'
                    )
                  )
                ORDER BY is_builtin DESC, updated_at DESC, title
                """,
                (owner_id,),
            ).fetchall()
        return [
            self._public(row, self.EXPERIMENT_JSON_FIELDS) or {}
            for row in rows
        ]

    def get_experiment(
        self,
        owner_id: str,
        slug: str,
        *,
        include_private: bool = True,
    ) -> dict[str, Any] | None:
        owners = ["''"]
        params: list[Any] = [slug]
        if include_private:
            owners.append("?")
            params.append(owner_id)
        with self._connect() as db:
            row = db.execute(
                f"""
                SELECT * FROM science_experiments
                WHERE slug = ? AND status = 'published'
                  AND (
                    owner_id IN ({", ".join(owners)})
                    OR (
                      visibility = 'public'
                      AND moderation_status = 'approved'
                    )
                  )
                ORDER BY is_builtin DESC, (owner_id = ?) DESC, updated_at DESC
                LIMIT 1
                """,
                (*params, owner_id),
            ).fetchone()
        return self._public(row, self.EXPERIMENT_JSON_FIELDS)

    def get_experiment_by_id(
        self,
        owner_id: str,
        experiment_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM science_experiments
                WHERE id = ? AND (
                    owner_id = ''
                    OR owner_id = ?
                    OR (visibility = 'public' AND moderation_status = 'approved')
                )
                """,
                (experiment_id, owner_id),
            ).fetchone()
        return self._public(row, self.EXPERIMENT_JSON_FIELDS)

    def upsert_experiment(
        self,
        owner_id: str,
        values: dict[str, Any],
        *,
        is_builtin: bool = False,
    ) -> dict[str, Any]:
        stamp = now_iso()
        existing = self.get_experiment(
            owner_id,
            str(values["slug"]),
            include_private=not is_builtin,
        )
        if is_builtin and existing and not existing.get("is_builtin"):
            existing = None
        same_owner = (
            bool(existing)
            and (
                (is_builtin and existing.get("owner_id") == "")
                or (
                    not is_builtin
                    and existing.get("owner_id") == owner_id
                )
            )
        )
        if same_owner and existing.get("source_hash") == str(values["source_hash"]):
            return existing
        version = int(existing.get("version") or 0) + 1 if same_owner else 1
        row = {
            "id": existing["id"] if same_owner else make_id("sci-exp"),
            "owner_id": "" if is_builtin else owner_id,
            "is_builtin": int(is_builtin),
            "slug": str(values["slug"])[:120],
            "title": str(values["title"])[:180],
            "aliases_json": _dump(values.get("aliases") or []),
            "category": str(values.get("category") or "")[:80],
            "discipline": str(values.get("discipline") or "")[:80],
            "summary": str(values.get("summary") or "")[:5000],
            "principles_markdown": str(values.get("principles_markdown") or ""),
            "formulas_json": _dump(values.get("formulas") or []),
            "diagrams_json": _dump(values.get("diagrams") or []),
            "discussion_json": _dump(values.get("discussion") or []),
            "keywords_json": _dump(values.get("keywords") or []),
            "data_requirements_json": _dump(values.get("data_requirements") or []),
            "safety_notes_json": _dump(values.get("safety_notes") or []),
            "source_meta_json": _dump(values.get("source_meta") or {}),
            "source_hash": str(values["source_hash"])[:128],
            "version": version,
            "status": "published",
            "visibility": (
                "public"
                if is_builtin
                else "public"
                if same_owner and existing.get("visibility") == "public"
                else "private"
            ),
            "moderation_status": (
                "approved"
                if is_builtin
                else "pending"
                if same_owner and existing.get("moderation_status") == "approved"
                else existing.get("moderation_status")
                if same_owner
                else "private"
            ),
            "reviewed_by": (
                existing.get("reviewed_by") or ""
                if same_owner and existing.get("moderation_status") != "approved"
                else ""
            ),
            "review_note": (
                "内容已更新，等待重新审核"
                if same_owner and existing.get("moderation_status") == "approved"
                else existing.get("review_note") or ""
                if same_owner
                else ""
            ),
            "reviewed_at": None if same_owner else None,
            "created_at": existing.get("created_at") if same_owner else stamp,
            "updated_at": stamp,
        }
        with self._connect() as db:
            if same_owner:
                db.execute(
                    """
                    UPDATE science_experiments SET
                        title = :title,
                        aliases_json = :aliases_json,
                        category = :category,
                        discipline = :discipline,
                        summary = :summary,
                        principles_markdown = :principles_markdown,
                        formulas_json = :formulas_json,
                        diagrams_json = :diagrams_json,
                        discussion_json = :discussion_json,
                        keywords_json = :keywords_json,
                        data_requirements_json = :data_requirements_json,
                        safety_notes_json = :safety_notes_json,
                        source_meta_json = :source_meta_json,
                        source_hash = :source_hash,
                        version = :version,
                        visibility = :visibility,
                        moderation_status = :moderation_status,
                        reviewed_by = :reviewed_by,
                        review_note = :review_note,
                        reviewed_at = :reviewed_at,
                        updated_at = :updated_at
                    WHERE id = :id AND owner_id = :owner_id
                    """,
                    row,
                )
            else:
                db.execute(
                    """
                    INSERT INTO science_experiments(
                        id, owner_id, is_builtin, slug, title, aliases_json,
                        category, discipline, summary, principles_markdown,
                        formulas_json, diagrams_json, discussion_json,
                        keywords_json, data_requirements_json, safety_notes_json,
                        source_meta_json, source_hash, version, status,
                        visibility, moderation_status, reviewed_by,
                        review_note, reviewed_at, created_at, updated_at
                    ) VALUES(
                        :id, :owner_id, :is_builtin, :slug, :title, :aliases_json,
                        :category, :discipline, :summary, :principles_markdown,
                        :formulas_json, :diagrams_json, :discussion_json,
                        :keywords_json, :data_requirements_json, :safety_notes_json,
                        :source_meta_json, :source_hash, :version, :status,
                        :visibility, :moderation_status, :reviewed_by,
                        :review_note, :reviewed_at, :created_at, :updated_at
                    )
                    """,
                    row,
                )
        return (
            self.get_experiment_by_id(owner_id, row["id"])
            or self._public(row, self.EXPERIMENT_JSON_FIELDS)
            or {}
        )

    def record_experiment_pack(
        self,
        owner_id: str,
        experiment: dict[str, Any],
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        row = {
            "id": make_id("sci-exp-pack"),
            "owner_id": owner_id,
            "experiment_id": experiment["id"],
            "slug": experiment["slug"],
            "version": int(experiment["version"]),
            "source_hash": experiment["source_hash"],
            "payload_json": _dump(payload),
            "created_at": now_iso(),
        }
        with self._connect() as db:
            existing = db.execute(
                """
                SELECT * FROM science_experiment_packs
                WHERE owner_id = ? AND source_hash = ?
                LIMIT 1
                """,
                (owner_id, row["source_hash"]),
            ).fetchone()
            if existing:
                return dict(existing)
            db.execute(
                """
                INSERT INTO science_experiment_packs(
                    id, owner_id, experiment_id, slug, version,
                    source_hash, payload_json, created_at
                ) VALUES(
                    :id, :owner_id, :experiment_id, :slug, :version,
                    :source_hash, :payload_json, :created_at
                )
                """,
                row,
            )
        return row

    def list_pending_experiments(self) -> dict[str, Any]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM science_experiments
                WHERE moderation_status = 'pending'
                ORDER BY updated_at ASC
                """
            ).fetchall()
            counts = db.execute(
                """
                SELECT moderation_status, COUNT(*) AS count
                FROM science_experiments
                WHERE is_builtin = 0
                GROUP BY moderation_status
                """
            ).fetchall()
        return {
            "items": [
                self._public(row, self.EXPERIMENT_JSON_FIELDS) or {}
                for row in rows
            ],
            "total": len(rows),
            "status_counts": {
                str(row["moderation_status"]): int(row["count"])
                for row in counts
            },
        }

    def update_experiment_moderation(
        self,
        experiment_id: str,
        *,
        approved: bool,
        reviewer_id: str,
        note: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE science_experiments
                SET visibility = ?, moderation_status = ?, reviewed_by = ?,
                    review_note = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ? AND is_builtin = 0
                """,
                (
                    "public" if approved else "private",
                    "approved" if approved else "rejected",
                    reviewer_id[:100],
                    note[:1000],
                    now_iso(),
                    now_iso(),
                    experiment_id,
                ),
            )
            row = db.execute(
                "SELECT * FROM science_experiments WHERE id = ?",
                (experiment_id,),
            ).fetchone()
        return self._public(row, self.EXPERIMENT_JSON_FIELDS)

    def replace_textbook_excerpts(
        self,
        owner_id: str,
        *,
        asset_id: str,
        experiment_slug: str,
        excerpts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        stamp = now_iso()
        with self._connect() as db:
            db.execute(
                """
                DELETE FROM science_textbook_excerpts
                WHERE owner_id = ? AND asset_id = ? AND experiment_slug = ?
                """,
                (owner_id, asset_id, experiment_slug),
            )
            for excerpt in excerpts:
                db.execute(
                    """
                    INSERT INTO science_textbook_excerpts(
                        id, owner_id, asset_id, experiment_slug, locator,
                        text, score, metadata_json, created_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        make_id("sci-text"),
                        owner_id,
                        asset_id,
                        experiment_slug,
                        str(excerpt["locator"])[:120],
                        str(excerpt["text"]),
                        float(excerpt.get("score") or 0),
                        _dump(excerpt.get("metadata") or {}),
                        stamp,
                    ),
                )
        return self.list_textbook_excerpts(
            owner_id,
            asset_id=asset_id,
            experiment_slug=experiment_slug,
            limit=100,
        )

    def list_textbook_excerpts(
        self,
        owner_id: str,
        *,
        asset_id: str,
        experiment_slug: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM science_textbook_excerpts
                WHERE owner_id = ? AND asset_id = ? AND experiment_slug = ?
                ORDER BY score DESC, created_at DESC
                LIMIT ?
                """,
                (
                    owner_id,
                    asset_id,
                    experiment_slug,
                    max(1, min(limit, 100)),
                ),
            ).fetchall()
        return [
            self._public(row, ("metadata_json",)) or {}
            for row in rows
        ]

    def create_report_template(
        self,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        stamp = now_iso()
        row = {
            "id": str(values.get("id") or make_id("sci-tpl")),
            "owner_id": owner_id,
            "name": str(values.get("name") or values.get("original_filename") or "报告模板")[:160],
            "format": str(values["format"])[:20],
            "original_filename": str(values["original_filename"])[:200],
            "storage_path": str(values["storage_path"]),
            "recognized_json": _dump(values.get("recognized") or {}),
            "fidelity": str(values.get("fidelity") or "unrecognized")[:40],
            "status": str(values.get("status") or "ready")[:40],
            "version": 1,
            "visibility": str(values.get("visibility") or "private")[:20],
            "moderation_status": str(
                values.get("moderation_status") or "private"
            )[:30],
            "reviewed_by": str(values.get("reviewed_by") or "")[:100],
            "review_note": str(values.get("review_note") or "")[:1000],
            "reviewed_at": values.get("reviewed_at"),
            "ai_review_json": _dump(values.get("ai_review") or {}),
            "download_count": int(values.get("download_count") or 0),
            "created_at": stamp,
            "updated_at": stamp,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_report_templates(
                    id, owner_id, name, format, original_filename,
                    storage_path, recognized_json, fidelity, status,
                    version, visibility, moderation_status, reviewed_by,
                    review_note, reviewed_at, ai_review_json, download_count,
                    created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :name, :format, :original_filename,
                    :storage_path, :recognized_json, :fidelity, :status,
                    :version, :visibility, :moderation_status, :reviewed_by,
                    :review_note, :reviewed_at, :ai_review_json, :download_count,
                    :created_at, :updated_at
                )
                """,
                row,
            )
        return self.get_report_template(row["id"], owner_id) or row

    def list_report_templates(
        self,
        owner_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        with self._connect() as db:
            total = db.execute(
                "SELECT COUNT(*) AS count FROM science_report_templates WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()["count"]
            rows = db.execute(
                """
                SELECT * FROM science_report_templates
                WHERE owner_id = ?
                ORDER BY updated_at DESC
                LIMIT ? OFFSET ?
                """,
                (owner_id, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
        return {
            "items": [
                self._public(row, ("recognized_json",)) or {}
                for row in rows
            ],
            "total": int(total),
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
        }

    def get_report_template(
        self,
        template_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM science_report_templates
                WHERE id = ? AND owner_id = ?
                """,
                (template_id, owner_id),
            ).fetchone()
        return self._public(row, ("recognized_json",))

    def list_public_report_templates(
        self,
        *,
        query: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        where = [
            "visibility = 'public'",
            "moderation_status = 'approved'",
        ]
        params: list[Any] = []
        if query.strip():
            where.append(
                "(name LIKE ? OR original_filename LIKE ? OR recognized_json LIKE ?)"
            )
            needle = f"%{query.strip()}%"
            params.extend([needle, needle, needle])
        clause = " AND ".join(where)
        with self._connect() as db:
            total = db.execute(
                f"SELECT COUNT(*) AS count FROM science_report_templates WHERE {clause}",
                tuple(params),
            ).fetchone()["count"]
            rows = db.execute(
                f"""
                SELECT * FROM science_report_templates
                WHERE {clause}
                ORDER BY download_count DESC, updated_at DESC
                LIMIT ? OFFSET ?
                """,
                (*params, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
        return {
            "items": [
                self._public(row, ("recognized_json", "ai_review_json")) or {}
                for row in rows
            ],
            "total": int(total),
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
        }

    def get_public_report_template(
        self,
        template_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM science_report_templates
                WHERE id = ? AND visibility = 'public'
                  AND moderation_status = 'approved'
                """,
                (template_id,),
            ).fetchone()
        return self._public(row, ("recognized_json", "ai_review_json"))

    def list_pending_report_templates(self) -> dict[str, Any]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM science_report_templates
                WHERE moderation_status = 'pending'
                ORDER BY updated_at ASC
                """
            ).fetchall()
            counts = db.execute(
                """
                SELECT moderation_status, COUNT(*) AS count
                FROM science_report_templates
                GROUP BY moderation_status
                """
            ).fetchall()
        return {
            "items": [
                self._public(row, ("recognized_json", "ai_review_json")) or {}
                for row in rows
            ],
            "total": len(rows),
            "status_counts": {
                str(row["moderation_status"]): int(row["count"])
                for row in counts
            },
        }

    def update_template_moderation(
        self,
        template_id: str,
        *,
        visibility: str,
        moderation_status: str,
        reviewed_by: str = "",
        review_note: str = "",
        reviewed_at: str | None = None,
        ai_review: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE science_report_templates
                SET visibility = ?, moderation_status = ?, reviewed_by = ?,
                    review_note = ?, reviewed_at = ?, ai_review_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    visibility,
                    moderation_status,
                    reviewed_by[:100],
                    review_note[:1000],
                    reviewed_at,
                    _dump(ai_review or {}),
                    now_iso(),
                    template_id,
                ),
            )
            row = db.execute(
                "SELECT * FROM science_report_templates WHERE id = ?",
                (template_id,),
            ).fetchone()
        return self._public(row, ("recognized_json", "ai_review_json"))

    def increment_template_download(self, template_id: str) -> None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE science_report_templates
                SET download_count = download_count + 1, updated_at = ?
                WHERE id = ?
                """,
                (now_iso(), template_id),
            )

    def update_report_template(
        self,
        template_id: str,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any] | None:
        row = {
            "template_id": template_id,
            "owner_id": owner_id,
            "name": values.get("name"),
            "recognized_json": (
                _dump(values["recognized"])
                if "recognized" in values
                else None
            ),
            "fidelity": values.get("fidelity"),
            "status": values.get("status"),
            "version": values.get("version"),
            "updated_at": now_iso(),
        }
        assignments = ["updated_at = :updated_at"]
        for field in ("name", "recognized_json", "fidelity", "status", "version"):
            if row[field] is not None:
                assignments.append(f"{field} = :{field}")
        with self._connect() as db:
            db.execute(
                f"""
                UPDATE science_report_templates
                SET {", ".join(assignments)}
                WHERE id = :template_id AND owner_id = :owner_id
                """,
                row,
            )
        return self.get_report_template(template_id, owner_id)

    def delete_report_template(self, template_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                """
                DELETE FROM science_report_templates
                WHERE id = ? AND owner_id = ?
                """,
                (template_id, owner_id),
            )
        return cursor.rowcount > 0

    def create_generation_job(
        self,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        stamp = now_iso()
        row = {
            "id": make_id("sci-gen"),
            "owner_id": owner_id,
            "project_id": str(values.get("project_id") or "")[:100],
            "template_id": str(values.get("template_id") or "")[:100],
            "mode": str(values["mode"])[:20],
            "status": "queued",
            "stage": "queued",
            "progress": 0,
            "max_tokens": int(values["max_tokens"]),
            "used_tokens": 0,
            "target_characters": int(values.get("target_characters") or 3000),
            "payload_json": _dump(values.get("payload") or {}),
            "output_json": "{}",
            "error": "",
            "cancel_requested": 0,
            "created_at": stamp,
            "updated_at": stamp,
            "finished_at": None,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_generation_jobs(
                    id, owner_id, project_id, template_id, mode, status,
                    stage, progress, max_tokens, used_tokens,
                    target_characters, payload_json, output_json, error,
                    cancel_requested, created_at, updated_at, finished_at
                ) VALUES(
                    :id, :owner_id, :project_id, :template_id, :mode, :status,
                    :stage, :progress, :max_tokens, :used_tokens,
                    :target_characters, :payload_json, :output_json, :error,
                    :cancel_requested, :created_at, :updated_at, :finished_at
                )
                """,
                row,
            )
        return self.get_generation_job(row["id"], owner_id) or row

    def get_generation_job(
        self,
        job_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM science_generation_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job_id, owner_id),
            ).fetchone()
            events = db.execute(
                """
                SELECT * FROM science_generation_events
                WHERE owner_id = ? AND job_id = ?
                ORDER BY created_at, rowid
                """,
                (owner_id, job_id),
            ).fetchall() if row is not None else []
        item = self._public(row, ("payload_json", "output_json"))
        if item is not None:
            item["events"] = [
                self._public(event, ("metadata_json",)) or {}
                for event in events
            ]
        return item

    def update_generation_job(
        self,
        job_id: str,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = {
            "status",
            "stage",
            "progress",
            "used_tokens",
            "output",
            "error",
            "cancel_requested",
        }
        clean = {key: value for key, value in values.items() if key in allowed}
        if "output" in clean:
            clean["output_json"] = _dump(clean.pop("output"))
        clean["updated_at"] = now_iso()
        if clean.get("status") in {"succeeded", "failed", "cancelled"}:
            clean["finished_at"] = now_iso()
        assignments = ", ".join(f"{key} = ?" for key in clean)
        with self._connect() as db:
            db.execute(
                f"""
                UPDATE science_generation_jobs
                SET {assignments}
                WHERE id = ? AND owner_id = ?
                """,
                (*clean.values(), job_id, owner_id),
            )
        return self.get_generation_job(job_id, owner_id)

    def append_generation_event(
        self,
        job_id: str,
        owner_id: str,
        *,
        stage: str,
        progress: int,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = {
            "id": make_id("sci-gen-event"),
            "owner_id": owner_id,
            "job_id": job_id,
            "stage": stage[:40],
            "progress": max(0, min(int(progress), 100)),
            "message": message[:1000],
            "metadata_json": _dump(metadata or {}),
            "created_at": now_iso(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_generation_events(
                    id, owner_id, job_id, stage, progress,
                    message, metadata_json, created_at
                ) VALUES(
                    :id, :owner_id, :job_id, :stage, :progress,
                    :message, :metadata_json, :created_at
                )
                """,
                row,
            )
        return self._public(row, ("metadata_json",)) or row

    def list_generation_events(
        self,
        job_id: str,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        job = self.get_generation_job(job_id, owner_id)
        return list(job.get("events") or []) if job else []

    def request_generation_cancel(
        self,
        job_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        return self.update_generation_job(
            job_id,
            owner_id,
            {"cancel_requested": 1},
        )

    # Projects ----------------------------------------------------------
    def create_project(self, owner_id: str, values: dict[str, Any]) -> dict[str, Any]:
        stamp = now_iso()
        row = {
            "id": make_id("sci-prj"),
            "owner_id": owner_id,
            "name": str(values.get("name") or "未命名科研项目").strip()[:120],
            "description": str(values.get("description") or "").strip()[:4000],
            "subject": str(values.get("subject") or "").strip()[:80],
            "experiment_type": str(values.get("experiment_type") or "other")[:40],
            "objective": str(values.get("objective") or "").strip()[:4000],
            "experiment_date": str(values.get("experiment_date") or "")[:20],
            "metadata_json": _dump(values.get("metadata") or {}),
            "created_at": stamp,
            "updated_at": stamp,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_projects(
                    id, owner_id, name, description, subject, experiment_type,
                    objective, experiment_date, metadata_json, created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :name, :description, :subject, :experiment_type,
                    :objective, :experiment_date, :metadata_json, :created_at, :updated_at
                )
                """,
                row,
            )
        return self.get_project(row["id"], owner_id) or row

    def list_projects(
        self, owner_id: str, *, include_deleted: bool = False
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT p.*,
                    (SELECT COUNT(*) FROM science_datasets d
                     WHERE d.project_id = p.id AND d.owner_id = p.owner_id
                       AND d.deleted_at IS NULL) AS dataset_count,
                    (SELECT COUNT(*) FROM science_analysis_runs r
                     WHERE r.project_id = p.id AND r.owner_id = p.owner_id) AS run_count,
                    (SELECT COUNT(*) FROM science_figures f
                     WHERE f.project_id = p.id AND f.owner_id = p.owner_id
                       AND f.deleted_at IS NULL) AS figure_count,
                    (SELECT COUNT(*) FROM science_assets a
                     WHERE a.project_id = p.id AND a.owner_id = p.owner_id
                       AND a.deleted_at IS NULL) AS asset_count
                FROM science_projects p
                WHERE p.owner_id = ?
                  AND (? = 1 OR p.deleted_at IS NULL)
                ORDER BY p.updated_at DESC
                """,
                (owner_id, int(include_deleted)),
            ).fetchall()
        return [self._public(row, ("metadata_json",)) or {} for row in rows]

    def get_project(
        self,
        project_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_projects WHERE id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL)",
                (project_id, owner_id, int(include_deleted)),
            ).fetchone()
        return self._public(row, ("metadata_json",))

    def update_project(
        self, project_id: str, owner_id: str, values: dict[str, Any]
    ) -> dict[str, Any] | None:
        allowed = {
            "name", "description", "subject", "experiment_type", "objective",
            "experiment_date",
        }
        clean = {
            key: str(value).strip()
            for key, value in values.items()
            if key in allowed and value is not None
        }
        if "metadata" in values and values["metadata"] is not None:
            clean["metadata_json"] = _dump(values["metadata"])
        if not clean:
            return self.get_project(project_id, owner_id)
        clean["updated_at"] = now_iso()
        assignments = ", ".join(f"{key} = :{key}" for key in clean)
        with self._connect() as db:
            cursor = db.execute(
                f"UPDATE science_projects SET {assignments} "
                "WHERE id = :project_id AND owner_id = :owner_id",
                {**clean, "project_id": project_id, "owner_id": owner_id},
            )
            if cursor.rowcount <= 0:
                return None
        return self.get_project(project_id, owner_id)

    def project_overview(self, project_id: str, owner_id: str) -> dict[str, Any] | None:
        project = self.get_project(project_id, owner_id)
        if project is None:
            return None
        with self._connect() as db:
            counts = db.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM science_datasets
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS dataset_count,
                  (SELECT COUNT(*) FROM science_assets
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS asset_count,
                  (SELECT COUNT(*) FROM science_analysis_runs
                   WHERE project_id = ? AND owner_id = ?) AS run_count,
                  (SELECT COUNT(*) FROM science_figures
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS figure_count,
                  (SELECT COUNT(*) FROM science_reports
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS report_count
                """,
                (project_id, owner_id) * 5,
            ).fetchone()
            recent = db.execute(
                """
                SELECT r.id, r.method_id, r.status, r.created_at,
                       d.name AS dataset_name
                FROM science_analysis_runs r
                LEFT JOIN science_datasets d ON d.id = r.dataset_id
                WHERE r.project_id = ? AND r.owner_id = ?
                ORDER BY r.created_at DESC LIMIT 8
                """,
                (project_id, owner_id),
            ).fetchall()
        return {
            "project": project,
            "counts": dict(counts) if counts else {},
            "recent_runs": [dict(row) for row in recent],
            "completeness": self.list_completeness(project_id, owner_id),
        }

    def project_file_paths(self, project_id: str, owner_id: str) -> list[str]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT storage_path FROM science_dataset_versions
                WHERE project_id = ? AND owner_id = ?
                UNION ALL
                SELECT storage_path FROM science_assets
                WHERE project_id = ? AND owner_id = ?
                UNION ALL
                SELECT storage_path FROM science_analysis_artifacts
                WHERE project_id = ? AND owner_id = ?
                UNION ALL
                SELECT storage_path FROM science_reports
                WHERE project_id = ? AND owner_id = ? AND storage_path <> ''
                """,
                (project_id, owner_id) * 4,
            ).fetchall()
        return [str(row["storage_path"]) for row in rows if row["storage_path"]]

    def delete_project(
        self,
        project_id: str,
        owner_id: str,
        *,
        deleted_by: str = "",
        reason: str = "",
    ) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_projects SET deleted_at = ?, deleted_by = ?, "
                "delete_reason = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now_iso(), deleted_by, reason[:500], now_iso(), project_id, owner_id),
            )
            return cursor.rowcount > 0

    def restore_project(self, project_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_projects SET deleted_at = NULL, deleted_by = '', "
                "delete_reason = '', updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NOT NULL",
                (now_iso(), project_id, owner_id),
            )
            return cursor.rowcount > 0

    def purge_project(self, project_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM science_projects WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (project_id, owner_id),
            )
            return cursor.rowcount > 0

    def project_dependencies(self, project_id: str, owner_id: str) -> dict[str, int]:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM science_datasets
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS datasets,
                  (SELECT COUNT(*) FROM science_analysis_runs
                   WHERE project_id = ? AND owner_id = ?) AS runs,
                  (SELECT COUNT(*) FROM science_figures
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS figures,
                  (SELECT COUNT(*) FROM science_reports
                   WHERE project_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS reports
                """,
                (project_id, owner_id) * 4,
            ).fetchone()
        return dict(row) if row else {}

    def project_purge_dependencies(
        self, project_id: str, owner_id: str
    ) -> dict[str, int]:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM science_datasets
                   WHERE project_id = ? AND owner_id = ?) AS datasets,
                  (SELECT COUNT(*) FROM science_assets
                   WHERE project_id = ? AND owner_id = ?) AS assets,
                  (SELECT COUNT(*) FROM science_analysis_runs
                   WHERE project_id = ? AND owner_id = ?) AS runs,
                  (SELECT COUNT(*) FROM science_figures
                   WHERE project_id = ? AND owner_id = ?) AS figures,
                  (SELECT COUNT(*) FROM science_reports
                   WHERE project_id = ? AND owner_id = ?) AS reports
                """,
                (project_id, owner_id) * 5,
            ).fetchone()
        return dict(row) if row else {}

    # Datasets ----------------------------------------------------------
    def create_dataset(
        self,
        *,
        owner_id: str,
        project_id: str,
        name: str,
        source: str,
        original_filename: str,
        format_name: str,
        size_bytes: int,
        sheet_name: str,
        storage_path: str,
        display_filename: str,
        row_count: int,
        columns: list[str],
        quality: dict[str, Any],
        units: dict[str, str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        stamp = now_iso()
        dataset_id = make_id("sci-ds")
        version_id = make_id("sci-ver")
        columns_json = _dump(columns)
        quality_json = _dump(quality)
        units_json = _dump(units or {})
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_datasets(
                    id, owner_id, project_id, name, source, original_filename,
                    format, size_bytes, row_count, column_count, sheet_name,
                    current_version_id, version_count, metadata_json,
                    created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    dataset_id, owner_id, project_id, name.strip()[:120] or original_filename,
                    source.strip()[:500], original_filename, format_name, size_bytes,
                    row_count, len(columns), sheet_name, version_id,
                    _dump(metadata or {}), stamp, stamp,
                ),
            )
            db.execute(
                """
                INSERT INTO science_dataset_versions(
                    id, dataset_id, owner_id, project_id, version_no, storage_path,
                    display_filename, row_count, column_count, columns_json,
                    quality_json, units_json, operation, parameters_json, diff_json,
                    parent_version_id, created_at
                ) VALUES(?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, 'import', '{}', '{}', NULL, ?)
                """,
                (
                    version_id, dataset_id, owner_id, project_id, storage_path,
                    display_filename, row_count, len(columns), columns_json,
                    quality_json, units_json, stamp,
                ),
            )
        return self.get_dataset(dataset_id, owner_id) or {}

    def list_datasets(
        self,
        project_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT d.*,
                    v.columns_json, v.quality_json, v.units_json, v.version_no,
                    v.created_at AS version_created_at
                FROM science_datasets d
                JOIN science_dataset_versions v ON v.id = d.current_version_id
                WHERE d.project_id = ? AND d.owner_id = ?
                  AND (? = 1 OR d.deleted_at IS NULL)
                ORDER BY d.updated_at DESC
                """,
                (project_id, owner_id, int(include_deleted)),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["columns"] = _load(item.pop("columns_json", "[]"), [])
            item["quality"] = _load(item.pop("quality_json", "{}"), {})
            item["units"] = _load(item.pop("units_json", "{}"), {})
            item["metadata"] = _load(item.pop("metadata_json", "{}"), {})
            items.append(item)
        return items

    def get_dataset(
        self,
        dataset_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT d.*, v.columns_json, v.quality_json, v.units_json, v.version_no,
                    v.storage_path, v.display_filename
                FROM science_datasets d
                JOIN science_dataset_versions v ON v.id = d.current_version_id
                WHERE d.id = ? AND d.owner_id = ?
                  AND (? = 1 OR d.deleted_at IS NULL)
                """,
                (dataset_id, owner_id, int(include_deleted)),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["columns"] = _load(item.pop("columns_json", "[]"), [])
        item["quality"] = _load(item.pop("quality_json", "{}"), {})
        item["units"] = _load(item.pop("units_json", "{}"), {})
        item["metadata"] = _load(item.pop("metadata_json", "{}"), {})
        return item

    def update_dataset(
        self, dataset_id: str, owner_id: str, values: dict[str, Any]
    ) -> dict[str, Any] | None:
        allowed = {"name", "source"}
        clean = {
            key: str(value).strip()
            for key, value in values.items()
            if key in allowed and value is not None
        }
        if "metadata" in values and values["metadata"] is not None:
            clean["metadata_json"] = _dump(values["metadata"])
        if not clean:
            return self.get_dataset(dataset_id, owner_id)
        clean["updated_at"] = now_iso()
        assignments = ", ".join(f"{key} = :{key}" for key in clean)
        with self._connect() as db:
            cursor = db.execute(
                f"UPDATE science_datasets SET {assignments} "
                "WHERE id = :dataset_id AND owner_id = :owner_id",
                {**clean, "dataset_id": dataset_id, "owner_id": owner_id},
            )
            if cursor.rowcount <= 0:
                return None
        return self.get_dataset(dataset_id, owner_id)

    def update_current_quality(
        self,
        dataset_id: str,
        owner_id: str,
        quality: dict[str, Any],
    ) -> None:
        with self._connect() as db:
            dataset = db.execute(
                "SELECT current_version_id FROM science_datasets "
                "WHERE id = ? AND owner_id = ?",
                (dataset_id, owner_id),
            ).fetchone()
            if dataset is None:
                raise LookupError("数据集不存在")
            db.execute(
                "UPDATE science_dataset_versions SET quality_json = ? "
                "WHERE id = ? AND owner_id = ?",
                (_dump(quality), dataset["current_version_id"], owner_id),
            )

    def update_dataset_units(
        self,
        dataset_id: str,
        owner_id: str,
        units: dict[str, str],
        quality: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            dataset = db.execute(
                "SELECT * FROM science_datasets WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (dataset_id, owner_id),
            ).fetchone()
            if dataset is None:
                return None
            metadata = _load(dataset["metadata_json"], {})
            metadata["units"] = dict(units)
            db.execute(
                "UPDATE science_datasets SET metadata_json = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ?",
                (_dump(metadata), now_iso(), dataset_id, owner_id),
            )
            db.execute(
                "UPDATE science_dataset_versions SET units_json = ?"
                + (", quality_json = ?" if quality is not None else "")
                + " WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (
                    (_dump(units), _dump(quality), dataset["current_version_id"], owner_id)
                    if quality is not None
                    else (_dump(units), dataset["current_version_id"], owner_id)
                ),
            )
        return self.get_dataset(dataset_id, owner_id)

    def create_dataset_version(
        self,
        *,
        dataset_id: str,
        owner_id: str,
        storage_path: str,
        display_filename: str,
        row_count: int,
        columns: list[str],
        quality: dict[str, Any],
        units: dict[str, str] | None = None,
        operation: str,
        parameters: dict[str, Any] | None = None,
        diff: dict[str, Any] | None = None,
        source_version_id: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as db:
            dataset = db.execute(
                "SELECT * FROM science_datasets WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (dataset_id, owner_id),
            ).fetchone()
            if dataset is None:
                raise LookupError("数据集不存在")
            version_no = int(
                db.execute(
                    "SELECT COALESCE(MAX(version_no), 0) + 1 AS next "
                    "FROM science_dataset_versions WHERE dataset_id = ?",
                    (dataset_id,),
                ).fetchone()["next"]
            )
            version_id = make_id("sci-ver")
            stamp = now_iso()
            metadata = _load(dataset["metadata_json"], {})
            metadata["units"] = dict(units or {})
            db.execute(
                """
                INSERT INTO science_dataset_versions(
                    id, dataset_id, owner_id, project_id, version_no, storage_path,
                    display_filename, row_count, column_count, columns_json,
                    quality_json, units_json, operation, parameters_json, diff_json,
                    parent_version_id, source_version_id, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id, dataset_id, owner_id, dataset["project_id"],
                    version_no, storage_path, display_filename, row_count,
                    len(columns), _dump(columns), _dump(quality), _dump(units or {}), operation,
                    _dump(parameters or {}), _dump(diff or {}),
                    dataset["current_version_id"], source_version_id, stamp,
                ),
            )
            db.execute(
                """
                UPDATE science_datasets
                SET current_version_id = ?, row_count = ?, column_count = ?,
                    version_count = ?, metadata_json = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    version_id, row_count, len(columns), version_no,
                    _dump(metadata), stamp, dataset_id, owner_id,
                ),
            )
        return self.get_version(version_id, owner_id) or {}

    def import_dataset_sheet(
        self,
        *,
        dataset_id: str,
        owner_id: str,
        storage_path: str,
        sheet_name: str,
        row_count: int,
        columns: list[str],
        quality: dict[str, Any],
        units: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        result = self.create_dataset_version(
            dataset_id=dataset_id,
            owner_id=owner_id,
            storage_path=storage_path,
            display_filename=f"sheet-{sheet_name}.csv",
            row_count=row_count,
            columns=columns,
            quality=quality,
            units=units,
            operation="select_sheet",
            parameters={"sheet_name": sheet_name},
            diff={"reason": "用户切换工作表，生成独立数据版本"},
        )
        with self._connect() as db:
            db.execute(
                "UPDATE science_datasets SET sheet_name = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ?",
                (sheet_name, now_iso(), dataset_id, owner_id),
            )
        return result

    def get_version(self, version_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_dataset_versions WHERE id = ? AND owner_id = ?",
                (version_id, owner_id),
            ).fetchone()
        return self._public(
            row,
            (
                "columns_json", "quality_json", "units_json",
                "parameters_json", "diff_json",
            ),
        )

    def list_versions(self, dataset_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM science_dataset_versions
                WHERE dataset_id = ? AND owner_id = ? AND deleted_at IS NULL
                ORDER BY version_no DESC
                """,
                (dataset_id, owner_id),
            ).fetchall()
        return [
            self._public(
                row,
                (
                    "columns_json", "quality_json", "units_json",
                    "parameters_json", "diff_json",
                ),
            ) or {}
            for row in rows
        ]

    def dataset_file_paths(self, dataset_id: str, owner_id: str) -> list[str]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT storage_path FROM science_dataset_versions "
                "WHERE dataset_id = ? AND owner_id = ?",
                (dataset_id, owner_id),
            ).fetchall()
        return [str(row["storage_path"]) for row in rows]

    def delete_dataset(
        self,
        dataset_id: str,
        owner_id: str,
        *,
        deleted_by: str = "",
        reason: str = "",
    ) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_datasets SET deleted_at = ?, deleted_by = ?, "
                "delete_reason = ?, updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now_iso(), deleted_by, reason[:500], now_iso(), dataset_id, owner_id),
            )
            return cursor.rowcount > 0

    def restore_dataset(self, dataset_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            dataset = db.execute(
                "SELECT project_id FROM science_datasets "
                "WHERE id = ? AND owner_id = ?",
                (dataset_id, owner_id),
            ).fetchone()
            if dataset is None:
                return False
            project = db.execute(
                "SELECT 1 FROM science_projects "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (dataset["project_id"], owner_id),
            ).fetchone()
            if project is None:
                raise ValueError("请先恢复数据集所属项目")
            cursor = db.execute(
                "UPDATE science_datasets SET deleted_at = NULL, deleted_by = '', "
                "delete_reason = '', updated_at = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NOT NULL",
                (now_iso(), dataset_id, owner_id),
            )
            return cursor.rowcount > 0

    def dataset_history_dependencies(self, dataset_id: str, owner_id: str) -> dict[str, int]:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM science_analysis_runs
                   WHERE dataset_id = ? AND owner_id = ?) AS runs,
                  (SELECT COUNT(*) FROM science_figures
                   WHERE dataset_id = ? AND owner_id = ? AND deleted_at IS NULL)
                    AS figures,
                  (SELECT COUNT(*) FROM science_jobs
                   WHERE dataset_id = ? AND owner_id = ?) AS jobs
                """,
                (dataset_id, owner_id) * 3,
            ).fetchone()
        return dict(row) if row else {}

    def delete_dataset_version(
        self, version_id: str, owner_id: str, deleted_by: str = ""
    ) -> bool:
        with self._connect() as db:
            version = db.execute(
                "SELECT * FROM science_dataset_versions "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (version_id, owner_id),
            ).fetchone()
            if version is None:
                return False
            dataset = db.execute(
                "SELECT current_version_id FROM science_datasets "
                "WHERE id = ? AND owner_id = ?",
                (version["dataset_id"], owner_id),
            ).fetchone()
            if dataset and dataset["current_version_id"] == version_id:
                raise ValueError("当前版本不能直接删除，请先恢复其他版本或归档数据集")
            refs = db.execute(
                "SELECT COUNT(*) AS count FROM science_analysis_runs "
                "WHERE dataset_version_id = ? AND owner_id = ?",
                (version_id, owner_id),
            ).fetchone()["count"]
            if refs:
                raise ValueError("该数据版本被历史 Analysis Run 引用，不能物理删除")
            cursor = db.execute(
                "UPDATE science_dataset_versions SET deleted_at = ?, deleted_by = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now_iso(), deleted_by, version_id, owner_id),
            )
            return cursor.rowcount > 0

    def purge_dataset(self, dataset_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM science_datasets WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (dataset_id, owner_id),
            )
            return cursor.rowcount > 0

    # Assets ------------------------------------------------------------
    def create_asset(self, owner_id: str, project_id: str, values: dict[str, Any]) -> dict[str, Any]:
        row = {
            "id": make_id("sci-asset"),
            "owner_id": owner_id,
            "project_id": project_id,
            "filename": values["filename"],
            "original_name": values["original_name"],
            "mime_type": values.get("mime_type", ""),
            "size_bytes": int(values.get("size_bytes") or 0),
            "storage_path": values["storage_path"],
            "kind": values.get("kind", "document"),
            "sha256": values["sha256"],
            "extracted_text": str(values.get("extracted_text") or "")[:500_000],
            "metadata_json": _dump(values.get("metadata") or {}),
            "created_at": now_iso(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_assets(
                    id, owner_id, project_id, filename, original_name, mime_type,
                    size_bytes, storage_path, kind, sha256, extracted_text,
                    metadata_json, created_at
                ) VALUES(
                    :id, :owner_id, :project_id, :filename, :original_name, :mime_type,
                    :size_bytes, :storage_path, :kind, :sha256, :extracted_text,
                    :metadata_json, :created_at
                )
                """,
                row,
            )
        return self.get_asset(row["id"], owner_id) or {}

    def list_assets(
        self,
        project_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_assets WHERE project_id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL) "
                "ORDER BY created_at DESC",
                (project_id, owner_id, int(include_deleted)),
            ).fetchall()
        return [self._public(row, ("metadata_json",)) or {} for row in rows]

    def get_asset(
        self,
        asset_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_assets WHERE id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL)",
                (asset_id, owner_id, int(include_deleted)),
            ).fetchone()
        return self._public(row, ("metadata_json",))

    def delete_asset(self, asset_id: str, owner_id: str, deleted_by: str = "") -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_assets SET deleted_at = ?, deleted_by = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now_iso(), deleted_by, asset_id, owner_id),
            )
            return cursor.rowcount > 0

    def restore_asset(self, asset_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_assets SET deleted_at = NULL, deleted_by = '' "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NOT NULL",
                (asset_id, owner_id),
            )
            return cursor.rowcount > 0

    def purge_asset(self, asset_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM science_assets WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (asset_id, owner_id),
            )
            return cursor.rowcount > 0

    def create_asset_text_version(
        self,
        *,
        asset_id: str,
        owner_id: str,
        content: str,
        source: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._connect() as db:
            asset = db.execute(
                "SELECT project_id FROM science_assets "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (asset_id, owner_id),
            ).fetchone()
            if asset is None:
                raise LookupError("研究资料不存在")
            version = int(
                db.execute(
                    "SELECT COALESCE(MAX(version_no), 0) + 1 AS version "
                    "FROM science_asset_text_versions WHERE asset_id = ?",
                    (asset_id,),
                ).fetchone()["version"]
            )
            row = {
                "id": make_id("sci-text"),
                "asset_id": asset_id,
                "owner_id": owner_id,
                "project_id": asset["project_id"],
                "version_no": version,
                "content": content[:500_000],
                "source": source,
                "metadata_json": _dump(metadata or {}),
                "created_at": now_iso(),
            }
            db.execute(
                """
                INSERT INTO science_asset_text_versions(
                    id, asset_id, owner_id, project_id, version_no, content,
                    source, metadata_json, created_at
                ) VALUES(
                    :id, :asset_id, :owner_id, :project_id, :version_no,
                    :content, :source, :metadata_json, :created_at
                )
                """,
                row,
            )
            db.execute(
                "UPDATE science_assets SET extracted_text = ? "
                "WHERE id = ? AND owner_id = ?",
                (row["content"], asset_id, owner_id),
            )
        item = dict(row)
        item["metadata"] = _load(item.pop("metadata_json", "{}"), {})
        return item

    def list_asset_text_versions(
        self, asset_id: str, owner_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_asset_text_versions "
                "WHERE asset_id = ? AND owner_id = ? ORDER BY version_no DESC",
                (asset_id, owner_id),
            ).fetchall()
        return [self._public(row, ("metadata_json",)) or {} for row in rows]

    # Protocols ---------------------------------------------------------
    def create_protocol(
        self,
        owner_id: str,
        project_id: str,
        *,
        dataset_id: str | None,
        name: str,
        experiment_type: str,
        goal: str,
        ai_plan: dict[str, Any],
        decisions: dict[str, Any],
        confirmed: bool,
    ) -> dict[str, Any]:
        with self._connect() as db:
            version = int(
                db.execute(
                    "SELECT COALESCE(MAX(version), 0) + 1 AS next "
                    "FROM science_protocols WHERE project_id = ? AND owner_id = ?",
                    (project_id, owner_id),
                ).fetchone()["next"]
            )
        stamp = now_iso()
        row = {
            "id": make_id("sci-protocol"),
            "owner_id": owner_id,
            "project_id": project_id,
            "dataset_id": dataset_id,
            "name": name.strip()[:160] or "分析方案",
            "experiment_type": experiment_type[:60],
            "goal": goal.strip()[:4000],
            "ai_plan_json": _dump(ai_plan),
            "decisions_json": _dump(decisions),
            "confirmed": int(confirmed),
            "version": version,
            "created_at": stamp,
            "updated_at": stamp,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_protocols(
                    id, owner_id, project_id, dataset_id, name, experiment_type,
                    goal, ai_plan_json, decisions_json, confirmed, version,
                    created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :project_id, :dataset_id, :name, :experiment_type,
                    :goal, :ai_plan_json, :decisions_json, :confirmed, :version,
                    :created_at, :updated_at
                )
                """,
                row,
            )
        return self.get_protocol(row["id"], owner_id) or {}

    def get_protocol(self, protocol_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_protocols WHERE id = ? AND owner_id = ?",
                (protocol_id, owner_id),
            ).fetchone()
        return self._public(row, ("ai_plan_json", "decisions_json"))

    def list_protocols(self, project_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_protocols WHERE project_id = ? AND owner_id = ? "
                "ORDER BY version DESC",
                (project_id, owner_id),
            ).fetchall()
        return [
            self._public(row, ("ai_plan_json", "decisions_json")) or {}
            for row in rows
        ]

    # Jobs and runs -----------------------------------------------------
    def create_run_and_job(
        self,
        *,
        owner_id: str,
        project_id: str,
        dataset_id: str,
        dataset_version_id: str,
        dataset_name_snapshot: str,
        dataset_filename_snapshot: str,
        dataset_version_no_snapshot: int,
        protocol_id: str | None,
        method_id: str,
        method_version: str,
        parameters: dict[str, Any],
        units: dict[str, Any],
        dependencies: dict[str, Any],
        dedupe_key: str,
        timeout_seconds: int,
        random_seed: int | None,
    ) -> dict[str, Any]:
        stamp = now_iso()
        run_id = make_id("sci-run")
        job_id = make_id("sci-job")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                """
                SELECT j.*, r.results_json
                FROM science_jobs j JOIN science_analysis_runs r ON r.id = j.run_id
                WHERE j.owner_id = ? AND j.dedupe_key = ?
                  AND j.status IN ('queued', 'running')
                ORDER BY j.created_at DESC LIMIT 1
                """,
                (owner_id, dedupe_key),
            ).fetchone()
            if active:
                item = dict(active)
                item["results"] = _load(item.pop("results_json", "{}"), {})
                item["duplicate"] = True
                return item
            db.execute(
                """
                INSERT INTO science_analysis_runs(
                    id, owner_id, project_id, dataset_id, dataset_version_id,
                    dataset_name_snapshot, dataset_filename_snapshot,
                    dataset_version_no_snapshot,
                    protocol_id, method_id, method_version, parameters_json,
                    units_json, dependencies_json, random_seed, status,
                    results_json, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', '{}', ?)
                """,
                (
                    run_id, owner_id, project_id, dataset_id, dataset_version_id,
                    dataset_name_snapshot, dataset_filename_snapshot,
                    dataset_version_no_snapshot,
                    protocol_id, method_id, method_version, _dump(parameters),
                    _dump(units), _dump(dependencies), random_seed, stamp,
                ),
            )
            db.execute(
                """
                INSERT INTO science_jobs(
                    id, owner_id, project_id, dataset_id, dataset_version_id,
                    protocol_id, run_id, method_id, method_version,
                    parameters_json, units_json, dedupe_key, status, progress,
                    timeout_seconds, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 0, ?, ?)
                """,
                (
                    job_id, owner_id, project_id, dataset_id, dataset_version_id,
                    protocol_id, run_id, method_id, method_version,
                    _dump(parameters), _dump(units), dedupe_key,
                    timeout_seconds, stamp,
                ),
            )
            self._event(
                db, owner_id, job_id, "job.queued", "计算任务已进入队列", {}
            )
        job = self.get_job(job_id, owner_id) or {}
        job["duplicate"] = False
        return job

    @staticmethod
    def _event(
        db: sqlite3.Connection,
        owner_id: str,
        job_id: str,
        event_type: str,
        message: str,
        metadata: dict[str, Any],
    ) -> None:
        db.execute(
            """
            INSERT INTO science_job_events(
                id, owner_id, job_id, event_type, message, metadata_json, created_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (
                make_id("sci-evt"), owner_id, job_id, event_type,
                message[:1000], _dump(metadata), now_iso(),
            ),
        )

    def get_job(self, job_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
        return self._public(row, ("parameters_json", "units_json"))

    def list_jobs(self, project_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_jobs WHERE project_id = ? AND owner_id = ? "
                "ORDER BY created_at DESC LIMIT 200",
                (project_id, owner_id),
            ).fetchall()
        return [self._public(row, ("parameters_json", "units_json")) or {} for row in rows]

    def create_profile_job(
        self,
        *,
        owner_id: str,
        project_id: str,
        dataset_id: str,
        dataset_version_id: str,
    ) -> dict[str, Any]:
        with self._connect() as db:
            active = db.execute(
                "SELECT * FROM science_profile_jobs "
                "WHERE owner_id = ? AND dataset_version_id = ? "
                "AND status IN ('queued', 'running') "
                "ORDER BY created_at DESC LIMIT 1",
                (owner_id, dataset_version_id),
            ).fetchone()
            if active:
                item = self._public(active, ("result_json",)) or {}
                item["duplicate"] = True
                return item
            row = {
                "id": make_id("sci-profile"),
                "owner_id": owner_id,
                "project_id": project_id,
                "dataset_id": dataset_id,
                "dataset_version_id": dataset_version_id,
                "status": "queued",
                "progress": 0,
                "result_json": "{}",
                "error": "",
                "worker_id": "",
                "created_at": now_iso(),
                "started_at": None,
                "finished_at": None,
            }
            db.execute(
                """
                INSERT INTO science_profile_jobs(
                    id, owner_id, project_id, dataset_id, dataset_version_id,
                    status, progress, result_json, error, worker_id,
                    created_at, started_at, finished_at
                ) VALUES(
                    :id, :owner_id, :project_id, :dataset_id, :dataset_version_id,
                    :status, :progress, :result_json, :error, :worker_id,
                    :created_at, :started_at, :finished_at
                )
                """,
                row,
            )
        item = self.get_profile_job(row["id"], owner_id) or {}
        item["duplicate"] = False
        return item

    def get_profile_job(self, job_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_profile_jobs "
                "WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
        return self._public(row, ("result_json",))

    def claim_profile_job(self, worker_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM science_profile_jobs WHERE status = 'queued' "
                "ORDER BY created_at LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            stamp = now_iso()
            db.execute(
                "UPDATE science_profile_jobs SET status = 'running', progress = 1, "
                "worker_id = ?, started_at = ? WHERE id = ? AND status = 'queued'",
                (worker_id, stamp, row["id"]),
            )
        return self.get_profile_job(row["id"], row["owner_id"])

    def claim_profile_job_by_id(
        self, job_id: str, worker_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_profile_jobs "
                "WHERE id = ? AND status = 'queued'",
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            cursor = db.execute(
                "UPDATE science_profile_jobs SET status = 'running', progress = 1, "
                "worker_id = ?, started_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (worker_id, now_iso(), job_id),
            )
            if cursor.rowcount <= 0:
                return None
        return self.get_profile_job(job_id, row["owner_id"])

    def update_profile_progress(
        self, job_id: str, owner_id: str, progress: int
    ) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE science_profile_jobs SET progress = ? "
                "WHERE id = ? AND owner_id = ? AND status = 'running'",
                (max(1, min(99, int(progress))), job_id, owner_id),
            )

    def finish_profile_job(
        self,
        job_id: str,
        owner_id: str,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_profile_jobs SET status = 'succeeded', progress = 100, "
                "result_json = ?, finished_at = ? "
                "WHERE id = ? AND owner_id = ? AND status = 'running'",
                (_dump(result), now_iso(), job_id, owner_id),
            )
            if cursor.rowcount <= 0:
                return self.get_profile_job(job_id, owner_id)
        return self.get_profile_job(job_id, owner_id)

    def fail_profile_job(
        self, job_id: str, owner_id: str, error: str
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute(
                "UPDATE science_profile_jobs SET status = 'failed', error = ?, "
                "finished_at = ? WHERE id = ? AND owner_id = ? "
                "AND status IN ('queued', 'running')",
                (error[:4000], now_iso(), job_id, owner_id),
            )
        return self.get_profile_job(job_id, owner_id)

    def claim_job(self, worker_id: str, lease_seconds: int) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM science_jobs WHERE status = 'queued' "
                "ORDER BY created_at LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            stamp = now_iso()
            lease = (
                datetime.now(timezone.utc) + timedelta(seconds=max(5, lease_seconds))
            ).isoformat(timespec="seconds")
            db.execute(
                """
                UPDATE science_jobs SET status = 'running', progress = 1,
                    worker_id = ?, lease_until = ?, started_at = ?,
                    finished_at = NULL, attempt = attempt + 1, error = ''
                WHERE id = ? AND status = 'queued'
                """,
                (worker_id, lease, stamp, row["id"]),
            )
            db.execute(
                "UPDATE science_analysis_runs SET status = 'running', started_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (stamp, row["run_id"]),
            )
            self._event(
                db, row["owner_id"], row["id"], "job.started",
                "科学计算 Worker 已领取任务", {"worker_id": worker_id},
            )
        return self.get_job(row["id"], row["owner_id"])

    def claim_job_by_id(
        self, job_id: str, worker_id: str, lease_seconds: int
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND status = 'queued'",
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            stamp = now_iso()
            lease = (
                datetime.now(timezone.utc)
                + timedelta(seconds=max(5, lease_seconds))
            ).isoformat(timespec="seconds")
            cursor = db.execute(
                """
                UPDATE science_jobs SET status = 'running', progress = 1,
                    worker_id = ?, lease_until = ?, started_at = ?,
                    finished_at = NULL, attempt = attempt + 1, error = ''
                WHERE id = ? AND status = 'queued'
                """,
                (worker_id, lease, stamp, job_id),
            )
            if cursor.rowcount <= 0:
                return None
            db.execute(
                "UPDATE science_analysis_runs SET status = 'running', started_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (stamp, row["run_id"]),
            )
            self._event(
                db, row["owner_id"], job_id, "job.started",
                "内联科学计算 Worker 已领取任务", {"worker_id": worker_id},
            )
        return self.get_job(job_id, row["owner_id"])

    def recover_expired_jobs(self) -> int:
        stamp = now_iso()
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_jobs WHERE status = 'running' "
                "AND lease_until IS NOT NULL AND lease_until < ?",
                (stamp,),
            ).fetchall()
            for row in rows:
                message = "Worker 租约过期，任务已标记失败；可使用相同参数重新执行"
                db.execute(
                    "UPDATE science_jobs SET status = 'failed', error = ?, finished_at = ? "
                    "WHERE id = ?",
                    (message, stamp, row["id"]),
                )
                db.execute(
                    "UPDATE science_analysis_runs SET status = 'failed', error = ?, "
                    "finished_at = ? WHERE id = ?",
                    (message, stamp, row["run_id"]),
                )
                self._event(
                    db, row["owner_id"], row["id"], "job.lease_expired", message, {}
                )
        return len(rows)

    def update_job_progress(self, job_id: str, owner_id: str, progress: int) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE science_jobs SET progress = ? WHERE id = ? AND owner_id = ?",
                (max(0, min(99, int(progress))), job_id, owner_id),
            )

    def renew_job_lease(
        self,
        *,
        job_id: str,
        owner_id: str,
        worker_id: str,
        lease_seconds: int,
        progress: int | None = None,
    ) -> bool:
        stamp = now_iso()
        lease = (
            datetime.now(timezone.utc)
            + timedelta(seconds=max(5, lease_seconds))
        ).isoformat(timespec="seconds")
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_jobs SET lease_until = ?, heartbeat_at = ?, "
                "progress = COALESCE(?, progress) "
                "WHERE id = ? AND owner_id = ? AND worker_id = ? "
                "AND status = 'running' AND cancel_requested = 0",
                (
                    lease,
                    stamp,
                    None if progress is None else max(1, min(99, int(progress))),
                    job_id,
                    owner_id,
                    worker_id,
                ),
            )
            return cursor.rowcount > 0

    def request_job_cancel(
        self, job_id: str, owner_id: str, requested_by: str
    ) -> dict[str, Any] | None:
        stamp = now_iso()
        with self._connect() as db:
            job = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            if job is None:
                return None
            if job["status"] in {"succeeded", "failed", "cancelled", "timed_out"}:
                raise ValueError("已完成、失败、取消或超时的任务不能再次取消")
            if job["status"] == "queued":
                db.execute(
                    "UPDATE science_jobs SET status = 'cancelled', "
                    "cancel_requested = 1, cancel_requested_at = ?, "
                    "cancel_requested_by = ?, finished_at = ? "
                    "WHERE id = ? AND owner_id = ?",
                    (stamp, requested_by, stamp, job_id, owner_id),
                )
                db.execute(
                    "UPDATE science_analysis_runs SET status = 'cancelled', "
                    "finished_at = ?, error = '用户取消' "
                    "WHERE id = ? AND owner_id = ?",
                    (stamp, job["run_id"], owner_id),
                )
                self._event(
                    db, owner_id, job_id, "job.cancelled",
                    "用户在排队阶段取消任务", {}, 
                )
            else:
                db.execute(
                    "UPDATE science_jobs SET cancel_requested = 1, "
                    "cancel_requested_at = ?, cancel_requested_by = ? "
                    "WHERE id = ? AND owner_id = ? AND status = 'running'",
                    (stamp, requested_by, job_id, owner_id),
                )
                self._event(
                    db, owner_id, job_id, "job.cancel_requested",
                    "用户请求取消，Worker 正在终止计算进程", {},
                )
        return self.get_job(job_id, owner_id)

    def cancel_job_now(
        self,
        *,
        job_id: str,
        owner_id: str,
        worker_id: str,
        message: str,
    ) -> dict[str, Any] | None:
        stamp = now_iso()
        with self._connect() as db:
            job = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            if job is None:
                return None
            cursor = db.execute(
                "UPDATE science_jobs SET status = 'cancelled', finished_at = ?, "
                "error = ? WHERE id = ? AND owner_id = ? AND worker_id = ? "
                "AND status = 'running'",
                (stamp, message[:4000], job_id, owner_id, worker_id),
            )
            if cursor.rowcount <= 0:
                return self.get_job(job_id, owner_id)
            db.execute(
                "UPDATE science_analysis_runs SET status = 'cancelled', "
                "error = ?, finished_at = ? WHERE id = ? AND owner_id = ?",
                (message[:4000], stamp, job["run_id"], owner_id),
            )
            self._event(db, owner_id, job_id, "job.cancelled", message[:1000], {})
        return self.get_job(job_id, owner_id)

    def timeout_job(
        self,
        *,
        job_id: str,
        owner_id: str,
        worker_id: str,
        message: str,
    ) -> dict[str, Any] | None:
        stamp = now_iso()
        with self._connect() as db:
            job = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            if job is None:
                return None
            cursor = db.execute(
                "UPDATE science_jobs SET status = 'timed_out', finished_at = ?, "
                "timed_out_at = ?, error = ? "
                "WHERE id = ? AND owner_id = ? AND worker_id = ? "
                "AND status = 'running'",
                (stamp, stamp, message[:4000], job_id, owner_id, worker_id),
            )
            if cursor.rowcount <= 0:
                return self.get_job(job_id, owner_id)
            db.execute(
                "UPDATE science_analysis_runs SET status = 'timed_out', "
                "error = ?, finished_at = ? WHERE id = ? AND owner_id = ?",
                (message[:4000], stamp, job["run_id"], owner_id),
            )
            self._event(db, owner_id, job_id, "job.timed_out", message[:1000], {})
        return self.get_job(job_id, owner_id)

    def finish_job(
        self,
        *,
        job_id: str,
        owner_id: str,
        results: dict[str, Any],
        log_text: str,
        explanation: str = "",
        worker_id: str | None = None,
    ) -> dict[str, Any] | None:
        stamp = now_iso()
        with self._connect() as db:
            job = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            if job is None:
                return None
            guard = " AND worker_id = ?" if worker_id else ""
            values: tuple[Any, ...] = (
                (stamp, job_id, owner_id, worker_id)
                if worker_id
                else (stamp, job_id, owner_id)
            )
            cursor = db.execute(
                "UPDATE science_jobs SET status = 'succeeded', progress = 100, "
                "error = '', finished_at = ? "
                "WHERE id = ? AND owner_id = ? AND status = 'running' "
                "AND cancel_requested = 0" + guard,
                values,
            )
            if cursor.rowcount <= 0:
                return self.get_job(job_id, owner_id)
            db.execute(
                "UPDATE science_analysis_runs SET status = 'succeeded', "
                "results_json = ?, dependencies_json = ?, explanation = ?, "
                "log_text = ?, error = '', "
                "finished_at = ? WHERE id = ? AND owner_id = ?",
                (
                    _dump(results),
                    _dump(results.get("dependencies") or {}),
                    explanation[:10_000],
                    log_text[:50_000],
                    stamp,
                    job["run_id"],
                    owner_id,
                ),
            )
            self._event(
                db, owner_id, job_id, "job.succeeded", "科学计算完成", {}
            )
        return self.get_run(job["run_id"], owner_id)

    def fail_job(
        self,
        *,
        job_id: str,
        owner_id: str,
        error: str,
        log_text: str = "",
        worker_id: str | None = None,
    ) -> dict[str, Any] | None:
        stamp = now_iso()
        with self._connect() as db:
            job = db.execute(
                "SELECT * FROM science_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            if job is None:
                return None
            guard = " AND worker_id = ?" if worker_id else ""
            values: tuple[Any, ...] = (
                (error[:4000], stamp, job_id, owner_id, worker_id)
                if worker_id
                else (error[:4000], stamp, job_id, owner_id)
            )
            cursor = db.execute(
                "UPDATE science_jobs SET status = 'failed', error = ?, finished_at = ? "
                "WHERE id = ? AND owner_id = ? AND status IN ('queued', 'running')"
                + guard,
                values,
            )
            if cursor.rowcount <= 0:
                return self.get_job(job_id, owner_id)
            db.execute(
                "UPDATE science_analysis_runs SET status = 'failed', error = ?, "
                "log_text = ?, finished_at = ? WHERE id = ? AND owner_id = ?",
                (error[:4000], log_text[:50_000], stamp, job["run_id"], owner_id),
            )
            self._event(
                db, owner_id, job_id, "job.failed", error[:1000], {}
            )
        return self.get_job(job_id, owner_id)

    def list_job_events(self, job_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_job_events WHERE job_id = ? AND owner_id = ? "
                "ORDER BY created_at, rowid",
                (job_id, owner_id),
            ).fetchall()
        return [self._public(row, ("metadata_json",)) or {} for row in rows]

    def get_run(self, run_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_analysis_runs WHERE id = ? AND owner_id = ?",
                (run_id, owner_id),
            ).fetchone()
        item = self._public(
            row,
            (
                "parameters_json", "units_json", "dependencies_json",
                "results_json",
            ),
        )
        if item is not None:
            item["artifacts"] = self.list_artifacts(owner_id, run_id=run_id)
        return item

    def list_runs(self, project_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT r.*,
                    COALESCE(NULLIF(r.dataset_name_snapshot, ''), d.name)
                        AS dataset_name,
                    COALESCE(r.dataset_version_no_snapshot, v.version_no)
                        AS version_no
                FROM science_analysis_runs r
                LEFT JOIN science_datasets d ON d.id = r.dataset_id
                LEFT JOIN science_dataset_versions v ON v.id = r.dataset_version_id
                WHERE r.project_id = ? AND r.owner_id = ?
                ORDER BY r.created_at DESC LIMIT 300
                """,
                (project_id, owner_id),
            ).fetchall()
        return [
            self._public(
                row,
                (
                    "parameters_json", "units_json", "dependencies_json",
                    "results_json",
                ),
            ) or {}
            for row in rows
        ]

    def update_run_explanation(self, run_id: str, owner_id: str, text: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_analysis_runs SET explanation = ? "
                "WHERE id = ? AND owner_id = ?",
                (text[:10_000], run_id, owner_id),
            )
            return cursor.rowcount > 0

    # Artifacts and figures ---------------------------------------------
    def create_artifact(
        self,
        *,
        owner_id: str,
        project_id: str,
        run_id: str | None,
        figure_id: str | None,
        kind: str,
        filename: str,
        mime_type: str,
        storage_path: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = {
            "id": make_id("sci-art"),
            "owner_id": owner_id,
            "project_id": project_id,
            "run_id": run_id,
            "figure_id": figure_id,
            "kind": kind,
            "filename": filename,
            "mime_type": mime_type,
            "storage_path": storage_path,
            "metadata_json": _dump(metadata or {}),
            "created_at": now_iso(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_analysis_artifacts(
                    id, owner_id, project_id, run_id, figure_id, kind, filename,
                    mime_type, storage_path, metadata_json, created_at
                ) VALUES(
                    :id, :owner_id, :project_id, :run_id, :figure_id, :kind,
                    :filename, :mime_type, :storage_path, :metadata_json, :created_at
                )
                """,
                row,
            )
        return self.get_artifact(row["id"], owner_id) or {}

    def get_artifact(self, artifact_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_analysis_artifacts WHERE id = ? AND owner_id = ?",
                (artifact_id, owner_id),
            ).fetchone()
        return self._public(row, ("metadata_json",))

    def list_artifacts(
        self,
        owner_id: str,
        *,
        run_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["owner_id = ?"]
        params: list[Any] = [owner_id]
        if run_id:
            clauses.append("run_id = ?")
            params.append(run_id)
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM science_analysis_artifacts WHERE {' AND '.join(clauses)} "
                "ORDER BY created_at DESC",
                params,
            ).fetchall()
        return [self._public(row, ("metadata_json",)) or {} for row in rows]

    def create_figure(
        self,
        *,
        owner_id: str,
        project_id: str,
        dataset_id: str,
        dataset_version_id: str,
        run_id: str | None,
        name: str,
        chart_type: str,
        config: dict[str, Any],
        plotly: dict[str, Any],
    ) -> dict[str, Any]:
        row = {
            "id": make_id("sci-fig"),
            "owner_id": owner_id,
            "project_id": project_id,
            "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id,
            "run_id": run_id,
            "name": name[:160] or "科学图表",
            "chart_type": chart_type,
            "config_json": _dump(config),
            "plotly_json": _dump(plotly),
            "status": "ready",
            "error": "",
            "created_at": now_iso(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_figures(
                    id, owner_id, project_id, dataset_id, dataset_version_id,
                    run_id, name, chart_type, config_json, plotly_json,
                    status, error, created_at
                ) VALUES(
                    :id, :owner_id, :project_id, :dataset_id, :dataset_version_id,
                    :run_id, :name, :chart_type, :config_json, :plotly_json,
                    :status, :error, :created_at
                )
                """,
                row,
            )
        return self.get_figure(row["id"], owner_id) or {}

    def get_figure(
        self,
        figure_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_figures WHERE id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL)",
                (figure_id, owner_id, int(include_deleted)),
            ).fetchone()
        item = self._public(row, ("config_json", "plotly_json"))
        if item is not None:
            item["artifacts"] = self.list_artifacts(owner_id)
            item["artifacts"] = [
                artifact for artifact in item["artifacts"]
                if artifact.get("figure_id") == figure_id
            ]
        return item

    def list_figures(
        self,
        project_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_figures WHERE project_id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL) "
                "ORDER BY created_at DESC",
                (project_id, owner_id, int(include_deleted)),
            ).fetchall()
        return [self._public(row, ("config_json", "plotly_json")) or {} for row in rows]

    def delete_figure(
        self, figure_id: str, owner_id: str, deleted_by: str = ""
    ) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_figures SET deleted_at = ?, deleted_by = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now_iso(), deleted_by, figure_id, owner_id),
            )
            return cursor.rowcount > 0

    def restore_figure(self, figure_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_figures SET deleted_at = NULL, deleted_by = '' "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NOT NULL",
                (figure_id, owner_id),
            )
            return cursor.rowcount > 0

    def purge_figure(self, figure_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            db.execute(
                "DELETE FROM science_analysis_artifacts "
                "WHERE figure_id = ? AND owner_id = ?",
                (figure_id, owner_id),
            )
            cursor = db.execute(
                "DELETE FROM science_figures WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (figure_id, owner_id),
            )
            return cursor.rowcount > 0

    # Completeness and reports ------------------------------------------
    def replace_completeness(
        self,
        project_id: str,
        owner_id: str,
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        stamp = now_iso()
        with self._connect() as db:
            db.execute(
                "DELETE FROM science_completeness_items "
                "WHERE project_id = ? AND owner_id = ?",
                (project_id, owner_id),
            )
            for item in items:
                db.execute(
                    """
                    INSERT INTO science_completeness_items(
                        id, owner_id, project_id, item_key, title, status,
                        basis, checked_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        make_id("sci-check"), owner_id, project_id,
                        item["key"], item["title"], item["status"],
                        str(item.get("basis") or "")[:2000], stamp,
                    ),
                )
        return self.list_completeness(project_id, owner_id)

    def list_completeness(self, project_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_completeness_items "
                "WHERE project_id = ? AND owner_id = ? ORDER BY rowid",
                (project_id, owner_id),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["key"] = item.pop("item_key")
            items.append(item)
        return items

    def create_report(
        self,
        *,
        owner_id: str,
        project_id: str,
        report_type: str,
        title: str,
        markdown: str,
        run_ids: list[str],
        output_format: str,
        storage_path: str,
        scope: str = "legacy",
    ) -> dict[str, Any]:
        row = {
            "id": make_id("sci-report"),
            "owner_id": owner_id,
            "project_id": project_id,
            "report_type": report_type,
            "title": title[:180],
            "markdown": markdown,
            "run_ids_json": _dump(run_ids),
            "output_format": output_format,
            "storage_path": storage_path,
            "scope": scope,
            "created_at": now_iso(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO science_reports(
                    id, owner_id, project_id, report_type, title, markdown,
                    run_ids_json, output_format, storage_path, scope, created_at
                ) VALUES(
                    :id, :owner_id, :project_id, :report_type, :title, :markdown,
                    :run_ids_json, :output_format, :storage_path, :scope, :created_at
                )
                """,
                row,
            )
        return self.get_report(row["id"], owner_id) or {}

    def get_report(
        self,
        report_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM science_reports WHERE id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL)",
                (report_id, owner_id, int(include_deleted)),
            ).fetchone()
        return self._public(row, ("run_ids_json",))

    def list_reports(
        self,
        project_id: str,
        owner_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM science_reports WHERE project_id = ? AND owner_id = ? "
                "AND (? = 1 OR deleted_at IS NULL) "
                "ORDER BY created_at DESC",
                (project_id, owner_id, int(include_deleted)),
            ).fetchall()
        return [self._public(row, ("run_ids_json",)) or {} for row in rows]

    def delete_report(
        self, report_id: str, owner_id: str, deleted_by: str = ""
    ) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_reports SET deleted_at = ?, deleted_by = ? "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (now_iso(), deleted_by, report_id, owner_id),
            )
            return cursor.rowcount > 0

    def restore_report(self, report_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE science_reports SET deleted_at = NULL, deleted_by = '' "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NOT NULL",
                (report_id, owner_id),
            )
            return cursor.rowcount > 0

    def purge_report(self, report_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM science_reports WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NOT NULL",
                (report_id, owner_id),
            )
            return cursor.rowcount > 0
