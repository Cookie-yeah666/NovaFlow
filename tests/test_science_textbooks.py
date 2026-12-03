from __future__ import annotations

import base64
import io

from docx import Document
from fastapi.testclient import TestClient
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from app.main import create_app


def _pdf_bytes(text: str) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    pdf.setFont("STSong-Light", 11)
    y = 780
    for line in text.splitlines():
        pdf.drawString(60, y, line)
        y -= 32
    pdf.save()
    return buffer.getvalue()


def _project(client: TestClient) -> str:
    response = client.post(
        "/api/v1/science/projects",
        json={"name": "普朗克常数测量", "experiment_type": "physics"},
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_pdf_textbook_finds_planck_pages_and_returns_source_locations() -> None:
    textbook = (
        "大学物理实验讲义\n"
        "光电效应与普朗克常数测量\n"
        "截止电压满足 eU0 = hf - W0。改变频率并测量截止电压，"
        "直线的斜率等于 h/e，因此可以由斜率求出普朗克常数。\n"
        "注意避免紫外光直射眼睛。\n"
    )
    with TestClient(create_app()) as client:
        project_id = _project(client)
        uploaded = client.post(
            "/api/v1/science/textbooks",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "filename": "近代物理实验讲义.pdf",
                "content_base64": base64.b64encode(_pdf_bytes(textbook)).decode("ascii"),
            },
        )
        assert uploaded.status_code == 200, uploaded.text
        asset_id = uploaded.json()["asset_id"]
        excerpts = client.post(
            f"/api/v1/science/textbooks/{asset_id}/excerpts",
            params={"project_id": project_id},
            json={"experiment_slug": "planck-constant", "limit": 5},
        )

    assert excerpts.status_code == 200, excerpts.text
    body = excerpts.json()
    assert body["items"]
    assert body["items"][0]["locator"].startswith("page:")
    assert "普朗克" in body["items"][0]["text"]
    assert body["items"][0]["score"] > 0


def test_docx_textbook_and_extractive_summary_respect_character_target() -> None:
    document = Document()
    document.add_heading("光电效应实验", level=1)
    document.add_paragraph(
        "光电效应的停止电压与入射频率满足线性关系。通过 U0-f 图斜率可以测量普朗克常数。"
    )
    document.add_paragraph("光强增大时饱和电流增大，但截止电压基本不变。")
    buffer = io.BytesIO()
    document.save(buffer)

    with TestClient(create_app()) as client:
        project_id = _project(client)
        uploaded = client.post(
            "/api/v1/science/textbooks",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "filename": "教材节选.docx",
                "content_base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
            },
        )
        assert uploaded.status_code == 200, uploaded.text
        asset_id = uploaded.json()["asset_id"]
        summary = client.post(
            f"/api/v1/science/textbooks/{asset_id}/summary",
            params={"project_id": project_id},
            json={
                "experiment_slug": "planck-constant",
                "target_characters": 350,
                "max_tokens": 600,
                "use_ai": False,
            },
        )

    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["mode"] == "extractive_fallback"
    assert 50 <= len(body["summary"]) <= 500
    assert body["target_characters"] == 350
    assert body["max_tokens"] == 600
    assert body["sources"]
    assert body["sources"][0]["locator"]


def test_textbook_import_rejects_another_users_project() -> None:
    app = create_app()
    with TestClient(app) as owner, TestClient(app, cookies={}) as other:
        project_id = _project(owner)
        forbidden = other.post(
            "/api/v1/science/textbooks",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "filename": "private.txt",
                "content_base64": base64.b64encode(
                    "普朗克常数讲义".encode("utf-8")
                ).decode("ascii"),
            },
        )
    assert forbidden.status_code == 404
