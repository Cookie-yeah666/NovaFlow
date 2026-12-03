from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import create_app


def test_copilot_respects_selected_sources() -> None:
    with TestClient(create_app()) as client:
        answer = client.post(
            "/api/v1/demo/copilot",
            json={
                "question": "Transformer 的注意力机制为什么能并行处理序列？",
                "source_ids": ["doc-math-04"],
            },
        ).json()
        selected = client.post(
            "/api/v1/demo/copilot",
            json={
                "question": "Transformer 的注意力机制为什么能并行处理序列？",
                "source_ids": ["doc-dl-03"],
            },
        ).json()

    assert answer["citations"] == []
    assert selected["citations"][0]["document_id"] == "doc-dl-03"


def test_copilot_actions_create_note_and_task() -> None:
    with TestClient(create_app()) as client:
        note = client.post(
            "/api/v1/demo/actions",
            json={
                "kind": "note",
                "title": "自注意力的并行性",
                "content": "任意位置可以直接计算相关性。",
                "source": "深度学习讲义 · 第 3 讲.pdf p.12",
            },
        )
        task = client.post(
            "/api/v1/demo/actions",
            json={
                "kind": "task",
                "title": "复习自注意力",
                "content": "先读完第 12 页，再完成一道题。",
                "source": "深度学习讲义 · 第 3 讲.pdf p.12",
            },
        )
        payload = client.get("/api/v1/demo/bootstrap").json()

    assert note.status_code == 200
    assert task.status_code == 200
    assert payload["notes"][0]["title"] == "自注意力的并行性"
    assert any(item["title"] == "复习自注意力" for item in payload["tasks"])


def test_wrong_answer_enters_review_queue_with_history() -> None:
    with TestClient(create_app()) as client:
        result = client.post(
            "/api/v1/demo/practice/answer",
            json={"question_id": "q-2", "answer": "A"},
        ).json()
        payload = client.get("/api/v1/demo/bootstrap").json()

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert result["next_review_date"] == tomorrow
    assert payload["practice"]["review_queue"][0]["question_id"] == "q-2"
    assert payload["practice"]["attempt_history"][0]["correct"] is False


def test_literature_notes_and_evidence_matrix() -> None:
    with TestClient(create_app()) as client:
        client.post("/api/v1/demo/literature/save", json={"paper_id": "paper-2"})
        note = client.post(
            "/api/v1/demo/literature/notes",
            json={
                "paper_id": "paper-2",
                "content": "多模态对齐可以作为教育问答的证据基础。",
                "section": "method",
            },
        )
        matrix = client.post("/api/v1/demo/literature/review").json()
        payload = client.get("/api/v1/demo/bootstrap").json()

    assert note.status_code == 200
    assert payload["literature"]["notes"][0]["paper_id"] == "paper-2"
    assert len(matrix["rows"]) >= 2
    assert "method" in matrix["columns"]


def test_data_cleaning_produces_a_versioned_result() -> None:
    csv_text = (
        "group,hours,score,sleep\n"
        "A,2,60,7.8\n"
        "A,2,60,7.8\n"
        "B,,88,7.0\n"
    )
    with TestClient(create_app()) as client:
        profile = client.post(
            "/api/v1/demo/data/profile", json={"csv_text": csv_text}
        ).json()
        cleaned = client.post(
            "/api/v1/demo/data/clean",
            json={
                "csv_text": csv_text,
                "operations": ["remove_duplicates", "fill_missing_mean"],
            },
        ).json()

    assert profile["quality"]["duplicate_rows"] == 1
    assert profile["quality"]["missing_cells"] == 1
    assert cleaned["row_count"] == 2
    assert cleaned["quality"]["duplicate_rows"] == 0
    assert cleaned["quality"]["missing_cells"] == 0
    assert cleaned["version"] == 2
    assert cleaned["transform_log"][0]["affected_rows"] == 1


def test_focus_session_updates_today_progress() -> None:
    with TestClient(create_app()) as client:
        before = client.get("/api/v1/demo/bootstrap").json()["today"]["stats"]["focus_min"]
        started = client.post(
            "/api/v1/demo/focus/start",
            json={"task_title": "复习自注意力"},
        )
        stopped = client.post(
            "/api/v1/demo/focus/stop",
            json={"elapsed_seconds": 300},
        )
        after = client.get("/api/v1/demo/bootstrap").json()["today"]["stats"]["focus_min"]

    assert started.status_code == 200
    assert stopped.json()["added_minutes"] == 5
    assert after == before + 5


def test_career_project_is_generated_from_real_evidence() -> None:
    with TestClient(create_app()) as client:
        client.post(
            "/api/v1/demo/actions",
            json={
                "kind": "note",
                "title": "注意力机制阅读笔记",
                "content": "记录了注意力机制的并行性。",
                "source": "深度学习讲义 · 第 3 讲.pdf p.12",
            },
        )
        project = client.post(
            "/api/v1/demo/career/project",
            json={"title": "深度学习课程学习闭环"},
        ).json()

    assert project["project"]["evidence_count"] >= 1
    assert project["project"]["bullets"]
    assert project["project"]["evidence"]
    assert all(item["source"] for item in project["project"]["evidence"])


def test_agent_tasks_are_added_to_today() -> None:
    with TestClient(create_app()) as client:
        run = client.post(
            "/api/v1/demo/workflow",
            json={"kind": "course", "topic": "深度学习导论"},
        ).json()
        payload = client.get("/api/v1/demo/bootstrap").json()

    task_titles = {task["title"] for task in payload["tasks"]}
    assert set(run["created_tasks"]).issubset(task_titles)


def test_today_task_can_be_completed() -> None:
    with TestClient(create_app()) as client:
        before = client.get("/api/v1/demo/bootstrap").json()["today"]["stats"]["due_tasks"]
        toggled = client.post("/api/v1/demo/tasks/task-1/toggle").json()
        after = client.get("/api/v1/demo/bootstrap").json()["today"]["stats"]["due_tasks"]

    assert toggled["status"] == "completed"
    assert after == before - 1


def test_correlation_keeps_rows_aligned_when_values_are_missing() -> None:
    csv_text = "x,y\n1,2\n2,\n3,6\n4,8\n"
    with TestClient(create_app()) as client:
        result = client.post(
            "/api/v1/demo/data/profile",
            json={"csv_text": csv_text},
        ).json()

    assert result["correlation"]["value"] == 1.0
