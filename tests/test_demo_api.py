from fastapi.testclient import TestClient

from app.main import create_app


def test_bootstrap_contains_the_full_demo_story() -> None:
    with TestClient(create_app()) as client:
        payload = client.get("/api/v1/demo/bootstrap").json()

    assert payload["brand"] == "NovaFlow"
    assert payload["today"]["next_action"]["label"]
    assert len(payload["courses"]) >= 2
    assert len(payload["practice"]["questions"]) >= 3
    assert len(payload["literature"]["items"]) >= 5
    assert payload["dataset"]["row_count"] == 18


def test_copilot_answer_is_grounded_in_course_material() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/demo/copilot",
            json={"question": "Transformer 的注意力机制为什么能并行处理序列？"},
        )

    body = response.json()
    assert response.status_code == 200
    assert body["mode"] == "sample"
    assert "注意力" in body["answer"]
    assert body["citations"][0]["filename"] == "深度学习讲义 · 第 3 讲.pdf"
    assert body["citations"][0]["page"] == 12


def test_copilot_refuses_without_source_evidence() -> None:
    with TestClient(create_app()) as client:
        body = client.post(
            "/api/v1/demo/copilot",
            json={"question": "怎样预订明天的羽毛球场？"},
        ).json()

    assert body["citations"] == []
    assert "资料中没有可靠依据" in body["answer"]


def test_wrong_answer_creates_a_review_item() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/demo/practice/answer",
            json={"question_id": "q-2", "answer": "A"},
        )
        payload = client.get("/api/v1/demo/bootstrap").json()

    assert response.status_code == 200
    assert response.json()["correct"] is False
    assert response.json()["scheduled_review"] is True
    assert payload["practice"]["mistake_count"] == 2


def test_literature_search_and_save_are_interactive() -> None:
    with TestClient(create_app()) as client:
        results = client.get(
            "/api/v1/demo/literature/search", params={"q": "multimodal"}
        ).json()
        saved = client.post(
            "/api/v1/demo/literature/save", json={"paper_id": "paper-2"}
        ).json()

    assert results["items"]
    assert all(
        "multimodal" in f"{item['title']} {item['abstract']}".lower()
        for item in results["items"]
    )
    assert saved["saved"] is True


def test_data_profile_uses_uploaded_csv() -> None:
    csv_text = (
        "group,hours,score,sleep\n"
        "A,2,60,7.8\n"
        "A,4,75,7.4\n"
        "B,6,88,7.0\n"
        "B,8,94,6.8\n"
    )
    with TestClient(create_app()) as client:
        body = client.post(
            "/api/v1/demo/data/profile", json={"csv_text": csv_text}
        ).json()

    assert body["row_count"] == 4
    assert body["column_count"] == 4
    assert body["numeric_columns"]["score"]["mean"] == 79.25
    assert body["correlation"]["columns"] == ["hours", "score"]
    assert body["chart"]["title"] == "group × score"


def test_research_workflow_returns_visible_steps_and_tasks() -> None:
    with TestClient(create_app()) as client:
        body = client.post(
            "/api/v1/demo/workflow",
            json={"kind": "review", "topic": "多模态学习中的教育应用"},
        ).json()

    assert body["status"] == "completed"
    assert all(step["status"] == "completed" for step in body["steps"])
    assert len(body["created_tasks"]) == 3
