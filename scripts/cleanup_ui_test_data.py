from __future__ import annotations

import argparse
import os
import re
import sqlite3
from pathlib import Path


PROFILE_PATTERNS = (
    re.compile(r"^UI Chat \d+$"),
    re.compile(r"^Round 2 (?:first|second) [0-9a-f]{6}$"),
)

CONVERSATION_PATTERNS = (
    re.compile(r"^你好$"),
    re.compile(r"^课程问答-\d+$"),
    re.compile(r"^本地文件 · studyforge-\d{4}-\d{2}-\d{2}-"),
    re.compile(r"^本机文件 · studyforge-\d{4}-\d{2}-\d{2}-"),
    re.compile(r"^请在桌面给我创建一个点 txt 文件"),
    re.compile(r"^待重命名对话$"),
)


def _database_path() -> Path:
    data_dir = Path(os.environ.get("STUDYFORGE_DATA_DIR", "studyforge_data"))
    path = data_dir / "learning.db"
    if not path.exists():
        raise SystemExit(f"找不到数据库：{path}")
    return path


def _matches(values: list[str], patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(pattern.search(value) for value in values for pattern in patterns)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="预览或清理明确的 UI 自动化测试模型与会话。",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="实际删除匹配项；不指定时只预览。",
    )
    args = parser.parse_args()
    path = _database_path()

    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        profiles = db.execute(
            "SELECT id, owner_id, name, provider, model, base_url, status, is_active "
            "FROM learning_vision_profiles ORDER BY created_at"
        ).fetchall()
        conversations = db.execute(
            "SELECT id, owner_id, title, created_at, archived_at "
            "FROM learning_ai_conversations ORDER BY created_at"
        ).fetchall()

        test_profiles = [
            row
            for row in profiles
            if _matches([row["name"], row["model"], row["base_url"]], PROFILE_PATTERNS)
        ]
        test_conversations = [
            row
            for row in conversations
            if _matches([row["title"]], CONVERSATION_PATTERNS)
        ]

        print(f"数据库：{path.resolve()}")
        print(f"待清理模型：{len(test_profiles)} / {len(profiles)}")
        for row in test_profiles:
            print(
                f"  {row['id']} | {row['name']} | {row['provider']} | "
                f"{row['model']} | active={row['is_active']}"
            )
        print(f"待清理对话：{len(test_conversations)} / {len(conversations)}")
        for row in test_conversations:
            print(f"  {row['id']} | {row['title']} | {row['created_at']}")

        if not args.apply:
            print("当前为预览模式。确认后使用 --apply 执行。")
            return

        profile_ids = [row["id"] for row in test_profiles]
        conversation_ids = [row["id"] for row in test_conversations]
        active_deleted = any(bool(row["is_active"]) for row in test_profiles)
        if profile_ids:
            db.executemany(
                "DELETE FROM learning_vision_profiles WHERE id = ?",
                [(profile_id,) for profile_id in profile_ids],
            )
        if conversation_ids:
            db.executemany(
                "DELETE FROM learning_ai_messages WHERE conversation_id = ?",
                [(conversation_id,) for conversation_id in conversation_ids],
            )
            db.executemany(
                "DELETE FROM learning_ai_conversations WHERE id = ?",
                [(conversation_id,) for conversation_id in conversation_ids],
            )

        if active_deleted:
            fallback = db.execute(
                "SELECT id FROM learning_vision_profiles "
                "WHERE status = 'ok' ORDER BY created_at LIMIT 1"
            ).fetchone()
            if fallback is not None:
                db.execute(
                    "UPDATE learning_vision_profiles SET is_active = 1 WHERE id = ?",
                    (fallback["id"],),
                )
        db.commit()
        print(
            f"已删除 {len(profile_ids)} 个测试模型、"
            f"{len(conversation_ids)} 个测试会话。"
        )


if __name__ == "__main__":
    main()
