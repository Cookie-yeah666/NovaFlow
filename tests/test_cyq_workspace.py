from __future__ import annotations

import base64
import secrets

from fastapi.testclient import TestClient

from app.deps import get_container
from app.main import create_app


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/v1/experience/login",
        json={"student_id": "2527405091", "password": "740591"},
    )
    assert response.status_code == 200


def test_ai_conversation_persists_messages(monkeypatch) -> None:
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
        lambda *args, **kwargs: "## 回答\n\n验证集用于**模型选择**，不参与参数训练。",
    )
    with TestClient(create_app()) as client:
        _login(client)
        sent = client.post(
            "/api/v1/learning/ai/chat",
            json={"message": "验证集为什么不能用来训练？"},
        )
        assert sent.status_code == 200
        conversation_id = sent.json()["conversation"]["id"]
        renamed = client.patch(
            f"/api/v1/learning/ai/conversations/{conversation_id}",
            json={"title": "验证集与模型选择"},
        )
        reloaded = client.get(f"/api/v1/learning/ai/conversations/{conversation_id}")
        listed = client.get("/api/v1/learning/ai/conversations")

    assert reloaded.status_code == 200
    assert [message["role"] for message in reloaded.json()["messages"]] == [
        "user",
        "assistant",
    ]
    assert "模型选择" in reloaded.json()["messages"][1]["content"]
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "验证集与模型选择"
    assert reloaded.json()["title"] == "验证集与模型选择"
    assert any(item["id"] == conversation_id for item in listed.json()["items"])


def test_training_bank_collection_uses_stable_tag_contract() -> None:
    name = f"高数训练题库-{secrets.token_hex(3)}"
    with TestClient(create_app()) as client:
        _login(client)
        created = client.post(
            "/api/v1/exam/tags",
            json={"tag_type": "bank_collection", "name": name},
        )
        assert created.status_code == 200
        collection = created.json()["tag"]
        assert collection["name"] == name
        listed = client.get(
            "/api/v1/exam/tags",
            params={"tag_type": "bank_collection"},
        )

    assert listed.status_code == 200
    assert any(item["id"] == collection["id"] for item in listed.json()["items"])


def test_ai_conversation_title_uses_first_two_questions(monkeypatch) -> None:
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

    def fake_chat(credentials, *, messages, **_kwargs):
        del credentials
        if "生成一个" in messages[0]["content"]:
            return "梯度下降与模型选择"
        return "这是一条用于测试的回答。"

    monkeypatch.setattr(container.learning, "_chat", fake_chat)
    with TestClient(create_app()) as client:
        _login(client)
        first = client.post(
            "/api/v1/learning/ai/chat",
            json={"message": "梯度下降为什么需要学习率？"},
        )
        conversation_id = first.json()["conversation"]["id"]
        second = client.post(
            "/api/v1/learning/ai/chat",
            json={
                "conversation_id": conversation_id,
                "message": "验证集应该怎样用于模型选择？",
            },
        )

    assert second.status_code == 200
    assert second.json()["conversation"]["title"] == "梯度下降与模型选择"


def test_ai_conversation_initial_title_keeps_a_longer_question(
    monkeypatch,
) -> None:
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
        lambda credentials, **_kwargs: "这是一条用于测试的回答。",
    )
    question = (
        "请解释梯度下降、学习率与验证集之间的关系，并说明模型选择时"
        "为什么不能只观察训练损失，还要比较不同参数组合的泛化表现。"
    )

    with TestClient(create_app()) as client:
        _login(client)
        response = client.post(
            "/api/v1/learning/ai/chat",
            json={"message": question},
        )

    assert response.status_code == 200
    assert response.json()["conversation"]["title"] == question[:64]


def test_duplicate_model_provider_and_id_is_rejected() -> None:
    payload = {
        "name": "主模型",
        "provider": "custom",
        "model": "duplicate-model-id",
        "base_url": "https://example.invalid/v1",
        "api_key": "sk-test-123456",
    }
    with TestClient(create_app()) as client:
        _login(client)
        first = client.post("/api/v1/learning/model-profiles", json=payload)
        duplicate = client.post(
            "/api/v1/learning/model-profiles",
            json={**payload, "name": "另一个同名模型"},
        )

    assert first.status_code == 200
    assert duplicate.status_code == 400
    assert "只能保留一份" in duplicate.json()["detail"]["message"]


def test_experiment_analysis_calculation_report_and_export() -> None:
    csv_text = "x,y,group\n1,2.1,A\n2,4.0,A\n3,6.1,A\n4,8.0,B\n"
    with TestClient(create_app()) as client:
        _login(client)
        processed = client.post(
            "/api/v1/learning/experiments/process",
            json={
                "filename": "raw.csv",
                "csv_text": "x,y\n1,2\n1,2\n2,\n3,100\n4,8\n",
                "protocol": {
                    "version": "P-TEST",
                    "duplicate_strategy": "keep_first",
                    "missing_strategy": "mean",
                    "outlier_strategy": "flag_iqr",
                    "normalization": "none",
                },
            },
        )
        assert processed.status_code == 200
        processed_dataset = processed.json()["dataset"]
        assert processed_dataset["row_count"] == 4
        assert processed_dataset["quality"]["missing_cells"] == 0
        assert "离群点_IQR" in processed_dataset["columns"]

        analyzed = client.post(
            "/api/v1/learning/experiments/analyze-text",
            json={"csv_text": csv_text},
        )
        assert analyzed.status_code == 200
        dataset = analyzed.json()["dataset"]
        assert dataset["row_count"] == 4
        assert dataset["rows"][0]["x"] == "1"

        uncertainty = client.post(
            "/api/v1/learning/experiments/uncertainty",
            json={
                "values": [2.1, 2.2, 2.0, 2.1],
                "instrument_error": 0.02,
                "distribution": "rectangular",
            },
        )
        assert uncertainty.status_code == 200
        assert uncertainty.json()["type_a"] > 0
        assert uncertainty.json()["combined"] >= uncertainty.json()["type_a"]

        fit = client.post(
            "/api/v1/learning/experiments/fit",
            json={"xs": [1, 2, 3], "ys": [2, 4, 6]},
        )
        assert fit.status_code == 200
        assert abs(fit.json()["slope"] - 2) < 1e-9
        assert fit.json()["r_squared"] == 1

        report = client.post(
            "/api/v1/learning/experiments/report",
            json={
                "title": "线性关系实验",
                "requirements": "包含数据、拟合和不确定度",
                "analysis": {
                    "dataset": dataset,
                    "uncertainty": uncertainty.json(),
                    "fit": fit.json(),
                },
                "use_model": False,
            },
        )
        assert report.status_code == 200
        assert "线性关系实验" in report.json()["markdown"]

        exported = client.post(
            "/api/v1/learning/experiments/report/export",
            json={
                "title": "线性关系实验",
                "markdown": report.json()["markdown"],
                "format": "docx",
            },
        )
        assert exported.status_code == 200
        document = base64.b64decode(exported.json()["content_base64"])
        assert document.startswith(b"PK")

        pdf = client.post(
            "/api/v1/learning/experiments/report/export",
            json={
                "title": "线性关系实验",
                "markdown": report.json()["markdown"],
                "format": "pdf",
            },
        )
        assert pdf.status_code == 200
        assert base64.b64decode(pdf.json()["content_base64"]).startswith(b"%PDF")
