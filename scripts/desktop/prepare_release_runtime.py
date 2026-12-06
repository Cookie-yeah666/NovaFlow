from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


IGNORED_DIRECTORY_NAMES = {
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "studyforge_data",
    "secrets",
    "agent_workspaces",
    "agent_snapshots",
    "backups",
    "logs",
}
IGNORED_FILE_PATTERNS = {
    "*.pyc",
    "*.pyo",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "*.log",
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
}
FORBIDDEN_ROOT_NAMES = {
    "studyforge_data",
    "secrets",
    "agent_workspaces",
    "agent_snapshots",
}
FORBIDDEN_FILE_NAMES = {
    "master.json",
    "auth.db",
    "agent.db",
    "exams.db",
    "learning.db",
    "library.db",
    "literature.db",
    "sync.db",
    "cookies.txt",
    "tokens.json",
}
RESOURCE_ROOTS = ("app", "static", "integrations")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_forbidden(path: Path) -> tuple[bool, str]:
    lowered_parts = {part.casefold() for part in path.parts}
    name = path.name.casefold()
    if lowered_parts & {item.casefold() for item in FORBIDDEN_ROOT_NAMES}:
        return True, "user-data directory"
    if name in {item.casefold() for item in FORBIDDEN_FILE_NAMES}:
        return True, "known user-data or secret file"
    if any(fnmatch.fnmatch(name, pattern) for pattern in IGNORED_FILE_PATTERNS):
        return True, "forbidden extension"
    if path.is_file():
        try:
            with path.open("rb") as handle:
                magic = handle.read(16)
        except OSError:
            return True, "unreadable file"
        if magic == b"SQLite format 3\x00":
            return True, "SQLite database content"
    return False, ""


def should_ignore(directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        candidate = Path(directory) / name
        lowered = name.casefold()
        if candidate.is_dir() and lowered in {
            item.casefold() for item in IGNORED_DIRECTORY_NAMES
        }:
            ignored.add(name)
            continue
        if any(fnmatch.fnmatch(lowered, pattern) for pattern in IGNORED_FILE_PATTERNS):
            ignored.add(name)
    return ignored


def copy_public_tree(source: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=should_ignore)
    for path in target.rglob("*"):
        forbidden, reason = is_forbidden(path)
        if forbidden:
            raise RuntimeError(f"forbidden release resource: {path} ({reason})")
        if path.is_symlink():
            raise RuntimeError(f"release resources must not contain symlinks: {path}")


def build_manifest(runtime_root: Path, source_root: Path) -> dict:
    files: list[dict[str, object]] = []
    for relative_root in RESOURCE_ROOTS:
        root = runtime_root / relative_root
        if not root.is_dir():
            raise RuntimeError(f"missing release resource root: {root}")
        for path in sorted(item for item in root.rglob("*") if item.is_file()):
            relative = path.relative_to(runtime_root).as_posix()
            files.append(
                {
                    "path": relative,
                    "bytes": path.stat().st_size,
                    "sha256": sha256(path),
                }
            )
    return {
        "schema": 1,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_root": ".",
        "files": files,
    }


def prune_python_bytecode(runtime_root: Path) -> int:
    """Remove transient bytecode so Windows installer tooling sees a stable tree."""
    removed = 0
    for cache_dir in sorted(runtime_root.rglob("__pycache__"), reverse=True):
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir)
            removed += 1
    for bytecode in runtime_root.rglob("*.py[co]"):
        if bytecode.is_file():
            bytecode.unlink()
            removed += 1
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare an explicit, audited Desktop release runtime",
    )
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--runtime-root", type=Path, required=True)
    args = parser.parse_args()

    source_root = args.source_root.resolve()
    runtime_root = args.runtime_root.resolve()
    previous_manifest: dict[str, object] = {}
    manifest_path = runtime_root / "runtime-manifest.json"
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                previous_manifest = loaded
        except (OSError, ValueError):
            previous_manifest = {}
    for required in (
        source_root / "app" / "main.py",
        source_root / "static" / "index.html",
        runtime_root / "python.exe",
        runtime_root / "node.exe",
        runtime_root / "integrations" / "libretv" / "server.js",
        runtime_root / "Lib" / "site-packages",
    ):
        if not required.exists():
            raise SystemExit(f"required release input is missing: {required}")

    copy_public_tree(source_root / "app", runtime_root / "app")
    copy_public_tree(source_root / "static", runtime_root / "static")
    pruned_bytecode = prune_python_bytecode(runtime_root)

    for path in runtime_root.iterdir():
        lower_name = path.name.casefold()
        if lower_name in {
            item.casefold() for item in FORBIDDEN_ROOT_NAMES | FORBIDDEN_FILE_NAMES
        }:
            raise SystemExit(f"forbidden top-level runtime resource: {path.name}")

    manifest = build_manifest(runtime_root, source_root)
    if previous_manifest.get("components"):
        manifest["components"] = previous_manifest["components"]
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + os.linesep,
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "runtime_root": str(runtime_root),
                "resource_files": len(manifest["files"]),
                "pruned_python_bytecode_entries": pruned_bytecode,
                "manifest": str(manifest_path),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
