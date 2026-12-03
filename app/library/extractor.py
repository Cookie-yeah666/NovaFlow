from __future__ import annotations

import html
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from PIL import Image

from app.exambank.documents import (
    document_to_pdf,
    extract_document,
    render_pdf_pages,
)
from app.processes import run_hidden
from app.library.errors import (
    LibraryError,
    empty_document,
    file_too_large,
    parse_failed,
    unreadable_image,
    unsupported_format,
)

MAX_LIBRARY_BYTES = 30 * 1024 * 1024
TEXT_FORMATS = {"txt", "md", "markdown", "html", "htm"}
IMAGE_FORMATS = {"png", "jpg", "jpeg", "webp"}


def _decode_text_document(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "gb18030", "big5"):
        try:
            text = data.decode(encoding)
            if text.count("\ufffd") == 0:
                return text
        except UnicodeDecodeError:
            continue
    return data.decode("gb18030", errors="replace")


def _clean_markdown_line(line: str) -> str:
    value = line.strip()
    if not value or re.fullmatch(r"(?:[-*_]\s*){3,}", value):
        return ""
    value = re.sub(r"^#{1,6}\s+", "", value)
    value = re.sub(r"^>\s?", "", value)
    value = re.sub(r"^\s*[-*+]\s+", "• ", value)
    value = re.sub(r"^\s*(\d+)[.)]\s+", r"\1. ", value)
    value = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"图片：\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    value = re.sub(r"(`{1,3}|~{3,})([^`]+)\1", r"\2", value)
    value = re.sub(r"(\*\*|__)(.+?)\1", r"\2", value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", value)
    return re.sub(r"[ \t]+", " ", value).strip()


def _plain_text_blocks(text: str, suffix: str) -> list[tuple[str, str]]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    if suffix in {"md", "markdown"}:
        blocks = []
        for line in normalized.splitlines():
            heading = re.match(r"^\s*(#{1,6})\s+", line)
            quote = re.match(r"^\s*>\s?", line)
            bullet = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", line)
            cleaned = _clean_markdown_line(line)
            if cleaned:
                kind = (
                    "heading1" if heading and len(heading.group(1)) == 1
                    else "heading2" if heading
                    else "quote" if quote
                    else "list" if bullet
                    else "paragraph"
                )
                blocks.append((kind, cleaned))
        return blocks
    blocks = []
    for paragraph in re.split(r"\n\s*\n+", normalized):
        value = re.sub(r"\s*\n\s*", " ", paragraph).strip()
        if value:
            blocks.append(("paragraph", value))
    return blocks


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.ignored = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript"}:
            self.ignored += 1
        elif tag in {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self.ignored:
            self.ignored -= 1
        elif tag in {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.ignored:
            self.parts.append(data)

    def text(self) -> str:
        text = html.unescape("".join(self.parts))
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def _trim_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """去掉首尾空白，但不要把图片 run 一起裁掉。"""
    text_indexes = [index for index, run in enumerate(runs) if run.get("text")]
    if not text_indexes:
        return runs
    first, last = text_indexes[0], text_indexes[-1]
    runs[first]["text"] = runs[first]["text"].lstrip()
    runs[last]["text"] = runs[last]["text"].rstrip()
    return [
        run for run in runs
        if run.get("image") or (run.get("text") or "").strip()
    ]


def _image_display_size(node) -> tuple[float | None, float | None]:
    """读出图片在文档里被指定的显示尺寸（CSS 像素）。

    DrawingML 用 ``wp:extent``（EMU，1px = 9525 EMU），旧版 VML 用
    ``v:shape`` 的 ``style="width:xxpt;height:yypt"``（pt → px × 96/72）。
    """
    parent = node.getparent()
    while parent is not None:
        tag = parent.tag.rsplit("}", 1)[-1]
        if tag in {"inline", "anchor"}:
            for child in parent:
                if child.tag.rsplit("}", 1)[-1] == "extent":
                    cx = float(child.get("cx") or 0)
                    cy = float(child.get("cy") or 0)
                    if cx > 0 and cy > 0:
                        return round(cx / 9525.0, 1), round(cy / 9525.0, 1)
            break
        parent = parent.getparent()

    parent = node.getparent()
    while parent is not None:
        tag = parent.tag.rsplit("}", 1)[-1]
        if tag in {"shape", "rect", "roundrect", "image"}:
            style = parent.get("style") or ""
            width = re.search(r"width:\s*([\d.]+)pt", style)
            height = re.search(r"height:\s*([\d.]+)pt", style)
            if width and height:
                return (
                    round(float(width.group(1)) * 96 / 72, 1),
                    round(float(height.group(1)) * 96 / 72, 1),
                )
        parent = parent.getparent()
    return None, None


def _run_image_blobs(run) -> list[dict[str, Any]]:
    """取出一个 run 里内嵌的图片（字节 + 文档里指定的显示尺寸）。"""
    try:
        from docx.oxml.ns import qn
    except ImportError:  # pragma: no cover
        return []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        nodes = list(run._element.xpath(".//a:blip"))
        nodes += list(run._element.xpath(".//*[local-name()='imagedata']"))
    except Exception:
        return items
    for node in nodes:
        rel_id = node.get(qn("r:embed")) or node.get(qn("r:id"))
        if not rel_id or rel_id in seen:
            continue
        seen.add(rel_id)
        part = run.part.related_parts.get(rel_id) if getattr(run, "part", None) else None
        blob = getattr(part, "blob", b"")
        if not blob:
            continue
        width, height = _image_display_size(node)
        items.append({"blob": blob, "width": width, "height": height})
    return items


def _looks_like_vector(blob: bytes) -> bool:
    """WMF/EMF 矢量图：Pillow 只能读到里面的小缩略图，必须走 .NET 渲染。"""
    if not blob:
        return False
    head = blob[:44]
    if head.startswith(b"\xd7\xcd\xc6\x9a"):  # 可放置 WMF
        return True
    if head[:4] in {b"\x01\x00\x09\x00", b"\x02\x00\x09\x00"}:
        return True
    if head[:4] == b"\x01\x00\x00\x00" and head[40:44] == b" EMF":
        return True
    return False


def _save_inline_image(blob: bytes, index: int, resource_dir: Path) -> str | None:
    """把段落里的图片存成 img-000N.png，返回文件名（矢量图返回 None 交给 .NET）。"""
    if not blob or _looks_like_vector(blob):
        return None
    name = f"img-{index:04d}.png"
    try:
        image = Image.open(io.BytesIO(blob))
        if image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGB")
        image.save(resource_dir / name, format="PNG")
        return name
    except Exception:
        return None


def _convert_vector_images(
    pairs: list[tuple[str, bytes, float | None]], resource_dir: Path
) -> set[str]:
    """把 EMF/WMF 这类矢量图转成 PNG（Word 里的公式常是这种格式）。

    用 Windows 自带的 System.Drawing 批量转换，不额外装依赖；
    渲染分辨率按文档里的显示宽度放大 3 倍，保证清晰但不会显示得过大。
    """
    failed = {name for name, _, _ in pairs}
    if not pairs or sys.platform != "win32":
        return failed
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return failed

    source_dir = resource_dir / "_vectors"
    source_dir.mkdir(parents=True, exist_ok=True)
    items: list[str] = []
    for index, (name, blob, display_width) in enumerate(pairs):
        raw = source_dir / f"v{index:04d}.emf"
        try:
            raw.write_bytes(blob)
        except OSError:
            continue
        # 渲染宽度 = 显示宽度 × 3（最小 240，最大 1600）
        render_width = 240 if not display_width else int(display_width * 3)
        render_width = max(240, min(1600, render_width))
        items.append(f"{raw}|{resource_dir / name}|{render_width}")
    if not items:
        return failed

    script = r"""
Add-Type -AssemblyName System.Drawing
$ErrorActionPreference = "SilentlyContinue"
foreach ($item in $env:SF_ITEMS.Split(";")) {
    if (-not $item) { continue }
    $parts = $item.Split("|")
    $src = $parts[0]; $dst = $parts[1]; $targetWidth = [int]$parts[2]
    try {
        $img = [System.Drawing.Image]::FromFile($src)
        $srcW = [int]$img.Width
        $srcH = [int]$img.Height
        $w = [Math]::Max(1, $targetWidth)
        $h = [Math]::Max(1, [int]($srcH * $w / $srcW))
        if ($h -gt 1200) {
            $h = 1200
            $w = [Math]::Max(1, [int]($srcW * $h / $srcH))
        }
        $bmp = New-Object System.Drawing.Bitmap($w, $h)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.Clear([System.Drawing.Color]::White)
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        # 必须用带源矩形的重载，否则 WMF 会画歪
        $dest = New-Object System.Drawing.Rectangle(0, 0, $w, $h)
        $g.DrawImage($img, $dest, 0, 0, $srcW, $srcH, [System.Drawing.GraphicsUnit]::Pixel)
        $bmp.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png)
        $g.Dispose(); $bmp.Dispose(); $img.Dispose()
    } catch { }
}
"""
    env = dict(os.environ)
    env["SF_ITEMS"] = ";".join(items)
    try:
        run_hidden(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return failed

    for name, _, _ in pairs:
        if (resource_dir / name).exists() and (resource_dir / name).stat().st_size > 0:
            failed.discard(name)
    shutil.rmtree(source_dir, ignore_errors=True)
    return failed


def _docx_rich_blocks(data: bytes, resource_dir: Path) -> list[dict[str, Any]]:
    """按段落抽取 DOCX，保留行内样式，并把图片按原位置抽出来。

    exambank 的抽取会把整份 DOCX 压成一段纯文本、图片变成占位符；
    这里单独走一遍 python-docx，段落结构和行内样式、插图位置都保留。
    """
    try:
        import docx
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:  # pragma: no cover
        raise parse_failed("document.docx", "缺少 python-docx 依赖") from exc

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise parse_failed("document.docx", f"DOCX 无法读取：{exc}") from exc

    align_map = {0: "left", 1: "center", 2: "right", 3: "justify"}
    blocks: list[dict[str, Any]] = []
    image_counter = [0]
    vector_pending: list[tuple[str, bytes, float | None]] = []
    number_counters: dict[tuple[str, str], int] = {}

    def _twips_to_em(value: Any) -> float | None:
        try:
            twips = float(value)
        except (TypeError, ValueError):
            return None
        return round(min(max(twips / 240.0, 0.0), 8.0), 2) if twips > 0 else None

    def _normalise_symbol_text(value: str) -> str:
        return (
            value.replace("\uf0b7", "•")
            .replace("\uf0a7", "▪")
            .replace("\uf06c", "●")
            .replace("\uf0d8", "➢")
        )

    def run_payload(run) -> list[dict[str, Any]]:
        """一个 run 可能既有文字又有图片：按顺序拆成若干 payload。"""
        payloads: list[dict[str, Any]] = []
        for part in _run_image_blobs(run):
            blob = part["blob"]
            width = part.get("width")
            height = part.get("height")
            name = _save_inline_image(blob, image_counter[0], resource_dir)
            target = f"img-{image_counter[0]:04d}.png"
            payload: dict[str, Any] = {"image": name or target, "text": ""}
            if width and height:
                # 记住文档里给它的显示尺寸，前端按这个尺寸还原
                payload["width"] = width
                payload["height"] = height
            if name is None:
                # 公式/几何图常是 EMF/WMF 矢量图，先记下来稍后统一转 PNG
                vector_pending.append((target, blob, width))
            image_counter[0] += 1
            payloads.append(payload)
        text = _normalise_symbol_text(run.text or "")
        if text:
            payload: dict[str, Any] = {"text": text}
            if run.bold:
                payload["bold"] = True
            if run.italic:
                payload["italic"] = True
            size = run.font.size
            if size is not None:
                payload["size"] = round(size.pt, 1)
            name = run.font.name
            if name:
                payload["font"] = name
            payloads.append(payload)
        return payloads

    def paragraph_block(paragraph) -> dict[str, Any] | None:
        runs: list[dict[str, Any]] = []
        for run in paragraph.runs:
            runs.extend(run_payload(run))
        runs = _trim_runs(runs)
        text = "".join(item.get("text", "") for item in runs)
        has_image = any(item.get("image") for item in runs)
        if not text.strip() and not has_image:
            return None

        style_name = ""
        try:
            style_name = paragraph.style.name or ""
        except Exception:
            style_name = ""
        lowered = style_name.lower()
        if "heading 1" in lowered or "标题 1" in style_name:
            kind = "heading1"
        elif "heading 2" in lowered or "标题 2" in style_name:
            kind = "heading2"
        elif "heading" in lowered or "标题" in style_name:
            kind = "heading3"
        elif "list" in lowered or "列表" in style_name:
            kind = "list"
        elif "list" in lowered or "列表" in style_name:
            kind = "list"
        else:
            kind = "paragraph"

        list_prefix = ""
        try:
            p_pr = paragraph._p.pPr
            num_pr = p_pr.numPr if p_pr is not None else None
            if num_pr is not None:
                num_id = num_pr.numId.val if num_pr.numId is not None else "0"
                level = int(num_pr.ilvl.val) if num_pr.ilvl is not None else 0
                kind = "list"
                key = (str(num_id), str(level))
                number_counters[key] = number_counters.get(key, 0) + 1
                counter = number_counters[key]
                if "list bullet" in lowered or "项目符号" in style_name:
                    list_prefix = ("•", "◦", "▪")[min(level, 2)] + " "
                elif level == 0:
                    list_prefix = f"{counter}. "
                elif level == 1:
                    list_prefix = f"（{counter}）"
                else:
                    list_prefix = f"{chr(97 + min(counter - 1, 25))}) "
        except Exception:
            pass
        if list_prefix:
            if runs and runs[0].get("text"):
                runs[0]["text"] = f"{list_prefix}{runs[0]['text']}"
            else:
                runs.insert(0, {"text": list_prefix})
            text = f"{list_prefix}{text}"

        block: dict[str, Any] = {"kind": kind, "text": text, "runs": runs}
        try:
            alignment = paragraph.alignment
            if alignment is not None:
                value = align_map.get(int(alignment))
                if value and value != "left":
                    block["align"] = value
        except Exception:
            pass
        try:
            first = paragraph.paragraph_format.first_line_indent
            if first is not None and first.pt > 0:
                block["indent"] = round(min(first.pt / 12.0, 4.0), 2)
            left = paragraph.paragraph_format.left_indent
            if left is not None and left.pt > 0:
                block["indent_left"] = round(min(left.pt / 12.0, 6.0), 2)
        except Exception:
            pass
        try:
            p_pr = paragraph._p.pPr
            ind = p_pr.ind if p_pr is not None else None
            if ind is not None:
                left = _twips_to_em(ind.get(qn("w:left")))
                hanging = _twips_to_em(ind.get(qn("w:hanging")))
                first_line = _twips_to_em(ind.get(qn("w:firstLine")))
                if left:
                    block["indent_left"] = left
                if hanging:
                    block["hanging_indent"] = hanging
                if first_line and not block.get("indent"):
                    block["indent"] = round(first_line, 2)
            spacing = p_pr.spacing if p_pr is not None else None
            if spacing is not None:
                line = spacing.get(qn("w:line"))
                rule = spacing.get(qn("w:lineRule"))
                if line:
                    numeric = float(line)
                    block["line_height"] = round(
                        numeric / 240.0 if rule == "auto" else max(1.0, numeric / 240.0),
                        2,
                    )
        except Exception:
            pass
        return block

    try:
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                block = paragraph_block(Paragraph(child, document))
                if block:
                    blocks.append(block)
            elif tag == "tbl":
                for row in Table(child, document).rows:
                    cells = []
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            value = paragraph.text.strip()
                            if value:
                                cells.append(value)
                    line = " | ".join(cells)
                    if line:
                        blocks.append({"kind": "paragraph", "text": line, "runs": [{"text": line}]})
    except Exception as exc:
        raise parse_failed("document.docx", f"DOCX 内容解析失败：{exc}") from exc

    if vector_pending:
        failed = _convert_vector_images(vector_pending, resource_dir)
        if failed:
            for block in blocks:
                for run in block.get("runs", []):
                    if run.get("image") in failed:
                        run["image_unavailable"] = True
    return blocks


PLACEHOLDER_PATTERN = re.compile(r"\[\[EXAM_IMG_\d+\]\]")


def _strip_placeholders(text: str) -> str:
    """清掉老解析器留下的图片占位符，避免混进正文和检索。"""
    return PLACEHOLDER_PATTERN.sub("", text).strip()


def _convert_with_soffice(source: Path, target: Path) -> bool:
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if not executable:
        return False
    try:
        run_hidden(
            [executable, "--headless", "--convert-to", "docx", "--outdir", str(target.parent), str(source)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return target.exists()


def _convert_with_office_com(source: Path, target: Path, prog_id: str) -> bool:
    """用 PowerShell 的 COM 接口转换（Word 或 WPS，都不需要 pywin32）。"""
    if sys.platform != "win32":
        return False
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return False
    script = r"""
$ErrorActionPreference = "Stop"
$app = $null
$doc = $null
try {
    $app = New-Object -ComObject $env:SF_PROGID
    try { $app.Visible = $false } catch {}
    try { $app.DisplayAlerts = 0 } catch {}
    $doc = $app.Documents.Open($env:SF_IN, $false, $true)
    try { $doc.SaveAs2($env:SF_OUT, 16) } catch { $doc.SaveAs($env:SF_OUT, 16) }
} finally {
    if ($doc -ne $null) { try { $doc.Close(0) } catch {} }
    if ($app -ne $null) { try { $app.Quit() } catch {} }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
"""
    env = dict(os.environ)
    env.update({"SF_PROGID": prog_id, "SF_IN": str(source), "SF_OUT": str(target)})
    try:
        run_hidden(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return target.exists() and target.stat().st_size > 0


def _convert_doc_to_docx(data: bytes) -> bytes | None:
    """旧版 .doc → .docx：依次尝试 LibreOffice、Word、WPS。"""
    with tempfile.TemporaryDirectory(prefix="studyforge-doc-") as temp_dir:
        source = Path(temp_dir) / "source.doc"
        target = Path(temp_dir) / "source.docx"
        source.write_bytes(data)
        if _convert_with_soffice(source, target) and target.stat().st_size > 0:
            return target.read_bytes()
        for prog_id in ("Word.Application", "KWPS.Application"):
            if target.exists():
                target.unlink()
            if _convert_with_office_com(source, target, prog_id) and target.stat().st_size > 0:
                return target.read_bytes()
    return None


def extract_library_file(
    filename: str,
    data: bytes,
    *,
    resource_dir: Path,
) -> dict[str, Any]:
    if len(data) > MAX_LIBRARY_BYTES:
        raise file_too_large(len(data), MAX_LIBRARY_BYTES)
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix in IMAGE_FORMATS:
        try:
            image = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception as exc:
            raise unreadable_image(filename) from exc
        image_name = "page-0001.png"
        image.save(resource_dir / image_name, format="PNG")
        return {
            "format": suffix,
            "page_count": 1,
            "blocks": [],
            "page_images": [image_name],
            "warnings": ["图片资料保留原始页面；文字识别需在模型设置中配置视觉模型"],
        }
    if suffix in TEXT_FORMATS:
        raw = _decode_text_document(data)
        if suffix in {"html", "htm"}:
            parser = _HTMLTextParser()
            parser.feed(raw)
            text = parser.text()
        else:
            text = raw.strip()
        if not text:
            raise empty_document(filename)
        blocks = [
            {"page": None, "index": index, "kind": kind, "text": block}
            for index, (kind, block) in enumerate(_plain_text_blocks(text, suffix))
        ]
        if not blocks:
            raise empty_document(filename)
        return {
            "format": suffix,
            "page_count": None,
            "blocks": blocks,
            "page_images": [],
            "warnings": [],
        }

    if suffix not in {"pdf", "docx", "doc"}:
        raise unsupported_format(filename)

    if suffix in {"docx", "doc"}:
        # DOCX/DOC 按段落抽，才能保留格式，并把插图放回原来的位置
        docx_bytes = data
        if suffix == "doc":
            converted = _convert_doc_to_docx(data)
            if not converted:
                raise parse_failed(
                    filename,
                    "这台机器没有可用的 Word / WPS / LibreOffice，无法读取旧版 .doc；"
                    "请用 Word 或 WPS 另存为 .docx 再导入",
                )
            docx_bytes = converted
        rich = _docx_rich_blocks(docx_bytes, resource_dir)
        if not rich:
            raise empty_document(filename)
        blocks = [
            {"page": None, "index": index, **block}
            for index, block in enumerate(rich)
        ]
        page_images: list[str] = []
        warnings: list[str] = []
        page_count = None
        try:
            pdf_bytes = document_to_pdf("source.docx" if suffix == "doc" else filename, docx_bytes)
            rendered = render_pdf_pages(pdf_bytes, dpi=120, max_pages=300)
            for page_number, image_bytes in rendered:
                image_name = f"page-{page_number:04d}.png"
                (resource_dir / image_name).write_bytes(image_bytes)
                page_images.append(image_name)
            page_count = len(page_images) or None
        except Exception as exc:
            warnings.append(f"原始页面预览不可用，已保留文字版：{exc}")
        return {
            "format": suffix,
            "page_count": page_count,
            "blocks": blocks,
            "page_images": page_images,
            "warnings": warnings,
        }

    try:
        extracted = extract_document(filename, data, media_dir=resource_dir)
    except LibraryError:
        raise
    except Exception as exc:
        raise parse_failed(filename, str(exc)) from exc
    blocks = []
    for block in extracted.blocks:
        text = _strip_placeholders(block.text)
        if not text:
            continue
        blocks.append(
            {
                "page": block.page,
                "index": block.index,
                "text": text,
            }
        )
    if not blocks:
        raise empty_document(filename)
    page_images: list[str] = []
    warnings: list[str] = []
    try:
        pdf_bytes = data if suffix == "pdf" else document_to_pdf(filename, data)
        rendered = render_pdf_pages(pdf_bytes, dpi=120, max_pages=300)
        for page_number, image_bytes in rendered:
            image_name = f"page-{page_number:04d}.png"
            (resource_dir / image_name).write_bytes(image_bytes)
            page_images.append(image_name)
    except Exception as exc:
        warnings.append(f"原始页面预览不可用，已保留文字版：{exc}")
    if suffix == "pdf" and page_images:
        # 扫描版 PDF 的 pypdf 文本通常为空。只用本地 OCR 补文字，
        # 不把 PDF 二进制或编码字符串发给模型。
        text_by_page: dict[int, int] = {}
        for block in blocks:
            page_number = block.get("page")
            if isinstance(page_number, int):
                text_by_page[page_number] = text_by_page.get(page_number, 0) + len(
                    str(block.get("text") or "")
                )
        try:
            from app.literature.documents import _ocr_page_image

            next_index = len(blocks)
            for page_number, image_name in enumerate(page_images, start=1):
                if text_by_page.get(page_number, 0) >= 40:
                    continue
                image_bytes = (resource_dir / image_name).read_bytes()
                ocr = _ocr_page_image(image_bytes)
                ocr_text = str((ocr or {}).get("text") or "").strip()
                if not ocr_text:
                    continue
                for line in ocr_text.splitlines():
                    value = line.strip()
                    if not value:
                        continue
                    blocks.append(
                        {
                            "page": page_number,
                            "index": next_index,
                            "kind": "paragraph",
                            "text": value,
                        }
                    )
                    next_index += 1
            blocks.sort(
                key=lambda item: (
                    item.get("page") or 0,
                    item.get("index") or 0,
                )
            )
            for index, block in enumerate(blocks):
                block["index"] = index
        except Exception as exc:
            warnings.append(f"扫描页本地 OCR 不可用：{exc}")
    return {
        "format": suffix,
        "page_count": extracted.page_count or len(page_images) or None,
        "blocks": blocks,
        "page_images": page_images,
        "warnings": warnings,
    }
