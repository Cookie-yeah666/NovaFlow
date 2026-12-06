from __future__ import annotations

import re
from datetime import datetime

from app.finance.importers import ParsedTransaction


def _tag(block: str, name: str) -> str:
    match = re.search(rf"<{name}>\s*([^<\r\n]+)", block, flags=re.IGNORECASE)
    return match.group(1).strip() if match else ""


def parse_ofx_transactions(content: bytes) -> list[ParsedTransaction]:
    text = content.decode("utf-8-sig", errors="replace")
    blocks = re.findall(
        r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    rows: list[ParsedTransaction] = []
    for block in blocks:
        raw_date = _tag(block, "DTPOSTED").replace("-", "")[:8]
        try:
            occurred_on = datetime.strptime(raw_date, "%Y%m%d").date().isoformat()
            amount = float(_tag(block, "TRNAMT").replace(",", ""))
        except (ValueError, TypeError):
            continue
        rows.append(
            ParsedTransaction(
                occurred_on=occurred_on,
                amount_minor=int(round(amount * 100)),
                payee=_tag(block, "NAME")[:120],
                memo=_tag(block, "MEMO")[:1000],
                external_id=_tag(block, "FITID")[:120],
            )
        )
    return rows
