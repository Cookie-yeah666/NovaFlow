"""Render a PDF page through the installed Windows PDF engine."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.literature.errors import LiteratureInputError


RENDER_SCRIPT = Path(__file__).with_name("render_pdf_page.ps1")


def render_pdf_page(
    content: bytes,
    *,
    page_number: int,
    width: int = 1200,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    if os.name != "nt":
        raise LiteratureInputError(
            "当前系统没有可用的 PDF 页面渲染组件，请使用 PDF 原文模式"
        )
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if powershell is None:
        raise LiteratureInputError("当前系统缺少 PowerShell，无法渲染 PDF 页面")
    capped_width = max(480, min(int(width), 2000))
    render_root = (
        Path(work_dir).resolve()
        if work_dir is not None
        else (Path.cwd() / ".pdf-render").resolve()
    )
    if not str(render_root).isascii():
        # Windows.Data.Pdf rejects some non-ASCII path encodings when called
        # through Windows PowerShell. Stage temporary files in the ASCII-safe
        # user temp directory and clean them up in the finally block.
        render_root = Path(tempfile.gettempdir())
    render_root.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    pdf_path = render_root / f"{token}.pdf"
    image_path = render_root / f"{token}.png"
    try:
        pdf_path.write_bytes(content)
        completed = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(RENDER_SCRIPT),
                "-InputPath",
                str(pdf_path),
                "-OutputPath",
                str(image_path),
                "-PageNumber",
                str(max(1, int(page_number))),
                "-Width",
                str(capped_width),
            ],
            capture_output=True,
            text=True,
            timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0 or not image_path.exists():
            message = " ".join(
                (completed.stderr or completed.stdout or "").split()
            )
            raise LiteratureInputError(
                f"PDF 页面渲染失败：{message[:300] or '未知错误'}"
            )
        image = image_path.read_bytes()
    finally:
        for candidate in (pdf_path, image_path):
            try:
                candidate.unlink(missing_ok=True)
            except PermissionError:
                pass
    try:
        from PIL import Image

        with Image.open(io.BytesIO(image)) as rendered:
            image_width, image_height = rendered.size
    except Exception:
        image_width = capped_width
        image_height = 0
    return {
        "content": image,
        "mime_type": "image/png",
        "width": image_width,
        "height": image_height,
        "page_number": max(1, int(page_number)),
    }
