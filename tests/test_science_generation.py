from __future__ import annotations

import base64
import io
import time

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.main import create_app


def _template(client: TestClient) -> dict:
    document = Document()
    paragraph = document.add_paragraph("实验标题：{{title}}")
    paragraph.style = document.styles["Normal"]
    document.add_paragraph("原理：{{principle}}")
    document.add_paragraph("结果：{{result}}")
    buffer = io.BytesIO()
    document.save(buffer)
    response = client.post(
        "/api/v1/science/templates",
        json={
            "filename": "report.docx",
            "content_base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
            "name": "固定实验模板",
        },
    )
    assert response.status_code == 200, response.text
    template = response.json()
    recognized = client.post(
        f"/api/v1/science/templates/{template['id']}/recognize"
    )
    assert recognized.status_code == 200, recognized.text
    return recognized.json()


def _project(client: TestClient) -> str:
    response = client.post(
        "/api/v1/science/projects",
        json={
            "name": "普朗克常数测量",
            "experiment_type": "physics",
            "objective": "由截止电压频率关系测量普朗克常数",
        },
    )
    return response.json()["id"]


def _fillable_pdf_template(client: TestClient) -> dict:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 780, "University Physics Report")
    pdf.acroForm.textfield(
        name="principle",
        x=72,
        y=650,
        width=430,
        height=60,
        borderStyle="inset",
        forceBorder=True,
    )
    pdf.acroForm.textfield(
        name="result",
        x=72,
        y=560,
        width=430,
        height=40,
        borderStyle="inset",
        forceBorder=True,
    )
    pdf.save()
    uploaded = client.post(
        "/api/v1/science/templates",
        json={
            "filename": "fillable.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
            "name": "可填写 PDF 模板",
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    template = uploaded.json()
    recognized = client.post(
        f"/api/v1/science/templates/{template['id']}/recognize"
    )
    assert recognized.status_code == 200, recognized.text
    return recognized.json()


def _wait_job(client: TestClient, job_id: str) -> dict:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/science/generations/{job_id}")
        assert response.status_code == 200, response.text
        body = response.json()
        if body["status"] in {"succeeded", "failed", "cancelled"}:
            return body
        time.sleep(0.1)
    raise AssertionError("generation job did not finish")


def test_generation_requires_template_for_template_mode() -> None:
    with TestClient(create_app()) as client:
        project_id = _project(client)
        response = client.post(
            "/api/v1/science/generations",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "mode": "template",
                "max_tokens": 1200,
                "sections": ["principle"],
            },
        )
    assert response.status_code == 400


def test_free_generation_persists_budget_and_reports_all_stages() -> None:
    with TestClient(create_app()) as client:
        project_id = _project(client)
        response = client.post(
            "/api/v1/science/generations",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "mode": "free",
                "max_tokens": 4096,
                "target_characters": 1800,
                "sections": ["principle", "discussion", "result"],
                "use_ai": False,
            },
        )
        assert response.status_code == 200, response.text
        job = _wait_job(client, response.json()["id"])
        events = client.get(
            f"/api/v1/science/generations/{job['id']}/events"
        ).json()
        download = client.get(
            f"/api/v1/science/generations/{job['id']}/download"
        )

    assert job["status"] == "succeeded", job
    assert job["max_tokens"] == 4096
    assert job["stage"] == "validating"
    assert job["progress"] == 100
    assert job["output"]["mode"] == "free"
    assert "普朗克常数测量" in job["output"]["content"]
    assert [event["stage"] for event in events["items"]] == [
        "extracting",
        "locating",
        "planning",
        "generating",
        "mapping",
        "validating",
    ]
    assert download.status_code == 200
    assert b"\\#" not in download.content
    assert download.content


def test_docx_template_generation_preserves_styles_and_replaces_slots() -> None:
    with TestClient(create_app()) as client:
        project_id = _project(client)
        template = _template(client)
        response = client.post(
            "/api/v1/science/generations",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "mode": "template",
                "template_id": template["id"],
                "max_tokens": 2400,
                "target_characters": 1200,
                "sections": ["title", "principle", "result"],
                "use_ai": False,
            },
        )
        assert response.status_code == 200, response.text
        job = _wait_job(client, response.json()["id"])
        download = client.get(
            f"/api/v1/science/generations/{job['id']}/download"
        )

    assert job["output"]["fidelity"] == "exact_docx"
    assert job["output"]["remaining_placeholders"] == []
    generated = Document(io.BytesIO(download.content))
    text = "\n".join(paragraph.text for paragraph in generated.paragraphs)
    assert "{{title}}" not in text
    assert "{{principle}}" not in text
    assert "普朗克常数测量" in text
    assert "光电效应" in text
    assert generated.paragraphs[0].style.name == "Normal"


def test_fillable_pdf_generation_writes_canonical_form_values() -> None:
    with TestClient(create_app()) as client:
        project_id = _project(client)
        template = _fillable_pdf_template(client)
        created = client.post(
            "/api/v1/science/generations",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "mode": "template",
                "template_id": template["id"],
                "max_tokens": 1200,
                "target_characters": 800,
                "sections": ["principle", "result"],
                "use_ai": False,
            },
        )
        assert created.status_code == 200, created.text
        job = _wait_job(client, created.json()["id"])
        downloaded = client.get(
            f"/api/v1/science/generations/{job['id']}/download"
        )

    assert job["output"]["fidelity"] == "exact_pdf_form"
    fields = PdfReader(io.BytesIO(downloaded.content)).get_fields()
    assert fields["principle"]["/V"]
    assert "光电效应" in fields["principle"]["/V"]


def test_generation_can_be_cancelled_before_completion_and_is_owner_scoped() -> None:
    app = create_app()
    with TestClient(app) as owner, TestClient(app, cookies={}) as other:
        project_id = _project(owner)
        created = owner.post(
            "/api/v1/science/generations",
            json={
                "project_id": project_id,
                "experiment_slug": "planck-constant",
                "mode": "free",
                "max_tokens": 1200,
                "use_ai": False,
            },
        ).json()
        forbidden = other.get(f"/api/v1/science/generations/{created['id']}")
        cancelled = owner.post(
            f"/api/v1/science/generations/{created['id']}/cancel"
        )
        final = _wait_job(owner, created["id"])

    assert forbidden.status_code == 404
    assert cancelled.status_code in {200, 409}
    assert final["status"] == "succeeded"
