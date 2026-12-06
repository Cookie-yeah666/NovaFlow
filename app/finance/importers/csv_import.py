from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from app.finance.importers import ParsedTransaction
from app.finance.models import FinanceError


@dataclass(frozen=True)
class CsvMapping:
    date: str
    amount: str
    payee: str = ""
    memo: str = ""
    external_id: str = ""


def _decode(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16").lstrip("\ufeff")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding).lstrip("\ufeff")
        except UnicodeDecodeError:
            continue
    raise FinanceError("无法识别 CSV 文件编码", code="invalid_import_encoding", status_code=422)


def _parse_date(value: str) -> str | None:
    text = value.strip()
    for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            from datetime import datetime

            return datetime.strptime(text[:10] if "%Y%m%d" not in pattern else text[:8], pattern).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_amount_minor(value: str) -> int | None:
    text = value.strip().replace(",", "").replace("¥", "").replace("￥", "")
    text = re.sub(r"^[A-Z]{3}\s*", "", text)
    if not text:
        return None
    try:
        decimal_value = Decimal(text)
    except InvalidOperation:
        return None
    if not decimal_value.is_finite():
        return None
    scaled = decimal_value * 100
    if scaled != scaled.to_integral_value():
        return None
    return int(scaled)


def parse_csv_transactions(
    content: bytes,
    mapping: CsvMapping,
) -> list[ParsedTransaction]:
    text = _decode(content)
    if not text.strip():
        return []
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        return []
    original_headers = {str(value).strip(): value for value in reader.fieldnames}
    required = [mapping.date, mapping.amount]
    for header in required:
        if header not in original_headers:
            raise FinanceError(
                f"CSV 缺少字段: {header}",
                code="import_field_missing",
                status_code=422,
            )
    rows: list[ParsedTransaction] = []
    for raw in reader:
        normalized = {
            str(key).strip(): (value or "").strip()
            for key, value in raw.items()
            if key is not None
        }
        occurred_on = _parse_date(normalized.get(mapping.date, ""))
        amount_minor = _parse_amount_minor(normalized.get(mapping.amount, ""))
        if occurred_on is None or amount_minor is None or amount_minor == 0:
            continue
        rows.append(
            ParsedTransaction(
                occurred_on=occurred_on,
                amount_minor=amount_minor,
                payee=normalized.get(mapping.payee, "")[:120] if mapping.payee else "",
                memo=normalized.get(mapping.memo, "")[:1000] if mapping.memo else "",
                external_id=(
                    normalized.get(mapping.external_id, "")[:120]
                    if mapping.external_id
                    else ""
                ),
            )
        )
        if len(rows) >= 200_000:
            raise FinanceError(
                "单次最多导入 200000 条交易",
                code="import_too_large",
                status_code=413,
            )
    return rows
