from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def local_ocr_status() -> dict[str, Any]:
    executable = shutil.which("tesseract")
    return {
        "available": executable is not None,
        "engine": "tesseract" if executable else "",
        "executable": executable or "",
        "message": (
            "Tesseract 本地 OCR 可用"
            if executable
            else "当前系统未安装 Tesseract，扫描件本地 OCR 不可用"
        ),
    }


def _run_tesseract(image_path: Path, language: str) -> str:
    executable = shutil.which("tesseract")
    if not executable:
        raise RuntimeError("Tesseract 未安装")
    result = subprocess.run(
        [
            executable,
            str(image_path),
            "stdout",
            "-l",
            language or "eng",
            "--psm",
            "6",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-1000:] or "Tesseract OCR 失败")
    return result.stdout.strip()


def ocr_image_bytes(data: bytes, suffix: str, language: str = "eng") -> dict[str, Any]:
    if not local_ocr_status()["available"]:
        raise RuntimeError("当前系统未安装 Tesseract")
    with tempfile.TemporaryDirectory(prefix="science-ocr-") as temp:
        image_path = Path(temp) / f"input{suffix or '.png'}"
        image_path.write_bytes(data)
        text = _run_tesseract(image_path, language)
    return {
        "text": text,
        "segments": [{"locator": "image:1", "text": text}],
        "engine": "tesseract",
        "review_required": True,
    }


def ocr_pdf_bytes(
    data: bytes,
    *,
    language: str = "eng",
    max_pages: int = 20,
    dpi: int = 200,
) -> dict[str, Any]:
    if not local_ocr_status()["available"]:
        raise RuntimeError("当前系统未安装 Tesseract")
    import fitz

    segments = []
    with tempfile.TemporaryDirectory(prefix="science-ocr-pdf-") as temp:
        document = fitz.open(stream=data, filetype="pdf")
        try:
            page_count = min(len(document), max(1, int(max_pages)))
            for index in range(page_count):
                page = document[index]
                pixmap = page.get_pixmap(dpi=max(96, min(400, int(dpi))))
                image_path = Path(temp) / f"page-{index + 1}.png"
                pixmap.save(str(image_path))
                text = _run_tesseract(image_path, language)
                segments.append(
                    {"locator": f"page:{index + 1}", "text": text}
                )
        finally:
            document.close()
    return {
        "text": "\n\n".join(
            f"[第 {segment['locator'].split(':')[1]} 页]\n{segment['text']}"
            for segment in segments
        ),
        "segments": segments,
        "engine": "tesseract",
        "page_count": len(segments),
        "page_limit_applied": len(segments) >= max_pages,
        "review_required": True,
    }
