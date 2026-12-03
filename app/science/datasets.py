from __future__ import annotations

import io
import math
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable


TABLE_SUFFIXES = {".csv", ".tsv", ".xlsx", ".parquet"}
DOCUMENT_SUFFIXES = {".pdf", ".doc", ".docx", ".txt", ".md"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_SUFFIXES = TABLE_SUFFIXES | DOCUMENT_SUFFIXES | IMAGE_SUFFIXES
DOCUMENT_UNCOMPRESSED_LIMIT = 100 * 1024 * 1024
PDF_PAGE_LIMIT = 500
IMAGE_PIXEL_LIMIT = 50_000_000


def safe_filename(name: str) -> str:
    base = Path(str(name or "")).name
    cleaned = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "_", base).strip(" .")
    return cleaned[:180] or "upload.bin"


def suffix_of(name: str) -> str:
    return Path(name).suffix.lower()


def decode_table_bytes(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def normalize_columns(columns: list[Any]) -> list[str]:
    result: list[str] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(columns):
        name = str(raw if raw is not None else "").strip()
        if name.lower().startswith("unnamed:"):
            name = ""
        if not name:
            name = f"列{index + 1}"
        count = seen.get(name, 0) + 1
        seen[name] = count
        if count > 1:
            name = f"{name}_{count}"
        while name in result:
            count += 1
            name = f"{name}_{count}"
        result.append(name)
    return result


def _validate_shape(
    rows: int,
    columns: int,
    *,
    max_rows: int,
    max_columns: int,
) -> None:
    if rows < 1:
        raise ValueError("表格中没有数据行")
    if columns < 1:
        raise ValueError("表格中没有数据列")
    if rows > max_rows:
        raise ValueError(f"数据行数 {rows} 超过限制 {max_rows}")
    if columns > max_columns:
        raise ValueError(f"数据列数 {columns} 超过限制 {max_columns}")


def validate_zip_archive(
    data: bytes,
    *,
    max_uncompressed_bytes: int = DOCUMENT_UNCOMPRESSED_LIMIT,
    max_entries: int = 10_000,
) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > max_entries:
                raise ValueError("压缩包内部条目过多")
            total = sum(max(0, member.file_size) for member in infos)
            if total > max_uncompressed_bytes:
                raise ValueError(
                    f"压缩包解压后大小 {total / 1024 / 1024:.1f}MB 超过限制"
                )
            for member in infos:
                normalized = Path(member.filename).as_posix()
                if normalized.startswith("../") or "/../" in normalized:
                    raise ValueError("压缩包包含路径穿越条目")
    except zipfile.BadZipFile as exc:
        raise ValueError("文件损坏或压缩格式不正确") from exc


def list_workbook_sheets(data: bytes) -> list[str]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return list(workbook.sheetnames)
    finally:
        workbook.close()


def inspect_xlsx_archive(
    data: bytes,
    *,
    max_uncompressed_bytes: int,
    max_sheets: int,
) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            total = sum(max(0, member.file_size) for member in infos)
            if total > max_uncompressed_bytes:
                raise ValueError(
                    f"Excel 解压后大小 {total / 1024 / 1024:.1f}MB "
                    f"超过限制 {max_uncompressed_bytes / 1024 / 1024:.0f}MB"
                )
            if len(infos) > 10_000:
                raise ValueError("Excel 压缩包包含过多内部条目")
    except zipfile.BadZipFile as exc:
        raise ValueError("Excel 文件损坏或不是有效的 XLSX") from exc
    sheets = list_workbook_sheets(data)
    if not sheets:
        raise ValueError("Excel 中没有工作表")
    if len(sheets) > max_sheets:
        raise ValueError(f"工作表数量 {len(sheets)} 超过限制 {max_sheets}")


def read_frame_bytes(
    data: bytes,
    *,
    filename: str,
    sheet_name: str | None,
    max_rows: int,
    max_columns: int,
    max_uncompressed_bytes: int,
    max_sheets: int,
) -> tuple[Any, dict[str, Any]]:
    import pandas as pd

    suffix = suffix_of(filename)
    if suffix not in TABLE_SUFFIXES:
        raise ValueError("数据文件仅支持 CSV、TSV、XLSX 或 Parquet")
    selected_sheet = ""
    sheets: list[str] = []
    if suffix in {".csv", ".tsv"}:
        separator = "\t" if suffix == ".tsv" else ","
        frame = pd.read_csv(
            io.StringIO(decode_table_bytes(data)),
            sep=separator,
        )
    elif suffix == ".xlsx":
        inspect_xlsx_archive(
            data,
            max_uncompressed_bytes=max_uncompressed_bytes,
            max_sheets=max_sheets,
        )
        sheets = list_workbook_sheets(data)
        selected_sheet = sheet_name or sheets[0]
        if selected_sheet not in sheets:
            raise ValueError(f"工作表不存在：{selected_sheet}")
        frame = pd.read_excel(
            io.BytesIO(data),
            sheet_name=selected_sheet,
            engine="openpyxl",
        )
    else:
        frame = pd.read_parquet(io.BytesIO(data))
    if len(frame.index) == 0:
        raise ValueError("表格中没有数据行")
    if len(frame.columns) == 0:
        raise ValueError("表格中没有数据列")
    _validate_shape(
        len(frame.index),
        len(frame.columns),
        max_rows=max_rows,
        max_columns=max_columns,
    )
    columns = normalize_columns(list(frame.columns))
    if len(set(columns)) != len(columns):
        raise ValueError("列名无法规范为唯一名称")
    frame.columns = columns
    return frame, {
        "format": suffix.lstrip("."),
        "sheet_name": selected_sheet,
        "sheets": sheets,
    }


def read_frame_path(path: str | Path) -> Any:
    import pandas as pd

    file = Path(path)
    if not file.exists():
        raise ValueError("数据版本文件不存在")
    suffix = file.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(file, encoding="utf-8-sig")
    if suffix == ".tsv":
        return pd.read_csv(file, sep="\t", encoding="utf-8-sig")
    if suffix == ".xlsx":
        return pd.read_excel(file, engine="openpyxl")
    if suffix == ".parquet":
        return pd.read_parquet(file)
    raise ValueError(f"不支持的已存数据格式：{suffix}")


def frame_to_csv_bytes(frame: Any) -> bytes:
    return frame.to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def frame_preview(frame: Any, *, page: int, page_size: int) -> dict[str, Any]:
    size = max(1, min(200, int(page_size)))
    page_number = max(1, int(page))
    start = (page_number - 1) * size
    stop = min(len(frame.index), start + size)
    rows = []
    for record in frame.iloc[start:stop].to_dict(orient="records"):
        rows.append(
            {
                str(key): (
                    None
                    if value is None or (isinstance(value, float) and value != value)
                    else str(value)
                    if not isinstance(value, (int, float, bool, str))
                    else value
                )
                for key, value in record.items()
            }
        )
    total_pages = max(1, (len(frame.index) + size - 1) // size)
    return {
        "rows": rows,
        "columns": [str(column) for column in frame.columns],
        "page": page_number,
        "page_size": size,
        "row_count": len(frame.index),
        "column_count": len(frame.columns),
        "total_pages": total_pages,
        "has_next": page_number < total_pages,
        "has_previous": page_number > 1,
    }


def csv_page_preview(
    path: str | Path,
    *,
    page: int,
    page_size: int,
    row_count: int,
) -> dict[str, Any]:
    """Read only one CSV page instead of materializing the entire file."""
    import pandas as pd

    size = max(1, min(200, int(page_size)))
    page_number = max(1, int(page))
    total_pages = max(1, (int(row_count) + size - 1) // size)
    page_number = min(page_number, total_pages)
    start = (page_number - 1) * size
    columns = list(pd.read_csv(path, encoding="utf-8-sig", nrows=0).columns)
    frame = pd.read_csv(
        path,
        encoding="utf-8-sig",
        skiprows=range(0, start + 1),
        header=None,
        names=columns,
        nrows=size,
    )
    preview = frame_preview(frame, page=1, page_size=size)
    preview.update(
        {
            "page": page_number,
            "row_count": int(row_count),
            "total_pages": total_pages,
            "has_next": page_number < total_pages,
            "has_previous": page_number > 1,
            "read_mode": "csv_page",
        }
    )
    return preview


def quality_report_csv_chunked(
    path: str | Path,
    *,
    units: dict[str, str] | None = None,
    chunksize: int = 50_000,
    sample_limit: int = 20_000,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Compute bounded quality evidence from a CSV without full materialization."""
    import numpy as np
    import pandas as pd

    reader = pd.read_csv(
        path,
        encoding="utf-8-sig",
        chunksize=max(1000, min(200_000, int(chunksize))),
    )
    total_rows = 0
    missing: dict[str, int] = {}
    numeric_stats: dict[str, dict[str, float | int]] = {}
    invalid_numeric: dict[str, int] = {}
    value_counts: dict[str, dict[str, int]] = {}
    duplicate_signatures: set[tuple[str, ...]] = set()
    duplicate_rows = 0
    duplicate_tracking_limited = False
    sample_parts: list[Any] = []
    sample_rows = 0
    columns: list[str] = []
    for chunk in reader:
        if not columns:
            columns = [str(column) for column in chunk.columns]
        missing_map = chunk.isna() | chunk.astype(str).apply(
            lambda series: series.str.strip().eq("")
        )
        for column in columns:
            missing[column] = missing.get(column, 0) + int(missing_map[column].sum())
            numeric = pd.to_numeric(chunk[column], errors="coerce")
            original_nonblank = chunk[column].notna() & chunk[column].astype(str).str.strip().ne("")
            invalid_numeric[column] = invalid_numeric.get(column, 0) + int(
                (original_nonblank & numeric.isna()).sum()
            )
            valid = numeric.dropna()
            if len(valid):
                stats = numeric_stats.setdefault(
                    column,
                    {"count": 0, "sum": 0.0, "sum_sq": 0.0, "min": float("inf"), "max": float("-inf")},
                )
                stats["count"] = int(stats["count"]) + len(valid)
                stats["sum"] = float(stats["sum"]) + float(valid.sum())
                stats["sum_sq"] = float(stats["sum_sq"]) + float((valid**2).sum())
                stats["min"] = min(float(stats["min"]), float(valid.min()))
                stats["max"] = max(float(stats["max"]), float(valid.max()))
            elif len(chunk):
                counts = chunk[column].dropna().astype(str).value_counts().head(20)
                bucket = value_counts.setdefault(column, {})
                for label, count in counts.items():
                    bucket[str(label)] = bucket.get(str(label), 0) + int(count)
        if not duplicate_tracking_limited:
            for record in chunk.astype(str).itertuples(index=False, name=None):
                signature = tuple(record)
                if signature in duplicate_signatures:
                    duplicate_rows += 1
                else:
                    duplicate_signatures.add(signature)
                if len(duplicate_signatures) >= 300_000:
                    duplicate_tracking_limited = True
                    break
        if sample_rows < sample_limit:
            remaining = sample_limit - sample_rows
            part = chunk.head(remaining).copy()
            sample_parts.append(part)
            sample_rows += len(part)
        total_rows += len(chunk)
        if progress is not None:
            progress(total_rows, int(total_rows))
    if not columns:
        raise ValueError("CSV 没有可读取的数据")
    sample = pd.concat(sample_parts, ignore_index=True) if sample_parts else pd.DataFrame(columns=columns)
    from app.science.quality import quality_report

    report = quality_report(sample, units or {})
    report.update(
        {
            "row_count": total_rows,
            "column_count": len(columns),
            "missing_cells": sum(missing.values()),
            "duplicate_rows": duplicate_rows,
            "read_mode": "chunked_csv",
            "chunk_size": chunksize,
            "sample_rows": len(sample.index),
            "duplicate_tracking_limited": duplicate_tracking_limited,
        }
    )
    by_name = {column["name"]: column for column in report.get("columns", [])}
    for column in columns:
        item = by_name.setdefault(
            column,
            {
                "name": column,
                "kind": "text",
                "missing": 0,
                "unit": (units or {}).get(column, ""),
            },
        )
        item["missing"] = missing.get(column, 0)
        item["missing_rate"] = (
            round(item["missing"] / total_rows, 6) if total_rows else 0
        )
        item["invalid_numeric"] = invalid_numeric.get(column, 0)
        stats = numeric_stats.get(column)
        if stats and int(stats["count"]):
            count = int(stats["count"])
            mean_value = float(stats["sum"]) / count
            variance = max(
                0.0,
                (float(stats["sum_sq"]) - float(stats["sum"]) ** 2 / count)
                / max(1, count - 1),
            )
            item["kind"] = "numeric"
            item["summary"] = {
                "count": count,
                "mean": round(mean_value, 8),
                "std": round(math.sqrt(variance), 8),
                "standard_error": round(
                    math.sqrt(variance) / math.sqrt(count), 8
                ),
                "min": round(float(stats["min"]), 8),
                "max": round(float(stats["max"]), 8),
            }
        elif value_counts.get(column):
            item["frequencies"] = [
                {"value": label, "count": count}
                for label, count in sorted(
                    value_counts[column].items(),
                    key=lambda pair: pair[1],
                    reverse=True,
                )[:20]
            ]
    report["columns"] = list(by_name.values())
    report.setdefault("issues", []).append(
        {
            "severity": "notice",
            "column": "",
            "type": "large_file_sampling",
            "message": (
                f"大文件采用分块聚合，异常值和相关性来自前 {len(sample.index)} 行样本；"
                "精确分位数或时间序列诊断需降采样确认"
            ),
        }
    )
    return report


def extract_document_text(data: bytes, suffix: str) -> tuple[str, dict[str, Any]]:
    if suffix in {".txt", ".md"}:
        text = decode_table_bytes(data)
        return text[:500_000], {"characters": len(text)}
    if suffix == ".docx":
        validate_zip_archive(data)
        from docx import Document

        document = Document(io.BytesIO(data))
        paragraphs = [
            paragraph.text.strip()
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]
        text = "\n".join(paragraphs)
        segments = []
        buffer = ""
        for index, paragraph in enumerate(paragraphs):
            if len(buffer) + len(paragraph) > 1200 and buffer:
                segments.append({"locator": f"paragraph:{max(1, index - 1)}", "text": buffer})
                buffer = ""
            buffer = f"{buffer}\n{paragraph}".strip()
        if buffer:
            segments.append({"locator": f"paragraph:{max(1, len(paragraphs) - 1)}", "text": buffer})
        return text[:500_000], {
            "characters": len(text),
            "paragraphs": len(document.paragraphs),
            "tables": len(document.tables),
            "segments": segments[:500],
        }
    if suffix == ".doc":
        from app.library.extractor import extract_document

        try:
            with tempfile.TemporaryDirectory(prefix="studyforge-doc-") as directory:
                extracted = extract_document(
                    "textbook.doc",
                    data,
                    media_dir=Path(directory),
                )
        except Exception as exc:  # noqa: BLE001
            raise ValueError(str(exc)) from exc
        text = "\n".join(
            str(block.text).strip()
            for block in extracted.blocks
            if str(block.text).strip()
        )
        segments = []
        for index, block in enumerate(extracted.blocks, start=1):
            block_text = str(block.text).strip()
            if block_text:
                locator = (
                    f"page:{block.page}"
                    if getattr(block, "page", None)
                    else f"paragraph:{index}"
                )
                segments.append({"locator": locator, "text": block_text[:4000]})
        return text[:500_000], {
            "characters": len(text),
            "pages": extracted.page_count,
            "segments": segments[:500],
            "converted_format": "docx",
        }
    if suffix == ".pdf":
        if not data.lstrip().startswith(b"%PDF-"):
            raise ValueError("文件扩展名为 PDF，但内容不是有效 PDF")
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("暂不支持加密 PDF")
        if len(reader.pages) > PDF_PAGE_LIMIT:
            raise ValueError(f"PDF 页数超过限制 {PDF_PAGE_LIMIT}")
        page_texts = [
            page.extract_text() or ""
            for page in reader.pages
        ]
        text = "\n".join(page_texts).strip()
        return text[:500_000], {
            "characters": len(text),
            "pages": len(reader.pages),
            "searchable": bool(text),
            "segments": [
                {"locator": f"page:{index + 1}", "text": page_text}
                for index, page_text in enumerate(page_texts)
                if page_text.strip()
            ][:500],
        }
    if suffix in IMAGE_SUFFIXES:
        from PIL import Image

        try:
            image = Image.open(io.BytesIO(data))
            width, height = image.size
            image.verify()
        except Exception as exc:  # noqa: BLE001
            raise ValueError("图片损坏或格式与扩展名不符") from exc
        if width * height > IMAGE_PIXEL_LIMIT:
            raise ValueError("图片像素数量超过安全限制")
        return "", {
            "image": True,
            "ocr_pending": True,
            "width": width,
            "height": height,
        }
    raise ValueError("资料仅支持 PDF、DOCX、TXT、Markdown 和常见图片")
