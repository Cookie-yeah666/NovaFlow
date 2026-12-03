from __future__ import annotations

import base64
import io

from docx import Document
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.main import create_app


def _template_bytes() -> bytes:
    document = Document()
    document.add_paragraph("{{principle}}")
    document.add_paragraph("{{result}}")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _upload(client: TestClient, name: str = "公开模板") -> dict:
    response = client.post(
        "/api/v1/science/templates",
        json={
            "filename": f"{name}.docx",
            "content_base64": base64.b64encode(_template_bytes()).decode("ascii"),
            "name": name,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _admin_app():
    app = create_app()

    async def admin_user():
        return AuthUser(
            user_id="admin-reviewer",
            username="admin-reviewer",
            name="审核员",
            display_name="审核员",
            role="admin",
            student_id="admin-reviewer",
            anonymous=False,
        )

    app.dependency_overrides[get_current_user] = admin_user
    return app


def test_member_submission_enters_review_then_becomes_public() -> None:
    app = create_app()
    with TestClient(app) as submitter, TestClient(app, cookies={}) as reader:
        template = _upload(submitter, "普朗克实验模板")
        submitted = submitter.post(
            f"/api/v1/science/templates/{template['id']}/submit"
        )
        before = reader.get("/api/v1/science/templates/public")

    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["moderation_status"] == "pending"
    assert before.status_code == 200
    assert all(item["id"] != template["id"] for item in before.json()["items"])

    with TestClient(_admin_app()) as admin, TestClient(app, cookies={}) as reader:
        pending = admin.get("/api/v1/science/templates/moderation/pending")
        assert pending.status_code == 200, pending.text
        assert any(item["id"] == template["id"] for item in pending.json()["items"])
        reviewed = admin.post(
            f"/api/v1/science/templates/{template['id']}/review",
            json={"approved": True, "note": "结构和字段确认无误"},
        )
        public = reader.get("/api/v1/science/templates/public")
        download = reader.get(
            f"/api/v1/science/templates/public/{template['id']}/download"
        )

    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["moderation_status"] == "approved"
    assert any(item["id"] == template["id"] for item in public.json()["items"])
    assert download.status_code == 200
    assert download.content[:2] == b"PK"


def test_rejected_template_is_not_public_and_reason_returns_to_owner() -> None:
    app = create_app()
    with TestClient(app) as owner, TestClient(_admin_app()) as admin:
        template = _upload(owner, "待拒绝模板")
        owner.post(f"/api/v1/science/templates/{template['id']}/submit")
        rejected = admin.post(
            f"/api/v1/science/templates/{template['id']}/review",
            json={"approved": False, "note": "请补充仪器单位"},
        )
        mine = owner.get("/api/v1/science/templates").json()["items"]
        public = owner.get("/api/v1/science/templates/public").json()["items"]

    assert rejected.json()["moderation_status"] == "rejected"
    stored = next(item for item in mine if item["id"] == template["id"])
    assert stored["review_note"] == "请补充仪器单位"
    assert all(item["id"] != template["id"] for item in public)


def test_moderation_stats_and_ai_precheck_are_visible_to_admin() -> None:
    app = create_app()
    with TestClient(app) as owner:
        template = _upload(owner, "AI 预审模板")
        owner.post(f"/api/v1/science/templates/{template['id']}/submit")

    with TestClient(_admin_app()) as admin:
        stats = admin.get("/api/v1/science/templates/moderation/stats")
        precheck = admin.post(
            f"/api/v1/science/templates/{template['id']}/ai-review",
            json={"use_ai": False},
        )

    assert stats.status_code == 200, stats.text
    assert stats.json()["pending"] >= 1
    assert precheck.status_code == 200, precheck.text
    body = precheck.json()
    assert body["mode"] == "rule_precheck"
    assert body["checks"]


def test_private_experiment_pack_can_be_submitted_and_published_by_admin() -> None:
    from test_experiment_catalog import _pack

    app = create_app()
    with TestClient(app) as owner, TestClient(app, cookies={}) as reader:
        imported = owner.post(
            "/api/v1/science/catalog/import",
            json=_pack("moderated-double-slit"),
        )
        assert imported.status_code == 200, imported.text
        experiment = imported.json()
        submitted = owner.post(
            "/api/v1/science/catalog/moderated-double-slit/submit"
        )
        hidden = reader.get(
            "/api/v1/science/catalog",
            params={"q": "双缝"},
        ).json()["items"]
        forbidden = reader.post(
            f"/api/v1/science/catalog/{experiment['id']}/review",
            json={"approved": True, "note": "x"},
        )

    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["moderation_status"] == "pending"
    assert all(item["id"] != experiment["id"] for item in hidden)
    assert forbidden.status_code == 403

    with TestClient(_admin_app()) as admin, TestClient(app, cookies={}) as reader:
        pending = admin.get(
            "/api/v1/science/catalog/moderation/pending"
        )
        reviewed = admin.post(
            f"/api/v1/science/catalog/{experiment['id']}/review",
            json={"approved": True, "note": "实验包结构通过"},
        )
        public = reader.get(
            "/api/v1/science/catalog",
            params={"q": "双缝"},
        ).json()["items"]

    assert pending.status_code == 200, pending.text
    assert any(item["id"] == experiment["id"] for item in pending.json()["items"])
    assert reviewed.json()["moderation_status"] == "approved"
    public_item = next(item for item in public if item["id"] == experiment["id"])
    assert public_item["review_note"] == "实验包结构通过"
