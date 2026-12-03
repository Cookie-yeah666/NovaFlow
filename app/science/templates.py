from __future__ import annotations

import io
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from app.science.datasets import safe_filename, suffix_of
from app.science.service import ScienceService
from app.science.store import ScienceStore, make_id, now_iso


_PLACEHOLDER_RE = re.compile(
    r"\{\{\s*([A-Za-z0-9_\-\u4e00-\u9fff.]+)\s*\}\}"
)
_TEMPLATE_SUFFIXES = {".docx", ".pdf", ".doc"}


def _validate_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            uncompressed = sum(
                max(0, int(info.file_size))
                for info in archive.infolist()
            )
            if uncompressed > 200 * 1024 * 1024:
                raise ValueError("DOCX 解压后内容超过 200 MB 安全上限")
            bad = archive.testzip()
            if bad:
                raise ValueError(f"模板压缩包损坏：{bad}")
            names = set(archive.namelist())
            if "word/document.xml" not in names:
                raise ValueError("DOCX 模板缺少 word/document.xml")
    except zipfile.BadZipFile as exc:
        raise ValueError("DOCX 模板不是有效的 Office 压缩包") from exc


def _add_placeholder_slots(
    slots: list[dict[str, Any]],
    text: str,
    locator: str,
    *,
    current_style: str = "",
) -> None:
    for match in _PLACEHOLDER_RE.finditer(text):
        slots.append(
            {
                "key": match.group(1),
                "kind": "placeholder",
                "locator": locator,
                "current_text": match.group(0),
                "style": current_style,
                "content_type": "markdown",
                "suggested_source": "analysis",
            }
        )


def _docx_recognition(data: bytes) -> dict[str, Any]:
    _validate_zip(data)
    from docx import Document
    from docx.oxml.ns import qn

    document = Document(io.BytesIO(data))
    slots: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    for index, paragraph in enumerate(document.paragraphs, start=1):
        text = paragraph.text.strip()
        if not text:
            continue
        style = paragraph.style.name if paragraph.style else ""
        if style.lower().startswith("heading") or style in {"Title", "Subtitle"}:
            sections.append(
                {
                    "title": text,
                    "level": 1 if style == "Title" else 2,
                    "locator": f"paragraph:{index}",
                    "style": style,
                }
            )
        _add_placeholder_slots(
            slots,
            text,
            f"paragraph:{index}",
            current_style=style,
        )
        underline_text = "".join(
            run.text
            for run in paragraph.runs
            if run.underline and re.fullmatch(r"[\s_＿.。·-]*", run.text or "")
        )
        if underline_text:
            slots.append(
                {
                    "key": f"blank_p{index}",
                    "kind": "underlined_blank",
                    "locator": f"paragraph:{index}",
                    "current_text": underline_text,
                    "style": style,
                    "content_type": "text",
                    "suggested_source": "analysis",
                }
            )
    for table_index, table in enumerate(document.tables, start=1):
        for row_index, row in enumerate(table.rows, start=1):
            for cell_index, cell in enumerate(row.cells, start=1):
                _add_placeholder_slots(
                    slots,
                    cell.text.strip(),
                    f"table:{table_index}:{row_index}:{cell_index}",
                )
    control_index = 0
    for control in document.element.body.iter(qn("w:sdt")):
        text_nodes = control.iter(qn("w:t"))
        text = "".join(node.text or "" for node in text_nodes).strip()
        tag_node = control.find(".//" + qn("w:tag"))
        alias_node = control.find(".//" + qn("w:alias"))
        key = (
            tag_node.get(qn("w:val"))
            if tag_node is not None
            else alias_node.get(qn("w:val"))
            if alias_node is not None
            else ""
        )
        if not key:
            control_index += 1
            key = f"content_control_{control_index}"
        if text or tag_node is not None or alias_node is not None:
            slots.append(
                {
                    "key": key,
                    "kind": "content_control",
                    "locator": f"content-control:{key}",
                    "current_text": text,
                    "style": "",
                    "content_type": "text",
                    "suggested_source": "analysis",
                }
            )
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for slot in slots:
        unique[(slot["key"], slot["locator"])] = slot
    slots = list(unique.values())
    return {
        "format": "docx",
        "fidelity": "exact_docx",
        "sections": sections,
        "slots": slots,
        "tables": len(document.tables),
        "form_fields": [],
        "warnings": [],
        "instructions": (
            "将复制原 DOCX 并仅替换确认的占位符或内容控件。"
            "较长内容按原段落样式自然换行或续页。"
        ),
    }


def _pdf_recognition(data: bytes) -> dict[str, Any]:
    if not data.lstrip().startswith(b"%PDF-"):
        raise ValueError("PDF 模板内容无效")
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("暂不支持加密 PDF 模板")
    fields = reader.get_fields() or {}
    slots = [
        {
            "key": str(name),
            "kind": "pdf_field",
            "locator": f"pdf-field:{name}",
            "current_text": str((field or {}).get("/V") or ""),
            "style": "",
            "content_type": "text",
            "suggested_source": "analysis",
        }
        for name, field in fields.items()
    ]
    headings: list[dict[str, Any]] = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        for line in text.splitlines():
            cleaned = line.strip()
            if cleaned and (
                "原理" in cleaned
                or "实验" in cleaned
                or "结果" in cleaned
                or "Principle" in cleaned
                or "Result" in cleaned
            ):
                headings.append(
                    {
                        "title": cleaned[:160],
                        "level": 2,
                        "locator": f"page:{page_number}",
                        "style": "pdf_text",
                    }
                )
    if fields:
        fidelity = "exact_pdf_form"
        warnings: list[str] = []
        instructions = "按 AcroForm 字段原位填写，保留 PDF 页面几何。"
    else:
        fidelity = "draft_only"
        warnings = [
            "该 PDF 没有可填写表单域，无法保证原位回填。",
            "生成时将创建独立草稿，不会宣称原模板逐像素不变。",
        ]
        instructions = "仅识别标题与文字区，生成独立草稿。"
    return {
        "format": "pdf",
        "fidelity": fidelity,
        "sections": headings,
        "slots": slots,
        "tables": 0,
        "form_fields": sorted(fields),
        "warnings": warnings,
        "instructions": instructions,
    }


class TemplateService:
    def __init__(
        self,
        store: ScienceStore,
        science: ScienceService,
    ) -> None:
        self.store = store
        self.science = science

    def upload(
        self,
        owner_id: str,
        *,
        filename: str,
        data: bytes,
        name: str = "",
    ) -> dict[str, Any]:
        safe_name = safe_filename(filename)
        suffix = suffix_of(safe_name)
        if suffix not in _TEMPLATE_SUFFIXES:
            raise ValueError("模板仅支持 DOCX、DOC 和 PDF")
        if not data:
            raise ValueError("模板文件为空")
        if len(data) > self.science.settings.science_max_upload_bytes:
            raise ValueError("模板文件超过上传上限")
        if suffix == ".docx":
            _validate_zip(data)
        elif suffix == ".pdf" and not data.lstrip().startswith(b"%PDF-"):
            raise ValueError("PDF 模板内容无效")
        template_id = make_id("sci-tpl")
        directory = (
            self.science._owner_root(owner_id)
            / "templates"
            / template_id
        )
        directory.mkdir(parents=True, exist_ok=False)
        target = directory / f"source{suffix}"
        target.write_bytes(data)
        return self.store.create_report_template(
            owner_id,
            {
                "id": template_id,
                "name": name.strip() or safe_name,
                "format": suffix.lstrip("."),
                "original_filename": safe_name,
                "storage_path": str(target),
                "recognized": {},
                "fidelity": "unrecognized",
                "status": "ready",
            },
        )

    def recognize(self, owner_id: str, template_id: str) -> dict[str, Any]:
        template = self.store.get_report_template(template_id, owner_id)
        if template is None:
            raise LookupError("模板不存在")
        path = Path(template["storage_path"])
        if not path.exists():
            raise LookupError("模板原文件不存在")
        data = path.read_bytes()
        if template["format"] == "docx":
            recognized = _docx_recognition(data)
        elif template["format"] == "pdf":
            recognized = _pdf_recognition(data)
        elif template["format"] == "doc":
            from app.library.extractor import _convert_doc_to_docx

            converted = _convert_doc_to_docx(data)
            if not converted:
                raise ValueError(
                    "当前机器无法将 DOC 转成 DOCX；请用 Word/WPS 另存为 DOCX"
                )
            recognized = _docx_recognition(converted)
            recognized["format"] = "doc"
            recognized["fidelity"] = "converted_docx"
            recognized["warnings"].append(
                "DOC 已通过本机转换器转为 DOCX；转换可能造成少量版式差异。"
            )
        else:
            raise ValueError("不支持的模板格式")
        recognized["recognized_at"] = make_id("recognized")
        return self.store.update_report_template(
            template_id,
            owner_id,
            {
                "recognized": recognized,
                "fidelity": recognized["fidelity"],
                "status": "recognized",
                "version": int(template["version"]) + 1,
            },
        ) or template

    def list_templates(
        self,
        owner_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self.store.list_report_templates(
            owner_id,
            limit=limit,
            offset=offset,
        )

    def get(self, owner_id: str, template_id: str) -> dict[str, Any]:
        template = self.store.get_report_template(template_id, owner_id)
        if template is None:
            raise LookupError("模板不存在")
        return template

    def download(self, owner_id: str, template_id: str) -> tuple[Path, str]:
        template = self.get(owner_id, template_id)
        path = Path(template["storage_path"])
        if not path.exists():
            raise LookupError("模板原文件不存在")
        return path, template["original_filename"]

    def submit_public(self, owner_id: str, template_id: str) -> dict[str, Any]:
        template = self.get(owner_id, template_id)
        if not (template.get("recognized") or {}).get("slots"):
            self.recognize(owner_id, template_id)
            template = self.get(owner_id, template_id)
        return self.store.update_template_moderation(
            template_id,
            visibility="public",
            moderation_status="pending",
            reviewed_by="",
            review_note="等待审核",
            reviewed_at=None,
            ai_review={},
        ) or template

    def list_public(
        self,
        *,
        query: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self.store.list_public_report_templates(
            query=query,
            limit=limit,
            offset=offset,
        )

    def public_download(self, template_id: str) -> tuple[Path, str]:
        template = self.store.get_public_report_template(template_id)
        if template is None:
            raise LookupError("公开模板不存在或尚未通过审核")
        path = Path(template["storage_path"])
        if not path.exists():
            raise LookupError("公开模板原文件不存在")
        self.store.increment_template_download(template_id)
        return path, template["original_filename"]

    def moderation_queue(self) -> dict[str, Any]:
        return self.store.list_pending_report_templates()

    def moderation_stats(self) -> dict[str, Any]:
        queue = self.store.list_pending_report_templates()
        counts = queue["status_counts"]
        return {
            "pending": counts.get("pending", 0),
            "approved": counts.get("approved", 0),
            "rejected": counts.get("rejected", 0),
            "private": counts.get("private", 0),
            "total": sum(counts.values()),
            "platforms": ["mobile", "tablet", "desktop"],
        }

    def review(
        self,
        reviewer_id: str,
        template_id: str,
        *,
        approved: bool,
        note: str,
    ) -> dict[str, Any]:
        # Reviewers may not own the submission; look it up without an owner filter.
        with self.store._connect() as db:
            row = db.execute(
                "SELECT * FROM science_report_templates WHERE id = ?",
                (template_id,),
            ).fetchone()
        if row is None:
            raise LookupError("模板不存在")
        status = "approved" if approved else "rejected"
        return self.store.update_template_moderation(
            template_id,
            visibility="public" if approved else "private",
            moderation_status=status,
            reviewed_by=reviewer_id,
            review_note=note,
            reviewed_at=now_iso(),
            ai_review=(
                self.store._public(row, ("ai_review_json",)) or {}
            ).get("ai_review", {}),
        ) or dict(row)

    def ai_precheck(
        self,
        reviewer_id: str,
        template_id: str,
        *,
        use_ai: bool,
    ) -> dict[str, Any]:
        with self.store._connect() as db:
            row = db.execute(
                "SELECT * FROM science_report_templates WHERE id = ?",
                (template_id,),
            ).fetchone()
        if row is None:
            raise LookupError("模板不存在")
        template = self.store._public(
            row,
            ("recognized_json", "ai_review_json"),
        ) or {}
        recognized = template.get("recognized") or {}
        checks = [
            {
                "key": "recognized",
                "status": "pass" if recognized.get("slots") else "warn",
                "message": (
                    f"识别出 {len(recognized.get('slots') or [])} 个可填充槽位"
                    if recognized.get("slots")
                    else "未识别到可填充槽位"
                ),
            },
            {
                "key": "fidelity",
                "status": "pass"
                if recognized.get("fidelity") in {"exact_docx", "exact_pdf_form"}
                else "warn",
                "message": f"保真级别：{fidelity_label(recognized.get('fidelity'))}",
            },
            {
                "key": "size",
                "status": "pass"
                if Path(template["storage_path"]).exists()
                else "risk",
                "message": "原模板文件可用"
                if Path(template["storage_path"]).exists()
                else "原模板文件缺失",
            },
        ]
        mode = "rule_precheck"
        ai_summary = ""
        credentials = (
            self.science.learning_service.credentials(reviewer_id)
            if use_ai and self.science.learning_service is not None
            else None
        )
        if credentials:
            mode = "rules+ai"
            prompt = (
                "你是高校实验报告模板审核助手。只根据结构化元数据给出风险提示，"
                "不得决定最终是否公开。模板名、识别槽位、保真级别如下：\n"
                + json.dumps(
                    {
                        "name": template["name"],
                        "format": template["format"],
                        "recognized": recognized,
                    },
                    ensure_ascii=False,
                )[:12_000]
            )
            try:
                ai_summary = self.science.learning_service._chat(
                    credentials,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=500,
                    timeout_seconds=45,
                ).strip()
            except Exception as exc:  # noqa: BLE001
                ai_summary = f"AI 预审失败，保留规则检查：{exc}"
        result = {
            "mode": mode,
            "checks": checks,
            "summary": ai_summary or "规则预审完成。最终公开决定仍由管理员确认。",
        }
        self.store.update_template_moderation(
            template_id,
            visibility=template["visibility"],
            moderation_status=template["moderation_status"],
            reviewed_by=template.get("reviewed_by") or "",
            review_note=template.get("review_note") or "",
            reviewed_at=template.get("reviewed_at"),
            ai_review=result,
        )
        return result

    def delete(self, owner_id: str, template_id: str) -> dict[str, bool]:
        template = self.get(owner_id, template_id)
        path = Path(template["storage_path"])
        directory = path.parent
        owner_root = self.science._owner_root(owner_id).resolve()
        resolved = directory.resolve()
        if owner_root == resolved or owner_root not in resolved.parents:
            raise ValueError("拒绝删除模板目录之外的路径")
        self.store.delete_report_template(template_id, owner_id)
        if directory.exists():
            shutil.rmtree(directory)
        return {"deleted": True}


def fidelity_label(value: str | None) -> str:
    return {
        "exact_docx": "DOCX 严格保真",
        "exact_pdf_form": "PDF 表单保真",
        "converted_docx": "DOC 已转换",
        "draft_only": "仅生成独立草稿",
        "unrecognized": "尚未识别",
    }.get(str(value or ""), str(value or "尚未识别"))
