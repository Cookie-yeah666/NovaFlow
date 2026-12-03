"""把历史上被"一次性访客身份"分散开的数据，合并到一个主身份下。

背景：访客身份 = ``guest-<cookie 前 20 位>``，而 cookie 之前是**会话级**的，
彻底关掉浏览器就没了，于是每次重开都是一个新身份，看起来"资料全没了"。

用法（默认只预览，不动数据）：

    python tools/merge_guests.py --list
    python tools/merge_guests.py --into guest-XXXXXXXX --dry-run
    python tools/merge_guests.py --into guest-XXXXXXXX --yes

合并内容：
  * library.db —— 文档 + 批注（同名文档跳过，避免出现一堆重复）
  * 磁盘上的 library/<owner>/<filename>/ 目录随之搬迁，并改写 page_images 路径
  * learning.db —— tasks / courses / activity / exams / libraries 等带 owner_id 的表

合并完成后，按提示把 STUDYFORGE_LOCAL_GUEST 写进启动脚本，旧身份就会固定下来。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402

LEARNING_TABLES = (
    "learning_tasks",
    "learning_courses",
    "learning_activity",
    "learning_attempts",
    "learning_calendar_settings",
    "learning_course_materials",
    "learning_exams",
    "learning_focus",
    "learning_libraries",
    "learning_questions",
    "learning_vision_profiles",
    "learning_vision_settings",
)

# 自动化验收脚本产生的临时文件，默认不并入主身份
TEST_PATTERNS = (
    "smoke-notes",
    "data-structures-",
    "linear-models-",
    "layout-check",
    "评选办法.md",
    "示例讲义-",
)


def _is_test_artifact(filename: str) -> bool:
    return any(name in filename for name in TEST_PATTERNS)


def _safe(owner_id: str) -> str:
    return owner_id.replace("/", "_").replace("\\", "_")


def _owner_folders(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {item.name for item in root.iterdir() if item.is_dir()}


def list_owners(library_db: Path, learning_db: Path, root: Path) -> list[dict]:
    stats: dict[str, dict] = {}
    if library_db.exists():
        con = sqlite3.connect(library_db)
        con.row_factory = sqlite3.Row
        for row in con.execute(
            "SELECT owner_id, COUNT(*) n, MAX(created_at) last FROM library_documents GROUP BY owner_id"
        ):
            entry = stats.setdefault(row["owner_id"], {"documents": 0, "tasks": 0, "last": ""})
            entry["documents"] = row["n"]
            entry["last"] = max(entry["last"], row["last"] or "")
        con.close()
    if learning_db.exists():
        con = sqlite3.connect(learning_db)
        try:
            for row in con.execute("SELECT owner_id, COUNT(*) n FROM learning_tasks GROUP BY owner_id"):
                entry = stats.setdefault(row[0], {"documents": 0, "tasks": 0, "last": ""})
                entry["tasks"] = row[1]
        except sqlite3.Error:
            pass
        con.close()
    for folder in _owner_folders(root):
        stats.setdefault(folder, {"documents": 0, "tasks": 0, "last": ""})
    return [
        {"owner_id": owner, **value}
        for owner, value in sorted(stats.items(), key=lambda item: item[1]["documents"], reverse=True)
    ]


def merge_library(
    library_db: Path, root: Path, target: str, *, apply: bool, skip_tests: bool = True
) -> dict:
    if not library_db.exists():
        return {"moved": 0, "skipped": 0, "tests": 0, "annotations": 0}
    con = sqlite3.connect(library_db)
    con.row_factory = sqlite3.Row
    moved = skipped = annotations = tests = 0

    existing = {
        row["filename"]
        for row in con.execute("SELECT filename FROM library_documents WHERE owner_id = ?", (target,))
    }
    documents = con.execute(
        "SELECT id, owner_id, filename, page_images_json FROM library_documents WHERE owner_id != ?",
        (target,),
    ).fetchall()
    for document in documents:
        filename = document["filename"]
        if skip_tests and _is_test_artifact(filename):
            tests += 1
            continue
        if filename in existing:
            skipped += 1
            continue
        existing.add(filename)
        old_owner = document["owner_id"]
        old_dir = root / _safe(old_owner) / _safe(filename)
        new_dir = root / _safe(target) / _safe(filename)
        images = []
        try:
            images = json.loads(document["page_images_json"] or "[]")
        except json.JSONDecodeError:
            images = []
        new_images = [f"{_safe(target)}/{_safe(filename)}/{Path(item).name}" for item in images]
        if apply:
            new_dir.parent.mkdir(parents=True, exist_ok=True)
            if old_dir.exists() and not new_dir.exists():
                shutil.move(str(old_dir), str(new_dir))
            elif old_dir.exists() and new_dir.exists():
                for item in old_dir.iterdir():
                    if not (new_dir / item.name).exists():
                        shutil.move(str(item), str(new_dir / item.name))
                shutil.rmtree(old_dir, ignore_errors=True)
            con.execute(
                "UPDATE library_documents SET owner_id = ?, page_images_json = ? WHERE id = ?",
                (target, json.dumps(new_images, ensure_ascii=False), document["id"]),
            )
            cursor = con.execute(
                "UPDATE library_annotations SET owner_id = ? WHERE document_id = ? AND owner_id != ?",
                (target, document["id"], target),
            )
            annotations += cursor.rowcount or 0
        moved += 1
    if apply:
        con.commit()
    con.close()
    return {"moved": moved, "skipped": skipped, "tests": tests, "annotations": annotations}


def purge_test_documents(library_db: Path, root: Path, *, apply: bool) -> dict:
    """清掉自动化测试留下的临时文档（连同磁盘目录）。"""
    if not library_db.exists():
        return {"documents": 0}
    con = sqlite3.connect(library_db)
    con.row_factory = sqlite3.Row
    rows = [
        row
        for row in con.execute("SELECT id, owner_id, filename FROM library_documents")
        if _is_test_artifact(row["filename"])
    ]
    if apply:
        for row in rows:
            folder = root / _safe(row["owner_id"]) / _safe(row["filename"])
            con.execute("DELETE FROM library_annotations WHERE document_id = ?", (row["id"],))
            con.execute("DELETE FROM library_documents WHERE id = ?", (row["id"],))
            shutil.rmtree(folder, ignore_errors=True)
        con.commit()
    con.close()
    return {"documents": len(rows)}


def merge_learning(learning_db: Path, target: str, *, apply: bool) -> dict:
    if not learning_db.exists():
        return {}
    con = sqlite3.connect(learning_db)
    counts: dict[str, int] = {}
    for table in LEARNING_TABLES:
        try:
            columns = [row[1] for row in con.execute(f"PRAGMA table_info({table})")]
        except sqlite3.Error:
            continue
        if "owner_id" not in columns:
            continue
        try:
            cursor = con.execute(
                f"UPDATE OR IGNORE {table} SET owner_id = ? WHERE owner_id != ?", (target, target)
            )
            counts[table] = cursor.rowcount or 0
        except sqlite3.Error as exc:  # pragma: no cover
            counts[table] = -1
            print(f"  跳过 {table}：{exc}")
    if apply:
        con.commit()
    con.close()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="合并分散的访客身份数据")
    parser.add_argument("--list", action="store_true", help="只列出各身份的数据量")
    parser.add_argument("--into", help="目标身份，例如 guest-XXXXXXXX")
    parser.add_argument("--yes", action="store_true", help="真正执行（默认只预览）")
    parser.add_argument(
        "--keep-tests",
        action="store_true",
        help="连自动化测试产生的临时文件一起合并（默认跳过）",
    )
    parser.add_argument(
        "--purge-tests",
        action="store_true",
        help="顺便删掉测试产生的临时文档（连同磁盘文件）",
    )
    args = parser.parse_args()

    settings = get_settings()
    library_db = settings.library_db_path
    learning_db = settings.learning_db_path
    root = settings.library_root
    print(f"数据目录：{settings.data_dir}\n")

    owners = list_owners(library_db, learning_db, root)
    if args.list or not args.into:
        print(f"{'身份':34s} {'文档':>4s} {'任务':>4s}  最近")
        for item in owners[:25]:
            print(f"{item['owner_id']:34s} {item['documents']:>4d} {item['tasks']:>4d}  {item['last']}")
        if len(owners) > 25:
            print(f"…… 还有 {len(owners) - 25} 个身份")
        if not args.into:
            print("\n用 --into <身份> 指定要合并到哪个身份；先不带 --yes 预览。")
        return 0

    target = args.into.strip()
    if not target.startswith("guest-"):
        print("目标身份必须以 guest- 开头")
        return 2
    print(f"目标身份：{target}")
    library_result = merge_library(
        library_db, root, target, apply=args.yes, skip_tests=not args.keep_tests
    )
    learning_result = merge_learning(learning_db, target, apply=args.yes)
    print(
        f"文档：迁移 {library_result['moved']}，跳过同名 {library_result['skipped']}，"
        f"跳过测试文件 {library_result['tests']}，批注 {library_result['annotations']}"
    )
    print("其他数据：" + ", ".join(f"{k}={v}" for k, v in learning_result.items() if v))
    if args.purge_tests:
        purged = purge_test_documents(library_db, root, apply=args.yes)
        print(f"清理测试文档：{purged['documents']} 份" + ("" if args.yes else "（预览）"))
    if not args.yes:
        print("\n这是预览。确认无误后加 --yes 再次执行。")
        return 0
    print("\n完成。请把下面这行写进启动脚本，让这个身份固定下来：")
    print(f"  set STUDYFORGE_LOCAL_GUEST={target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
