from __future__ import annotations

import base64

from fastapi.testclient import TestClient

from app.main import create_app


def test_learning_routes_are_available_without_login() -> None:
    with TestClient(create_app()) as client:
        overview = client.get("/api/v1/learning/overview")
        profiles = client.get("/api/v1/learning/model-profiles")

    assert overview.status_code == 200
    assert profiles.status_code == 200
    assert "vision_configured" in overview.json()


def test_exam_csv_import_previews_and_commits() -> None:
    csv_text = (
        "题干,选项,答案,解析,知识点,难度\n"
        "栈的特点是什么？,A.先进先出|B.后进先出,B,栈按最后进入的元素先出,栈,简单\n"
        "队列的特点是什么？,A.先进先出|B.后进先出,A,队列按先进先出原则,队列,简单\n"
    )
    with TestClient(create_app()) as client:
        collection = client.post(
            "/api/v1/exam/bank/collections",
            json={"name": "高等数学题库"},
        )
        preview = client.post(
            "/api/v1/exam/imports",
            json={
                "filename": "questions.csv",
                "kind": "wrong",
                "content_base64": base64.b64encode(csv_text.encode()).decode(),
            },
        )
        assert preview.status_code == 200
        batch = preview.json()["batch"]
        committed = client.post(
            f"/api/v1/exam/imports/{batch['id']}/commit",
            json={"collection_name": "高等数学题库"},
        )
        questions = client.get("/api/v1/exam/bank/questions?kind=wrong").json()

    assert committed.status_code == 200
    assert collection.status_code == 200
    assert questions["total"] >= 2
    assert any("栈的特点" in item["question_text"] for item in questions["items"])
    assert any("题库:高等数学题库" in item.get("tags", []) for item in questions["items"])


def test_course_prose_extracts_notes_and_inherits_building() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/learning/courses/extract",
            json={
                "text": (
                    "周一一早八点上《数据结构》，在计算机楼302，老师爱点名；"
                    "第二节接着上《离散数学》，同一个楼换到205。"
                    "下午两节《计算机组成原理》，在计楼401。晚上可选《算法竞赛训练》。"
                ),
                "use_model": False,
            },
        )

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 4
    assert items[0]["start_time"] == "08:00"
    assert items[0]["period_start"] == 1
    assert items[1]["location"] == "计算机楼205"
    assert items[1]["period_start"] == 2
    assert items[2]["period_start"] == 5
    assert items[2]["period_end"] == 6
    assert "点名" in items[0]["note"]
    assert items[3]["start_time"] == "19:00"


def test_course_can_be_edited_from_calendar() -> None:
    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/learning/courses",
            json={
                "name": "数据结构",
                "weekday": 1,
                "start_time": "08:00",
                "end_time": "09:40",
                "location": "计算机楼302",
                "note": "老师爱点名",
            },
        ).json()
        updated = client.patch(
            f"/api/v1/learning/courses/{created['id']}",
            json={"location": "计算机楼305", "note": "带电脑"},
        )

    assert updated.status_code == 200
    assert updated.json()["location"] == "计算机楼305"
    assert updated.json()["note"] == "带电脑"


def test_course_multiple_sessions_weeks_and_delete() -> None:
    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/learning/courses",
            json={
                "name": "数据结构",
                "color": "#245e68",
                "credits": 3,
                "week_numbers": [1, 2, 5, 10, 11, 12, 13, 14, 15, 16, 17],
                "sessions": [
                    {"weekday": 1, "start_time": "08:00", "end_time": "09:40", "location": "计算机楼302", "period_start": 1, "period_end": 2},
                    {"weekday": 3, "start_time": "14:00", "end_time": "15:40", "location": "机房A", "period_start": 5, "period_end": 6},
                ],
            },
        ).json()
        settings = client.put(
            "/api/v1/learning/calendar/settings",
            json={
                "semester_start": "2026-09-06",
                "semester_end": "2027-01-10",
                "period_times": [
                    {"index": 1, "start": "08:00", "end": "08:45"},
                    {"index": 2, "start": "08:55", "end": "09:40"},
                ],
            },
        )
        deleted = client.delete(f"/api/v1/learning/courses/{created['id']}")

    assert created["credits"] == 3
    assert len(created["sessions_json"]) > 2
    assert settings.status_code == 200
    assert settings.json()["semester_start"] == "2026-09-06"
    assert deleted.status_code == 200


def test_exam_notice_text_extraction() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/learning/exams/extract",
            json={
                "text": "高等数学期末考试，2026年12月20日上午9:00-11:00，博学楼A201，座位号18，闭卷",
                "use_model": False,
            },
        )

    assert response.status_code == 200
    exam = response.json()["items"][0]
    assert exam["exam_date"] == "2026-12-20"
    assert exam["start_time"] == "09:00"
    assert exam["end_time"] == "11:00"
    assert exam["seat_number"] == "18"
    assert "博学楼A201" in exam["note"]


def test_task_and_exam_can_be_edited_and_deleted() -> None:
    with TestClient(create_app()) as client:
        task = client.post(
            "/api/v1/learning/tasks",
            json={
                "tasks": [
                    {
                        "title": "完成课程作业",
                        "detail": "先写提纲",
                        "duration_min": 45,
                        "priority": "medium",
                        "start_date": "2026-11-26",
                        "due_date": "2026-11-27",
                    }
                ]
            },
        ).json()["items"][0]
        task_update = client.patch(
            f"/api/v1/learning/tasks/{task['id']}",
            json={
                "title": "完成课程作业并检查引用",
                "status": "completed",
                "priority": "high",
                "due_date": "2026-11-28",
            },
        )
        task_delete = client.delete(f"/api/v1/learning/tasks/{task['id']}")

        exam = client.post(
            "/api/v1/learning/exams",
            json={
                "course_name": "高等数学",
                "exam_date": "2026-12-20",
                "start_time": "09:00",
                "end_time": "11:00",
                "location": "A201",
                "seat_number": "18",
                "note": "闭卷",
            },
        ).json()
        exam_update = client.patch(
            f"/api/v1/learning/exams/{exam['id']}",
            json={
                "course_name": "高等数学（期末）",
                "exam_date": "2026-12-21",
                "start_time": "10:00",
                "end_time": "12:00",
                "location": "B305",
                "seat_number": "26",
                "note": "可带计算器",
            },
        )
        exam_delete = client.delete(f"/api/v1/learning/exams/{exam['id']}")

    assert task_update.status_code == 200
    assert task_update.json()["title"] == "完成课程作业并检查引用"
    assert task_update.json()["status"] == "completed"
    assert task_delete.status_code == 200
    assert exam_update.status_code == 200
    assert exam_update.json()["course_name"] == "高等数学（期末）"
    assert exam_update.json()["start_time"] == "10:00"
    assert exam_update.json()["end_time"] == "12:00"
    assert exam_update.json()["seat_number"] == "26"
    assert exam_delete.status_code == 200


def test_question_batch_imports_into_selected_library() -> None:
    with TestClient(create_app()) as client:
        library = client.post(
            "/api/v1/learning/libraries",
            json={"name": "高数易错题", "subject": "数学"},
        ).json()
        imported = client.post(
            "/api/v1/learning/questions/batch",
            json={
                "library_id": library["id"],
                "items": [
                    {
                        "question_text": "求极限",
                        "options": ["0", "1"],
                        "reference_answer": "B",
                        "analysis": "使用等价无穷小",
                        "knowledge_points": ["极限"],
                        "difficulty": "medium",
                    }
                ],
            },
        )
        questions = client.get(
            f"/api/v1/learning/questions?library_id={library['id']}"
        ).json()

    assert imported.status_code == 200
    assert imported.json()["count"] == 1
    assert questions["items"][0]["question_text"] == "求极限"


def test_achievement_activity_is_recorded() -> None:
    with TestClient(create_app()) as client:
        client.post("/api/v1/learning/activity/ping", json={"seconds": 120})
        response = client.get("/api/v1/learning/achievements")

    assert response.status_code == 200
    assert response.json()["metrics"]["usage_minutes"] >= 2


def test_academic_calendar_import_update_and_delete() -> None:
    with TestClient(create_app()) as client:
        imported = client.post(
            "/api/v1/learning/academic-calendar",
            json={
                "items": [
                    {
                        "title": "国庆假期",
                        "start_date": "2026-10-01",
                        "end_date": "2026-10-07",
                        "kind": "holiday",
                        "note": "放假七天",
                        "source": "import",
                    }
                ]
            },
        )
        event = imported.json()["items"][0]
        updated = client.patch(
            f"/api/v1/learning/academic-calendar/{event['id']}",
            json={"title": "国庆与中秋假期", "note": "已校对"},
        )
        listing = client.get("/api/v1/learning/academic-calendar").json()
        deleted = client.delete(
            f"/api/v1/learning/academic-calendar/{event['id']}"
        )

    assert imported.status_code == 200
    assert updated.status_code == 200
    assert updated.json()["title"] == "国庆与中秋假期"
    assert listing["items"][0]["end_date"] == "2026-10-07"
    assert deleted.status_code == 200


def test_academic_calendar_text_extraction() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/learning/academic-calendar/extract",
            json={
                "text": "2026年9月1日开学报到；2026年10月1日至10月7日国庆放假；2027年1月18日至22日期末考试",
                "use_model": False,
            },
        )

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 3
    assert items[0]["start_date"] == "2026-09-01"
    assert items[1]["kind"] == "holiday"
    assert items[2]["end_date"] == "2027-01-22"


def test_reading_character_count_only_counts_viewed_pages() -> None:
    with TestClient(create_app()) as client:
        client.post(
            "/api/v1/learning/activity/reading",
            json={"document_id": "doc-test", "page": 1, "char_count": 120},
        )
        client.post(
            "/api/v1/learning/activity/reading",
            json={"document_id": "doc-test", "page": 1, "char_count": 120},
        )
        client.post(
            "/api/v1/learning/activity/reading",
            json={"document_id": "doc-test", "page": 2, "char_count": 80},
        )
        achievements = client.get("/api/v1/learning/achievements").json()

    assert achievements["metrics"]["reading_chars"] == 200
    assert achievements["metrics"]["reading_pages"] == 2
    assert achievements["metrics"]["reading_documents"] == 1


def test_model_profile_saves_masked_api_key() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/learning/model-profiles",
            json={
                "name": "测试模型",
                "provider": "custom",
                "model": "test-chat",
                "base_url": "https://example.invalid/v1",
                "official_url": "",
                "note": "",
                "api_key": "sk-test-secret-1234",
            },
        )
        profiles = client.get("/api/v1/learning/model-profiles").json()

    assert response.status_code == 200
    assert profiles["items"][0]["name"] == "测试模型"
    assert "sk-test-secret-1234" not in str(profiles)
    assert profiles["items"][0]["key_masked"].endswith("1234")
