from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_container
from app.main import create_app


def test_single_question_text_analysis_is_structurally_parsed(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.learning,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.learning,
        "_chat",
        lambda *args, **kwargs: json.dumps(
            {
                "question_text": "求函数在 x=0 处的极限。",
                "options": ["A. 0", "B. 1", "C. 不存在", "D. 无法判断"],
                "reference_answer": "",
                "analysis": "",
                "knowledge_points": ["极限", "左右极限"],
            },
            ensure_ascii=False,
        ),
    )

    with TestClient(create_app()) as client:
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        assert login.status_code == 200
        response = client.post(
            "/api/v1/exam/imports/analyze-text",
            json={
                "raw_text": "求函数在 x=0 处的极限。A.0 B.1 C.不存在 D.无法判断",
                "allow_answer_analysis": False,
            },
        )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["question_text"].startswith("求函数")
    assert len(data["options"]) == 4
    assert data["reference_answer"] == ""
    assert data["analysis"] == ""
    assert data["knowledge_points"] == ["极限", "左右极限"]


def test_single_question_frontend_defaults_to_image_and_optional_answer_fields() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "static" / "exambank.js").read_text(encoding="utf-8")
    styles = (root / "static" / "exambank.css").read_text(encoding="utf-8")

    assert "singleInputMode: 'image'" in script
    assert "文字智能分析" in script
    assert "data-toggle-single-answer" in script
    assert "single-import-dual" in script
    assert "single-question-source-image" in script
    assert ".single-import-dual" in styles
