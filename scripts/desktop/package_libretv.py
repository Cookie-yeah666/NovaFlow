from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


IGNORED_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".git",
    ".next/cache",
    "__pycache__",
    "studyforge_data",
    "secrets",
}
IGNORED_PATTERNS = {
    "*.log",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
}


def _ignore(directory: str, names: list[str]) -> set[str]:
    directory_path = Path(directory)
    ignored: set[str] = set()
    for name in names:
        candidate = directory_path / name
        relative = candidate.as_posix()
        if name.casefold() in {item.casefold() for item in IGNORED_NAMES}:
            ignored.add(name)
            continue
        if name.casefold().startswith(".env."):
            ignored.add(name)
            continue
        if relative.endswith("/.next/cache"):
            ignored.add(name)
            continue
        if any(
            fnmatch.fnmatch(name.casefold(), pattern)
            for pattern in IGNORED_PATTERNS
        ):
            ignored.add(name)
    return ignored


def _copy_tree(source: Path, target: Path) -> None:
    if not source.is_dir():
        raise RuntimeError(f"missing packaging input: {source}")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=_ignore)
    for path in target.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"packaged LibreTV must not contain symlinks: {path}")


def package_standalone(source: Path, target: Path) -> dict[str, object]:
    source = source.resolve()
    target = target.resolve()
    standalone = source / ".next" / "standalone"
    server = standalone / "server.js"
    if not server.is_file():
        raise RuntimeError(
            "LibreTV standalone server is missing; build with DOCKER_BUILD=1"
        )

    _copy_tree(standalone, target)
    _copy_tree(source / ".next" / "static", target / ".next" / "static")
    public = source / "public"
    if public.is_dir():
        _copy_tree(public, target / "public")

    for name in ("package.json", "LICENSE", "UPSTREAM.md", "README.md"):
        candidate = source / name
        if candidate.is_file():
            shutil.copy2(candidate, target / name)

    required = (
        target / "server.js",
        target / ".next" / "server",
        target / ".next" / "static",
        target / "LICENSE",
        target / "UPSTREAM.md",
    )
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise RuntimeError("packaged LibreTV is incomplete: " + ", ".join(missing))

    package = json.loads((source / "package.json").read_text(encoding="utf-8"))
    metadata = {
        "schema": 1,
        "version": str(package.get("version", "")),
        "packaged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entrypoint": "server.js",
        "license": "AGPL-3.0-or-later",
    }
    (target / "runtime.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return metadata


def build_standalone(source: Path) -> None:
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise RuntimeError("npm is required to build LibreTV")
    env = dict(os.environ)
    env["DOCKER_BUILD"] = "1"
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    completed = subprocess.run(
        [npm, "run", "build"],
        cwd=source,
        env=env,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"LibreTV build failed with exit code {completed.returncode}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Package LibreTV as a standalone sidecar")
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--target-root", type=Path, required=True)
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()

    source = args.source_root.resolve()
    target = args.target_root.resolve()
    if not (source / "package.json").is_file():
        raise SystemExit(f"LibreTV package.json is missing: {source}")
    if not args.skip_build:
        build_standalone(source)
    metadata = package_standalone(source, target)
    print(json.dumps({"target": str(target), **metadata}, ensure_ascii=False))


if __name__ == "__main__":
    main()
