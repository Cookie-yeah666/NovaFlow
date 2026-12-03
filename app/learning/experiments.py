"""Student experiment data helpers.

The module deliberately keeps analysis deterministic. AI may help read a report
template or draft prose, but numerical calculations are performed locally and
return their formulas so a student can check them.
"""

from __future__ import annotations

import csv
import io
import math
import re
from pathlib import Path
from statistics import mean, median, stdev
from typing import Any


SUPPORTED_TABLE_SUFFIXES = {".csv", ".tsv", ".xlsx"}
SUPPORTED_DOCUMENT_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}
SUPPORTED_REPORT_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _numeric(value: Any) -> float | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _column_profile(values: list[float]) -> dict[str, float | int]:
    return {
        "count": len(values),
        "mean": round(mean(values), 6),
        "median": round(median(values), 6),
        "min": round(min(values), 6),
        "max": round(max(values), 6),
        "std": round(stdev(values), 6) if len(values) >= 2 else 0.0,
    }


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    size = min(len(xs), len(ys))
    if size < 2:
        return None
    xs = xs[:size]
    ys = ys[:size]
    mx, my = mean(xs), mean(ys)
    numerator = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    denominator = math.sqrt(
        sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)
    )
    return numerator / denominator if denominator else None


def build_table_dataset(
    columns: list[str],
    rows: list[dict[str, Any]],
    *,
    filename: str,
    sheet_name: str = "",
) -> dict[str, Any]:
    clean_columns = [str(column).strip() for column in columns if str(column).strip()]
    if not clean_columns or not rows:
        raise ValueError("没有读取到有效表格数据")
    numeric_values: dict[str, list[float]] = {}
    for column in clean_columns:
        values = [number for row in rows if (number := _numeric(row.get(column))) is not None]
        if values:
            numeric_values[column] = values
    profiles = {
        column: _column_profile(values)
        for column, values in numeric_values.items()
    }
    numeric_names = list(numeric_values)
    correlation: dict[str, Any] = {"columns": [], "value": None}
    if len(numeric_names) >= 2:
        x_name, y_name = numeric_names[:2]
        paired = [
            (x, y)
            for row in rows
            if (x := _numeric(row.get(x_name))) is not None
            and (y := _numeric(row.get(y_name))) is not None
        ]
        value = _pearson([item[0] for item in paired], [item[1] for item in paired])
        correlation = {
            "columns": [x_name, y_name],
            "value": round(value, 4) if value is not None else None,
            "pairwise_rows": len(paired),
        }
    duplicates = len(rows) - len(
        {tuple(str(row.get(column, "")).strip() for column in clean_columns) for row in rows}
    )
    missing = sum(
        1
        for row in rows
        for column in clean_columns
        if not str(row.get(column, "")).strip()
    )
    suggested_charts = []
    if len(numeric_names) >= 2:
        suggested_charts.extend(["scatter", "line"])
    if numeric_names:
        suggested_charts.extend(["bar", "pie"])
    return {
        "filename": filename,
        "sheet_name": sheet_name,
        "row_count": len(rows),
        "column_count": len(clean_columns),
        "columns": clean_columns,
        "rows": rows[:5000],
        "truncated": len(rows) > 5000,
        "numeric_columns": profiles,
        "correlation": correlation,
        "quality": {
            "missing_cells": missing,
            "duplicate_rows": duplicates,
            "score": max(0, 100 - missing * 3 - duplicates * 4),
        },
        "suggested_charts": list(dict.fromkeys(suggested_charts)),
    }


def parse_table_text(
    text: str,
    *,
    filename: str = "experiment.csv",
    separator: str | None = None,
) -> dict[str, Any]:
    content = text.lstrip("\ufeff").strip()
    if not content:
        raise ValueError("表格内容不能为空")
    dialect: type[csv.Dialect] | csv.Dialect = csv.excel_tab if separator == "\t" else csv.excel
    try:
        rows = list(csv.DictReader(io.StringIO(content), dialect=dialect))
    except csv.Error as exc:
        raise ValueError(f"CSV 格式无法读取：{exc}") from exc
    if not rows:
        raise ValueError("表格中没有数据行")
    columns = list(rows[0].keys())
    return build_table_dataset(columns, rows, filename=filename)


def _quantile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("没有可用于分位数计算的数据")
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def process_experiment_table(
    csv_text: str,
    *,
    protocol: dict[str, Any],
    filename: str = "实验数据处理.csv",
) -> dict[str, Any]:
    """按用户确认的口径处理表格，不自动替用户决定缺失值或异常值规则。"""
    content = csv_text.lstrip("\ufeff").strip()
    if not content:
        raise ValueError("表格内容不能为空")
    reader = csv.DictReader(io.StringIO(content))
    rows = [dict(row) for row in reader]
    columns = list(reader.fieldnames or [])
    if not columns or not rows:
        raise ValueError("表格中没有数据行")

    duplicate_strategy = str(protocol.get("duplicate_strategy") or "")
    missing_strategy = str(protocol.get("missing_strategy") or "")
    outlier_strategy = str(protocol.get("outlier_strategy") or "")
    normalization = str(protocol.get("normalization") or "none")
    if duplicate_strategy not in {"keep_first", "stop"}:
        raise ValueError("请先确认重复行的处理方式")
    if missing_strategy not in {"stop", "drop_rows", "mean", "median"}:
        raise ValueError("请先确认缺失值的处理方式")
    if outlier_strategy not in {"none", "flag_iqr", "remove_iqr_rows"}:
        raise ValueError("请先确认异常值的处理方式")
    if normalization not in {"none", "minmax"}:
        raise ValueError("请先确认是否进行归一化")

    transform_log: list[dict[str, Any]] = []
    raw_count = len(rows)

    if duplicate_strategy == "stop":
        signatures = {
            tuple(str(row.get(column, "")).strip() for column in columns)
            for row in rows
        }
        duplicate_count = raw_count - len(signatures)
        if duplicate_count:
            raise ValueError(f"检测到 {duplicate_count} 行重复数据，请确认后再处理")
    else:
        seen: set[tuple[str, ...]] = set()
        unique_rows = []
        for row in rows:
            signature = tuple(str(row.get(column, "")).strip() for column in columns)
            if signature in seen:
                continue
            seen.add(signature)
            unique_rows.append(row)
        removed = raw_count - len(unique_rows)
        rows = unique_rows
        transform_log.append(
            {"operation": "remove_duplicates", "rows_removed": removed}
        )

    numeric_columns = {
        column
        for column in columns
        if any(_numeric(row.get(column)) is not None for row in rows)
    }
    missing_count = sum(
        1
        for row in rows
        for column in columns
        if not str(row.get(column, "")).strip()
    )
    if missing_strategy == "stop" and missing_count:
        raise ValueError(f"检测到 {missing_count} 个缺失单元格，请确认后再处理")
    if missing_strategy == "drop_rows" and missing_count:
        before = len(rows)
        rows = [
            row
            for row in rows
            if all(str(row.get(column, "")).strip() for column in columns)
        ]
        transform_log.append(
            {
                "operation": "drop_missing_rows",
                "rows_removed": before - len(rows),
            }
        )
    elif missing_strategy in {"mean", "median"} and missing_count:
        filled = 0
        for column in numeric_columns:
            values = [
                number
                for row in rows
                if (number := _numeric(row.get(column))) is not None
            ]
            if not values:
                continue
            replacement = mean(values) if missing_strategy == "mean" else median(values)
            for row in rows:
                if not str(row.get(column, "")).strip():
                    row[column] = replacement
                    filled += 1
        transform_log.append(
            {
                "operation": f"fill_missing_{missing_strategy}",
                "cells_filled": filled,
            }
        )

    if outlier_strategy in {"flag_iqr", "remove_iqr_rows"} and rows:
        flagged_ids: set[int] = set()
        limits: dict[str, tuple[float, float]] = {}
        for column in numeric_columns:
            values = [
                value
                for row in rows
                if (value := _numeric(row.get(column))) is not None
            ]
            if len(values) < 4:
                continue
            q1 = _quantile(values, 0.25)
            q3 = _quantile(values, 0.75)
            iqr = q3 - q1
            lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            limits[column] = (lower, upper)
            for index, row in enumerate(rows):
                value = _numeric(row.get(column))
                if value is not None and (value < lower or value > upper):
                    flagged_ids.add(index)
        if outlier_strategy == "flag_iqr":
            flag_column = "离群点_IQR"
            while flag_column in columns:
                flag_column += "_"
            columns.append(flag_column)
            for index, row in enumerate(rows):
                row[flag_column] = "是" if index in flagged_ids else "否"
            transform_log.append(
                {
                    "operation": "flag_outliers_iqr",
                    "rows_flagged": len(flagged_ids),
                    "limits": limits,
                }
            )
        elif flagged_ids:
            rows = [
                row
                for index, row in enumerate(rows)
                if index not in flagged_ids
            ]
            transform_log.append(
                {
                    "operation": "remove_outlier_rows_iqr",
                    "rows_removed": len(flagged_ids),
                    "limits": limits,
                }
            )

    if normalization == "minmax" and rows:
        normalized = {}
        for column in numeric_columns:
            values = [
                value
                for row in rows
                if (value := _numeric(row.get(column))) is not None
            ]
            if not values:
                continue
            minimum, maximum = min(values), max(values)
            if maximum == minimum:
                continue
            for row in rows:
                value = _numeric(row.get(column))
                if value is not None:
                    row[column] = round((value - minimum) / (maximum - minimum), 8)
            normalized[column] = {"min": minimum, "max": maximum}
        transform_log.append(
            {"operation": "normalize_minmax", "columns": normalized}
        )

    dataset = build_table_dataset(
        columns,
        rows,
        filename=filename,
    )
    return {
        "dataset": dataset,
        "protocol": protocol,
        "transform_log": transform_log,
        "version": str(protocol.get("version") or ""),
    }


def _rows_from_xlsx(data: bytes) -> tuple[list[str], list[dict[str, Any]], str]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheet = workbook.active
    values = list(sheet.iter_rows(values_only=True))
    if not values:
        raise ValueError("Excel 文件是空的")
    headers = [str(value or "").strip() for value in values[0]]
    headers = [header or f"列 {index + 1}" for index, header in enumerate(headers)]
    rows = []
    for values_row in values[1:]:
        if not any(value not in (None, "") for value in values_row):
            continue
        rows.append(
            {
                header: values_row[index] if index < len(values_row) else ""
                for index, header in enumerate(headers)
            }
        )
    return headers, rows, sheet.title


def analyze_experiment_file(filename: str, data: bytes) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    if not data:
        raise ValueError("文件为空")
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("文件不能超过 20MB")
    if suffix in {".csv", ".tsv"}:
        text = data.decode("utf-8-sig", errors="replace")
        dataset = parse_table_text(
            text,
            filename=filename,
            separator="\t" if suffix == ".tsv" else None,
        )
        return {"kind": "table", "dataset": dataset, "extracted_text": text}
    if suffix == ".xlsx":
        columns, rows, sheet_name = _rows_from_xlsx(data)
        dataset = build_table_dataset(
            columns,
            rows,
            filename=filename,
            sheet_name=sheet_name,
        )
        return {"kind": "table", "dataset": dataset, "extracted_text": ""}
    if suffix == ".docx":
        from docx import Document

        document = Document(io.BytesIO(data))
        lines = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        table_candidates: list[dict[str, Any]] = []
        for table in document.tables:
            values = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if len(values) < 2 or not values[0]:
                continue
            headers = values[0]
            rows = [
                {
                    headers[index]: row[index] if index < len(row) else ""
                    for index in range(len(headers))
                }
                for row in values[1:]
            ]
            if rows:
                table_candidates.append(
                    build_table_dataset(headers, rows, filename=filename)
                )
        return {
            "kind": "document",
            "extracted_text": "\n".join(lines),
            "tables": table_candidates,
        }
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        if not text:
            raise ValueError("PDF 中没有可提取的文字；扫描件请先配置视觉模型")
        return {"kind": "document", "extracted_text": text, "page_count": len(reader.pages)}
    if suffix in {".txt", ".md"}:
        text = data.decode("utf-8-sig", errors="replace")
        lines = [line for line in text.splitlines() if line.strip()]
        if lines and ("," in lines[0] or "\t" in lines[0]):
            try:
                return {
                    "kind": "table",
                    "dataset": parse_table_text(
                        text,
                        filename=filename,
                        separator="\t" if "\t" in lines[0] else None,
                    ),
                    "extracted_text": text,
                }
            except ValueError:
                pass
        return {"kind": "document", "extracted_text": text}
    if suffix in SUPPORTED_REPORT_IMAGE_SUFFIXES:
        return {"kind": "image", "extracted_text": ""}
    raise ValueError("支持 CSV、TSV、XLSX、PDF、DOCX、TXT、MD 和实验截图")


def uncertainty_summary(
    values: list[float],
    *,
    instrument_error: float = 0.0,
    distribution: str = "rectangular",
    coverage_factor: float = 2.0,
) -> dict[str, Any]:
    cleaned = [float(value) for value in values if math.isfinite(float(value))]
    if not cleaned:
        raise ValueError("至少需要一个有效测量值")
    average = mean(cleaned)
    standard_deviation = stdev(cleaned) if len(cleaned) >= 2 else 0.0
    type_a = standard_deviation / math.sqrt(len(cleaned)) if cleaned else 0.0
    error = max(0.0, float(instrument_error or 0.0))
    if distribution == "normal":
        divisor = max(1.0, float(coverage_factor or 2.0))
    else:
        divisor = math.sqrt(3.0)
    type_b = error / divisor
    combined = math.sqrt(type_a**2 + type_b**2)
    return {
        "count": len(cleaned),
        "mean": average,
        "sample_std": standard_deviation,
        "type_a": type_a,
        "type_b": type_b,
        "combined": combined,
        "relative_uncertainty": combined / abs(average) if average else None,
        "formula": {
            "type_a": "s / sqrt(n)",
            "type_b": "Δ / sqrt(3)" if distribution != "normal" else "Δ / k",
            "combined": "sqrt(uA^2 + uB^2)",
        },
        "distribution": "normal" if distribution == "normal" else "rectangular",
    }


def linear_fit(xs: list[float], ys: list[float]) -> dict[str, Any]:
    size = min(len(xs), len(ys))
    if size < 2:
        raise ValueError("线性拟合至少需要两组数据")
    xs, ys = xs[:size], ys[:size]
    mx, my = mean(xs), mean(ys)
    denominator = sum((x - mx) ** 2 for x in xs)
    if not denominator:
        raise ValueError("X 值不能全部相同")
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denominator
    intercept = my - slope * mx
    predictions = [slope * x + intercept for x in xs]
    ss_res = sum((y - predicted) ** 2 for y, predicted in zip(ys, predictions))
    ss_total = sum((y - my) ** 2 for y in ys)
    r_squared = 1 - ss_res / ss_total if ss_total else 1.0
    return {
        "count": size,
        "slope": slope,
        "intercept": intercept,
        "equation": f"y = {slope:.6g}x + {intercept:.6g}",
        "r_squared": r_squared,
        "points": [{"x": x, "y": y, "fitted": predicted} for x, y, predicted in zip(xs, ys, predictions)],
    }


def _markdown_lines(markdown: str) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if not line:
            items.append(("blank", ""))
        elif line.startswith("### "):
            items.append(("heading3", line[4:]))
        elif line.startswith("## "):
            items.append(("heading2", line[3:]))
        elif line.startswith("# "):
            items.append(("heading1", line[2:]))
        elif re.match(r"^[-*] ", line):
            items.append(("bullet", line[2:]))
        else:
            items.append(("paragraph", re.sub(r"[*_`]", "", line)))
    return items


def markdown_to_docx(markdown: str, title: str = "实验报告") -> bytes:
    from docx import Document

    document = Document()
    document.add_heading(title, level=0)
    for kind, value in _markdown_lines(markdown):
        if kind == "blank":
            continue
        if kind.startswith("heading"):
            document.add_heading(value, level=int(kind[-1]))
        elif kind == "bullet":
            document.add_paragraph(value, style="List Bullet")
        else:
            document.add_paragraph(value)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def markdown_to_pdf(markdown: str, title: str = "实验报告") -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    output = io.BytesIO()
    styles = getSampleStyleSheet()
    font_name = "STSong-Light"
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
        for style in styles.byName.values():
            style.fontName = font_name
    except Exception:
        font_name = "Helvetica"
    story = [Paragraph(escape(title), styles["Title"]), Spacer(1, 8 * mm)]
    for kind, value in _markdown_lines(markdown):
        if kind == "blank":
            story.append(Spacer(1, 3 * mm))
        elif kind.startswith("heading"):
            style = styles[f"Heading{min(3, int(kind[-1]))}"]
            story.append(Paragraph(escape(value), style))
        else:
            prefix = "- " if kind == "bullet" else ""
            story.append(Paragraph(prefix + escape(value), styles["BodyText"]))
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    document.build(story)
    return output.getvalue()
