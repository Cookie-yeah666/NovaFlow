from __future__ import annotations

import base64
import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.config import Settings
from app.desktop.runtime_manager import (
    ReleaseArtifact,
    ReleaseError,
    ReleaseManifest,
    RuntimeManager,
)


def _package(version: str = "1.2.3", dangerous: bool = False) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(f"runtime-{version}/manifest.json", json.dumps({"version": version}))
        archive.writestr(f"runtime-{version}/python-runtime.txt", "NovaFlow runtime")
        if dangerous:
            archive.writestr("../escape.txt", "bad")
    return output.getvalue()


def _manifest(data: bytes, *, signature: str, url: str) -> ReleaseManifest:
    digest = hashlib.sha256(data).hexdigest()
    return ReleaseManifest.from_dict(
        {
            "schema": 1,
            "generated_at": "2026-11-27T00:00:00+00:00",
            "releases": {
                "runtime": {
                    "version": "1.2.3",
                    "channel": "stable",
                    "artifacts": [
                        {
                            "platform": "windows",
                            "arch": "x64",
                            "url": url,
                            "size": len(data),
                            "sha256": digest,
                            "signature": signature,
                        }
                    ],
                }
            },
        }
    )


def _server_for(data: bytes):
    seen_ranges: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            range_header = self.headers.get("Range", "")
            seen_ranges.append(range_header)
            start = 0
            if range_header.startswith("bytes="):
                start = int(range_header.split("=", 1)[1].split("-", 1)[0] or 0)
            payload = data[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Accept-Ranges", "bytes")
            if start:
                self.send_header(
                    "Content-Range",
                    f"bytes {start}-{len(data) - 1}/{len(data)}",
                )
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen_ranges


def test_manifest_selects_platform_artifact_and_rejects_unsupported(tmp_path) -> None:
    data = _package()
    manifest = _manifest(data, signature="unused", url="http://127.0.0.1/file.zip")

    artifact = manifest.select("runtime", platform="windows", arch="x64")

    assert artifact.version == "1.2.3"
    assert artifact.size == len(data)
    with pytest.raises(ReleaseError, match="不支持"):
        manifest.select("runtime", platform="linux", arch="arm64")


def test_download_resumes_partial_file_and_verifies_hash(tmp_path) -> None:
    data = _package()
    server, ranges = _server_for(data)
    try:
        key = Ed25519PrivateKey.generate()
        digest = hashlib.sha256(data).digest()
        signature = base64.b64encode(key.sign(digest)).decode()
        url = f"http://127.0.0.1:{server.server_port}/runtime.zip"
        manifest = _manifest(data, signature=signature, url=url)
        artifact = manifest.select("runtime", platform="windows", arch="x64")
        manager = RuntimeManager(
            Settings(data_dir=tmp_path / "data"),
            public_key=key.public_key().public_bytes_raw(),
        )
        destination = tmp_path / "downloads" / "runtime.zip"
        destination.parent.mkdir()
        destination.with_suffix(".zip.part").write_bytes(data[:100])

        downloaded = manager.download(artifact, destination)
        manager.verify_signature(artifact, downloaded)
    finally:
        server.shutdown()

    assert downloaded.read_bytes() == data
    assert ranges and ranges[0] == "bytes=100-"


def test_download_rejects_bad_checksum(tmp_path) -> None:
    data = _package()
    tampered = bytearray(data)
    tampered[-1] ^= 0xFF
    server, _ = _server_for(bytes(tampered))
    try:
        artifact = ReleaseArtifact(
            kind="runtime",
            version="1.2.3",
            platform="windows",
            arch="x64",
            url=f"http://127.0.0.1:{server.server_port}/runtime.zip",
            size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            signature="bad",
        )
        manager = RuntimeManager(Settings(data_dir=tmp_path / "data"))
        with pytest.raises(ReleaseError, match="SHA256"):
            manager.download(artifact, tmp_path / "runtime.zip")
    finally:
        server.shutdown()


def test_install_is_atomic_and_rolls_back_on_unsafe_archive(tmp_path) -> None:
    key = Ed25519PrivateKey.generate()
    good = _package("1.2.3")
    bad = _package("2.0.0", dangerous=True)
    good_sig = base64.b64encode(key.sign(hashlib.sha256(good).digest())).decode()
    bad_sig = base64.b64encode(key.sign(hashlib.sha256(bad).digest())).decode()
    manifest = _manifest(good, signature=good_sig, url="http://127.0.0.1/good.zip")
    artifact = manifest.select("runtime", platform="windows", arch="x64")
    manager = RuntimeManager(
        Settings(data_dir=tmp_path / "data"),
        public_key=key.public_key().public_bytes_raw(),
    )
    destination = tmp_path / "runtimes"
    good_archive = tmp_path / "good.zip"
    good_archive.write_bytes(good)

    installed = manager.install(artifact, good_archive, destination)
    current = destination / "current"
    assert installed["version"] == "1.2.3"
    assert (current / "manifest.json").is_file()

    bad_artifact = ReleaseArtifact(
        kind="runtime",
        version="2.0.0",
        platform="windows",
        arch="x64",
        url="http://127.0.0.1/bad.zip",
        size=len(bad),
        sha256=hashlib.sha256(bad).hexdigest(),
        signature=bad_sig,
    )
    bad_archive = tmp_path / "bad.zip"
    bad_archive.write_bytes(bad)
    with pytest.raises(ReleaseError):
        manager.install(bad_artifact, bad_archive, destination)

    assert (current / "manifest.json").is_file()
    assert json.loads((current / "manifest.json").read_text())["version"] == "1.2.3"


def test_manifest_signature_can_be_verified_without_downloading_payload(tmp_path) -> None:
    key = Ed25519PrivateKey.generate()
    data = _package()
    signature = base64.b64encode(key.sign(hashlib.sha256(data).digest())).decode()
    manifest = _manifest(data, signature=signature, url="http://127.0.0.1/file.zip")
    artifact = manifest.select("runtime", platform="windows", arch="x64")
    manager = RuntimeManager(
        Settings(data_dir=tmp_path / "data"),
        public_key=key.public_key().public_bytes_raw(),
    )

    manager.verify_artifact_metadata(artifact)

    tampered = ReleaseArtifact(**{**artifact.as_dict(), "signature": "bad"})
    with pytest.raises(ReleaseError, match="签名"):
        manager.verify_artifact_metadata(tampered)
