from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import urllib.request
import uuid
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.config import Settings


class ReleaseError(ValueError):
    pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class ReleaseArtifact:
    kind: str
    version: str
    platform: str
    arch: str
    url: str
    size: int
    sha256: str
    signature: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReleaseManifest:
    schema: int
    generated_at: str
    releases: dict[str, dict[str, Any]]

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ReleaseManifest":
        if int(value.get("schema") or 0) != 1:
            raise ReleaseError("不支持的发布清单版本")
        releases = value.get("releases")
        if not isinstance(releases, dict):
            raise ReleaseError("发布清单缺少 releases")
        return cls(
            schema=1,
            generated_at=str(value.get("generated_at") or ""),
            releases=releases,
        )

    def select(self, kind: str, *, platform: str, arch: str) -> ReleaseArtifact:
        release = self.releases.get(kind)
        if not isinstance(release, dict):
            raise ReleaseError("发布清单不包含该产品")
        for item in release.get("artifacts") or []:
            if item.get("platform") == platform and item.get("arch") == arch:
                try:
                    return ReleaseArtifact(
                        kind=kind,
                        version=str(release["version"]),
                        platform=str(item["platform"]),
                        arch=str(item["arch"]),
                        url=str(item["url"]),
                        size=int(item["size"]),
                        sha256=str(item["sha256"]).lower(),
                        signature=str(item["signature"]),
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    raise ReleaseError("发布构件字段不完整") from exc
        raise ReleaseError(f"当前系统不支持：{platform}/{arch}")


class RuntimeManager:
    def __init__(self, settings: Settings, *, public_key: bytes = b"") -> None:
        self.settings = settings
        if public_key:
            self.public_key = public_key
        elif settings.runtime_public_key:
            try:
                self.public_key = base64.b64decode(settings.runtime_public_key, validate=True)
            except ValueError as exc:
                raise ReleaseError("Runtime 公钥不是合法 base64") from exc
        else:
            self.public_key = b""

    def download(self, artifact: ReleaseArtifact, destination: Path) -> Path:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = destination.with_name(destination.name + ".part")
        if destination.is_file():
            if (
                destination.stat().st_size == artifact.size
                and _sha256_file(destination) == artifact.sha256
            ):
                return destination
            destination.unlink()
        start = part.stat().st_size if part.is_file() else 0
        headers = {"Range": f"bytes={start}-"} if start else {}
        request = urllib.request.Request(artifact.url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status = int(getattr(response, "status", 200))
                mode = "ab" if start and status == 206 else "wb"
                if mode == "wb":
                    start = 0
                with part.open(mode) as handle:
                    for chunk in iter(lambda: response.read(1024 * 1024), b""):
                        handle.write(chunk)
        except Exception as exc:
            raise ReleaseError(f"下载失败：{exc}") from exc
        if not part.is_file() or part.stat().st_size != artifact.size:
            part.unlink(missing_ok=True)
            raise ReleaseError("下载文件大小不匹配")
        digest = _sha256_file(part)
        if digest != artifact.sha256:
            part.unlink(missing_ok=True)
            raise ReleaseError("下载文件 SHA256 校验失败")
        part.replace(destination)
        return destination

    def verify_signature(self, artifact: ReleaseArtifact, archive: Path) -> None:
        archive = Path(archive)
        if not archive.is_file() or _sha256_file(archive) != artifact.sha256:
            raise ReleaseError("安装包 SHA256 校验失败")
        self.verify_artifact_metadata(artifact)

    def verify_artifact_metadata(self, artifact: ReleaseArtifact) -> None:
        if not self.public_key:
            raise ReleaseError("未配置 Runtime 发布签名公钥，拒绝安装")
        try:
            signature = base64.b64decode(artifact.signature, validate=True)
            Ed25519PublicKey.from_public_bytes(self.public_key).verify(
                signature,
                bytes.fromhex(artifact.sha256),
            )
        except Exception as exc:
            raise ReleaseError("发布签名校验失败") from exc

    @staticmethod
    def _validate_archive(archive: Path) -> None:
        try:
            with zipfile.ZipFile(archive) as bundle:
                for info in bundle.infolist():
                    name = info.filename.replace("\\", "/")
                    path = PurePosixPath(name)
                    if (
                        path.is_absolute()
                        or ".." in path.parts
                        or (info.external_attr >> 16) & 0o170000 == 0o120000
                    ):
                        raise ReleaseError("Runtime 安装包包含不安全路径")
        except zipfile.BadZipFile as exc:
            raise ReleaseError("Runtime 安装包不是合法 ZIP") from exc

    def install(
        self,
        artifact: ReleaseArtifact,
        archive: Path,
        destination_root: Path,
    ) -> dict[str, Any]:
        archive = Path(archive)
        destination_root = Path(destination_root).resolve()
        self.verify_signature(artifact, archive)
        self._validate_archive(archive)
        destination_root.mkdir(parents=True, exist_ok=True)
        staging = destination_root / f".staging-{uuid.uuid4().hex}"
        current = destination_root / "current"
        backup = destination_root / f".backup-{uuid.uuid4().hex}"
        moved_current = False
        try:
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(staging)
            candidates = [item for item in staging.iterdir()]
            package_root = (
                candidates[0]
                if len(candidates) == 1 and candidates[0].is_dir()
                else staging
            )
            if not (package_root / "manifest.json").is_file():
                raise ReleaseError("Runtime 安装包缺少 manifest.json")
            if current.exists():
                current.replace(backup)
                moved_current = True
            package_root.replace(current)
            state = {
                "version": artifact.version,
                "sha256": artifact.sha256,
                "previous_backup": str(backup) if moved_current else "",
                "installed_at": __import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ).isoformat(timespec="seconds"),
            }
            (destination_root / "runtime-state.json").write_text(
                json.dumps(state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            if moved_current and backup.exists() and not current.exists():
                backup.replace(current)
            raise
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        previous = destination_root / ".previous"
        if previous.exists():
            shutil.rmtree(previous)
        if moved_current and backup.exists():
            backup.replace(previous)
        return {
            "version": artifact.version,
            "path": str(current),
            "state": json.loads(
                (destination_root / "runtime-state.json").read_text(encoding="utf-8")
            ),
        }

    def status(self, destination_root: Path) -> dict[str, Any]:
        destination_root = Path(destination_root)
        current = destination_root / "current"
        state_path = destination_root / "runtime-state.json"
        state = {}
        if state_path.is_file():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                state = {"error": "runtime-state.json 损坏"}
        return {
            "installed": current.is_dir(),
            "current_path": str(current),
            "version": state.get("version", ""),
            "previous_available": (destination_root / ".previous").is_dir(),
            "state": state,
        }

    def rollback(self, destination_root: Path) -> dict[str, Any]:
        destination_root = Path(destination_root)
        current = destination_root / "current"
        previous = destination_root / ".previous"
        if not previous.is_dir():
            raise ReleaseError("没有可回滚的 Runtime 版本")
        failed = destination_root / f".failed-{uuid.uuid4().hex}"
        if current.exists():
            current.replace(failed)
        try:
            previous.replace(current)
        except Exception:
            if failed.exists() and not current.exists():
                failed.replace(current)
            raise
        if failed.exists():
            shutil.rmtree(failed)
        return {"rolled_back": True, "path": str(current)}
