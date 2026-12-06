from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path


FORBIDDEN_NAMES = {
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
FORBIDDEN_DIRECTORIES = {
    "studyforge_data",
    "secrets",
    "agent_workspaces",
    "agent_snapshots",
}
FORBIDDEN_PATTERNS = {
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    ".env",
    ".env.*",
}
ALLOWED_RUNTIME_ROOT_NAMES = {
    "app",
    "static",
    "integrations",
    "Lib",
    "runtime-manifest.json",
    "VERSION",
}
ALLOWED_RUNTIME_ROOT_PATTERNS = {
    "*.dll",
    "*.exe",
    "*.pyd",
    "*.zip",
    "*.cat",
    "*.txt",
    "*.md",
    "*. _pth".replace(" ", ""),
}
RESOURCE_ROOTS = ("app", "static", "integrations")
DEV_CREDENTIAL_LITERALS = ("2527405091", "740591")
LOCAL_PATH_LITERALS = ("D:\\Qoder", "C:\\Users\\123")
ALLOWED_SENSITIVE_PATHS = {
    "resources/runtime/Lib/site-packages/certifi/cacert.pem",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_7zip(explicit: str) -> Path:
    candidates = [
        explicit,
        shutil.which("7z") or "",
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
        r"C:\Program Files\NVIDIA Corporation\NVIDIA app\7z.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise SystemExit("7-Zip is required for installer extraction audit")


def is_name_forbidden(name: str) -> bool:
    lowered = name.casefold()
    return (
        lowered in {item.casefold() for item in FORBIDDEN_NAMES}
        or any(fnmatch.fnmatch(lowered, pattern) for pattern in FORBIDDEN_PATTERNS)
    )


def scan_extracted(root: Path) -> dict:
    blockers: list[dict[str, str]] = []
    runtime_roots: list[Path] = []
    for path in root.rglob("python.exe"):
        if path.parent.name.casefold() == "runtime":
            runtime_roots.append(path.parent)
    if len(runtime_roots) != 1:
        blockers.append(
            {
                "path": "resources/runtime/python.exe",
                "reason": f"expected one runtime root, found {len(runtime_roots)}",
            }
        )

    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        lowered_parts = {part.casefold() for part in path.parts}
        if path.is_dir():
            if lowered_parts & {item.casefold() for item in FORBIDDEN_DIRECTORIES}:
                blockers.append({"path": relative, "reason": "forbidden user-data directory"})
            continue
        if path.is_symlink():
            blockers.append({"path": relative, "reason": "installer contains a symlink"})
            continue
        if is_name_forbidden(path.name) and relative not in ALLOWED_SENSITIVE_PATHS:
            blockers.append({"path": relative, "reason": "forbidden file name or extension"})
            continue
        with path.open("rb") as handle:
            magic = handle.read(16)
        if magic == b"SQLite format 3\x00":
            blockers.append({"path": relative, "reason": "SQLite database content"})

    manifest_check: dict[str, object] = {"matched": False}
    if runtime_roots:
        runtime_root = runtime_roots[0]
        for child in runtime_root.iterdir():
            if child.name in ALLOWED_RUNTIME_ROOT_NAMES:
                continue
            if child.is_file() and any(
                fnmatch.fnmatch(child.name.casefold(), pattern)
                for pattern in ALLOWED_RUNTIME_ROOT_PATTERNS
            ):
                continue
            blockers.append(
                {
                    "path": child.relative_to(root).as_posix(),
                    "reason": "unexpected runtime root resource",
                }
            )

        manifest_path = runtime_root / "runtime-manifest.json"
        if not manifest_path.is_file():
            blockers.append(
                {
                    "path": manifest_path.relative_to(root).as_posix(),
                    "reason": "runtime manifest is missing",
                }
            )
        else:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            expected = {
                item["path"]: item["sha256"]
                for item in manifest.get("files", [])
                if isinstance(item, dict) and item.get("path") and item.get("sha256")
            }
            actual: dict[str, str] = {}
            for prefix in RESOURCE_ROOTS:
                for path in (runtime_root / prefix).rglob("*"):
                    if path.is_file():
                        actual[path.relative_to(runtime_root).as_posix()] = sha256(path)
            missing = sorted(set(expected) - set(actual))
            unexpected = sorted(set(actual) - set(expected))
            changed = sorted(
                path
                for path in set(expected) & set(actual)
                if expected[path].casefold() != actual[path].casefold()
            )
            manifest_check = {
                "matched": not missing and not unexpected and not changed,
                "expected_files": len(expected),
                "actual_files": len(actual),
                "missing": missing,
                "unexpected": unexpected,
                "changed": changed,
            }
            if not manifest_check["matched"]:
                blockers.append(
                    {
                        "path": "resources/runtime/runtime-manifest.json",
                        "reason": "packaged app/static files do not match runtime manifest",
                    }
                )

        credential_hits: list[str] = []
        local_path_hits: list[str] = []
        for branch in ("app", "static"):
            for path in (runtime_root / branch).rglob("*"):
                if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                relative = path.relative_to(root).as_posix()
                if any(value in text for value in DEV_CREDENTIAL_LITERALS):
                    credential_hits.append(relative)
                if any(value in text for value in LOCAL_PATH_LITERALS):
                    local_path_hits.append(relative)
        if credential_hits:
            blockers.append(
                {
                    "path": ", ".join(credential_hits[:10]),
                    "reason": "development credential literals are present",
                }
            )
        if local_path_hits:
            blockers.append(
                {
                    "path": ", ".join(local_path_hits[:10]),
                    "reason": "developer absolute paths are present",
                }
            )

    return {
        "root": str(root),
        "runtime_roots": [path.relative_to(root).as_posix() for path in runtime_roots],
        "manifest": manifest_check,
        "blockers": blockers,
        "passed": not blockers,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit NovaFlow installer resources")
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seven-zip", default="")
    args = parser.parse_args()
    installer = args.installer.resolve()
    if not installer.is_file():
        raise SystemExit(f"installer is missing: {installer}")
    seven_zip = find_7zip(args.seven_zip)

    with tempfile.TemporaryDirectory(prefix="studyforge-installer-audit-") as temporary:
        extraction = Path(temporary)
        completed = subprocess.run(
            [
                str(seven_zip),
                "x",
                "-y",
                f"-o{extraction}",
                str(installer),
            ],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        if completed.returncode != 0:
            raise SystemExit(
                f"installer extraction failed with {completed.returncode}: "
                f"{completed.stderr[-1000:]}"
            )
        audit = scan_extracted(extraction)

    report = {
        "schema": 1,
        "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "installer": {
            "path": str(installer),
            "bytes": installer.stat().st_size,
            "sha256": sha256(installer),
        },
        **audit,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
