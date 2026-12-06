from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

from app.auth.local_store import LocalAccountStore


ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    path = ROOT / "scripts" / "desktop" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"studyforge_{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_local_account_is_not_seeded_without_explicit_credentials(
    tmp_path: Path,
) -> None:
    store = LocalAccountStore(tmp_path / "auth.db")

    assert store.login("2527405091", "740591") is None


def test_local_demo_account_requires_explicit_credentials(tmp_path: Path) -> None:
    store = LocalAccountStore(
        tmp_path / "auth.db",
        demo_credentials=("student-demo", "local-password", "本机测试用户"),
    )

    result = store.login("student-demo", "local-password")

    assert result is not None
    assert result[0].display_name == "本机测试用户"


def test_installer_scanner_rejects_database_and_secret_files(
    tmp_path: Path,
) -> None:
    module = _load_script("audit_installer")
    runtime = tmp_path / "resources" / "runtime"
    app = runtime / "app"
    static = runtime / "static"
    app.mkdir(parents=True)
    static.mkdir()
    (runtime / "python.exe").write_bytes(b"test runtime")
    (app / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (static / "index.html").write_text("<main>ok</main>\n", encoding="utf-8")
    manifest = {
        "files": [
            {"path": "app/main.py", "sha256": _hash(app / "main.py")},
            {"path": "static/index.html", "sha256": _hash(static / "index.html")},
        ]
    }
    (runtime / "runtime-manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    clean = module.scan_extracted(tmp_path)
    assert clean["passed"] is True

    (runtime / "studyforge_data").mkdir()
    (runtime / "studyforge_data" / "learning.db").write_bytes(
        b"SQLite format 3\x00sensitive"
    )
    unsafe = module.scan_extracted(tmp_path)

    assert unsafe["passed"] is False
    assert any(
        "studyforge_data" in blocker["path"] for blocker in unsafe["blockers"]
    )


def test_runtime_preparation_excludes_secret_tree(tmp_path: Path) -> None:
    module = _load_script("prepare_release_runtime")
    source = tmp_path / "source"
    runtime = tmp_path / "runtime"
    (source / "app").mkdir(parents=True)
    (source / "static").mkdir()
    (source / "app" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (source / "static" / "index.html").write_text("<main>ok</main>\n", encoding="utf-8")
    (runtime / "Lib" / "site-packages").mkdir(parents=True)
    (runtime / "python.exe").write_bytes(b"python")
    (source / "app" / "secrets").mkdir()
    (source / "app" / "secrets" / "master.json").write_text(
        "{}",
        encoding="utf-8",
    )

    module.copy_public_tree(source / "app", runtime / "app")

    assert (runtime / "app" / "main.py").is_file()
    assert not (runtime / "app" / "secrets").exists()


def test_libretv_standalone_packaging_copies_runtime_assets_and_license(
    tmp_path: Path,
) -> None:
    module = _load_script("package_libretv")
    source = tmp_path / "libretv"
    target = tmp_path / "runtime" / "integrations" / "libretv"
    standalone = source / ".next" / "standalone"
    (standalone / ".next" / "server").mkdir(parents=True)
    (standalone / "node_modules" / "next").mkdir(parents=True)
    (standalone / "server.js").write_text("server();\n", encoding="utf-8")
    (standalone / "node_modules" / "next" / "index.js").write_text(
        "module.exports = {};\n",
        encoding="utf-8",
    )
    (source / ".next" / "static" / "chunks").mkdir(parents=True)
    (source / ".next" / "static" / "chunks" / "app.js").write_text(
        "console.log('app');\n",
        encoding="utf-8",
    )
    (source / "public").mkdir()
    (source / "public" / "icon.svg").write_text("<svg/>\n", encoding="utf-8")
    (source / "package.json").write_text('{"version":"2.24.1"}\n', encoding="utf-8")
    (source / "LICENSE").write_text("AGPL-3.0\n", encoding="utf-8")
    (source / "UPSTREAM.md").write_text("pinned\n", encoding="utf-8")

    module.package_standalone(source, target)

    assert (target / "server.js").is_file()
    assert (target / ".next" / "static" / "chunks" / "app.js").is_file()
    assert (target / "public" / "icon.svg").is_file()
    assert (target / "node_modules" / "next" / "index.js").is_file()
    assert (target / "LICENSE").is_file()
    assert (target / "UPSTREAM.md").is_file()


def test_native_watch_release_assets_and_acceptance_checklist_exist() -> None:
    runtime_script = (ROOT / "scripts" / "desktop" / "build_runtime.ps1").read_text(
        encoding="utf-8"
    )
    candidate_script = (
        ROOT / "scripts" / "desktop" / "build_secure_candidate.py"
    ).read_text(encoding="utf-8")
    config = (ROOT / "desktop" / "src-tauri" / "tauri.conf.json").read_text(
        encoding="utf-8"
    )
    checklist = (ROOT / "docs" / "testing" / "LIBRETV_REAL_SOURCE_ACCEPTANCE.md")

    assert (ROOT / "app" / "life" / "watch" / "service.py").is_file()
    assert (ROOT / "static" / "features" / "watch" / "index.js").is_file()
    assert 'Join-Path $root "app"' in runtime_script
    assert 'Join-Path $root "static"' in runtime_script
    assert "node.exe" in runtime_script
    assert "integrations" in runtime_script
    assert "NODE_LICENSE.txt" in runtime_script
    assert 'Join-Path $PythonRuntimeSource "NODE_LICENSE.txt"' in runtime_script
    assert "THIRD_PARTY_NOTICES.md" in runtime_script
    assert "PythonRuntimeSource" in runtime_script
    assert "PythonRuntimeSource" in candidate_script
    constraints = ROOT / "desktop" / "runtime" / "constraints.txt"
    assert constraints.is_file()
    assert "fastapi==0.115.14" in constraints.read_text(encoding="utf-8")
    assert "starlette==0.46.2" in constraints.read_text(encoding="utf-8")
    assert "desktop\\runtime\\constraints.txt" in runtime_script
    assert '-r (Join-Path $root "desktop\\runtime\\constraints.txt")' in runtime_script
    assert '"resources/runtime/*.md"' in config
    assert '"resources/runtime/integrations/**/*"' in config
    assert '"resources/runtime/app/**/*"' in config
    assert '"resources/runtime/static/**/*"' in config
    assert checklist.is_file()
