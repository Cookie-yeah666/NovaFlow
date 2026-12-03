from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"


def test_tauri_configuration_targets_loopback_runtime_and_minimal_permissions() -> None:
    config = json.loads(
        (DESKTOP / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
    )
    capability = json.loads(
        (DESKTOP / "src-tauri" / "capabilities" / "default.json").read_text(
            encoding="utf-8"
        )
    )
    package = json.loads((DESKTOP / "package.json").read_text(encoding="utf-8"))

    assert config["identifier"] == "com.studyforge.desktop"
    assert config["app"]["withGlobalTauri"] is True
    assert config["app"]["security"]["csp"].find("http://127.0.0.1:*") >= 0
    assert "shell:allow-execute" not in capability["permissions"]
    assert "fs:default" not in capability["permissions"]
    assert package["devDependencies"]["@tauri-apps/cli"].lstrip("^~").startswith("2.")
    resources = config["bundle"]["resources"]
    assert "resources/runtime/**/*" not in resources
    assert "resources/runtime/app/**/*" in resources
    assert "resources/runtime/static/**/*" in resources
    assert "resources/runtime/Lib/**/*" in resources


def test_desktop_process_bridge_never_receives_token_on_command_line() -> None:
    source = (DESKTOP / "src-tauri" / "src" / "lib.rs").read_text(encoding="utf-8")
    bridge_script = (DESKTOP / "web" / "splash.js").read_text(encoding="utf-8")

    assert "--data-dir" in source
    assert "--token" not in source
    assert "handshake.json" in source
    assert "127.0.0.1" in source
    assert "desktop_session" in source
    assert "initialization_script" in source
    assert "__STUDYFORGE_RUNTIME_TOKEN__" in source
    assert "WebviewUrl::External" in source
    assert "resource_dir" in source
    assert "python.exe" in source
    assert "desktop_startup_error" in bridge_script
    assert "desktop_restart" in bridge_script
    assert "window.location.replace" not in bridge_script


def test_desktop_build_includes_embedded_python_runtime() -> None:
    runtime_script = (ROOT / "scripts" / "desktop" / "build_runtime.ps1").read_text(
        encoding="utf-8"
    )
    build_script = (ROOT / "scripts" / "desktop" / "build_windows.ps1").read_text(
        encoding="utf-8"
    )
    config = json.loads(
        (DESKTOP / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
    )

    assert 'PythonVersion = "3.12.10"' in runtime_script
    assert "python-$PythonVersion-embed-amd64" in runtime_script
    assert "Lib/site-packages" in runtime_script or "Lib\\site-packages" in runtime_script
    assert "build_secure_candidate.py" in build_script
    assert "resources/runtime" in json.dumps(config)
