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
