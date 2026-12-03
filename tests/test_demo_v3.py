from fastapi.testclient import TestClient

from app.main import create_app


def test_study_pack_creates_grounded_practice_and_tasks() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/demo/study-packs",
            json={"document_id": "doc-dl-03"},
        )
        payload = client.get("/api/v1/demo/bootstrap").json()

    assert response.status_code == 200
    pack = response.json()
    assert pack["title"]
    assert len(pack["questions"]) == 3
    assert len(pack["flashcards"]) >= 2
    assert pack["citations"][0]["document_id"] == "doc-dl-03"
    assert all(question["citation"] for question in payload["practice"]["questions"][-3:])
    assert any(task["source"] == "学习包" for task in payload["tasks"])


def test_copilot_reports_evidence_support_strength() -> None:
    with TestClient(create_app()) as client:
        single = client.post(
            "/api/v1/demo/copilot",
            json={
                "question": "Transformer 的注意力机制为什么能并行处理序列？",
                "source_ids": ["doc-dl-03"],
            },
        ).json()
        multiple = client.post(
            "/api/v1/demo/copilot",
            json={
                "question": "过拟合和验证误差与学习率有什么关系？",
                "source_ids": ["doc-dl-02", "doc-math-04"],
            },
        ).json()

    assert single["support_level"] == "single_source"
    assert multiple["support_level"] == "multiple_sources"
    assert multiple["source_count"] == 2


def test_project_workspace_aggregates_cross_asset_evidence() -> None:
    with TestClient(create_app()) as client:
        client.post(
            "/api/v1/demo/actions",
            json={
                "kind": "note",
                "title": "注意力机制笔记",
                "content": "记录并行性的来源。",
                "source": "深度学习讲义 · 第 3 讲.pdf p.12",
            },
        )
        client.post("/api/v1/demo/literature/save", json={"paper_id": "paper-2"})
        client.post(
            "/api/v1/demo/literature/notes",
            json={
                "paper_id": "paper-2",
                "content": "多模态对齐可作为教育问答证据。",
                "section": "evidence",
            },
        )
        client.post(
            "/api/v1/demo/practice/answer",
            json={"question_id": "q-2", "answer": "A"},
        )
        payload = client.get("/api/v1/demo/bootstrap").json()

    evidence_kinds = {item["kind"] for item in payload["project"]["evidence"]}
    assert {"course_note", "paper", "attempt", "review"}.issubset(evidence_kinds)
    assert payload["project"]["evidence_count"] >= 4


def test_project_report_download_contains_sources_and_limitations() -> None:
    with TestClient(create_app()) as client:
        client.post(
            "/api/v1/demo/actions",
            json={
                "kind": "note",
                "title": "注意力机制笔记",
                "content": "记录并行性的来源。",
                "source": "深度学习讲义 · 第 3 讲.pdf p.12",
            },
        )
        response = client.get("/api/v1/demo/project/report")

    assert response.status_code == 200
    assert "text/markdown" in response.headers["content-type"]
    assert "# NovaFlow 项目报告" in response.text
    assert "深度学习讲义" in response.text
    assert "局限" in response.text


def test_project_is_meaningful_on_first_visit() -> None:
    with TestClient(create_app()) as client:
        project = client.get("/api/v1/demo/bootstrap").json()["project"]

    kinds = {item["kind"] for item in project["evidence"]}
    assert {"course_note", "paper", "paper_note", "attempt", "data"}.issubset(kinds)
    assert project["evidence_count"] >= 5
