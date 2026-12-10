from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DESKTOP_SOURCE = PROJECT_ROOT / "desktop"
BUILD_ROOT = PROJECT_ROOT / "artifacts"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], *, cwd: Path) -> None:
    print("+", " ".join(command), flush=True)
    completed = subprocess.run(
        command,
        cwd=cwd,
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(f"command failed with {completed.returncode}: {' '.join(command)}")


def git_value(*args: str, fallback: str = "") -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return completed.stdout.strip() if completed.returncode == 0 else fallback


def copy_tree(source: Path, target: Path, ignored: set[str] | None = None) -> None:
    ignored = ignored or set()

    def ignore(directory: str, names: list[str]) -> set[str]:
        del directory
        return {name for name in names if name in ignored}

    shutil.copytree(source, target, ignore=ignore)


def stage_desktop(stage: Path) -> Path:
    desktop_stage = stage / "desktop"
    desktop_stage.mkdir(parents=True)
    for filename in ("package.json", "package-lock.json", "README.md"):
        source = DESKTOP_SOURCE / filename
        if source.is_file():
            shutil.copy2(source, desktop_stage / filename)
    copy_tree(DESKTOP_SOURCE / "web", desktop_stage / "web")

    tauri_stage = desktop_stage / "src-tauri"
    tauri_stage.mkdir()
    for filename in ("build.rs", "Cargo.toml", "Cargo.lock", "tauri.conf.json"):
        shutil.copy2(DESKTOP_SOURCE / "src-tauri" / filename, tauri_stage / filename)
    copy_tree(DESKTOP_SOURCE / "src-tauri" / "icons", tauri_stage / "icons")
    copy_tree(DESKTOP_SOURCE / "src-tauri" / "src", tauri_stage / "src")
    copy_tree(
        DESKTOP_SOURCE / "src-tauri" / "capabilities",
        tauri_stage / "capabilities",
    )
    (tauri_stage / "resources" / "runtime").mkdir(parents=True)
    return desktop_stage


def source_inventory() -> dict[str, dict[str, object]]:
    inventory: dict[str, dict[str, object]] = {}
    for root_name in ("app", "static"):
        root = PROJECT_ROOT / root_name
        for path in sorted(item for item in root.rglob("*") if item.is_file()):
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            inventory[path.relative_to(PROJECT_ROOT).as_posix()] = {
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
    desktop_source = PROJECT_ROOT / "desktop" / "src-tauri"
    for path in sorted(desktop_source.rglob("*")):
        if not path.is_file():
            continue
        if any(
            part in {"target", "resources"}
            for part in path.relative_to(desktop_source).parts
        ):
            continue
        inventory[path.relative_to(PROJECT_ROOT).as_posix()] = {
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
    for filename in ("requirements.txt", "desktop/package.json", "desktop/package-lock.json"):
        path = PROJECT_ROOT / filename
        if path.is_file():
            inventory[filename] = {
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
    return inventory


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a clean NovaFlow Desktop beta candidate",
    )
    parser.add_argument("--label", default="0.6.0")
    parser.add_argument("--output-root", type=Path, default=PROJECT_ROOT / "release")
    args = parser.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_root = args.output_root.resolve()
    output_dir = output_root / f"novaflow-{args.label}-{stamp}"
    stage = BUILD_ROOT / f"desktop-secure-build-{args.label}-{stamp}"
    if output_dir.exists() or stage.exists():
        raise SystemExit("refusing to overwrite an existing build or release directory")
    output_dir.mkdir(parents=True)
    stage.mkdir(parents=True)

    desktop_stage = stage_desktop(stage)
    runtime_root = desktop_stage / "src-tauri" / "resources" / "runtime"
    inventory = source_inventory()
    (stage / "source-inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    run(
        [
            "pwsh",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(PROJECT_ROOT / "scripts" / "desktop" / "build_runtime.ps1"),
            "-PythonRuntimeSource",
            str(PROJECT_ROOT / "desktop" / "src-tauri" / "resources" / "runtime"),
            "-OutputRoot",
            str(runtime_root),
            "-Force",
        ],
        cwd=PROJECT_ROOT,
    )
    run(
        [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "desktop" / "prepare_release_runtime.py"),
            "--source-root",
            str(PROJECT_ROOT),
            "--runtime-root",
            str(runtime_root),
        ],
        cwd=PROJECT_ROOT,
    )

    npm = shutil.which("npm.cmd") or shutil.which("npm")
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not npm or not npx:
        raise SystemExit("npm and npx are required")
    run([npm, "ci"], cwd=desktop_stage)
    run([npx, "tauri", "build"], cwd=desktop_stage)

    installers = sorted(
        (desktop_stage / "src-tauri" / "target" / "release" / "bundle" / "nsis").glob(
            "*-setup.exe"
        )
    )
    if len(installers) != 1:
        raise SystemExit(f"expected one NSIS installer, found {len(installers)}")
    staged_installer = installers[0]
    final_installer = output_dir / f"NovaFlow_{args.label}_x64-setup.exe"
    if final_installer.exists():
        raise SystemExit(f"refusing to overwrite installer: {final_installer}")
    shutil.copy2(staged_installer, final_installer)

    audit_path = output_dir / "installer-audit.json"
    run(
        [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "desktop" / "audit_installer.py"),
            "--installer",
            str(final_installer),
            "--output",
            str(audit_path),
        ],
        cwd=PROJECT_ROOT,
    )

    msi_candidates = sorted(
        (desktop_stage / "src-tauri" / "target" / "release" / "bundle" / "msi").glob(
            "*.msi"
        )
    )
    if len(msi_candidates) == 1:
        shutil.copy2(
            msi_candidates[0],
            output_dir / f"NovaFlow_{args.label}_x64.msi",
        )

    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if not audit.get("passed"):
        raise SystemExit("installer audit failed; candidate must not be distributed")

    release_manifest = {
        "schema": 1,
        "candidate": args.label,
        "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "git": {
            "branch": git_value("branch", "--show-current"),
            "commit": git_value("rev-parse", "HEAD"),
            "dirty": bool(git_value("status", "--porcelain=v1")),
        },
        "platform": "windows-x64",
        "installer": {
            "path": final_installer.name,
            "bytes": final_installer.stat().st_size,
            "sha256": sha256(final_installer),
        },
        "source_inventory_sha256": hashlib.sha256(
            json.dumps(inventory, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "runtime_manifest": str(runtime_root / "runtime-manifest.json"),
        "installer_audit": audit_path.name,
    }
    manifest_path = output_dir / "release-manifest.json"
    manifest_path.write_text(
        json.dumps(release_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    shutil.copy2(stage / "source-inventory.json", output_dir / "source-inventory.json")
    (output_dir / "SHA256SUMS.txt").write_text(
        f"{release_manifest['installer']['sha256']}  {final_installer.name}\n",
        encoding="ascii",
    )
    print(
        json.dumps(
            {
                "installer": str(final_installer),
                "audit": str(audit_path),
                "manifest": str(manifest_path),
                "stage": str(stage),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
