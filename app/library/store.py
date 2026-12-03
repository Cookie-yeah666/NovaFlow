from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _row(value: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(value) if value is not None else None


class LibraryStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS library_documents (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    format TEXT NOT NULL,
                    page_count INTEGER,
                    blocks_json TEXT NOT NULL DEFAULT '[]',
                    page_images_json TEXT NOT NULL DEFAULT '[]',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_library_documents_owner
                    ON library_documents(owner_id, created_at);

                CREATE TABLE IF NOT EXISTS library_annotations (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    page INTEGER,
                    quote TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'note',
                    created_at TEXT NOT NULL,
                    block_index INTEGER,
                    start_offset INTEGER,
                    end_offset INTEGER,
                    style TEXT NOT NULL DEFAULT 'note',
                    color TEXT,
                    FOREIGN KEY(document_id) REFERENCES library_documents(id)
                );
                CREATE INDEX IF NOT EXISTS idx_library_annotations_document
                    ON library_annotations(owner_id, document_id, created_at);
                """
            )
            self._migrate_annotations(db)

    @staticmethod
    def _migrate_annotations(db: sqlite3.Connection) -> None:
        """给老库补上"原文锚点 + 标注样式"需要的列（幂等）。"""
        existing = {row["name"] for row in db.execute("PRAGMA table_info(library_annotations)")}
        additions = (
            ("block_index", "INTEGER"),
            ("start_offset", "INTEGER"),
            ("end_offset", "INTEGER"),
            ("style", "TEXT NOT NULL DEFAULT 'note'"),
            ("color", "TEXT"),
            ("group_id", "TEXT"),
        )
        for name, ddl in additions:
            if name not in existing:
                db.execute(f"ALTER TABLE library_annotations ADD COLUMN {name} {ddl}")

    def create_document(
        self,
        owner_id: str,
        *,
        filename: str,
        kind: str,
        format: str,
        page_count: int | None,
        blocks: list[dict[str, Any]],
        page_images: list[str],
        warnings: list[str],
    ) -> dict[str, Any]:
        document_id = _id("doc")
        created_at = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO library_documents(
                    id, owner_id, filename, kind, format, page_count,
                    blocks_json, page_images_json, warnings_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    owner_id,
                    filename,
                    kind,
                    format,
                    page_count,
                    json.dumps(blocks, ensure_ascii=False),
                    json.dumps(page_images, ensure_ascii=False),
                    json.dumps(warnings, ensure_ascii=False),
                    created_at,
                ),
            )
        return self.get_document(owner_id, document_id) or {}

    def list_documents(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM library_documents
                WHERE owner_id = ?
                ORDER BY created_at DESC
                """,
                (owner_id,),
            ).fetchall()
        return [self._public(row, include_blocks=False) for row in rows]

    def delete_document(self, owner_id: str, document_id: str) -> str | None:
        """删掉一份资料连同它的所有批注，返回文件名（供上层清理磁盘文件）。"""
        with self._connect() as db:
            row = db.execute(
                "SELECT filename FROM library_documents WHERE id = ? AND owner_id = ?",
                (document_id, owner_id),
            ).fetchone()
            if row is None:
                return None
            db.execute(
                "DELETE FROM library_annotations WHERE owner_id = ? AND document_id = ?",
                (owner_id, document_id),
            )
            db.execute(
                "DELETE FROM library_documents WHERE id = ? AND owner_id = ?",
                (document_id, owner_id),
            )
        return str(row["filename"])

    def get_document(
        self, owner_id: str, document_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM library_documents WHERE id = ? AND owner_id = ?",
                (document_id, owner_id),
            ).fetchone()
        return self._public(row) if row else None

    def add_annotation(
        self,
        owner_id: str,
        document_id: str,
        *,
        page: int | None,
        quote: str,
        note: str,
        kind: str,
        block_index: int | None = None,
        start_offset: int | None = None,
        end_offset: int | None = None,
        style: str = "note",
        color: str | None = None,
    ) -> dict[str, Any]:
        if self.get_document(owner_id, document_id) is None:
            raise KeyError(document_id)
        annotation_id = _id("note")
        created_at = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO library_annotations(
                    id, document_id, owner_id, page, quote, note, kind, created_at,
                    block_index, start_offset, end_offset, style, color
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    annotation_id,
                    document_id,
                    owner_id,
                    page,
                    quote,
                    note,
                    kind,
                    created_at,
                    block_index,
                    start_offset,
                    end_offset,
                    style,
                    color,
                ),
            )
        return {
            "annotation_id": annotation_id,
            "document_id": document_id,
            "page": page,
            "quote": quote,
            "note": note,
            "kind": kind,
            "created_at": created_at,
            "block_index": block_index,
            "start_offset": start_offset,
            "end_offset": end_offset,
            "style": style,
            "color": color,
        }

    def delete_annotation(
        self, owner_id: str, document_id: str, annotation_id: str
    ) -> bool:
        with self._connect() as db:
            group = db.execute(
                """
                SELECT group_id FROM library_annotations
                WHERE id = ? AND owner_id = ? AND document_id = ?
                """,
                (annotation_id, owner_id, document_id),
            ).fetchone()
            if group is not None and group["group_id"]:
                cursor = db.execute(
                    """
                    DELETE FROM library_annotations
                    WHERE group_id = ? AND owner_id = ? AND document_id = ?
                    """,
                    (group["group_id"], owner_id, document_id),
                )
                return cursor.rowcount > 0
            cursor = db.execute(
                """
                DELETE FROM library_annotations
                WHERE id = ? AND owner_id = ? AND document_id = ?
                """,
                (annotation_id, owner_id, document_id),
            )
        return cursor.rowcount > 0

    def add_annotation_ranges(
        self,
        owner_id: str,
        document_id: str,
        *,
        page: int | None,
        quote: str,
        note: str,
        kind: str,
        ranges: list[dict[str, Any]],
        style: str,
        color: str | None,
    ) -> dict[str, Any]:
        if self.get_document(owner_id, document_id) is None:
            raise KeyError(document_id)
        group_id = _id("grp") if len(ranges) > 1 else None
        created_at = _now()
        ids: list[str] = []
        with self._connect() as db:
            for index, item in enumerate(ranges):
                annotation_id = _id("note")
                ids.append(annotation_id)
                segment_quote = str(item.get("quote") or quote or "")
                db.execute(
                    """
                    INSERT INTO library_annotations(
                        id, document_id, owner_id, page, quote, note, kind, created_at,
                        block_index, start_offset, end_offset, style, color, group_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        annotation_id,
                        document_id,
                        owner_id,
                        page,
                        segment_quote,
                        note if index == 0 else "",
                        kind,
                        created_at,
                        item.get("block_index"),
                        item.get("start_offset"),
                        item.get("end_offset"),
                        style,
                        color,
                        group_id,
                    ),
                )
        first = ranges[0] if ranges else {}
        return {
            "annotation_id": ids[0] if ids else "",
            "annotation_ids": ids,
            "group_id": group_id,
            "document_id": document_id,
            "page": page,
            "quote": quote,
            "note": note,
            "kind": kind,
            "created_at": created_at,
            "block_index": first.get("block_index"),
            "start_offset": first.get("start_offset"),
            "end_offset": first.get("end_offset"),
            "style": style,
            "color": color,
            "ranges": ranges,
        }

    def list_annotations(
        self, owner_id: str, document_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM library_annotations
                WHERE owner_id = ? AND document_id = ?
                ORDER BY created_at ASC
                """,
                (owner_id, document_id),
            ).fetchall()
        grouped: dict[str, list[sqlite3.Row]] = {}
        order: list[str] = []
        for row in rows:
            key = row["group_id"] or f"single:{row['id']}"
            if key not in grouped:
                order.append(key)
            grouped.setdefault(key, []).append(row)
        items: list[dict[str, Any]] = []
        for key in order:
            group = grouped[key]
            first = group[0]
            ranges = [
                {
                    "annotation_id": row["id"],
                    "block_index": row["block_index"],
                    "start_offset": row["start_offset"],
                    "end_offset": row["end_offset"],
                    "quote": row["quote"],
                }
                for row in group
            ]
            quotes = [str(row["quote"] or "").strip() for row in group if row["quote"]]
            items.append(
                {
                    "annotation_id": first["id"],
                    "annotation_ids": [row["id"] for row in group],
                    "group_id": first["group_id"],
                    "document_id": first["document_id"],
                    "page": first["page"],
                    "quote": "\n".join(quotes),
                    "note": next(
                        (row["note"] for row in group if row["note"]),
                        "",
                    ),
                    "kind": first["kind"],
                    "created_at": first["created_at"],
                    "block_index": first["block_index"],
                    "start_offset": first["start_offset"],
                    "end_offset": first["end_offset"],
                    "style": first["style"] or "note",
                    "color": first["color"],
                    "ranges": ranges,
                }
            )
        return items

    def activity_summary(self, owner_id: str) -> dict[str, Any]:
        """一次查询算出成长档案需要的阅读统计，避免逐份资料 N+1。

        ``reading_chars`` 是段落文字总字数；``last_read_at`` 取"最近一次批注"
        与"最近一次导入"里较晚的那个，没有数据时为 ``None``。
        """
        with self._connect() as db:
            documents = db.execute(
                "SELECT blocks_json, created_at FROM library_documents WHERE owner_id = ?",
                (owner_id,),
            ).fetchall()
            last_annotation = db.execute(
                "SELECT MAX(created_at) AS last_at FROM library_annotations WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()

        reading_chars = 0
        last_import_at: str | None = None
        for row in documents:
            blocks = json.loads(row["blocks_json"] or "[]")
            reading_chars += sum(len(block.get("text") or "") for block in blocks)
            created_at = row["created_at"]
            if last_import_at is None or created_at > last_import_at:
                last_import_at = created_at

        candidates = [
            value
            for value in (last_import_at, last_annotation["last_at"] if last_annotation else None)
            if value
        ]
        return {
            "document_count": len(documents),
            "reading_chars": reading_chars,
            "last_read_at": max(candidates) if candidates else None,
        }

    def update_document_extraction(
        self,
        owner_id: str,
        document_id: str,
        *,
        blocks: list[dict[str, Any]],
        warnings: list[str],
        page_count: int | None = None,
    ) -> None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE library_documents
                SET blocks_json = ?, warnings_json = ?,
                    page_count = COALESCE(?, page_count)
                WHERE id = ? AND owner_id = ?
                """,
                (
                    json.dumps(blocks, ensure_ascii=False),
                    json.dumps(warnings, ensure_ascii=False),
                    page_count,
                    document_id,
                    owner_id,
                ),
            )

    @staticmethod
    def _public(row: sqlite3.Row, *, include_blocks: bool = True) -> dict[str, Any]:
        blocks = json.loads(row["blocks_json"] or "[]")
        result = {
            "document_id": row["id"],
            "filename": row["filename"],
            "kind": row["kind"],
            "format": row["format"],
            "page_count": row["page_count"],
            "block_count": len(blocks),
            "page_images": json.loads(row["page_images_json"] or "[]"),
            "warnings": json.loads(row["warnings_json"] or "[]"),
            "created_at": row["created_at"],
        }
        if include_blocks:
            result["blocks"] = blocks
        return result
