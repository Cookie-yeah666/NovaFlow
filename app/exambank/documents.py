"""文档抽取的本地兜底实现。

C2/C3 需要先从 PDF/DOCX/DOC 拿到带页码的文本块；正式环境由 jyj 的解析 Job
提供同样的 ``DocumentBlock``，这里保留一个可替换的本地实现，避免前端
在没有 Job 服务时完全不可用。旧版 DOC 会先经 Word/LibreOffice 转成
临时 DOCX 再抽取；分题逻辑仍留在 ``imports.py``。
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.exambank.errors import ExamBankError
from app.processes import run_hidden


@dataclass(frozen=True)
class DocumentBlock:
    """一页（或 DOCX 的一段）的可定位文本。"""

    index: int
    page: int | None
    text: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class DocumentExtraction:
    document_id: str
    filename: str
    format: str
    page_count: int | None
    blocks: list[DocumentBlock]
    images: dict[str, str] = field(default_factory=dict)


def _normalize_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


_MAX_DOCUMENT_IMAGES = 200


def _image_extension(data: bytes, name: str = "") -> str:
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data.startswith(b"GIF8"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    suffix = Path(name).suffix.lower()
    return suffix if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".wmf", ".emf"} else ".png"


def _save_document_image(
    data: bytes,
    *,
    name: str,
    index: int,
    image_dir: Path | None,
    images: dict[str, str],
) -> str:
    """把文档内嵌图片落盘，返回可插进文本的占位 token。"""
    token = f"[[EXAM_IMG_{index:04d}]]"
    if image_dir is None or index >= _MAX_DOCUMENT_IMAGES:
        return ""
    try:
        image_dir.mkdir(parents=True, exist_ok=True)
        suffix = _image_extension(data, name)
        if suffix in {".wmf", ".emf"}:
            # 旧版 Word 的公式常是 WMF/EMF；浏览器和导出模板都不认，
            # 先用 Pillow（Windows 上带 WMF 支持）转成 PNG。
            try:
                from PIL import Image

                with Image.open(io.BytesIO(data)) as image:
                    converted = image.convert("RGB")
                    # 旧 Word 的公式 WMF 往往只有十几像素高；放大后再交给
                    # 视觉模型，避免小字号公式被当成噪声。
                    if converted.width < 480:
                        factor = max(2, min(4, 480 // max(1, converted.width)))
                        resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                        converted = converted.resize(
                            (converted.width * factor, converted.height * factor),
                            resampling,
                        )
                    buffer = io.BytesIO()
                    converted.save(buffer, format="PNG")
                    data = buffer.getvalue()
                    suffix = ".png"
            except Exception:
                return ""
        target = image_dir / f"img-{index:04d}{suffix}"
        target.write_bytes(data)
    except OSError:
        return ""
    images[token] = str(target)
    return token


def _pdf_blocks(
    data: bytes, image_dir: Path | None = None
) -> tuple[list[DocumentBlock], int, dict[str, str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - 依赖缺失时给出可操作提示
        raise ExamBankError("缺少 PDF 解析依赖 pypdf，请先安装 requirements.txt") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExamBankError("PDF 已加密，无法读取")
        pages = list(reader.pages)
    except ExamBankError:
        raise
    except Exception as exc:
        raise ExamBankError(f"PDF 无法读取: {exc}") from exc

    blocks: list[DocumentBlock] = []
    images: dict[str, str] = {}
    image_index = 0
    cursor = 0
    for page_number, page in enumerate(pages, start=1):
        try:
            text = _normalize_text(page.extract_text() or "")
        except Exception as exc:
            raise ExamBankError(f"PDF 第 {page_number} 页文本抽取失败: {exc}") from exc
        image_tokens: list[str] = []
        try:
            page_images = list(page.images)
        except Exception:
            page_images = []
        for image in page_images:
            token = _save_document_image(
                image.data,
                name=getattr(image, "name", ""),
                index=image_index,
                image_dir=image_dir,
                images=images,
            )
            image_index += 1
            if token:
                image_tokens.append(token)
        if image_tokens:
            text = "\n".join([text, *image_tokens]).strip()
        if not text:
            continue
        blocks.append(
            DocumentBlock(
                index=len(blocks),
                page=page_number,
                text=text,
                char_start=cursor,
                char_end=cursor + len(text),
            )
        )
        cursor += len(text) + 1
    return blocks, len(pages), images


def _docx_blocks(
    data: bytes, image_dir: Path | None = None
) -> tuple[list[DocumentBlock], None, dict[str, str]]:
    try:
        import docx
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:  # pragma: no cover
        raise ExamBankError("缺少 DOCX 解析依赖 python-docx，请先安装 requirements.txt") from exc

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ExamBankError(f"DOCX 无法读取: {exc}") from exc

    images: dict[str, str] = {}
    image_index = 0

    def paragraph_text(paragraph: Paragraph) -> str:
        nonlocal image_index
        chunks: list[str] = []
        seen: set[int] = set()

        def add_image(node: Any, attribute: str) -> None:
            nonlocal image_index
            marker = id(node)
            if marker in seen:
                return
            seen.add(marker)
            rel_id = node.get(qn(attribute))
            part = paragraph.part.related_parts.get(rel_id) if rel_id else None
            blob = getattr(part, "blob", b"")
            if not blob:
                return
            token = _save_document_image(
                blob,
                name=str(getattr(part, "partname", "")),
                index=image_index,
                image_dir=image_dir,
                images=images,
            )
            image_index += 1
            if token:
                chunks.append(f"\n{token}\n")

        for run in paragraph.runs:
            try:
                for node in run._element.xpath(".//a:blip"):
                    add_image(node, "r:embed")
            except Exception:
                pass
            try:
                # 旧版 .doc 转成 DOCX 后，公式/图常常是 VML 的 v:imagedata，
                # 不是 DrawingML 的 a:blip；只读 a:blip 会把整份数学作业的
                # 公式全部丢掉。
                for node in run._element.xpath(".//*[local-name()='imagedata']"):
                    add_image(node, "r:id")
            except Exception:
                pass
            if run.text:
                chunks.append(run.text)

        # 有些 Word 对象（尤其 OLE 公式）挂在段落级而不是 w:r 里，
        # 上面的 run 遍历看不到；这里再按段落补一次，并靠 seen 去重。
        try:
            for node in paragraph._element.xpath(".//*[local-name()='imagedata']"):
                add_image(node, "r:id")
            for node in paragraph._element.xpath(".//*[local-name()='blip']"):
                add_image(node, "r:embed")
        except Exception:
            pass

        if not chunks and paragraph.text:
            chunks.append(paragraph.text)
        return _normalize_text("".join(chunks))

    texts: list[str] = []
    # 按文档顺序遍历段落和表格，避免表格题全部跑到文末。
    try:
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                text = paragraph_text(Paragraph(child, document))
                if text:
                    texts.append(text)
            elif tag == "tbl":
                for row in Table(child, document).rows:
                    cells = [paragraph_text(p) for cell in row.cells for p in cell.paragraphs]
                    line = " | ".join(cell for cell in cells if cell)
                    if line:
                        texts.append(line)
    except Exception as exc:
        raise ExamBankError(f"DOCX 内容解析失败: {exc}") from exc

    text = "\n".join(texts).strip()
    if not text:
        return [], None, images
    return [
        DocumentBlock(index=0, page=None, text=text, char_start=0, char_end=len(text))
    ], None, images


def _convert_doc_with_soffice(source: Path, target: Path) -> bool:
    """Linux/服务器上优先用 LibreOffice 做无头转换。"""
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if not executable:
        return False
    try:
        run_hidden(
            [
                executable,
                "--headless",
                "--convert-to",
                "docx",
                "--outdir",
                str(target.parent),
                str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=45,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return target.exists()


def _convert_doc_with_word(source: Path, target: Path) -> bool:
    """Windows 本机用 Word COM 把旧 .doc 另存为 .docx。

    不依赖 pywin32：直接调用 PowerShell 的 COM 接口。这样开发机不必多装
    一个 Python 包；没有 Word 的服务器会走后面的可操作报错。
    """
    if sys.platform != "win32":
        return False
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return False
    script = r"""
$ErrorActionPreference = "Stop"
$before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$attached = $before.Count -gt 0
$word = $null
$document = $null
$oldVisible = $null
$oldAlerts = $null
$oldSecurity = $null
try {
    $word = New-Object -ComObject Word.Application
    $oldVisible = $word.Visible
    $oldAlerts = $word.DisplayAlerts
    $oldSecurity = $word.AutomationSecurity
    if (-not $attached) { $word.Visible = $false }
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $document = $word.Documents.Open($env:CAMPUS_DOC_IN, $false, $true)
    $out = $env:CAMPUS_DOC_OUT
    $document.SaveAs([ref]$out, [ref]16)
} finally {
    if ($document -ne $null) {
        try { $document.Close(0) } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($document) } catch {}
    }
    if ($word -ne $null) {
        if (-not $attached) {
            try { $word.Quit() } catch {}
        } else {
            try { $word.Visible = $oldVisible } catch {}
            try { $word.DisplayAlerts = $oldAlerts } catch {}
            try { $word.AutomationSecurity = $oldSecurity } catch {}
        }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch {}
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
Start-Sleep -Milliseconds 300
$after = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })
foreach ($process in $after) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
"""
    env = {
        **os.environ,
        "CAMPUS_DOC_IN": str(source),
        "CAMPUS_DOC_OUT": str(target),
    }
    try:
        run_hidden(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return target.exists()



def _convert_to_pdf_with_soffice(source: Path, target: Path) -> bool:
    """Linux/服务器上把 DOC/DOCX 无头转成 PDF。"""
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if not executable:
        return False
    try:
        run_hidden(
            [
                executable,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(target.parent),
                str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return target.exists()


def _convert_to_pdf_with_word(source: Path, target: Path) -> bool:
    """Windows 本机用 Word COM 把 DOC/DOCX 另存为 PDF。

    与 ``_convert_doc_with_word`` 一样，尽量复用用户已经打开的 Word，
    只关闭临时文档，不退出用户正在编辑的 Word。
    """
    if sys.platform != "win32":
        return False
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return False
    script = r"""
$ErrorActionPreference = "Stop"
$before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$attached = $before.Count -gt 0
$word = $null
$document = $null
$oldVisible = $null
$oldAlerts = $null
$oldSecurity = $null
try {
    $word = New-Object -ComObject Word.Application
    $oldVisible = $word.Visible
    $oldAlerts = $word.DisplayAlerts
    $oldSecurity = $word.AutomationSecurity
    if (-not $attached) { $word.Visible = $false }
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $document = $word.Documents.Open($env:CAMPUS_DOC_IN, $false, $true)
    $out = $env:CAMPUS_DOC_OUT
    $document.SaveAs([ref]$out, [ref]17)
} finally {
    if ($document -ne $null) {
        try { $document.Close(0) } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($document) } catch {}
    }
    if ($word -ne $null) {
        if (-not $attached) {
            try { $word.Quit() } catch {}
        } else {
            try { $word.Visible = $oldVisible } catch {}
            try { $word.DisplayAlerts = $oldAlerts } catch {}
            try { $word.AutomationSecurity = $oldSecurity } catch {}
        }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch {}
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
Start-Sleep -Milliseconds 300
$after = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })
foreach ($process in $after) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
"""
    env = {
        **os.environ,
        "CAMPUS_DOC_IN": str(source),
        "CAMPUS_DOC_OUT": str(target),
    }
    try:
        run_hidden(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return target.exists()


def document_to_pdf(filename: str, data: bytes) -> bytes:
    """把 PDF/DOC/DOCX 统一成 PDF 字节；页面渲染用。"""
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix == "pdf":
        return data
    if suffix not in {"doc", "docx"}:
        raise ExamBankError("逐页识别只支持 PDF、DOCX、DOC")
    with tempfile.TemporaryDirectory(prefix="campus-doc-pdf-") as temp_dir:
        source = Path(temp_dir) / f"source.{suffix}"
        target = Path(temp_dir) / "source.pdf"
        source.write_bytes(data)
        converted = _convert_to_pdf_with_soffice(source, target)
        if not converted:
            converted = _convert_to_pdf_with_word(source, target)
        if not converted or not target.exists():
            raise ExamBankError(
                "无法把 DOC/DOCX 转成 PDF：当前环境需要 Microsoft Word 或 LibreOffice。"
                "请安装 Word，或先用 Word/WPS 另存为 PDF 再导入。"
            )
        return target.read_bytes()


def render_pdf_pages(
    pdf_bytes: bytes, *, dpi: int = 144, max_pages: int = 30
) -> list[tuple[int, bytes]]:
    """把 PDF 每页渲染为 PNG，供整页视觉识别使用。"""
    try:
        import pymupdf  # type: ignore
    except ImportError as exc:  # pragma: no cover - 环境缺包时给出明确提示
        raise ExamBankError("缺少 pymupdf，无法渲染 PDF 页面；请先安装 pymupdf。") from exc
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ExamBankError(f"PDF 打不开：{exc}") from exc
    pages: list[tuple[int, bytes]] = []
    try:
        scale = max(dpi, 72) / 72.0
        matrix = pymupdf.Matrix(scale, scale)
        for index, page in enumerate(document):
            if index >= max_pages:
                break
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            pages.append((index + 1, pixmap.tobytes("png")))
    finally:
        document.close()
    if not pages:
        raise ExamBankError("PDF 没有可渲染的页面。")
    return pages

def _doc_blocks(
    data: bytes, image_dir: Path | None = None
) -> tuple[list[DocumentBlock], int | None, dict[str, str]]:
    """把旧版 OLE .doc 转成临时 .docx，再复用 DOCX 文本抽取。"""
    with tempfile.TemporaryDirectory(prefix="campus-doc-") as temp_dir:
        source = Path(temp_dir) / "source.doc"
        target = Path(temp_dir) / "source.docx"
        source.write_bytes(data)
        converted = _convert_doc_with_soffice(source, target)
        if not converted:
            converted = _convert_doc_with_word(source, target)
        if not converted or not target.exists():
            raise ExamBankError(
                "DOC 读取失败：当前环境需要 Microsoft Word 或 LibreOffice 才能转换；"
                "如 Word 正在弹窗或被占用，请关闭后重试；也可以先用 Word/WPS 将文件另存为 DOCX 再导入。"
            )
        return _docx_blocks(target.read_bytes(), image_dir)


def extract_document(
    filename: str, data: bytes, *, media_dir: Path | None = None
) -> DocumentExtraction:
    """按后缀抽取 PDF/DOCX/DOC，返回稳定的文档 id、文本块和内嵌图片。"""
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in {"pdf", "docx", "doc"}:
        raise ExamBankError("文档导入只支持 PDF、DOCX、DOC")
    document_id = hashlib.sha256(data).hexdigest()
    image_dir = media_dir / document_id[:16] if media_dir is not None else None
    if suffix == "pdf":
        blocks, page_count, images = _pdf_blocks(data, image_dir)
        fmt = "pdf"
    elif suffix == "doc":
        blocks, page_count, images = _doc_blocks(data, image_dir)
        fmt = "doc"
    else:
        blocks, page_count, images = _docx_blocks(data, image_dir)
        fmt = "docx"
    if not blocks:
        raise ExamBankError("文档没有可提取的文本；扫描版 PDF 请先走 OCR")
    return DocumentExtraction(
        document_id=document_id,
        filename=filename,
        format=fmt,
        page_count=page_count,
        blocks=blocks,
        images=images,
    )
