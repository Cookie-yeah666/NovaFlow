from __future__ import annotations

from pathlib import Path

from starlette.requests import Request

import app.libretv_runtime as runtime_module
from app.config import Settings
from app.libretv_runtime import LibreTVRuntime


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_COMMIT = "ddb96fda25c3d671b9277fe2c23ec698176edc55"


def test_vendored_libretv_source_is_pinned_and_licensed() -> None:
    root = ROOT / "integrations" / "libretv"

    assert (root / "src" / "app" / "page.tsx").is_file()
    assert (root / "LICENSE").is_file()
    upstream = (root / "UPSTREAM.md").read_text(encoding="utf-8")
    assert UPSTREAM_COMMIT in upstream
    assert "2.24.1" in upstream


def test_libretv_build_artifacts_are_ignored() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "integrations/libretv/node_modules/" in ignored
    assert "integrations/libretv/.next/" in ignored


def test_runtime_status_never_exposes_the_local_password(tmp_path: Path) -> None:
    settings = Settings(
        libretv_enabled=True,
        libretv_root=tmp_path / "missing-libretv",
        libretv_port=1,
        libretv_password="local-only-secret",
    )
    runtime = LibreTVRuntime(settings)

    assert runtime.start() is False
    status = runtime.status()
    assert status["enabled"] is True
    assert status["running"] is False
    assert status["configured"] is True
    assert "local-only-secret" not in repr(status)


def test_runtime_can_recover_after_the_sidecar_exits(monkeypatch) -> None:
    runtime = LibreTVRuntime(
        Settings(
            libretv_enabled=True,
            libretv_port=1,
            libretv_password="test-secret",
        )
    )
    health = iter((False, False, True))
    monkeypatch.setattr(runtime, "is_healthy", lambda: next(health))
    monkeypatch.setattr(runtime, "start", lambda: True)

    assert runtime.ensure_started() is True


def test_local_environment_example_documents_libretv_without_a_secret() -> None:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")

    assert "STUDYFORGE_LIBRETV_ENABLED=1" in example
    assert "STUDYFORGE_LIBRETV_PASSWORD=" in example
    password_line = next(
        line
        for line in example.splitlines()
        if line.startswith("STUDYFORGE_LIBRETV_PASSWORD=")
    )
    assert password_line == "STUDYFORGE_LIBRETV_PASSWORD="


def test_runtime_never_spawns_inside_isolated_pytest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    root = tmp_path / "libretv"
    (root / ".next").mkdir(parents=True)
    (root / ".next" / "BUILD_ID").write_text("test", encoding="utf-8")
    (root / "node_modules" / "next" / "dist" / "bin").mkdir(parents=True)
    (root / "node_modules" / "next" / "dist" / "bin" / "next").write_text(
        "", encoding="utf-8"
    )
    monkeypatch.setenv("STUDYFORGE_TEST_MODE", "1")
    monkeypatch.setattr(
        "app.libretv_runtime.subprocess.Popen",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("Popen must not run during isolated tests")
        ),
    )
    runtime = LibreTVRuntime(
        Settings(
            libretv_enabled=True,
            libretv_root=root,
            libretv_port=1,
            libretv_password="test-secret",
        )
    )
    monkeypatch.setattr(runtime, "is_healthy", lambda: False)

    assert runtime.start() is False
    assert "测试模式" in str(runtime.status()["error"])


def test_packaged_runtime_uses_bundled_node_and_standalone_server(
    tmp_path: Path,
) -> None:
    root = tmp_path / "integrations" / "libretv"
    root.mkdir(parents=True)
    server = root / "server.js"
    server.write_text("", encoding="utf-8")
    node = tmp_path / "node.exe"
    node.write_bytes(b"node")
    runtime = LibreTVRuntime(
        Settings(
            libretv_enabled=True,
            libretv_root=root,
            libretv_node=node,
            libretv_port=8110,
            libretv_password="test-secret",
        )
    )

    assert runtime._launch_command() == [str(node), str(server)]


def test_buffered_media_proxy_rejects_oversized_response(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {"Content-Type": "image/jpeg"}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _size=-1):
            return b"x" * 16

    monkeypatch.setattr(
        runtime_module.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(),
    )
    monkeypatch.setattr(runtime_module, "_MAX_BUFFERED_MEDIA_BYTES", 8)
    runtime = LibreTVRuntime(Settings(libretv_password="test-secret"))
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/proxy",
            "query_string": b"url=https%3A%2F%2Fexample.com%2Fa.jpg",
            "headers": [],
        }
    )

    status, _headers, content = runtime._proxy_buffer_sync(
        request,
        "api/proxy",
        "ltv_session=test",
    )

    assert status == 413
    assert b"too large" in content
