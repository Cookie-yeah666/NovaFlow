"""错题/题库导出：PDF 与 DOCX。

导出只依赖已冻结的题目字典，不反向依赖路由或前端。
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from app.exambank.errors import ExamBankError
from app.exambank.pdf_math import to_reportlab
from app.exambank.render import question_figure_paths, question_original_paths


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _options(question: dict[str, Any]) -> list[str]:
    options = question.get("options") or []
    if isinstance(options, list):
        return [_clean(item) for item in options if _clean(item)]
    return []


def _option_text(option: str) -> str:
    # 导入时选项常带“A.”前缀；导出统一重新编号，避免 A. A. 成立。
    return re.sub(r"^\s*[A-Za-z][\.、)．]\s*", "", option).strip()


def _source_line(question: dict[str, Any]) -> str:
    source = _clean(question.get("source"))
    number = _clean(question.get("source_question_no"))
    page = _clean(question.get("source_page"))
    if not (source or number or page):
        return ""
    bits = []
    if source:
        bits.append(source)
    if number:
        bits.append(number)
    if page:
        bits.append(f"第{page}页")
    return " · ".join(bits)


def _meta_line(question: dict[str, Any]) -> str:
    bits: list[str] = []
    knowledge = question.get("knowledge_points") or []
    if knowledge:
        bits.append("知识点：" + " / ".join(str(item) for item in knowledge))
    error_types = question.get("error_types") or []
    if error_types:
        bits.append("易错点：" + " / ".join(str(item) for item in error_types))
    difficulty = _clean(question.get("difficulty"))
    if difficulty:
        bits.append("难度：" + {"easy": "易", "medium": "中", "hard": "难"}.get(difficulty, difficulty))
    return "　".join(bits)


def _answer_text(question: dict[str, Any]) -> str:
    value = _clean(question.get("reference_answer"))
    return "" if value in {"待确认", "无法确定", "（未填写）"} else value


def _analysis_text(question: dict[str, Any]) -> str:
    return _clean(question.get("analysis"))


def _original_paths(question: dict[str, Any], include_original: bool) -> list[Path]:
    return question_original_paths(question) if include_original else []


def build_docx(
    questions: list[dict[str, Any]],
    title: str = "错题整理",
    *,
    include_answer: bool = True,
    include_analysis: bool = True,
    include_meta: bool = True,
    include_original: bool = False,
    original_position: str = "after",
) -> bytes:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise ExamBankError("缺少 python-docx，无法导出 DOCX") from exc

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.8)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(2.0)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    heading = doc.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run(title)
    run.bold = True
    run.font.size = Pt(18)
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.add_run(f"共 {len(questions)} 题").font.size = Pt(9)

    for index, question in enumerate(questions, start=1):
        original = _original_paths(question, include_original)
        if include_original and original_position == "before":
            for path in original:
                try:
                    doc.add_picture(str(path), width=Cm(13.5))
                except Exception:
                    continue
            if original:
                note = doc.add_paragraph("原题截图（对照）")
                note.runs[0].font.size = Pt(8)
                note.alignment = WD_ALIGN_PARAGRAPH.CENTER
        source_line = _source_line(question)
        if source_line:
            source_para = doc.add_paragraph()
            source_para.paragraph_format.space_before = Pt(8)
            source_para.paragraph_format.space_after = Pt(0)
            source_run = source_para.add_run(source_line)
            source_run.font.size = Pt(8)
        stem = doc.add_paragraph()
        stem.paragraph_format.space_before = Pt(4)
        stem.paragraph_format.space_after = Pt(2)
        stem_run = stem.add_run(f"{index:02d}　{_clean(question.get('question_text'))}")
        stem_run.bold = True
        stem_run.font.size = Pt(11)
        for label, option in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (_option_text(item) for item in _options(question))):
            para = doc.add_paragraph()
            para.paragraph_format.left_indent = Cm(0.6)
            para.paragraph_format.space_after = Pt(1)
            para.add_run(f"{label}. {option}")
        for media_path in question_figure_paths(question):
            try:
                doc.add_picture(str(media_path), width=Cm(13.5))
            except Exception:
                continue
        if include_answer:
            answer = doc.add_paragraph()
            answer.paragraph_format.space_before = Pt(3)
            answer.add_run("答案：").bold = True
            answer.add_run(_answer_text(question))
        analysis = _analysis_text(question)
        if include_analysis and analysis:
            para = doc.add_paragraph()
            para.add_run("解析：").bold = True
            para.add_run(analysis)
        meta = _meta_line(question)
        if include_meta and meta:
            para = doc.add_paragraph()
            para.add_run(meta).font.size = Pt(9)
        if include_original and original_position == "after":
            for path in original:
                try:
                    doc.add_picture(str(path), width=Cm(13.5))
                except Exception:
                    continue
            if original:
                note = doc.add_paragraph("原题截图（对照）")
                note.runs[0].font.size = Pt(8)
                note.alignment = WD_ALIGN_PARAGRAPH.CENTER

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf_fonts() -> tuple[str, str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    try:
        pdfmetrics.registerFont(TTFont("SimSun", "C:/Windows/Fonts/simsun.ttc", subfontIndex=0))
        pdfmetrics.registerFont(TTFont("SimSunB", "C:/Windows/Fonts/simsun.ttc", subfontIndex=1))
        try:
            pdfmetrics.registerFont(TTFont("SegoeUISymbol", "C:/Windows/Fonts/seguisym.ttf"))
            return "SimSun", "SimSunB", "SegoeUISymbol"
        except Exception:
            return "SimSun", "SimSunB", "SimSun"
    except Exception:
        try:
            pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        except Exception:
            pass
        return "STSong-Light", "STSong-Light", "STSong-Light"


def _pdf_styles(font: str, bold_font: str):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.styles import ParagraphStyle

    base = dict(fontName=font, wordWrap="CJK")
    return {
        "title": ParagraphStyle("title", fontSize=19, leading=27, alignment=TA_CENTER, spaceAfter=4, fontName=bold_font, wordWrap="CJK"),
        "sub": ParagraphStyle("sub", fontSize=9, leading=14, alignment=TA_CENTER, spaceAfter=10, textColor=colors.HexColor("#6b7280"), **base),
        "card_title": ParagraphStyle("card_title", fontSize=13, leading=19, fontName=bold_font, wordWrap="CJK", spaceAfter=4),
        "header": ParagraphStyle("header", fontSize=20, leading=22, fontName=bold_font, textColor=colors.white, wordWrap="CJK", spaceAfter=0),
        "header_source": ParagraphStyle("header_source", fontSize=8.2, leading=12, fontName=font, textColor=colors.HexColor("#d1fae5"), wordWrap="CJK"),
        "label": ParagraphStyle("label", fontSize=8.8, leading=13, fontName=bold_font, textColor=colors.HexColor("#0f766e"), wordWrap="CJK", spaceBefore=4),
        "stem": ParagraphStyle("stem", fontSize=10.8, leading=17, spaceBefore=2, spaceAfter=3, **base),
        "option": ParagraphStyle("option", fontSize=10.2, leading=16, leftIndent=16, spaceAfter=1, **base),
        "caption": ParagraphStyle("caption", fontSize=8.5, leading=13, alignment=TA_CENTER, textColor=colors.HexColor("#6b7280"), **base),
        "answer": ParagraphStyle("answer", fontSize=10.2, leading=16, spaceBefore=4, **base),
        "meta": ParagraphStyle("meta", fontSize=8.2, leading=12.5, textColor=colors.HexColor("#5b6572"), **base),
    }


def build_pdf(
    questions: list[dict[str, Any]],
    title: str = "错题整理",
    *,
    include_answer: bool = True,
    include_analysis: bool = True,
    include_meta: bool = True,
    include_original: bool = False,
    original_position: str = "after",
) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib.utils import ImageReader
        from reportlab.platypus import Image as RLImage
        from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise ExamBankError("缺少 reportlab，无法导出 PDF") from exc

    font, bold_font, math_font = _pdf_fonts()
    styles = _pdf_styles(font, bold_font)
    buf = BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor("#7a8492")
        canvas.drawCentredString(A4[0] / 2, 1.0 * cm, f"第 {doc.page} 页")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.7 * cm,
        title=title,
        author="NovaFlow",
    )
    card_width = A4[0] - 3.6 * cm
    story: list[Any] = [
        Paragraph(escape(title), styles["title"]),
        Paragraph(f"共 {len(questions)} 题", styles["sub"]),
    ]

    def image_flowable(path: Path, max_width: float, max_height: float):
        reader = ImageReader(str(path))
        width, height = reader.getSize()
        if not width or not height:
            return None
        scale = min(max_width / width, max_height / height, 1.0)
        return RLImage(str(path), width=width * scale, height=height * scale)

    for index, question in enumerate(questions, start=1):
        rows: list[list[Any]] = []

        def add(flowable: Any) -> None:
            if flowable is not None:
                rows.append([flowable])

        source_line = _source_line(question)
        header_inner = Table(
            [[
                Paragraph(f"{index:02d}", styles["header"]),
                Paragraph(escape(source_line or "来源未记录"), styles["header_source"]),
            ]],
            colWidths=[1.6 * cm, card_width - 2.7 * cm],
        )
        header_inner.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        add(header_inner)
        add(Paragraph("题目", styles["label"]))
        original = _original_paths(question, include_original)
        if original and original_position == "before":
            for path in original:
                try:
                    add(image_flowable(path, 14 * cm, 5.8 * cm))
                except Exception:
                    continue
            if original:
                add(Paragraph("原题截图（对照）", styles["caption"]))
        add(Paragraph(to_reportlab(_clean(question.get("question_text")), math_font), styles["stem"]))
        for label, option in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (_option_text(item) for item in _options(question))):
            add(Paragraph(f"{label}. {to_reportlab(option, math_font)}", styles["option"]))
        for figure in question_figure_paths(question):
            try:
                add(image_flowable(figure, 14 * cm, 6.5 * cm))
                add(Spacer(1, 2))
            except Exception:
                continue
        if include_answer:
            add(Paragraph("答案", styles["label"]))
            add(Paragraph(to_reportlab(_answer_text(question), math_font), styles["answer"]))
        analysis = _analysis_text(question)
        if include_analysis and analysis:
            add(Paragraph("解析", styles["label"]))
            add(Paragraph(to_reportlab(analysis, math_font), styles["answer"]))
        if include_original and original_position == "after" and original:
            add(Spacer(1, 4))
            for path in original:
                try:
                    add(image_flowable(path, 14 * cm, 5.8 * cm))
                except Exception:
                    continue
            add(Paragraph("原题截图（对照）", styles["caption"]))
        meta = _meta_line(question)
        if include_meta and meta:
            add(Paragraph(to_reportlab(meta, math_font), styles["meta"]))
        card = Table(rows, colWidths=[card_width])
        card.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#d7deea")),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#ffffff")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 11),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(KeepTogether(card))
        story.append(Spacer(1, 9))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
