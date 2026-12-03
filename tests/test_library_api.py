from __future__ import annotations

import base64
import io

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen import canvas

from app.main import create_app


def _upload_text(client: TestClient):
    content = "第一章 机器学习基础\n\n监督学习需要标签。\n\n第二章 模型评估\n\n验证集用于选择模型。"
    return client.post(
        "/api/v1/library/documents",
        json={
            "filename": "course-notes.md",
            "kind": "course",
            "content_base64": base64.b64encode(content.encode()).decode(),
        },
    )


def _upload(client: TestClient, filename: str, data: bytes, kind: str = "course"):
    return client.post(
        "/api/v1/library/documents",
        json={
            "filename": filename,
            "kind": kind,
            "content_base64": base64.b64encode(data).decode(),
        },
    )


def _pdf_bytes() -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 760, "Chapter 1: Linear Models")
    pdf.drawString(72, 730, "A linear model predicts a numeric target.")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _docx_bytes() -> bytes:
    document = Document()
    document.add_heading("数据结构", level=1)
    document.add_paragraph("栈遵循后进先出原则。")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _error_body(response) -> dict:
    body = response.json()
    assert set(body) == {"code", "message", "detail"}, body
    assert isinstance(body["detail"], dict), body
    return body


# ---------------- 导入与阅读 ----------------


def test_text_material_import_and_reader_content() -> None:
    with TestClient(create_app()) as client:
        uploaded = _upload_text(client)
        document = uploaded.json()
        detail = client.get(
            f"/api/v1/library/documents/{document['document_id']}"
        ).json()
        listing = client.get("/api/v1/library/documents").json()

    assert uploaded.status_code == 200
    assert document["filename"] == "course-notes.md"
    assert detail["blocks"]
    assert any("监督学习" in block["text"] for block in detail["blocks"])
    assert len(detail["blocks"]) >= 4
    assert listing["items"][0]["document_id"] == document["document_id"]


def test_markdown_heading_hierarchy_is_preserved() -> None:
    content = "# 第一章 绪论\n\n正文一。\n\n## 1.1 背景\n\n正文二。\n\n- 要点甲\n- 要点乙"
    with TestClient(create_app()) as client:
        document = _upload(client, "outline.md", content.encode()).json()
        detail = client.get(
            f"/api/v1/library/documents/{document['document_id']}"
        ).json()

    kinds = [block["kind"] for block in detail["blocks"]]
    assert "heading1" in kinds
    assert "heading2" in kinds
    assert "list" in kinds


def test_material_annotation_can_be_saved_without_model() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={
                "page": None,
                "quote": "验证集用于选择模型。",
                "note": "验证集不参与参数训练。",
                "mode": "note",
            },
        )
        annotations = client.get(
            f"/api/v1/library/documents/{document['document_id']}/annotations"
        ).json()

    assert response.status_code == 200
    assert annotations["items"][0]["quote"] == "验证集用于选择模型。"
    assert annotations["items"][0]["note"] == "验证集不参与参数训练。"


def test_docx_material_import() -> None:
    with TestClient(create_app()) as client:
        response = _upload(client, "data-structures.docx", _docx_bytes())

    assert response.status_code == 200
    assert response.json()["format"] == "docx"
    assert response.json()["block_count"] >= 1


def test_docx_inline_image_keeps_position_and_is_served() -> None:
    from docx.shared import Inches

    picture = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(picture, format="PNG")

    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("图片之前。")
    paragraph.add_run().add_picture(io.BytesIO(picture.getvalue()), width=Inches(1.2))
    paragraph.add_run("图片之后。")
    buffer = io.BytesIO()
    document.save(buffer)

    with TestClient(create_app()) as client:
        uploaded = _upload(client, "with-image.docx", buffer.getvalue())
        payload = uploaded.json()
        detail = client.get(
            f"/api/v1/library/documents/{payload['document_id']}"
        ).json()
        block = detail["blocks"][0]
        image_name = next(run["image"] for run in block["runs"] if run.get("image"))
        asset = client.get(
            f"/api/v1/library/documents/{payload['document_id']}/assets/{image_name}"
        )

    kinds = ["image" if run.get("image") else "text" for run in block["runs"]]
    assert kinds == ["text", "image", "text"], block["runs"]
    assert block["text"] == "图片之前。图片之后。"
    assert "[[EXAM_IMG" not in block["text"]
    assert asset.status_code == 200
    assert asset.headers["content-type"].startswith("image/png")


def test_placeholder_tokens_are_stripped() -> None:
    from app.library.extractor import _strip_placeholders

    assert _strip_placeholders("第一段\n[[EXAM_IMG_0000]]\n第二段") == "第一段\n\n第二段"
    assert _strip_placeholders("[[EXAM_IMG_0001]]") == ""


def test_unknown_asset_is_404() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        missing = client.get(
            f"/api/v1/library/documents/{document['document_id']}/assets/img-9999.png"
        )
        escape = client.get(
            f"/api/v1/library/documents/{document['document_id']}/assets/..%2F..%2Flearning.db"
        )

    assert missing.status_code == 404
    assert escape.status_code in {400, 404}


def test_docx_keeps_paragraph_and_inline_formatting() -> None:
    from docx.shared import Pt

    document = Document()
    document.add_heading("第一章 绪论", level=1)
    paragraph = document.add_paragraph()
    paragraph.add_run("普通文字")
    bold_run = paragraph.add_run("加粗部分")
    bold_run.bold = True
    big_run = paragraph.add_run("大字")
    big_run.font.size = Pt(18)
    indented = document.add_paragraph("缩进段落")
    indented.paragraph_format.first_line_indent = Pt(24)
    buffer = io.BytesIO()
    document.save(buffer)

    with TestClient(create_app()) as client:
        uploaded = _upload(client, "formatted.docx", buffer.getvalue())
        document_payload = client.get(
            f"/api/v1/library/documents/{uploaded.json()['document_id']}"
        ).json()

    blocks = document_payload["blocks"]
    assert any(block["kind"] == "heading1" for block in blocks), blocks
    assert len(blocks) >= 3

    rich = next(block for block in blocks if "加粗部分" in block["text"])
    assert any(run.get("bold") for run in rich["runs"])
    assert any(run.get("size") == 18.0 for run in rich["runs"])

    indented_block = next(block for block in blocks if block["text"] == "缩进段落")
    assert indented_block.get("indent", 0) > 1


def test_pdf_material_has_rendered_page_image() -> None:
    with TestClient(create_app()) as client:
        response = _upload(client, "linear-models.pdf", _pdf_bytes())
        document = response.json()
        page = client.get(
            f"/api/v1/library/documents/{document['document_id']}/pages/1"
        )

    assert response.status_code == 200
    assert document["page_count"] == 1
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("image/png")


def test_image_material_keeps_original_page() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), "white").save(buffer, format="PNG")

    with TestClient(create_app()) as client:
        response = _upload(client, "geometry-page.png", buffer.getvalue())
        document = response.json()
        page = client.get(
            f"/api/v1/library/documents/{document['document_id']}/pages/1"
        )

    assert response.status_code == 200
    assert document["page_count"] == 1
    assert document["page_images"]
    assert page.status_code == 200


def test_corrupt_image_is_rejected_with_stable_code() -> None:
    with TestClient(create_app()) as client:
        response = _upload(client, "broken.png", b"\x89PNG\r\n\x1a\nnotreallyapng")

    assert response.status_code == 400
    assert _error_body(response)["code"] == "unreadable_image"


# ---------------- 非法输入 ----------------


def test_unsupported_material_format_is_rejected() -> None:
    with TestClient(create_app()) as client:
        response = _upload(client, "book.exe", b"not a book")

    assert response.status_code == 400
    body = _error_body(response)
    assert body["code"] == "unsupported_format"
    assert "格式" in body["message"]


def test_oversized_file_reports_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.library.extractor.MAX_LIBRARY_BYTES", 1024)
    with TestClient(create_app()) as client:
        response = _upload(client, "huge.txt", b"x" * 4096)

    assert response.status_code == 400
    body = _error_body(response)
    assert body["code"] == "file_too_large"
    assert body["detail"]["max_bytes"] == 1024
    assert body["detail"]["size_bytes"] == 4096


def test_invalid_base64_is_rejected() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/library/documents",
            json={"filename": "notes.md", "kind": "course", "content_base64": "!!!notb64!!!"},
        )

    assert response.status_code == 400
    assert _error_body(response)["code"] == "invalid_base64"


def test_empty_text_file_is_rejected() -> None:
    with TestClient(create_app()) as client:
        response = _upload(client, "blank.txt", b"   \n\n  ")

    assert response.status_code == 400
    assert _error_body(response)["code"] == "empty_document"


def test_empty_annotation_note_is_rejected() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={"page": None, "quote": "监督学习需要标签。", "note": "   ", "mode": "note"},
        )

    assert response.status_code == 400
    assert _error_body(response)["code"] == "annotation_empty"


def test_missing_document_returns_structured_404() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/library/documents/doc-missing")

    assert response.status_code == 404
    assert _error_body(response)["code"] == "document_not_found"


def test_missing_page_returns_structured_404() -> None:
    with TestClient(create_app()) as client:
        document = _upload(client, "linear-models.pdf", _pdf_bytes()).json()
        response = client.get(
            f"/api/v1/library/documents/{document['document_id']}/pages/9"
        )

    assert response.status_code == 404
    assert _error_body(response)["code"] == "page_not_found"


# ---------------- 阅读统计（LibraryActivityPort） ----------------


def test_activity_summary_is_zeroed_for_new_owner() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/library/activity/summary")

    assert response.status_code == 200
    assert response.json() == {
        "document_count": 0,
        "reading_chars": 0,
        "last_read_at": None,
    }


def test_activity_summary_counts_documents_and_characters() -> None:
    content = "第一段文字。\n\n第二段文字更长一些。"
    with TestClient(create_app()) as client:
        _upload(client, "summary.md", content.encode())
        _upload(client, "summary-two.txt", "另外一份资料。".encode())
        summary = client.get("/api/v1/library/activity/summary").json()

    expected_chars = len("第一段文字。") + len("第二段文字更长一些。") + len("另外一份资料。")
    assert summary["document_count"] == 2
    assert summary["reading_chars"] == expected_chars
    assert summary["last_read_at"]


def test_activity_summary_is_scoped_to_owner() -> None:
    with TestClient(create_app()) as first:
        _upload(first, "mine.md", "我的资料。".encode())
        assert first.get("/api/v1/library/activity/summary").json()["document_count"] == 1

    with TestClient(create_app()) as second:
        assert second.get("/api/v1/library/activity/summary").json()["document_count"] == 0


# ---------------- 资料问答：检索与降级 ----------------


def test_chinese_question_retrieves_relevant_passage_without_model() -> None:
    """没有模型时仍要能命中中文问句对应的原文片段（旧实现几乎总是零命中）。"""
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/ask",
            json={"question": "验证集有什么用？"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "degraded"
    assert payload["warning_code"] == "model_not_configured"
    assert payload["citations"], payload
    assert any("验证集" in item["text"] for item in payload["citations"])
    assert "验证集" in payload["answer"]
    # 结果按文档顺序返回，读起来才连贯
    paragraphs = [
        int(item["citation"].rsplit("第", 1)[1].split("段")[0])
        for item in payload["citations"]
        if "第" in item["citation"]
    ]
    assert paragraphs == sorted(paragraphs)


def test_question_without_any_match_stays_explicit() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/ask",
            json={"question": "quantum chromodynamics"},
        )

    payload = response.json()
    assert payload["citations"] == []
    assert payload["warning_code"] == "no_match"
    assert "没有找到" in payload["answer"]


def test_explain_without_model_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.routes_library._ai_credentials", lambda owner: None)
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={"page": None, "quote": "监督学习需要标签。", "note": "", "mode": "explain"},
        )

    assert response.status_code == 409
    assert _error_body(response)["code"] == "model_not_configured"


def test_explain_with_model_persists_ai_note(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )
    monkeypatch.setattr(
        "app.api.routes_library._ai_chat",
        lambda credentials, messages, *, max_tokens: "监督学习依靠标签学习映射关系。",
    )
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={"page": None, "quote": "监督学习需要标签。", "note": "", "mode": "explain"},
        )
        annotations = client.get(
            f"/api/v1/library/documents/{document['document_id']}/annotations"
        ).json()

    assert response.status_code == 200
    assert response.json()["kind"] == "ai_explain"
    assert annotations["items"][0]["note"] == "监督学习依靠标签学习映射关系。"


def test_explain_model_failure_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )

    def boom(credentials, messages, *, max_tokens):
        raise RuntimeError("upstream timeout")

    monkeypatch.setattr("app.api.routes_library._ai_chat", boom)
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/annotations",
            json={"page": None, "quote": "监督学习需要标签。", "note": "", "mode": "explain"},
        )

    assert response.status_code == 503
    body = _error_body(response)
    assert body["code"] == "model_failed"
    assert "upstream timeout" in body["detail"]["reason"]


def test_ask_falls_back_to_retrieval_when_model_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )

    def boom(credentials, messages, *, max_tokens):
        raise RuntimeError("rate limited")

    monkeypatch.setattr("app.api.routes_library._ai_chat", boom)
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/ask",
            json={"question": "模型评估用什么数据？"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "degraded"
    assert payload["warning_code"] == "model_failed"
    assert payload["citations"]


def test_ask_uses_live_answer_when_model_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )
    monkeypatch.setattr(
        "app.api.routes_library._ai_chat",
        lambda credentials, messages, *, max_tokens: "验证集用于选择模型。[来源 1]",
    )
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = client.post(
            f"/api/v1/library/documents/{document['document_id']}/ask",
            json={"question": "验证集的作用是什么？"},
        )

    payload = response.json()
    assert payload["mode"] == "live"
    assert payload["answer"] == "验证集用于选择模型。[来源 1]"
    assert payload["citations"]


# ---------------- 教材优先的知识问答 ----------------

def _qa(client: TestClient, document: dict, question: str):
    return client.post(
        f"/api/v1/library/documents/{document['document_id']}/qa",
        json={"question": question},
    )


def test_qa_without_model_falls_back_to_textbook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.routes_library._ai_credentials", lambda owner: None)
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _qa(client, document, "验证集用来做什么？")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "degraded"
    assert payload["citations"]
    assert "验证集" in payload["answer"]
    assert payload["external"] == []


def test_qa_grounded_answer_stays_inside_textbook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )
    monkeypatch.setattr(
        "app.api.routes_library._ai_chat",
        lambda credentials, messages, *, max_tokens: "验证集用于选择模型。[来源 1]",
    )
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _qa(client, document, "验证集的作用是什么？")

    payload = response.json()
    assert payload["mode"] == "grounded"
    assert payload["external"] == []
    assert payload["citations"]


def test_qa_supplement_exposes_external_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )
    answer = (
        "教材只讲了验证集的用途。[来源 1]\n\n"
        "## 教材之外的补充\n"
        "更多细节见 [scikit-learn 交叉验证](https://scikit-learn.org/stable/modules/cross_validation.html)。"
    )
    monkeypatch.setattr(
        "app.api.routes_library._ai_chat",
        lambda credentials, messages, *, max_tokens: answer,
    )
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _qa(client, document, "验证集和交叉验证有什么关系？")

    payload = response.json()
    assert payload["mode"] == "mixed"
    assert payload["external"]
    assert payload["external"][0]["url"].startswith("https://scikit-learn.org/")
    assert payload["external"][0]["title"] == "scikit-learn 交叉验证"


def test_qa_pulls_neighbour_paragraphs_of_a_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    """标题命中后，下面不带关键词的条目也要一起检索到。"""
    content = (
        "# 评选办法\n\n"
        "第三条 评选对象为全日制本科生。\n\n"
        "第四条 三好学生评选条件：\n\n"
        "（一）拥护党的路线、方针、政策，德育测评等级为 A。\n\n"
        "（二）学习态度端正，获得综合奖学金。\n\n"
        "（三）坚持体育锻炼，体育课成绩达到 B 级。\n"
    )
    captured: dict[str, str] = {}

    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )

    def fake_chat(credentials, messages, *, max_tokens):
        captured["prompt"] = messages[-1]["content"]
        return "见（一）（二）（三）。[来源 1]"

    monkeypatch.setattr("app.api.routes_library._ai_chat", fake_chat)

    with TestClient(create_app()) as client:
        document = _upload(client, "评选办法.md", content.encode()).json()
        response = _qa(client, document, "三好学生评选要求是什么？")

    assert response.status_code == 200
    prompt = captured["prompt"]
    assert "第四条 三好学生评选条件" in prompt
    assert "拥护党的路线" in prompt
    assert "综合奖学金" in prompt
    citations = response.json()["citations"]
    assert any("第四" in item["quote"] for item in citations)
    assert any("第" in item["citation"] for item in citations)


def test_qa_reports_when_textbook_has_no_match(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.routes_library._ai_credentials",
        lambda owner: {"api_key": "k", "base_url": "http://x", "model": "m"},
    )
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _qa(client, document, "quantum chromodynamics")

    payload = response.json()
    assert payload["mode"] == "empty"
    assert payload["citations"] == []
    assert "没有检索到" in payload["answer"]


def test_qa_missing_document_returns_404() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/library/documents/doc-missing/qa",
            json={"question": "这是什么？"},
        )

    assert response.status_code == 404
    assert _error_body(response)["code"] == "document_not_found"


# ---------------- 删除教材与笔记 ----------------

def test_document_delete_removes_annotations_and_files() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        document_id = document["document_id"]
        _annotation(client, document, quote="监督学习", note="删除前先写一条")

        response = client.delete(f"/api/v1/library/documents/{document_id}")
        after = client.get(f"/api/v1/library/documents/{document_id}")
        annotations_after = client.get(f"/api/v1/library/documents/{document_id}/annotations")
        page_after = client.get(f"/api/v1/library/documents/{document_id}/pages/1")
        listing = client.get("/api/v1/library/documents").json()
        second = client.delete(f"/api/v1/library/documents/{document_id}")

    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert after.status_code == 404
    assert annotations_after.status_code == 404
    assert page_after.status_code == 404
    assert all(item["document_id"] != document_id for item in listing["items"])
    assert second.status_code == 404
    assert _error_body(second)["code"] == "document_not_found"


# ---------------- 原文锚点与行内标注 ----------------


def _annotation(client: TestClient, document: dict, **payload):
    return client.post(
        f"/api/v1/library/documents/{document['document_id']}/annotations",
        json=payload,
    )


def _annotations(client: TestClient, document: dict) -> list[dict]:
    return client.get(
        f"/api/v1/library/documents/{document['document_id']}/annotations"
    ).json()["items"]


def test_highlight_mark_keeps_anchor_and_style() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        detail = client.get(f"/api/v1/library/documents/{document['document_id']}").json()
        target = next(index for index, block in enumerate(detail["blocks"]) if "监督学习" in block["text"])
        text = detail["blocks"][target]["text"]
        start = text.index("监督学习")
        response = _annotation(
            client,
            document,
            quote="监督学习",
            note="",
            style="highlight",
            block_index=target,
            start_offset=start,
            end_offset=start + 4,
        )
        items = _annotations(client, document)

    assert response.status_code == 200
    created = response.json()
    assert created["kind"] == "mark"
    assert created["style"] == "highlight"
    assert created["block_index"] == target
    assert created["start_offset"] == start
    assert created["end_offset"] == start + 4
    assert items[0]["style"] == "highlight"
    assert items[0]["quote"] == "监督学习"


def test_bold_mark_can_skip_note() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="验证集",
            note="",
            style="bold",
            block_index=0,
            start_offset=0,
            end_offset=3,
        )

    assert response.status_code == 200
    assert response.json()["kind"] == "mark"
    assert response.json()["style"] == "bold"


def test_note_keeps_anchor_for_inline_marker() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="验证集用于选择模型。",
            note="验证集只用于选模型。",
            style="note",
            block_index=1,
            start_offset=0,
            end_offset=6,
        )

    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "note"
    assert body["style"] == "note"
    assert body["block_index"] == 1


def test_anchor_outside_blocks_is_rejected() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="x",
            note="",
            style="highlight",
            block_index=99,
            start_offset=0,
            end_offset=1,
        )

    assert response.status_code == 400
    assert _error_body(response)["code"] == "invalid_anchor"


def test_empty_offset_range_is_rejected() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="x",
            note="",
            style="highlight",
            block_index=0,
            start_offset=5,
            end_offset=5,
        )

    assert response.status_code == 400
    assert _error_body(response)["code"] == "invalid_anchor"


def test_offsets_are_clamped_to_block_length() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        detail = client.get(f"/api/v1/library/documents/{document['document_id']}").json()
        length = len(detail["blocks"][0]["text"])
        response = _annotation(
            client,
            document,
            quote="",
            note="",
            style="bold",
            block_index=0,
            start_offset=0,
            end_offset=99999,
        )

    assert response.status_code == 200
    assert response.json()["end_offset"] == length


def test_unknown_style_is_rejected_by_schema() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="x",
            note="",
            style="rainbow",
            block_index=0,
            start_offset=0,
            end_offset=1,
        )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_mark_can_be_deleted() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        created = _annotation(
            client,
            document,
            quote="监督学习",
            note="",
            style="highlight",
            block_index=0,
            start_offset=0,
            end_offset=4,
        ).json()
        first = client.delete(
            f"/api/v1/library/documents/{document['document_id']}/annotations/{created['annotation_id']}"
        )
        remaining = _annotations(client, document)
        second = client.delete(
            f"/api/v1/library/documents/{document['document_id']}/annotations/{created['annotation_id']}"
        )

    assert first.status_code == 200
    assert first.json()["deleted"] is True
    assert remaining == []
    assert second.status_code == 404
    assert _error_body(second)["code"] == "annotation_not_found"


def test_annotation_needs_note_unless_it_is_a_mark() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        empty_note = _annotation(client, document, quote="监督学习", note="", style="note")
        mark = _annotation(client, document, quote="监督学习", note="", style="highlight")

    assert empty_note.status_code == 400
    assert _error_body(empty_note)["code"] == "annotation_empty"
    assert mark.status_code == 200


# ---------------- 高亮颜色 ----------------

def test_highlight_keeps_chosen_color() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="监督学习",
            note="",
            style="highlight",
            color="#cdeccd",
            block_index=0,
            start_offset=0,
            end_offset=4,
        )
        items = _annotations(client, document)

    assert response.status_code == 200
    assert response.json()["color"] == "#cdeccd"
    assert items[0]["color"] == "#cdeccd"


def test_highlight_defaults_to_yellow() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="监督学习",
            note="",
            style="highlight",
            block_index=0,
            start_offset=0,
            end_offset=4,
        )

    assert response.status_code == 200
    assert response.json()["color"] == "#fbeaa8"


def test_unknown_color_is_rejected() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="监督学习",
            note="",
            style="highlight",
            color="#ff00ff",
            block_index=0,
            start_offset=0,
            end_offset=4,
        )

    assert response.status_code == 400
    assert _error_body(response)["code"] == "invalid_color"


def test_bold_ignores_color() -> None:
    with TestClient(create_app()) as client:
        document = _upload_text(client).json()
        response = _annotation(
            client,
            document,
            quote="监督学习",
            note="",
            style="bold",
            color="#cdeccd",
            block_index=0,
            start_offset=0,
            end_offset=4,
        )

    assert response.status_code == 200
    assert response.json()["color"] is None
