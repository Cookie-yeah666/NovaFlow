from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_value(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def source_inventory() -> dict[str, dict[str, object]]:
    inventory: dict[str, dict[str, object]] = {}
    for root_name in ("app", "static"):
        for path in sorted((PROJECT_ROOT / root_name).rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            relative = path.relative_to(PROJECT_ROOT).as_posix()
            inventory[relative] = {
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
        relative = path.relative_to(PROJECT_ROOT).as_posix()
        inventory[relative] = {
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
    parser = argparse.ArgumentParser(description="Audit and finalize a built candidate")
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--msi", type=Path, default=None)
    parser.add_argument("--label", default="0.1.0-beta.1")
    parser.add_argument("--output-root", type=Path, default=PROJECT_ROOT / "release")
    args = parser.parse_args()

    installer = args.installer.resolve()
    if not installer.is_file():
        raise SystemExit(f"installer is missing: {installer}")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = args.output_root.resolve() / f"novaflow-{args.label}-{stamp}"
    if output_dir.exists():
        raise SystemExit(f"refusing to overwrite: {output_dir}")
    output_dir.mkdir(parents=True)

    final_installer = output_dir / f"NovaFlow_{args.label}_x64-setup.exe"
    shutil.copy2(installer, final_installer)
    final_msi: Path | None = None
    if args.msi and args.msi.is_file():
        final_msi = output_dir / f"NovaFlow_{args.label}_x64.msi"
        shutil.copy2(args.msi, final_msi)

    audit_path = output_dir / "installer-audit.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "desktop" / "audit_installer.py"),
            "--installer",
            str(final_installer),
            "--output",
            str(audit_path),
        ],
        cwd=PROJECT_ROOT,
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit("installer audit failed")

    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    inventory = source_inventory()
    (output_dir / "source-inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manifest = {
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
            "sha256": audit["installer"]["sha256"],
        },
        "msi": (
            {
                "path": final_msi.name,
                "bytes": final_msi.stat().st_size,
                "sha256": sha256(final_msi),
            }
            if final_msi
            else None
        ),
        "source_inventory_sha256": hashlib.sha256(
            json.dumps(inventory, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "installer_audit": audit_path.name,
    }
    (output_dir / "release-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "SHA256SUMS.txt").write_text(
        f"{manifest['installer']['sha256']}  {final_installer.name}\n",
        encoding="ascii",
    )
    print(
        json.dumps(
            {
                "output_dir": str(output_dir),
                "installer": str(final_installer),
                "audit": str(audit_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
