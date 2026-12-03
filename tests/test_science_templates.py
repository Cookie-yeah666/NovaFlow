from __future__ import annotations

import base64
import io

from docx import Document
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.main import create_app


def _docx_template() -> bytes:
    document = Document()
    document.add_heading("大学物理实验报告", level=0)
    document.add_heading("一、实验原理", level=1)
    document.add_paragraph("{{principle}}")
    document.add_heading("二、数据处理", level=1)
    document.add_paragraph("拟合结果：{{result}}")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "普朗克常数"
    table.cell(0, 1).text = "{{measured_h}}"
    table.cell(1, 0).text = "相对误差"
    table.cell(1, 1).text = "{{relative_error}}"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf(fields: bool = False) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 780, "University Physics Laboratory Report")
    pdf.drawString(72, 740, "Principle")
    if fields:
        pdf.acroForm.textfield(
            name="principle",
            tooltip="Experiment principle",
            x=72,
            y=640,
            width=420,
            height=50,
            borderStyle="inset",
            forceBorder=True,
        )
        pdf.acroForm.textfield(
            name="result",
            tooltip="Measured result",
            x=72,
            y=560,
            width=420,
            height=30,
            borderStyle="inset",
            forceBorder=True,
        )
    pdf.save()
    return buffer.getvalue()


def _upload(client: TestClient, filename: str, data: bytes) -> dict:
    response = client.post(
        "/api/v1/science/templates",
        json={
            "filename": filename,
            "content_base64": base64.b64encode(data).decode("ascii"),
            "name": "实验报告模板",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_docx_placeholders_headings_and_tables_are_recognized() -> None:
    with TestClient(create_app()) as client:
        template = _upload(client, "physics-report.docx", _docx_template())
        recognized = client.post(
            f"/api/v1/science/templates/{template['id']}/recognize"
        )
        listed = client.get("/api/v1/science/templates").json()

    assert recognized.status_code == 200, recognized.text
    result = recognized.json()
    assert result["format"] == "docx"
    assert result["fidelity"] == "exact_docx"
    slots = {slot["key"]: slot for slot in result["recognized"]["slots"]}
    assert {"principle", "result", "measured_h", "relative_error"} <= set(slots)
    assert slots["principle"]["locator"].startswith("paragraph:")
    assert slots["measured_h"]["locator"].startswith("table:")
    assert result["recognized"]["sections"]
    assert listed["total"] == 1
    assert listed["items"][0]["fidelity"] == "exact_docx"


def test_non_fillable_pdf_is_explicitly_draft_only() -> None:
    with TestClient(create_app()) as client:
        template = _upload(client, "plain-template.pdf", _pdf(False))
        result = client.post(
            f"/api/v1/science/templates/{template['id']}/recognize"
        )

    assert result.status_code == 200, result.text
    body = result.json()
    assert body["format"] == "pdf"
    assert body["fidelity"] == "draft_only"
    assert body["recognized"]["form_fields"] == []
    assert body["recognized"]["warnings"]


def test_fillable_pdf_fields_are_recognized_as_exact_slots() -> None:
    with TestClient(create_app()) as client:
        template = _upload(client, "fillable-template.pdf", _pdf(True))
        body = client.post(
            f"/api/v1/science/templates/{template['id']}/recognize"
        ).json()

    assert body["fidelity"] == "exact_pdf_form"
    assert {slot["key"] for slot in body["recognized"]["slots"]} >= {
        "principle",
        "result",
    }
    assert all(
        slot["locator"].startswith("pdf-field:")
        for slot in body["recognized"]["slots"]
    )


def test_templates_are_owner_scoped_and_original_file_is_preserved() -> None:
    app = create_app()
    original = _docx_template()
    with TestClient(app) as owner, TestClient(app, cookies={}) as other:
        template = _upload(owner, "owned-template.docx", original)
        owner.post(f"/api/v1/science/templates/{template['id']}/recognize")
        forbidden = other.get(
            f"/api/v1/science/templates/{template['id']}/download"
        )
        download = owner.get(
            f"/api/v1/science/templates/{template['id']}/download"
        )

    assert forbidden.status_code == 404
    assert download.status_code == 200
    assert download.content == original
