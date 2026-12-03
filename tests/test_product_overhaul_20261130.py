from __future__ import annotations

import base64
import io
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.desktop.resource_urls import sign_runtime_resource, valid_runtime_signature
from app.library.extractor import _decode_text_document
from app.library.store import LibraryStore
from app.exambank.ocr import format_question_text
from app.literature.model_client import build_literature_ai_from_credentials
from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]


def test_runtime_resource_signature_allows_headerless_images_without_leaking_token(
    monkeypatch,
) -> None:
    monkeypatch.setenv("STUDYFORGE_RUNTIME_TOKEN", "runtime-secret")
    path = "/api/v1/library/documents/doc-1/assets/img-0001.png"
    signed = sign_runtime_resource(path, now=1_000)
    assert "runtime-secret" not in signed
    assert "exp=4600" in signed
    assert "sig=" in signed
    signature = signed.split("sig=", 1)[1]
    assert valid_runtime_signature(
        path,
        "runtime-secret",
        "4600",
        signature,
        now=1_001,
    )
    assert not valid_runtime_signature(
        path,
        "runtime-secret",
        "4600",
        signature,
        now=4_601,
    )


def test_cross_paragraph_annotation_is_one_group_and_deletes_atomically(tmp_path) -> None:
    store = LibraryStore(tmp_path / "library.db")
    document = store.create_document(
        "student-a",
        filename="notes.md",
        kind="course",
        format="md",
        page_count=None,
        blocks=[
            {"index": 0, "text": "第一段开头和结尾"},
            {"index": 1, "text": "中间整段"},
            {"index": 2, "text": "末段内容"},
        ],
        page_images=[],
        warnings=[],
    )
    created = store.add_annotation_ranges(
        "student-a",
        document["document_id"],
        page=None,
        quote="结尾\n中间整段\n末段",
        note="跨段笔记",
        kind="note",
        style="note",
        color=None,
        ranges=[
            {"block_index": 0, "start_offset": 4, "end_offset": 7, "quote": "结尾"},
            {"block_index": 1, "start_offset": 0, "end_offset": 4, "quote": "中间整段"},
            {"block_index": 2, "start_offset": 0, "end_offset": 2, "quote": "末段"},
        ],
    )
    listed = store.list_annotations("student-a", document["document_id"])
    assert len(listed) == 1
    assert len(listed[0]["ranges"]) == 3
    assert listed[0]["annotation_id"] == created["annotation_id"]
    assert store.delete_annotation(
        "student-a",
        document["document_id"],
        created["annotation_id"],
    )
    assert store.list_annotations("student-a", document["document_id"]) == []


def test_text_import_detects_gb18030_and_utf16() -> None:
    source = "中文资料：注意力与复习"
    assert _decode_text_document(source.encode("gb18030")) == source
    assert _decode_text_document(source.encode("utf-16")) == source


def test_literature_unified_model_uses_same_endpoint_for_text_and_images() -> None:
    settings = Settings()
    ai = build_literature_ai_from_credentials(
        settings,
        {
            "base_url": "https://models.example/v1",
            "api_key": "sk-test",
            "model": "vision-capable-model",
        },
    )
    assert ai.is_configured is True
    assert ai.model_name == "vision-capable-model"
    assert ai.vision_model_name == "vision-capable-model"
    assert ai.client.text == ai.client.vision


def test_web_shell_opens_all_workspaces_except_hidden_modules() -> None:
    app_source = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    desktop_source = (ROOT / "static" / "desktop.js").read_text(encoding="utf-8")
    runtime_source = (ROOT / "app" / "runtime.py").read_text(encoding="utf-8")
    assert "new Set(['internships'])" in app_source
    assert "item.classList.remove('needs-desktop')" in desktop_source
    assert "RuntimeCapability.AGENT_EXECUTE" not in runtime_source.split(
        "_LOCAL_ONLY_CAPABILITIES = {", 1
    )[1].split("}", 1)[0]


def test_ai_reflow_repairs_half_escaped_latex_and_returns_visible_output() -> None:
    class FakeLearning:
        def credentials(self, owner_id: str):
            assert owner_id == "student-a"
            return {"base_url": "https://example.invalid", "api_key": "x", "model": "vision"}

        def _chat(self, credentials, *, messages, **_kwargs):
            del credentials, messages
            return '{"question_text":"设 $A=\\\\{1,2,3\\\\}$，求 $A\\\\cap B$。","reference_answer":"$A\\\\cap B=\\\\varnothing$。"}'

    result = format_question_text(
        FakeLearning(),
        "student-a",
        r"设 $A=\{1,2,3\}$，求 $A\cap B$。",
        r"$A\cap B=\varnothing$。",
    )
    assert r"\langle" not in result["question_text"]
    assert r"\{" in result["question_text"]
    assert r"\cap" in result["question_text"]
    assert result["reference_answer"]


def test_exambank_single_progress_image_mirror_and_practice_entry_are_wired() -> None:
    exam_script = (ROOT / "static" / "exambank.js").read_text(encoding="utf-8")
    practice_script = (
        ROOT / "static" / "features" / "study" / "practice.js"
    ).read_text(encoding="utf-8")
    assert "recognizeSingleQuestionImage" in exam_script
    assert "single-question-recognition-progress" in exam_script
    assert "image_base64: await mediaBase64" in exam_script
    assert "practice-bank-question" in exam_script
    assert "use-question-bank" in practice_script
    assert "renderBankPractice" in practice_script
    for path in (
        ROOT / "app" / "library" / "extractor.py",
        ROOT / "app" / "exambank" / "documents.py",
    ):
        source = path.read_text(encoding="utf-8")
        assert "run_hidden(" in source
        assert "subprocess.run(" not in source


def test_reader_and_settings_css_disables_known_layout_regressions() -> None:
    styles = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    exam_styles = (ROOT / "static" / "exambank.css").read_text(encoding="utf-8")
    assert "@keyframes studyforge-spin" in styles
    assert ".annotation-card .rich-answer" in styles
    assert "body.is-immersive-open .view-page" in styles
    assert ".account-settings-overlay .overlay-panel" in styles
    assert ".calendar-day" in styles
    assert ".exam-question-card {\n  min-width: 0;" in exam_styles
    assert ".compat-drawer .drawer-head {\n  position: sticky;" in exam_styles


def test_release_dependencies_include_pdf_image_and_document_tooling() -> None:
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    for package in ("Pillow", "pymupdf", "python-docx", "reportlab"):
        assert package.casefold() in requirements.casefold()


def test_local_pdf_can_be_imported_and_streamed_for_original_preview() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document = canvas.Canvas(buffer)
    document.setFont("STSong-Light", 14)
    document.drawString(72, 780, "中文论文原始页面")
    document.drawString(72, 755, "English and 123 must remain readable.")
    document.showPage()
    document.save()
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")

    with TestClient(create_app()) as client:
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        assert login.status_code == 200
        imported = client.post(
            "/api/v1/literature/papers/import",
            json={
                "filename": "中文原始页面.pdf",
                "content_base64": encoded,
                "title": "中文原始页面验证",
                "authors": ["NovaFlow"],
                "year": 2026,
            },
        )
        assert imported.status_code == 200, imported.text
        paper_id = imported.json()["paper"]["paper_id"]
        reading = client.get(f"/api/v1/literature/papers/{paper_id}/document")
        assert reading.status_code == 200
        original_url = reading.json()["original_url"]
        original = client.get(original_url, headers={"Range": "bytes=0-31"})
        assert original.status_code == 206
        assert original.content.startswith(b"%PDF")
