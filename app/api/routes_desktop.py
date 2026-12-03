from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from app.deps import get_container
from app.desktop.runtime_manager import ReleaseArtifact

router = APIRouter(prefix="/desktop", tags=["desktop"])


@router.get("/releases", summary="Desktop 与 Runtime 发布清单")
def releases() -> dict[str, Any]:
    settings = get_container().settings
    if not settings.desktop_release_manifest:
        return {"configured": False, "releases": {}, "message": "官方发布清单尚未配置"}
    path = Path(settings.desktop_release_manifest)
    if not path.is_file():
        return {"configured": True, "releases": {}, "message": "发布清单文件不存在"}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"configured": True, "releases": {}, "message": "发布清单格式无效"}
    manager = get_container().runtime_manager
    trusted = bool(manager.public_key)
    for release in (payload.get("releases") or {}).values():
        if not isinstance(release, dict):
            continue
        for item in release.get("artifacts") or []:
            verified = False
            try:
                manager.verify_artifact_metadata(
                    ReleaseArtifact(
                        kind="release",
                        version=str(release.get("version") or ""),
                        platform=str(item.get("platform") or ""),
                        arch=str(item.get("arch") or ""),
                        url=str(item.get("url") or ""),
                        size=int(item.get("size") or 0),
                        sha256=str(item.get("sha256") or ""),
                        signature=str(item.get("signature") or ""),
                    )
                )
                verified = True
            except (TypeError, ValueError, KeyError):
                verified = False
            item["signature_verified"] = verified
            trusted = trusted and verified
    return {
        "configured": True,
        "trusted": bool(trusted),
        "public_key_configured": bool(manager.public_key),
        **payload,
    }


@router.get("/runtime/status", summary="本地 Runtime 安装状态")
def runtime_status() -> dict[str, Any]:
    container = get_container()
    return container.runtime_manager.status(container.settings.runtime_install_dir)
