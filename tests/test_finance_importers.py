from __future__ import annotations

from app.finance.importers.csv_import import CsvMapping, parse_csv_transactions
from app.finance.importers.ofx_import import parse_ofx_transactions
from app.finance.importers.qif_import import parse_qif_transactions


def test_csv_import_handles_chinese_headers_and_negative_expense() -> None:
    rows = parse_csv_transactions(
        "日期,金额,摘要\n2026-12-05,-28.50,午饭\n".encode(),
        CsvMapping(date="日期", amount="金额", payee="摘要"),
    )

    assert rows[0].occurred_on == "2026-12-05"
    assert rows[0].amount_minor == -2850
    assert rows[0].payee == "午饭"


def test_utf16_bom_is_detected() -> None:
    content = "\ufeff日期,金额\n2026-12-05,12.00\n".encode("utf-16")
    rows = parse_csv_transactions(content, CsvMapping(date="日期", amount="金额"))
    assert len(rows) == 1
    assert rows[0].amount_minor == 1200


def test_csv_import_skips_blank_and_invalid_rows_with_count() -> None:
    rows = parse_csv_transactions(
        "日期,金额\n2026-12-05,\n,\n".encode(),
        CsvMapping(date="日期", amount="金额"),
    )
    assert rows == []


def test_ofx_import_extracts_fitid_amount_and_date() -> None:
    content = b"""
    <OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>
    <STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261205120000</DTPOSTED>
    <TRNAMT>-28.50</TRNAMT><FITID>fit-1</FITID><NAME>FACILITY</NAME>
    <MEMO>lunch</MEMO></STMTTRN>
    </BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>
    """
    rows = parse_ofx_transactions(content)
    assert rows[0].occurred_on == "2026-12-05"
    assert rows[0].amount_minor == -2850
    assert rows[0].external_id == "fit-1"


def test_qif_import_extracts_quicken_date_amount_and_payee() -> None:
    content = b"""
    !Type:Bank
    D12/05/2026
    T-28.50
    PFACILITY
    Mlunch
    ^
    """
    rows = parse_qif_transactions(content)
    assert [(row.occurred_on, row.amount_minor, row.payee) for row in rows] == [
        ("2026-12-05", -2850, "FACILITY")
    ]
