from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.finance.importers import ParsedTransaction


def parse_qif_transactions(content: bytes) -> list[ParsedTransaction]:
    text = content.decode("utf-8-sig", errors="replace")
    records = text.split("^")
    rows: list[ParsedTransaction] = []
    for record in records:
        fields: dict[str, str] = {}
        for line in record.splitlines():
            line = line.strip("\r\n ")
            if not line or line.startswith("!"):
                continue
            code = line[0]
            value = line[1:].strip()
            if code in {"D", "T", "P", "M", "N"}:
                fields[code] = value
        if not fields.get("D") or not fields.get("T"):
            continue
        date_text = fields["D"].split("'")[0]
        occurred_on = None
        for pattern in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
            try:
                occurred_on = datetime.strptime(date_text, pattern).date().isoformat()
                break
            except ValueError:
                continue
        if occurred_on is None:
            continue
        try:
            amount = Decimal(fields["T"].replace(",", ""))
        except InvalidOperation:
            continue
        rows.append(
            ParsedTransaction(
                occurred_on=occurred_on,
                amount_minor=int(amount * 100),
                payee=fields.get("P", "")[:120],
                memo=fields.get("M", "")[:1000],
                external_id=fields.get("N", "")[:120],
            )
        )
    return rows
