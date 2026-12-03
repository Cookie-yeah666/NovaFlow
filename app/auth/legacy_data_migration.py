from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.auth.legacy_migration import LegacyMigrationError, LegacyMigrationService


RULE_VERSION = "batch3b-v1"
SENSITIVE_SOURCE_DIRS = {"secrets", "runtime"}

REFERENCE_COLUMNS: dict[str, dict[str, tuple[str, ...]]] = {
    "learning.db": {
        "learning_questions": ("image_path",),
        "science_assets": ("storage_path",),
        "science_analysis_artifacts": ("storage_path",),
        "science_dataset_versions": ("storage_path",),
        "science_reports": ("storage_path",),
    },
    "exams.db": {
        "exam_exports": ("filename",),
        "exam_import_batches": ("filename",),
        "exam_ocr_job_items": ("filename",),
    },
    "library.db": {
        "library_documents": ("filename", "page_images_json"),
    },
    "literature.db": {
        "literature_document_assets": ("relative_path",),
        "literature_documents": ("original_path",),
        "literature_pdf_annotations": ("path_json",),
    },
    "agent.db": {
        "agent_file_changes": (
            "path",
            "before_path",
            "before_artifact",
            "after_artifact",
        ),
        "agent_workspaces": ("root_path",),
    },
}


class LegacyDataMigrationError(LegacyMigrationError):
    code = "legacy_data_migration_error"
    status_code = 409
    message = "旧账号业务数据迁移失败"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    target = (
        Path(path).resolve().as_uri() + "?mode=ro"
        if read_only
        else str(path)
    )
    connection = sqlite3.connect(
        target,
        uri=read_only,
        timeout=10,
        isolation_level=None,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class LegacyDataMigrationService(LegacyMigrationService):
    """Batch 3B isolated, resumeable business-data migration drill."""

    def _database_names(self) -> tuple[str, ...]:
        return (
            self.settings.learning_db,
            self.settings.exams_db,
            self.settings.library_db,
            "literature.db",
            self.settings.agent_db,
            self.settings.sync_db,
        )

    def _validate_isolated_roots(
        self,
        source_root: Path,
        target_root: Path,
    ) -> tuple[Path, Path]:
        source = Path(source_root).expanduser().resolve()
        target = Path(target_root).expanduser().resolve()
        formal = self.settings.data_dir.expanduser().resolve()
        if source == target:
            raise LegacyDataMigrationError(
                "源目录与目标目录不能相同",
                code="migration_root_overlap",
            )
        if source in target.parents or target in source.parents:
            raise LegacyDataMigrationError(
                "源目录与目标目录不能互相包含",
                code="migration_root_overlap",
            )
        for root in (source, target):
            if root == formal or formal in root.parents or root in formal.parents:
                raise LegacyDataMigrationError(
                    "Batch 3B 只能操作与正式数据目录隔离的副本",
                    code="migration_formal_root_forbidden",
                )
        if not source.is_dir():
            raise LegacyDataMigrationError(
                "源数据目录不存在",
                code="migration_source_missing",
            )
        return source, target

    def _direct_owner_tables(
        self,
        root: Path,
    ) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        for database_name in self._database_names():
            path = root / database_name
            if not path.is_file():
                continue
            db = _connect(path, read_only=True)
            try:
                tables = [
                    str(row[0])
                    for row in db.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                        "ORDER BY name"
                    ).fetchall()
                ]
                result[database_name] = [
                    table
                    for table in tables
                    if "owner_id" in self._table_columns(db, table)
                ]
            finally:
                db.close()
        return result

    @staticmethod
    def _table_columns(db: sqlite3.Connection, table: str) -> set[str]:
        escaped = table.replace('"', '""')
        return {
            str(row[1])
            for row in db.execute(f'PRAGMA table_info("{escaped}")').fetchall()
        }

    def _indirect_tables(self, root: Path) -> list[dict[str, Any]]:
        direct = self._direct_owner_tables(root)
        report = []
        for database_name, direct_tables in direct.items():
            path = root / database_name
            db = _connect(path, read_only=True)
            try:
                tables = [
                    str(row[0])
                    for row in db.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                ]
                for table in tables:
                    if table in direct_tables:
                        continue
                    escaped = table.replace('"', '""')
                    foreign_keys = db.execute(
                        f'PRAGMA foreign_key_list("{escaped}")'
                    ).fetchall()
                    owner_targets = [
                        str(fk["table"])
                        for fk in foreign_keys
                        if str(fk["table"]) in direct_tables
                    ]
                    count = db.execute(
                        f'SELECT COUNT(*) FROM "{escaped}"'
                    ).fetchone()[0]
                    if owner_targets:
                        report.append(
                            {
                                "database": database_name,
                                "table": table,
                                "relationship": "indirect_foreign_key",
                                "parent_tables": owner_targets,
                                "rows": int(count),
                            }
                        )
                    elif count:
                        report.append(
                            {
                                "database": database_name,
                                "table": table,
                                "relationship": "unknown_or_global",
                                "parent_tables": [],
                                "rows": int(count),
                            }
                        )
            finally:
                db.close()
        return report

    def _all_files(self, root: Path) -> list[Path]:
        return sorted(
            path
            for path in root.rglob("*")
            if path.is_file()
            and not any(
                part in SENSITIVE_SOURCE_DIRS
                for part in path.relative_to(root).parts
            )
            and path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}
            and not path.name.endswith((".db-wal", ".db-shm"))
        )

    @staticmethod
    def _path_values(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, (dict, list)):
            values = []
            stack = [value]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    stack.extend(item.values())
                elif isinstance(item, list):
                    stack.extend(item)
                elif isinstance(item, str) and item.strip():
                    values.append(item.strip())
            return values
        text = str(value).strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return [text]
        return LegacyDataMigrationService._path_values(parsed)

    def _file_references(
        self,
        root: Path,
        *,
        owners: set[str],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        references = []
        missing = []
        for database_name, tables in REFERENCE_COLUMNS.items():
            path = root / database_name
            if not path.is_file():
                continue
            db = _connect(path, read_only=True)
            try:
                for table, columns in tables.items():
                    escaped = table.replace('"', '""')
                    table_columns = self._table_columns(db, table)
                    if "owner_id" not in table_columns:
                        continue
                    for column in columns:
                        if column not in table_columns:
                            continue
                        column_sql = column.replace('"', '""')
                        rows = db.execute(
                            f'SELECT owner_id, "{column_sql}" AS value '
                            f'FROM "{escaped}" '
                            f'WHERE owner_id IN ({",".join("?" for _ in owners)}) '
                            f'AND "{column_sql}" IS NOT NULL'
                            if owners
                            else f'SELECT owner_id, "{column_sql}" AS value '
                            f'FROM "{escaped}" WHERE 0',
                            tuple(owners),
                        ).fetchall()
                        for row in rows:
                            for raw in self._path_values(row["value"]):
                                if raw.lower().startswith(("http://", "https://", "data:")):
                                    continue
                                candidate = Path(raw)
                                if candidate.is_absolute():
                                    try:
                                        candidate = candidate.resolve().relative_to(root)
                                    except ValueError:
                                        item = {
                                            "database": database_name,
                                            "table": table,
                                            "column": column,
                                            "owner_id": str(row["owner_id"]),
                                            "value": raw,
                                            "status": "outside_root",
                                        }
                                        missing.append(item)
                                        continue
                                candidate_path = (root / candidate).resolve()
                                try:
                                    candidate_path.relative_to(root)
                                except ValueError:
                                    item = {
                                        "database": database_name,
                                        "table": table,
                                        "column": column,
                                        "owner_id": str(row["owner_id"]),
                                        "value": raw,
                                        "status": "outside_root",
                                    }
                                    missing.append(item)
                                    continue
                                item = {
                                    "database": database_name,
                                    "table": table,
                                    "column": column,
                                    "owner_id": str(row["owner_id"]),
                                    "value": raw,
                                    "relative_path": str(candidate).replace("\\", "/"),
                                    "status": "present" if candidate_path.is_file() else "missing",
                                }
                                if candidate_path.is_file():
                                    item["sha256"] = _sha256(candidate_path)
                                    references.append(item)
                                else:
                                    missing.append(item)
            finally:
                db.close()
        return references, missing

    def _confirmed_mappings(self, source_scope: str) -> dict[str, str]:
        db = _connect(self.store.path, read_only=True)
        try:
            self._assert_auth_epoch(db)
            rows = db.execute(
                """
                SELECT legacy_user_id, cloud_user_id
                FROM legacy_identity_links
                WHERE source_scope = ? AND status = 'confirmed'
                """,
                (source_scope,),
            ).fetchall()
        finally:
            db.close()
        return {
            str(row["legacy_user_id"]): str(row["cloud_user_id"])
            for row in rows
        }

    def preview(self, *, source_root: Path, source_scope: str) -> dict[str, Any]:
        source = Path(source_root).expanduser().resolve()
        scope = self._validate_scope(source_scope)
        direct = self._direct_owner_tables(source)
        mappings = self._confirmed_mappings(scope)
        owner_rows: dict[str, dict[str, dict[str, int]]] = {}
        all_owners: set[str] = set()
        direct_table_count = 0
        for database_name, tables in direct.items():
            db = _connect(source / database_name, read_only=True)
            try:
                for table in tables:
                    direct_table_count += 1
                    escaped = table.replace('"', '""')
                    rows = db.execute(
                        f'SELECT owner_id, COUNT(*) AS count FROM "{escaped}" '
                        "WHERE owner_id IS NOT NULL AND owner_id <> '' "
                        "GROUP BY owner_id"
                    ).fetchall()
                    for row in rows:
                        owner = str(row["owner_id"])
                        all_owners.add(owner)
                        owner_rows.setdefault(owner, {}).setdefault(
                            database_name, {}
                        )[table] = int(row["count"])
            finally:
                db.close()

        cloud_targets = list(mappings.values())
        multiple_old_to_same_new = sorted(
            target
            for target in set(cloud_targets)
            if cloud_targets.count(target) > 1
        )
        unmapped = sorted(
            owner
            for owner in all_owners
            if owner not in mappings and not owner.startswith("guest-")
        )
        conflicts = []
        if multiple_old_to_same_new:
            conflicts.append(
                {
                    "type": "multiple_legacy_to_same_cloud",
                    "cloud_user_ids": multiple_old_to_same_new,
                }
            )
        if unmapped:
            conflicts.append(
                {
                    "type": "unmapped_owner_ids",
                    "owner_ids": unmapped,
                }
            )
        references, missing = self._file_references(source, owners=set(mappings))
        return {
            "source_scope": scope,
            "source_root": str(source),
            "confirmed_mapping_count": len(mappings),
            "mappings": mappings,
            "direct_table_count": direct_table_count,
            "direct_tables": direct,
            "indirect_tables": self._indirect_tables(source),
            "owner_table_counts": owner_rows,
            "file_reference_count": len(references),
            "file_references": references,
            "missing_file_count": len(missing),
            "missing_files": missing,
            "conflicts": conflicts,
        }

    def _manifest(self, root: Path) -> dict[str, Any]:
        databases = {}
        table_counts = {}
        for database_name in self._database_names():
            path = root / database_name
            if not path.is_file():
                continue
            databases[database_name] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
            db = _connect(path, read_only=True)
            try:
                tables = [
                    str(row[0])
                    for row in db.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                ]
                table_counts[database_name] = {
                    table: int(
                        db.execute(
                            f'SELECT COUNT(*) FROM "{table.replace(chr(34), chr(34) * 2)}"'
                        ).fetchone()[0]
                    )
                    for table in tables
                }
            finally:
                db.close()
        files = {
            str(path.relative_to(root)).replace("\\", "/"): _sha256(path)
            for path in self._all_files(root)
        }
        return {
            "databases": databases,
            "table_counts": table_counts,
            "files": files,
        }

    def _copy_source_tree(self, source: Path, target: Path) -> None:
        target.mkdir(parents=True, exist_ok=False)
        for database_name in self._database_names():
            source_db = source / database_name
            if not source_db.is_file():
                continue
            source_connection = sqlite3.connect(
                source_db.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=10,
            )
            target_connection = sqlite3.connect(target / database_name, timeout=10)
            try:
                source_connection.backup(target_connection)
                target_connection.commit()
            finally:
                target_connection.close()
                source_connection.close()
        for directory in sorted(
            path
            for path in source.iterdir()
            if path.is_dir() and path.name not in SENSITIVE_SOURCE_DIRS
        ):
            shutil.copytree(directory, target / directory.name)

    def create_batch(
        self,
        *,
        source_root: Path,
        target_root: Path,
        source_scope: str,
    ) -> dict[str, Any]:
        source, target = self._validate_isolated_roots(source_root, target_root)
        if target.exists() and any(target.iterdir()):
            raise LegacyDataMigrationError(
                "迁移目标必须不存在或为空目录",
                code="migration_target_not_empty",
            )
        if target.exists():
            target.rmdir()
        preview = self.preview(source_root=source, source_scope=source_scope)
        if preview["conflicts"]:
            for conflict in preview["conflicts"]:
                if conflict["type"] == "multiple_legacy_to_same_cloud":
                    raise LegacyDataMigrationError(
                        "多个旧账号不能自动合并到同一个 Cloud 用户",
                        code="legacy_account_merge_conflict",
                        detail=conflict,
                    )
            raise LegacyDataMigrationError(
                "迁移预览存在阻断冲突",
                code="migration_preview_conflict",
                detail=preview["conflicts"],
            )
        if not preview["mappings"]:
            raise LegacyDataMigrationError(
                "没有 confirmed 映射",
                code="migration_no_confirmed_mappings",
            )
        self._copy_source_tree(source, target)
        source_manifest = self._manifest(source)
        target_manifest = self._manifest(target)
        batch_id = f"mig_{datetime.now().strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
        db = _connect(self.store.path)
        try:
            self._assert_auth_epoch(db)
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """
                INSERT INTO legacy_data_migration_batches(
                    batch_id, source_scope, source_root, target_root, status,
                    rule_version, source_manifest_json, target_initial_manifest_json,
                    created_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    source_scope,
                    str(source),
                    str(target),
                    RULE_VERSION,
                    _json(source_manifest),
                    _json(target_manifest),
                    _now(),
                ),
            )
            for legacy_user_id, cloud_user_id in preview["mappings"].items():
                for database_name, tables in preview["direct_tables"].items():
                    for table in tables:
                        expected = (
                            preview["owner_table_counts"]
                            .get(legacy_user_id, {})
                            .get(database_name, {})
                            .get(table, 0)
                        )
                        if expected <= 0:
                            continue
                        db.execute(
                            """
                            INSERT INTO legacy_data_migration_steps(
                                step_id, batch_id, database_name, table_name,
                                old_owner_id, new_owner_id, status, expected_rows,
                                created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                            """,
                            (
                                f"step_{uuid.uuid4().hex}",
                                batch_id,
                                database_name,
                                table,
                                legacy_user_id,
                                cloud_user_id,
                                expected,
                                _now(),
                            ),
                        )
            reference_counts: dict[str, int] = defaultdict(int)
            for item in preview["file_references"]:
                reference_counts[item["relative_path"]] += 1
            for relative_path, digest in target_manifest["files"].items():
                db.execute(
                    """
                    INSERT INTO legacy_data_migration_files(
                        batch_id, relative_path, sha256, reference_count, status
                    ) VALUES (?, ?, ?, ?, 'pending')
                    """,
                    (
                        batch_id,
                        relative_path,
                        digest,
                        reference_counts.get(relative_path, 0),
                    ),
                )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
        return {
            "batch_id": batch_id,
            "status": "pending",
            "preview": preview,
        }

    def batch_status(self, batch_id: str) -> dict[str, Any]:
        db = _connect(self.store.path, read_only=True)
        db.row_factory = sqlite3.Row
        try:
            batch = db.execute(
                "SELECT * FROM legacy_data_migration_batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
            steps = db.execute(
                "SELECT status, COUNT(*) AS count FROM legacy_data_migration_steps "
                "WHERE batch_id = ? GROUP BY status",
                (batch_id,),
            ).fetchall()
        finally:
            db.close()
        if batch is None:
            raise LegacyDataMigrationError(
                "迁移批次不存在",
                code="migration_batch_not_found",
                status_code=404,
            )
        payload = dict(batch)
        payload["steps"] = {str(row["status"]): int(row["count"]) for row in steps}
        return payload

    def _verify_source(self, batch: dict[str, Any]) -> None:
        expected = json.loads(batch["source_manifest_json"])
        actual = self._manifest(Path(batch["source_root"]))
        if actual != expected:
            raise LegacyDataMigrationError(
                "源数据库或文件在批次创建后发生变化",
                code="migration_source_changed",
            )

    def execute_batch(self, batch_id: str) -> dict[str, Any]:
        batch = self.batch_status(batch_id)
        if batch["status"] == "completed":
            return {"batch_id": batch_id, "status": "completed", "transitions": 0}
        if batch["status"] == "rolled_back":
            raise LegacyDataMigrationError(
                "已回滚批次不能继续执行",
                code="migration_batch_rolled_back",
            )
        self._verify_source(batch)
        target_issues = self._validate_target(batch)
        if target_issues:
            raise LegacyDataMigrationError(
                "目标数据库或文件与批次创建时不一致",
                code="migration_target_changed",
                detail=target_issues,
            )
        db = _connect(self.store.path)
        transitions = 0
        completed_databases: set[str] = set()
        current_database: str | None = None
        existing_completed = 0
        try:
            self._assert_auth_epoch(db)
            existing_completed = db.execute(
                "SELECT COUNT(*) FROM legacy_data_migration_steps "
                "WHERE batch_id = ? AND status = 'completed'",
                (batch_id,),
            ).fetchone()[0]
            db.execute(
                "UPDATE legacy_data_migration_batches SET status = 'running', "
                "started_at = COALESCE(started_at, ?), failure_reason = '' "
                "WHERE batch_id = ?",
                (_now(), batch_id),
            )
            steps = db.execute(
                "SELECT * FROM legacy_data_migration_steps "
                "WHERE batch_id = ? AND status <> 'completed' "
                "ORDER BY database_name, table_name, old_owner_id",
                (batch_id,),
            ).fetchall()
            grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
            for step in steps:
                grouped[str(step["database_name"])].append(step)
            target_root = Path(batch["target_root"])
            for database_name, database_steps in sorted(grouped.items()):
                current_database = database_name
                target_db = target_root / database_name
                if not target_db.is_file():
                    raise LegacyDataMigrationError(
                        f"目标数据库不存在：{database_name}",
                        code="migration_target_database_missing",
                    )
                connection = _connect(target_db)
                updates = []
                try:
                    connection.execute("BEGIN IMMEDIATE")
                    for step in database_steps:
                        escaped = str(step["table_name"]).replace('"', '""')
                        before = connection.execute(
                            f'SELECT COUNT(*) FROM "{escaped}" WHERE owner_id = ?',
                            (step["old_owner_id"],),
                        ).fetchone()[0]
                        updated = 0
                        if before:
                            updated = connection.execute(
                                f'UPDATE "{escaped}" SET owner_id = ? WHERE owner_id = ?',
                                (step["new_owner_id"], step["old_owner_id"]),
                            ).rowcount
                        after_old = connection.execute(
                            f'SELECT COUNT(*) FROM "{escaped}" WHERE owner_id = ?',
                            (step["old_owner_id"],),
                        ).fetchone()[0]
                        after_new = connection.execute(
                            f'SELECT COUNT(*) FROM "{escaped}" WHERE owner_id = ?',
                            (step["new_owner_id"],),
                        ).fetchone()[0]
                        if after_old != 0:
                            raise RuntimeError(f"旧 owner 未完全迁移：{database_name}/{step['table_name']}")
                        updates.append(
                            (step["step_id"], before, updated, after_new, _now())
                        )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
                finally:
                    connection.close()
                db.execute("BEGIN IMMEDIATE")
                for step_id, before, updated, after_new, completed_at in updates:
                    db.execute(
                        """
                        UPDATE legacy_data_migration_steps
                        SET status = 'completed', before_rows = ?,
                            updated_rows = ?, after_rows = ?, completed_at = ?
                        WHERE step_id = ?
                        """,
                        (before, updated, after_new, completed_at, step_id),
                    )
                    transitions += updated
                db.commit()
                completed_databases.add(database_name)
                current_database = None
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE legacy_data_migration_batches SET status = 'completed', "
                "completed_at = ? WHERE batch_id = ?",
                (_now(), batch_id),
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            status = (
                "partially_completed"
                if completed_databases or existing_completed
                else "failed"
            )
            db.execute("BEGIN IMMEDIATE")
            if current_database is not None:
                db.execute(
                    "UPDATE legacy_data_migration_steps SET status = 'failed', error = ? "
                    "WHERE batch_id = ? AND database_name = ? AND status <> 'completed'",
                    (str(exc)[:1000], batch_id, current_database),
                )
            else:
                db.execute(
                    "UPDATE legacy_data_migration_steps SET status = 'failed', error = ? "
                    "WHERE batch_id = ? AND status <> 'completed'",
                    (str(exc)[:1000], batch_id),
                )
            db.execute(
                "UPDATE legacy_data_migration_batches SET status = ?, "
                "failure_reason = ?, completed_at = ? WHERE batch_id = ?",
                (status, str(exc)[:1000], _now(), batch_id),
            )
            db.commit()
            raise LegacyDataMigrationError(
                "迁移执行失败，需要核对或回滚",
                code="migration_execution_failed",
                detail={"batch_status": status},
            ) from exc
        finally:
            db.close()
        verification = self.verify_batch(batch_id)
        if verification["status"] != "passed":
            db = _connect(self.store.path)
            try:
                db.execute(
                    "UPDATE legacy_data_migration_batches SET status = 'rollback_required', "
                    "failure_reason = ? WHERE batch_id = ?",
                    ("迁移后核对失败", batch_id),
                )
            finally:
                db.close()
            raise LegacyDataMigrationError(
                "迁移后核对失败",
                code="migration_verification_failed",
            )
        return {
            "batch_id": batch_id,
            "status": "completed",
            "transitions": transitions,
        }

    def _validate_target(self, batch: dict[str, Any]) -> list[str]:
        source = Path(batch["source_root"])
        target = Path(batch["target_root"])
        expected = json.loads(batch["source_manifest_json"])
        issues = []
        for database_name, source_info in expected["databases"].items():
            target_db = target / database_name
            if not target_db.is_file():
                issues.append(f"{database_name}:missing")
                continue
            db = _connect(target_db, read_only=True)
            try:
                tables = expected["table_counts"].get(database_name, {})
                for table, expected_count in tables.items():
                    escaped = table.replace('"', '""')
                    actual = db.execute(
                        f'SELECT COUNT(*) FROM "{escaped}"'
                    ).fetchone()[0]
                    if actual != expected_count:
                        issues.append(f"{database_name}/{table}:row_count")
                if db.execute("PRAGMA foreign_key_check").fetchall():
                    issues.append(f"{database_name}:foreign_key")
            finally:
                db.close()
        for relative, expected_hash in expected["files"].items():
            path = target / relative
            if not path.is_file() or _sha256(path) != expected_hash:
                issues.append(f"{relative}:file_hash")
        actual_files = self._manifest(target)["files"]
        for relative in sorted(set(actual_files) - set(expected["files"])):
            issues.append(f"{relative}:unexpected_file")
        return issues

    def verify_batch(self, batch_id: str) -> dict[str, Any]:
        db = _connect(self.store.path, read_only=True)
        try:
            batch_row = db.execute(
                "SELECT * FROM legacy_data_migration_batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
            mappings = db.execute(
                "SELECT database_name, table_name, old_owner_id, new_owner_id, "
                "expected_rows FROM legacy_data_migration_steps "
                "WHERE batch_id = ?",
                (batch_id,),
            ).fetchall()
        finally:
            db.close()
        if batch_row is None:
            raise LegacyDataMigrationError("迁移批次不存在", code="migration_batch_not_found")
        batch = dict(batch_row)
        issues = self._validate_target(batch)
        source = Path(batch["source_root"])
        target = Path(batch["target_root"])
        for pair in mappings:
            old_owner = str(pair["old_owner_id"])
            database_name = str(pair["database_name"])
            table_name = str(pair["table_name"])
            new_owner = str(pair["new_owner_id"])
            expected_rows = int(pair["expected_rows"])
            connection = _connect(target / database_name, read_only=True)
            try:
                escaped = table_name.replace('"', '""')
                new_count = connection.execute(
                    f'SELECT COUNT(*) FROM "{escaped}" WHERE owner_id = ?',
                    (new_owner,),
                ).fetchone()[0]
                if new_count < expected_rows:
                    issues.append(
                        f"{database_name}/{table_name}:new_owner:{new_owner}"
                    )
            finally:
                connection.close()
            direct = self._direct_owner_tables(target)
            for database_name, tables in direct.items():
                connection = _connect(target / database_name, read_only=True)
                try:
                    for table in tables:
                        escaped = table.replace('"', '""')
                        remaining = connection.execute(
                            f'SELECT COUNT(*) FROM "{escaped}" WHERE owner_id = ?',
                            (old_owner,),
                        ).fetchone()[0]
                        if remaining:
                            issues.append(f"{database_name}/{table}:old_owner:{old_owner}")
                finally:
                    connection.close()
        source_files = self._manifest(source)["files"]
        target_files = self._manifest(target)["files"]
        for relative, digest in source_files.items():
            if target_files.get(relative) != digest:
                issues.append(f"{relative}:file_hash")
        for relative in sorted(set(target_files) - set(source_files)):
            issues.append(f"{relative}:unexpected_file")
        mapped_cloud_users = {str(pair["new_owner_id"]) for pair in mappings}
        migrated_references, migrated_missing = self._file_references(
            target,
            owners=mapped_cloud_users,
        )
        for item in migrated_missing:
            issues.append(f"{item['relative_path']}:missing_file_reference")
        db = _connect(self.store.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            for relative, digest in target_files.items():
                status = (
                    "verified"
                    if source_files.get(relative) == digest
                    else "failed"
                )
                db.execute(
                    "UPDATE legacy_data_migration_files SET status = ? "
                    "WHERE batch_id = ? AND relative_path = ?",
                    (status, batch_id, relative),
                )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
        return {
            "batch_id": batch_id,
            "status": "passed" if not issues else "failed",
            "issues": issues,
            "source_files": len(source_files),
            "target_files": len(target_files),
            "file_references": len(migrated_references),
        }

    def rollback_batch(self, batch_id: str) -> dict[str, Any]:
        batch = self.batch_status(batch_id)
        if batch["status"] not in {
            "failed",
            "partially_completed",
            "rollback_required",
        }:
            raise LegacyDataMigrationError(
                "当前批次状态不允许回滚",
                code="migration_rollback_state_invalid",
            )
        self._verify_source(batch)
        auth_db = _connect(self.store.path, read_only=True)
        try:
            self._assert_auth_epoch(auth_db)
        finally:
            auth_db.close()
        source = Path(batch["source_root"])
        target = Path(batch["target_root"])
        for database_name in self._database_names():
            source_db = source / database_name
            if not source_db.is_file():
                continue
            source_connection = sqlite3.connect(
                source_db.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=10,
            )
            target_path = target / database_name
            for suffix in ("-wal", "-shm"):
                Path(str(target_path) + suffix).unlink(missing_ok=True)
            target_connection = sqlite3.connect(target_path, timeout=10)
            try:
                source_connection.backup(target_connection)
                target_connection.commit()
            finally:
                target_connection.close()
                source_connection.close()
        self._restore_files(source, target)
        db = _connect(self.store.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE legacy_data_migration_steps SET status = 'rolled_back' "
                "WHERE batch_id = ?",
                (batch_id,),
            )
            db.execute(
                "UPDATE legacy_data_migration_batches SET status = 'rolled_back', "
                "completed_at = ? WHERE batch_id = ?",
                (_now(), batch_id),
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
        return {"batch_id": batch_id, "status": "rolled_back"}

    @staticmethod
    def _restore_files(source: Path, target: Path) -> None:
        for directory in sorted(path for path in source.iterdir() if path.is_dir()):
            destination = target / directory.name
            if destination.exists():
                for source_file in directory.rglob("*"):
                    if not source_file.is_file():
                        continue
                    relative = source_file.relative_to(source)
                    target_file = target / relative
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source_file, target_file)
            else:
                shutil.copytree(directory, destination)
