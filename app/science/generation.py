from __future__ import annotations

import json
import math
import re
import shutil
from pathlib import Path
from typing import Any

from app.science.catalog import CatalogService
from app.science.service import ScienceService
from app.science.store import ScienceStore
from app.science.templates import TemplateService


_PLACEHOLDER_RE = re.compile(
    r"\{\{\s*([A-Za-z0-9_\-\u4e00-\u9fff.]+)\s*\}\}"
)


class GenerationService:
    def __init__(
        self,
        store: ScienceStore,
        science: ScienceService,
        catalog: CatalogService,
        templates: TemplateService,
    ) -> None:
        self.store = store
        self.science = science
        self.catalog = catalog
        self.templates = templates

    def start(
        self,
        owner_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        mode = str(payload.get("mode") or "").strip()
        if mode not in {"free", "template"}:
            raise ValueError("生成模式必须为 free 或 template")
        experiment_slug = str(payload.get("experiment_slug") or "").strip()
        if self.catalog.get(owner_id, experiment_slug) is None:
            raise ValueError("实验不存在")
        project_id = str(payload.get("project_id") or "").strip()
        if project_id:
            self.science._require_project(owner_id, project_id)
        template_id = str(payload.get("template_id") or "").strip()
        if mode == "template":
            if not template_id:
                raise ValueError("固定模板模式必须选择模板")
            self.templates.get(owner_id, template_id)
        max_tokens = max(128, min(int(payload.get("max_tokens") or 4096), 32_768))
        target_characters = max(
            120,
            min(int(payload.get("target_characters") or 3000), 20_000),
        )
        sections = [
            str(section)
            for section in (payload.get("sections") or [
                "title",
                "principle",
                "result",
                "discussion",
            ])
            if str(section).strip()
        ][:20]
        return self.store.create_generation_job(
            owner_id,
            {
                "project_id": project_id,
                "template_id": template_id,
                "mode": mode,
                "max_tokens": max_tokens,
                "target_characters": target_characters,
                "payload": {
                    "experiment_slug": experiment_slug,
                    "sections": sections,
                    "use_ai": bool(payload.get("use_ai", True)),
                    "user_notes": str(payload.get("user_notes") or "")[:20_000],
                },
            },
        )

    def get(self, owner_id: str, job_id: str) -> dict[str, Any]:
        job = self.store.get_generation_job(job_id, owner_id)
        if job is None:
            raise LookupError("生成任务不存在")
        return job

    def cancel(self, owner_id: str, job_id: str) -> dict[str, Any]:
        job = self.get(owner_id, job_id)
        if job["status"] in {"succeeded", "failed", "cancelled"}:
            raise ValueError("任务已经结束，不能取消")
        updated = self.store.request_generation_cancel(job_id, owner_id)
        return updated or job

    def download(self, owner_id: str, job_id: str) -> tuple[Path, str]:
        job = self.get(owner_id, job_id)
        if job["status"] != "succeeded":
            raise ValueError("生成任务尚未成功完成")
        output = job.get("output") or {}
        path_value = output.get("storage_path")
        if not path_value:
            raise LookupError("生成结果文件不存在")
        path = Path(path_value)
        if not path.exists():
            raise LookupError("生成结果文件不存在")
        return path, str(output.get("filename") or path.name)

    def _stage(
        self,
        owner_id: str,
        job_id: str,
        stage: str,
        progress: int,
        message: str,
    ) -> None:
        self.store.update_generation_job(
            job_id,
            owner_id,
            {"stage": stage, "progress": progress, "status": "running"},
        )
        self.store.append_generation_event(
            job_id,
            owner_id,
            stage=stage,
            progress=progress,
            message=message,
        )

    def _cancelled(self, owner_id: str, job_id: str) -> bool:
        job = self.get(owner_id, job_id)
        return bool(job.get("cancel_requested"))

    def run(self, owner_id: str, job_id: str) -> dict[str, Any]:
        job = self.get(owner_id, job_id)
        payload = job.get("payload") or {}
        experiment = self.catalog.get(owner_id, payload["experiment_slug"])
        if experiment is None:
            return self.store.update_generation_job(
                job_id,
                owner_id,
                {
                    "status": "failed",
                    "stage": "extracting",
                    "error": "实验不存在",
                },
            ) or job
        try:
            self._stage(owner_id, job_id, "extracting", 8, "读取实验与项目证据")
            project = None
            runs: list[dict[str, Any]] = []
            if job.get("project_id"):
                project = self.science._require_project(
                    owner_id,
                    job["project_id"],
                )
                runs = self.store.list_runs(job["project_id"], owner_id)
            if self._cancelled(owner_id, job_id):
                return self._finish_cancelled(owner_id, job_id)

            self._stage(owner_id, job_id, "locating", 22, "定位原理、数据与真实运行结果")
            evidence = self._build_evidence(experiment, project, runs)
            if self._cancelled(owner_id, job_id):
                return self._finish_cancelled(owner_id, job_id)

            self._stage(owner_id, job_id, "planning", 36, "按目标章节规划内容")
            sections = set(payload.get("sections") or [])
            content = self._deterministic_content(
                experiment,
                evidence,
                sections=sections,
                target_characters=int(job["target_characters"]),
                user_notes=str(payload.get("user_notes") or ""),
            )
            ai_warning = ""
            self._stage(
                owner_id,
                job_id,
                "generating",
                54,
                "生成报告正文并控制 token 预算",
            )
            if payload.get("use_ai") and self.science.learning_service is not None:
                credentials = self.science.learning_service.credentials(owner_id)
                if credentials:
                    try:
                        content = self.science.learning_service._chat(
                            credentials,
                            messages=[
                                {
                                    "role": "user",
                                    "content": self._generation_prompt(
                                        experiment,
                                        evidence,
                                        sections,
                                        int(job["target_characters"]),
                                    ),
                                }
                            ],
                            max_tokens=int(job["max_tokens"]),
                            timeout_seconds=90,
                        ).strip() or content
                    except Exception as exc:  # noqa: BLE001
                        ai_warning = f"AI 生成失败，已使用确定性草稿：{exc}"
            if self._cancelled(owner_id, job_id):
                return self._finish_cancelled(owner_id, job_id)
            content = content[: max(int(job["target_characters"]), 120)]
            used_tokens = min(
                int(job["max_tokens"]),
                max(1, math.ceil(len(content) / 2.5)),
            )
            self.store.update_generation_job(
                job_id,
                owner_id,
                {"used_tokens": used_tokens},
            )

            self._stage(owner_id, job_id, "mapping", 72, "写入自由报告或确认的模板槽位")
            output = self._write_output(
                owner_id,
                job,
                experiment,
                content,
                evidence,
            )
            if self._cancelled(owner_id, job_id):
                return self._finish_cancelled(owner_id, job_id)

            self._stage(owner_id, job_id, "validating", 92, "检查占位符、格式与完成状态")
            output["warning"] = ai_warning
            output["used_tokens"] = used_tokens
            output["max_tokens"] = int(job["max_tokens"])
            output["evidence"] = {
                "experiment_slug": experiment["slug"],
                "run_ids": [run["id"] for run in runs if run.get("status") == "succeeded"],
                "numerical_source": "registered_runs" if runs else "no_runs",
            }
            return self.store.update_generation_job(
                job_id,
                owner_id,
                {
                    "status": "succeeded",
                    "stage": "validating",
                    "progress": 100,
                    "used_tokens": used_tokens,
                    "output": output,
                },
            ) or job
        except Exception as exc:  # noqa: BLE001
            return self.store.update_generation_job(
                job_id,
                owner_id,
                {
                    "status": "failed",
                    "stage": self.get(owner_id, job_id).get("stage") or "failed",
                    "error": str(exc)[:2000],
                },
            ) or job

    def _finish_cancelled(self, owner_id: str, job_id: str) -> dict[str, Any]:
        return self.store.update_generation_job(
            job_id,
            owner_id,
            {"status": "cancelled", "stage": self.get(owner_id, job_id).get("stage") or "cancelled"},
        ) or self.get(owner_id, job_id)

    @staticmethod
    def _build_evidence(
        experiment: dict[str, Any],
        project: dict[str, Any] | None,
        runs: list[dict[str, Any]],
    ) -> dict[str, Any]:
        completed = [run for run in runs if run.get("status") == "succeeded"]
        return {
            "project": project
            or {
                "name": experiment["title"],
                "objective": experiment.get("summary"),
            },
            "runs": completed,
            "result_text": (
                "\n".join(
                    f"- {run.get('method_id')}: "
                    + json.dumps(run.get("results") or {}, ensure_ascii=False)[:1200]
                    for run in completed[:8]
                )
                if completed
                else "当前项目尚无成功 Analysis Run；数值结果需在注册式计算完成后回填。"
            ),
        }

    @staticmethod
    def _deterministic_content(
        experiment: dict[str, Any],
        evidence: dict[str, Any],
        *,
        sections: set[str],
        target_characters: int,
        user_notes: str,
    ) -> str:
        parts: list[str] = []
        if not sections or "title" in sections:
            parts.append(f"# {experiment['title']}\n\n{experiment['summary']}")
        if "principle" in sections:
            parts.append("## 实验原理\n\n" + experiment["principles_markdown"])
        if "result" in sections:
            parts.append("## 实验数据处理\n\n" + evidence["result_text"])
        if "discussion" in sections:
            discussion = "\n\n".join(
                f"**问：{item['question']}**\n\n答：{item['answer']}"
                for item in experiment.get("discussion") or []
            )
            parts.append("## 问题讨论\n\n" + discussion)
        if user_notes.strip():
            parts.append("## 补充说明\n\n" + user_notes.strip())
        return "\n\n".join(parts).strip()[: max(target_characters, 1200)]

    @staticmethod
    def _generation_prompt(
        experiment: dict[str, Any],
        evidence: dict[str, Any],
        sections: set[str],
        target_characters: int,
    ) -> str:
        compact_runs = [
            {
                "method_id": run.get("method_id"),
                "results": run.get("results"),
            }
            for run in evidence["runs"][:8]
        ]
        return (
            "你是大学实验报告写作助手。只使用给定实验原理和真实 Analysis Run 结果。"
            "不得改写数值，不得补造实验过程。输出 Markdown。"
            f"目标章节：{sorted(sections)}；目标长度约 {target_characters} 字。\n\n"
            f"实验：{json.dumps(experiment, ensure_ascii=False)[:24_000]}\n\n"
            f"真实运行：{json.dumps(compact_runs, ensure_ascii=False)[:20_000]}"
        )

    def _write_output(
        self,
        owner_id: str,
        job: dict[str, Any],
        experiment: dict[str, Any],
        content: str,
        evidence: dict[str, Any],
    ) -> dict[str, Any]:
        directory = (
            self.science._owner_root(owner_id)
            / "generations"
            / job["id"]
        )
        directory.mkdir(parents=True, exist_ok=True)
        if job["mode"] == "free":
            path = directory / "report.md"
            path.write_text(content, encoding="utf-8")
            return {
                "mode": "free",
                "filename": f"{experiment['title']}-自由报告.md",
                "storage_path": str(path),
                "content": content,
                "fidelity": "structured_markdown",
                "remaining_placeholders": [],
            }
        template = self.templates.get(owner_id, job["template_id"])
        source = Path(template["storage_path"])
        suffix = source.suffix.lower()
        values = {
            "title": experiment["title"],
            "summary": experiment["summary"],
            "principle": experiment["principles_markdown"],
            "result": evidence["result_text"],
            "discussion": "\n\n".join(
                f"{item['question']} {item['answer']}"
                for item in experiment.get("discussion") or []
            ),
            "measured_h": content[:500],
            "relative_error": "请根据参考值完成相对误差计算",
            "content": content,
        }
        if suffix == ".docx":
            target = directory / "report.docx"
            shutil.copy2(source, target)
            remaining = self._fill_docx(target, values)
            return {
                "mode": "template",
                "filename": f"{experiment['title']}-模板报告.docx",
                "storage_path": str(target),
                "content": content,
                "fidelity": "exact_docx",
                "remaining_placeholders": remaining,
            }
        if suffix == ".pdf":
            fidelity = (
                template.get("recognized", {}).get("fidelity")
                or template.get("fidelity")
            )
            if fidelity == "exact_pdf_form":
                target = directory / "report.pdf"
                self._fill_pdf_form(source, target, values)
                return {
                    "mode": "template",
                    "filename": f"{experiment['title']}-模板报告.pdf",
                    "storage_path": str(target),
                    "content": content,
                    "fidelity": "exact_pdf_form",
                    "remaining_placeholders": [],
                }
        target = directory / "draft.md"
        target.write_text(content, encoding="utf-8")
        return {
            "mode": "template",
            "filename": f"{experiment['title']}-独立草稿.md",
            "storage_path": str(target),
            "content": content,
            "fidelity": "draft_only",
            "remaining_placeholders": sorted(
                set(
                    match.group(0)
                    for match in _PLACEHOLDER_RE.finditer(content)
                )
            ),
        }

    @staticmethod
    def _fill_docx(path: Path, values: dict[str, str]) -> list[str]:
        from docx import Document

        document = Document(path)
        remaining: set[str] = set()

        def replace_paragraph(paragraph) -> None:
            original = paragraph.text
            matches = list(_PLACEHOLDER_RE.finditer(original))
            if not matches:
                return
            replaced = original
            for match in matches:
                key = match.group(1)
                replacement = values.get(key, f"待补充：{key}")
                replaced = replaced.replace(match.group(0), replacement)
            runs = paragraph.runs
            if runs:
                runs[0].text = replaced
                for run in runs[1:]:
                    run.text = ""
            else:
                paragraph.add_run(replaced)
            remaining.update(
                match.group(0)
                for match in _PLACEHOLDER_RE.finditer(paragraph.text)
            )

        for paragraph in document.paragraphs:
            replace_paragraph(paragraph)
        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        replace_paragraph(paragraph)
        for section in document.sections:
            for paragraph in section.header.paragraphs:
                replace_paragraph(paragraph)
            for paragraph in section.footer.paragraphs:
                replace_paragraph(paragraph)
        from docx.oxml.ns import qn

        for control in document.element.body.iter(qn("w:sdt")):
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
                continue
            text_nodes = list(control.iter(qn("w:t")))
            if text_nodes:
                text_nodes[0].text = values.get(key, values.get("content", ""))
                for node in text_nodes[1:]:
                    node.text = ""
        document.save(path)
        return sorted(remaining)

    @staticmethod
    def _fill_pdf_form(
        source: Path,
        target: Path,
        values: dict[str, str],
    ) -> None:
        from pypdf import PdfReader, PdfWriter

        reader = PdfReader(source)
        writer = PdfWriter()
        writer.clone_document_from_reader(reader)
        fields = writer.get_fields() or {}
        payload = {
            name: values.get(name, values.get("content", ""))
            for name in fields
        }
        writer.update_page_form_field_values(
            None,
            payload,
            auto_regenerate=True,
        )
        if hasattr(writer, "set_need_appearances_writer"):
            writer.set_need_appearances_writer(True)
        with target.open("wb") as stream:
            writer.write(stream)
