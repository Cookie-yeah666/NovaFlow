from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.main import create_app


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/v1/experience/login",
        json={"student_id": "2527405091", "password": "740591"},
    )
    assert response.status_code == 200


def _cleanup_courses(client: TestClient, *prefixes: str) -> None:
    items = client.get("/api/v1/learning/courses").json().get("items", [])
    for item in items:
        if any(str(item.get("name", "")).startswith(prefix) for prefix in prefixes):
            client.delete(f"/api/v1/learning/courses/{item['id']}")


def _course(
    name: str,
    *,
    teacher: str = "张老师",
    course_code: str = "CS101",
    teaching_class: str = "01",
    weekday: int = 1,
    start: str = "08:00",
    end: str = "09:40",
    week_numbers: list[int] | None = None,
) -> dict:
    return {
        "name": name,
        "teacher": teacher,
        "course_code": course_code,
        "teaching_class": teaching_class,
        "weekday": weekday,
        "start_time": start,
        "end_time": end,
        "location": "计算机楼302",
        "weeks": "",
        "week_parity": "all",
        "note": "老师的补充说明",
        "credits": 3,
        "sessions": [
            {
                "weekday": weekday,
                "start_time": start,
                "end_time": end,
                "location": "计算机楼302",
            }
        ],
        "week_numbers": week_numbers if week_numbers is not None else list(range(1, 19)),
    }


def test_same_course_sessions_are_merged_into_one_course() -> None:
    unique = uuid.uuid4().hex[:6]
    name = f"数据结构-{unique}"
    with TestClient(create_app()) as client:
        _login(client)
        _cleanup_courses(client, "")
        first = client.post("/api/v1/learning/courses", json=_course(name))
        second = client.post(
            "/api/v1/learning/courses",
            json=_course(name, weekday=3, start="10:00", end="11:40"),
        )
        courses = client.get("/api/v1/learning/courses").json()["items"]

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]
    matching = [item for item in courses if item["name"] == name]
    assert len(matching) == 1
    sessions = matching[0]["sessions"]
    assert {(item["weekday"], item["start_time"]) for item in sessions} == {
        (1, "08:00"),
        (3, "10:00"),
    }


def test_same_name_with_different_teacher_or_class_is_not_merged() -> None:
    unique = uuid.uuid4().hex[:6]
    test_weeks = [40 + int(unique[:2], 16) % 15]
    name = f"高等数学-{unique}"
    with TestClient(create_app()) as client:
        _login(client)
        _cleanup_courses(client, "")
        first = client.post(
            "/api/v1/learning/courses",
            json=_course(name, week_numbers=test_weeks),
        )
        second = client.post(
            "/api/v1/learning/courses",
            json=_course(name, teacher="李老师", weekday=2, week_numbers=test_weeks),
        )
        third = client.post(
            "/api/v1/learning/courses",
            json=_course(
                name,
                teaching_class="02",
                weekday=5,
                week_numbers=test_weeks,
            ),
        )
        courses = client.get("/api/v1/learning/courses").json()["items"]

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 200
    assert len({first.json()["id"], second.json()["id"], third.json()["id"]}) == 3
    assert len([item for item in courses if item["name"] == name]) == 3


def test_overlapping_course_time_is_rejected_with_actionable_conflict() -> None:
    unique = uuid.uuid4().hex[:6]
    test_weeks = [40 + int(unique[:2], 16) % 15]
    with TestClient(create_app()) as client:
        _login(client)
        for item in client.get("/api/v1/learning/courses").json().get("items", []):
            client.delete(f"/api/v1/learning/courses/{item['id']}")
        first = client.post(
            "/api/v1/learning/courses",
            json=_course(
                f"操作系统-{unique}",
                course_code=f"OS-{unique}",
                week_numbers=test_weeks,
            ),
        )
        conflict = client.post(
            "/api/v1/learning/courses",
            json=_course(
                f"数据库-{unique}",
                course_code=f"DB-{unique}",
                start="09:00",
                end="10:40",
                week_numbers=test_weeks,
            ),
        )
        adjacent = client.post(
            "/api/v1/learning/courses",
            json=_course(
                f"计算机网络-{unique}",
                course_code=f"NET-{unique}",
                start="09:40",
                end="11:20",
                week_numbers=test_weeks,
            ),
        )

    assert first.status_code == 200
    assert conflict.status_code == 409
    detail = conflict.json()["detail"]
    assert detail["code"] == "course_time_conflict"
    assert detail["conflict"]["course_name"] == f"操作系统-{unique}"
    assert adjacent.status_code == 200


def test_editing_a_course_into_an_existing_slot_is_rejected() -> None:
    unique = uuid.uuid4().hex[:6]
    test_weeks = [40 + int(unique[:2], 16) % 15]
    with TestClient(create_app()) as client:
        _login(client)
        for item in client.get("/api/v1/learning/courses").json().get("items", []):
            client.delete(f"/api/v1/learning/courses/{item['id']}")
        first = client.post(
            "/api/v1/learning/courses",
            json=_course(
                f"编译原理-{unique}",
                course_code=f"C-{unique}",
                week_numbers=test_weeks,
            ),
        )
        second = client.post(
            "/api/v1/learning/courses",
            json=_course(
                f"软件工程-{unique}",
                course_code=f"SE-{unique}",
                weekday=2,
                start="12:30",
                end="13:30",
                week_numbers=test_weeks,
            ),
        )
        assert second.status_code == 200, second.text
        update = client.patch(
            f"/api/v1/learning/courses/{second.json()['id']}",
            json={
                "sessions": [
                    {
                        "weekday": 1,
                        "start_time": "08:30",
                        "end_time": "09:30",
                        "location": "A101",
                    }
                ],
                "week_numbers": test_weeks,
            },
        )

    assert first.status_code == 200
    assert second.status_code == 200
    assert update.status_code == 409


def test_course_import_uses_the_same_merge_rule() -> None:
    unique = uuid.uuid4().hex[:6]
    course_name = f"数据结构{unique}"
    with TestClient(create_app()) as client:
        _login(client)
        _cleanup_courses(client, "")
        imported = client.post(
            "/api/v1/learning/courses/import",
            json={
                "text": (
                    f"周一 05:00-05:40 {course_name} 计算机楼302\n"
                    f"周三 06:00-06:40 {course_name} 计算机楼205"
                )
            },
        )
        courses = client.get("/api/v1/learning/courses").json()["items"]

    assert imported.status_code == 200, imported.text
    matching = [item for item in courses if item["name"] == course_name]
    assert len(matching) == 1
    assert len(matching[0]["sessions"]) == 2


def test_adjacent_sessions_of_same_course_merge_into_one_block() -> None:
    unique = uuid.uuid4().hex[:6]
    with TestClient(create_app()) as client:
        _login(client)
        _cleanup_courses(client, "")
        created = client.post(
            "/api/v1/learning/courses",
            json={
                "name": f"连续课程-{unique}",
                "teacher": "连续老师",
                "course_code": f"SEQ-{unique}",
                "teaching_class": "01",
                "credits": 2,
                "week_numbers": [45],
                "sessions": [
                    {
                        "weekday": 3,
                        "start_time": "08:00",
                        "end_time": "08:45",
                        "location": "A301",
                        "period_start": 1,
                        "period_end": 1,
                    },
                    {
                        "weekday": 3,
                        "start_time": "08:55",
                        "end_time": "09:40",
                        "location": "A301",
                        "period_start": 2,
                        "period_end": 2,
                    },
                ],
            },
        )

    assert created.status_code == 200, created.text
    sessions = created.json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["start_time"] == "08:00"
    assert sessions[0]["end_time"] == "09:40"


def test_similar_course_names_do_not_merge_by_fuzzy_matching() -> None:
    unique = uuid.uuid4().hex[:6]
    lecture_name = f"数据结构-{unique}"
    practice_name = f"数据结构实践-{unique}"
    with TestClient(create_app()) as client:
        _login(client)
        _cleanup_courses(client, "")
        lecture = client.post(
            "/api/v1/learning/courses",
            json=_course(
                lecture_name,
                course_code=f"DS-{unique}",
                start="08:00",
                end="08:45",
                week_numbers=[47],
            ),
        )
        practice = client.post(
            "/api/v1/learning/courses",
            json=_course(
                practice_name,
                course_code=f"DSP-{unique}",
                start="08:55",
                end="09:40",
                week_numbers=[47],
            ),
        )

    assert lecture.status_code == 200, lecture.text
    assert practice.status_code == 200, practice.text
    assert lecture.json()["id"] != practice.json()["id"]


def test_import_conflict_does_not_leave_partial_courses() -> None:
    unique = uuid.uuid4().hex[:6]
    blocker = f"已占用{unique}"
    new_course = f"新课{unique}"
    conflict_course = f"冲突课{unique}"
    with TestClient(create_app()) as client:
        _login(client)
        _cleanup_courses(client, "")
        existing = client.post(
            "/api/v1/learning/courses",
            json=_course(
                blocker,
                course_code=f"BLOCK-{unique}",
                start="08:00",
                end="09:00",
                week_numbers=[46],
            ),
        )
        assert existing.status_code == 200
        imported = client.post(
            "/api/v1/learning/courses/import",
            json={
                "text": (
                    f"周一 10:00-11:00 {new_course} A101\n"
                    f"周一 08:30-09:30 {conflict_course} A102"
                )
            },
        )
        courses = client.get("/api/v1/learning/courses").json()["items"]

    assert imported.status_code == 409
    names = {item["name"] for item in courses}
    assert new_course not in names
    assert conflict_course not in names
    assert blocker in names
