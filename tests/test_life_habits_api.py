from __future__ import annotations

import sqlite3
import base64
import io
import zipfile
from datetime import date

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.life.service import LifeService
from app.main import create_app


def _user(user_id: str = "habit-user") -> AuthUser:
    return AuthUser(
        user_id=user_id,
        username=user_id,
        name=user_id,
        role="student",
        anonymous=False,
    )


def _client(user: AuthUser | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user or _user()
    return TestClient(app)


def _boolean_payload(name: str) -> dict[str, object]:
    return {
        "name": name,
        "type": "boolean",
        "question": "今天完成了吗？",
        "description": "用于 API 测试",
        "color": "#2D7560",
        "frequency_numerator": 1,
        "frequency_denominator": 1,
        "target_type": "at_least",
        "category": "学习",
        "reminder": {
            "hour": 20,
            "minute": 30,
            "days": [0, 1, 2, 3, 4, 5, 6],
        },
    }


def test_create_read_update_archive_and_user_isolation() -> None:
    name = f"复习英语-{date.today().isoformat()}"
    with _client() as client:
        created = client.post("/api/v1/life/habits", json=_boolean_payload(name))
        assert created.status_code == 200, created.text
        habit = created.json()
        assert habit["name"] == name
        assert habit["type"] == "boolean"
        assert habit["frequency"] == {
            "numerator": 1,
            "denominator": 1,
            "label": "每天",
        }
        assert habit["reminder"]["days"] == [0, 1, 2, 3, 4, 5, 6]

        fetched = client.get(f"/api/v1/life/habits/{habit['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["category"] == "学习"

        updated = client.patch(
            f"/api/v1/life/habits/{habit['id']}",
            json={"name": f"{name}-已编辑", "color": "#B14848"},
        )
        assert updated.status_code == 200
        assert updated.json()["name"].endswith("-已编辑")
        assert updated.json()["color"] == "#B14848"

        archived = client.post(
            "/api/v1/life/habits/archive",
            json={"ids": [habit["id"]], "archived": True},
        )
        assert archived.status_code == 200
        assert client.get(f"/api/v1/life/habits/{habit['id']}").json()["archived"] is True

    with _client(_user("other-user")) as other:
        assert other.get(f"/api/v1/life/habits/{habit['id']}").status_code == 404


def test_create_numerical_habit_with_period_target() -> None:
    payload = {
        "name": "每周跑步",
        "type": "numerical",
        "question": "这周跑了多少公里？",
        "unit": "公里",
        "target_value": 15,
        "target_type": "at_least",
        "frequency_numerator": 3,
        "frequency_denominator": 7,
        "category": "健康",
    }
    with _client(_user("numerical-user")) as client:
        response = client.post("/api/v1/life/habits", json=payload)
        assert response.status_code == 200, response.text
        habit = response.json()
        assert habit["type"] == "numerical"
        assert habit["unit"] == "公里"
        assert habit["target_value"] == 15
        assert habit["frequency"]["numerator"] == 3
        assert habit["frequency"]["denominator"] == 7


def test_legacy_checkins_are_migrated_to_habit_entries(tmp_path) -> None:
    db_path = tmp_path / "life.db"
    database = sqlite3.connect(db_path)
    database.executescript(
        """
        CREATE TABLE life_habits (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE life_checkins (
            habit_id TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            checkin_date TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY(habit_id, checkin_date)
        );
        """
    )
    database.execute(
        "INSERT INTO life_habits(id, owner_id, name, created_at) VALUES(?,?,?,?)",
        ("legacy-habit", "habit-user", "旧习惯", "2026-01-01T00:00:00+00:00"),
    )
    database.execute(
        "INSERT INTO life_checkins VALUES(?,?,?,?,?)",
        ("legacy-habit", "habit-user", "2026-12-03", "旧备注", "2026-12-03T00:00:00+00:00"),
    )
    database.commit()
    database.close()

    service = LifeService(db_path)
    habit = service.get_habit(_user(), "legacy-habit")
    assert habit["name"] == "旧习惯"
    assert habit["archived"] is False
    entries = service.habit_entries(_user(), "legacy-habit", "2026-12-03", "2026-12-03")
    assert entries["items"][0]["value"] == 2
    assert entries["items"][0]["notes"] == "旧备注"


def test_entry_states_numeric_values_notes_and_backfill() -> None:
    with _client(_user("entry-user")) as client:
        boolean = client.post(
            "/api/v1/life/habits",
            json=_boolean_payload("补录测试"),
        ).json()
        url = f"/api/v1/life/habits/{boolean['id']}/entries/2026-12-01"
        saved = client.put(url, json={"state": "yes", "notes": "完成得很好"})
        assert saved.status_code == 200, saved.text
        assert saved.json()["value"] == 2
        assert saved.json()["notes"] == "完成得很好"

        skipped = client.put(url, json={"state": "skip", "notes": "外出请假"})
        assert skipped.status_code == 200
        assert skipped.json()["value"] == 3
        assert skipped.json()["notes"] == "外出请假"

        listed = client.get(
            f"/api/v1/life/habits/{boolean['id']}/entries"
            "?start=2026-12-01&end=2026-12-02"
        )
        assert listed.status_code == 200
        assert listed.json()["total"] == 1

        numerical = client.post(
            "/api/v1/life/habits",
            json={
                "name": "喝水",
                "type": "numerical",
                "target_value": 2,
                "unit": "升",
            },
        ).json()
        numeric = client.put(
            f"/api/v1/life/habits/{numerical['id']}/entries/2026-12-01",
            json={"state": "yes", "numeric_value": 1.75},
        )
        assert numeric.status_code == 200
        assert numeric.json()["value"] == 1750
        assert numeric.json()["numeric_value"] == 1.75


def test_reorder_and_bulk_delete_are_owner_scoped() -> None:
    with _client(_user("bulk-user")) as client:
        first = client.post("/api/v1/life/habits", json=_boolean_payload("习惯一")).json()
        second = client.post("/api/v1/life/habits", json=_boolean_payload("习惯二")).json()
        reordered = client.post(
            "/api/v1/life/habits/reorder",
            json={"ids": [second["id"], first["id"]]},
        )
        assert reordered.status_code == 200
        assert reordered.json()["ids"] == [second["id"], first["id"]]

        deleted = client.request(
            "DELETE",
            "/api/v1/life/habits/bulk",
            json={"ids": [first["id"], second["id"]]},
        )
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] == 2


def test_habit_list_searches_sorts_filters_and_includes_entries() -> None:
    user = _user("list-user")
    with _client(user) as client:
        reading = client.post(
            "/api/v1/life/habits",
            json={
                **_boolean_payload("阅读"),
                "question": "今天读了专业书吗？",
                "category": "学习",
            },
        ).json()
        running = client.post(
            "/api/v1/life/habits",
            json={
                "name": "跑步",
                "type": "numerical",
                "unit": "公里",
                "target_value": 3,
                "category": "健康",
                "question": "今天跑了多远？",
            },
        ).json()
        client.put(
            f"/api/v1/life/habits/{reading['id']}/entries/2026-12-04",
            json={"state": "yes", "notes": "读了一章"},
        )
        client.put(
            f"/api/v1/life/habits/{running['id']}/entries/2026-12-04",
            json={"state": "yes", "numeric_value": 5},
        )

        searched = client.get(
            "/api/v1/life/habits?days=7&query=专业书&end=2026-12-04"
        )
        assert searched.status_code == 200, searched.text
        payload = searched.json()
        assert payload["days"] == 7
        assert [item["name"] for item in payload["items"]] == ["阅读"]
        assert payload["items"][0]["entries"]["2026-12-04"]["notes"] == "读了一章"

        sorted_payload = client.get(
            "/api/v1/life/habits?days=7&sort=name&end=2026-12-04"
        ).json()
        assert [item["name"] for item in sorted_payload["items"]] == ["跑步", "阅读"]

        completed = client.get(
            "/api/v1/life/habits?days=7&status=completed&end=2026-12-04"
        ).json()
        assert {item["name"] for item in completed["items"]} == {"阅读", "跑步"}
        assert all(item["today_status"] != "pending" for item in completed["items"])


def test_habit_detail_contains_loop_equivalent_analytics() -> None:
    user = _user("detail-user")
    with _client(user) as client:
        habit = client.post(
            "/api/v1/life/habits",
            json={
                **_boolean_payload("晨间冥想"),
                "frequency_numerator": 3,
                "frequency_denominator": 7,
            },
        ).json()
        for day in range(1, 5):
            client.put(
                f"/api/v1/life/habits/{habit['id']}/entries/2026-12-0{day}",
                json={"state": "yes"},
            )
        detail = client.get(
            f"/api/v1/life/habits/{habit['id']}/detail?end=2026-12-04"
        )
        assert detail.status_code == 200, detail.text
        body = detail.json()
        for key in ("overview", "targets", "scores", "bars", "history", "streaks", "weekday_frequency"):
            assert key in body
        assert body["overview"]["total_completions"] == 4
        assert body["overview"]["score"] > 0
        assert "month_diff" in body["overview"]
        assert "year_diff" in body["overview"]
        assert len(body["streaks"]) >= 1
        assert body["streaks"][0]["length"] == 4


def test_habit_preferences_round_trip_per_user() -> None:
    user = _user("preferences-user")
    with _client(user) as client:
        defaults = client.get("/api/v1/life/habits/preferences")
        assert defaults.status_code == 200
        assert defaults.json() == {
            "single_click": True,
            "skip_enabled": True,
            "unknown_enabled": False,
            "midnight_delay": False,
            "first_weekday": 0,
            "animations": True,
            "hide_completed": False,
            "oldest_first": False,
        }

        updated = client.put(
            "/api/v1/life/habits/preferences",
            json={
                "single_click": False,
                "skip_enabled": False,
                "unknown_enabled": True,
                "midnight_delay": True,
                "first_weekday": 6,
                "animations": False,
                "hide_completed": True,
                "oldest_first": True,
            },
        )
        assert updated.status_code == 200
        persisted = client.get("/api/v1/life/habits/preferences").json()
        assert persisted["first_weekday"] == 6
        assert persisted["hide_completed"] is True
        assert persisted["oldest_first"] is True

    with _client(_user("other-preferences-user")) as other:
        assert other.get("/api/v1/life/habits/preferences").json()["skip_enabled"] is True


def test_habit_json_and_csv_exports_include_real_records() -> None:
    with _client(_user("export-user")) as client:
        habit = client.post("/api/v1/life/habits", json=_boolean_payload("导出测试")).json()
        client.put(
            f"/api/v1/life/habits/{habit['id']}/entries/2026-12-04",
            json={"state": "yes", "notes": "真实备注"},
        )
        exported = client.get("/api/v1/life/habits/export.json")
        assert exported.status_code == 200
        assert exported.json()["habits"][0]["name"] == "导出测试"
        assert exported.json()["entries"][0]["notes"] == "真实备注"

        csv_export = client.get("/api/v1/life/habits/export.csv")
        assert csv_export.status_code == 200
        with zipfile.ZipFile(io.BytesIO(csv_export.content)) as archive:
            assert "Habits.csv" in archive.namelist()
            assert "Entries.csv" in archive.namelist()
            assert "导出测试" in archive.read("Habits.csv").decode("utf-8-sig")
            assert "真实备注" in archive.read("Entries.csv").decode("utf-8-sig")


def test_loop_database_import_maps_habits_and_repetitions(tmp_path) -> None:
    loop_db = tmp_path / "loop.db"
    database = sqlite3.connect(loop_db)
    database.executescript(
        """
        CREATE TABLE Habits (
            id INTEGER PRIMARY KEY,
            name TEXT,
            description TEXT,
            question TEXT,
            freq_num INTEGER,
            freq_den INTEGER,
            color INTEGER,
            position INTEGER,
            reminder_hour INTEGER,
            reminder_min INTEGER,
            reminder_days INTEGER,
            archived INTEGER,
            type INTEGER,
            target_value REAL,
            target_type INTEGER,
            unit TEXT,
            uuid TEXT,
            category TEXT
        );
        CREATE TABLE Repetitions (
            id INTEGER PRIMARY KEY,
            habit INTEGER,
            timestamp INTEGER,
            value INTEGER,
            notes TEXT
        );
        """
    )
    database.execute(
        "INSERT INTO Habits VALUES(1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "来自 Loop",
            "导入说明",
            "今天完成了吗？",
            3,
            7,
            8,
            0,
            20,
            30,
            127,
            0,
            0,
            0,
            0,
            "",
            "loop-uuid",
            "学习",
        ),
    )
    database.execute(
        "INSERT INTO Repetitions VALUES(1,1,?,?,?)",
        (1796342400000, 2, "Loop 备注"),
    )
    database.commit()
    database.close()
    encoded = base64.b64encode(loop_db.read_bytes()).decode("ascii")

    with _client(_user("loop-import-user")) as client:
        imported = client.post(
            "/api/v1/life/habits/import/loop",
            json={"filename": "loop.db", "content_base64": encoded},
        )
        assert imported.status_code == 200, imported.text
        payload = imported.json()
        assert payload["habits"] == 1
        assert payload["entries"] == 1
        habits = client.get("/api/v1/life/habits?days=7&end=2026-12-04").json()
        assert habits["items"][0]["name"] == "来自 Loop"
        assert habits["items"][0]["category"] == "学习"


def test_hide_completed_counts_are_kept_before_filtering() -> None:
    with _client(_user("hide-completed-user")) as client:
        completed = client.post(
            "/api/v1/life/habits",
            json=_boolean_payload("已完成习惯"),
        ).json()
        client.post("/api/v1/life/habits", json=_boolean_payload("待记录习惯"))
        client.put(
            f"/api/v1/life/habits/{completed['id']}/entries/2026-12-04",
            json={"state": "yes"},
        )
        response = client.get(
            "/api/v1/life/habits?end=2026-12-04&hide_completed=true"
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert [item["name"] for item in payload["items"]] == ["待记录习惯"]
        assert payload["matched_total"] == 2
        assert payload["matched_completed"] == 1


def test_generic_habitbull_csv_import_maps_boolean_and_numeric_history() -> None:
    content = (
        "HabitName,HabitDescription,HabitCategory,Date,Value,Notes\n"
        "阅读,每天读书,学习,2026-12-01,1,读完一章\n"
        "阅读,每天读书,学习,2026-12-02,3,读了三章\n"
        "晨跑,跑步,健康,2026-12-01,1,\n"
    ).encode("utf-8")
    encoded = base64.b64encode(content).decode("ascii")
    with _client(_user("habitbull-user")) as client:
        imported = client.post(
            "/api/v1/life/habits/import",
            json={"filename": "habitbull.csv", "content_base64": encoded},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["source"] == "habitbull"
        assert imported.json()["habits"] == 2
        assert imported.json()["entries"] == 3
        listing = client.get(
            "/api/v1/life/habits?days=7&end=2026-12-04&sort=name"
        ).json()
        by_name = {item["name"]: item for item in listing["items"]}
        assert by_name["阅读"]["type"] == "numerical"
        assert by_name["阅读"]["entries"]["2026-12-02"]["numeric_value"] == 3
        assert by_name["晨跑"]["entries"]["2026-12-01"]["state"] == "yes"


def test_generic_tickmate_database_import_preserves_groups_and_ticks(tmp_path) -> None:
    source = tmp_path / "tickmate.db"
    database = sqlite3.connect(source)
    database.executescript(
        """
        CREATE TABLE tracks (_id INTEGER PRIMARY KEY, name TEXT, description TEXT);
        CREATE TABLE groups (_id INTEGER PRIMARY KEY, name TEXT, "order" INTEGER);
        CREATE TABLE track2groups (_track_id INTEGER, _group_id INTEGER);
        CREATE TABLE ticks (_track_id INTEGER, year INTEGER, month INTEGER, day INTEGER);
        """
    )
    database.execute("INSERT INTO tracks VALUES(1, '拉伸', '睡前拉伸')")
    database.execute("INSERT INTO groups VALUES(1, '健康', 0)")
    database.execute("INSERT INTO track2groups VALUES(1, 1)")
    database.execute("INSERT INTO ticks VALUES(1, 2026, 11, 4)")
    database.commit()
    database.close()
    encoded = base64.b64encode(source.read_bytes()).decode("ascii")

    with _client(_user("tickmate-user")) as client:
        imported = client.post(
            "/api/v1/life/habits/import",
            json={"filename": "tickmate.db", "content_base64": encoded},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["source"] == "tickmate"
        listing = client.get("/api/v1/life/habits?days=7&end=2026-12-04").json()
        habit = listing["items"][0]
        assert habit["name"] == "拉伸"
        assert habit["category"] == "健康"
        assert habit["entries"]["2026-12-04"]["state"] == "yes"


def test_generic_rewire_database_import_maps_frequency_and_reminder(tmp_path) -> None:
    source = tmp_path / "rewire.db"
    database = sqlite3.connect(source)
    database.executescript(
        """
        CREATE TABLE UNIT (_id INTEGER PRIMARY KEY);
        CREATE TABLE habits (
            _id INTEGER PRIMARY KEY,
            name TEXT,
            description TEXT,
            schedule INTEGER,
            active_days TEXT,
            repeating_count INTEGER,
            days INTEGER,
            period INTEGER
        );
        CREATE TABLE reminders (habit_id INTEGER, time INTEGER, active_days TEXT);
        CREATE TABLE CHECKINS (habit_id INTEGER, date TEXT, type INTEGER);
        """
    )
    database.execute(
        "INSERT INTO habits VALUES(1, '早起', '', 0, '0,2,4', 1, 1, 0)"
    )
    database.execute("INSERT INTO reminders VALUES(1, 480, '0,1,2,3,4')")
    database.execute("INSERT INTO CHECKINS VALUES(1, '20261204', 2)")
    database.commit()
    database.close()
    encoded = base64.b64encode(source.read_bytes()).decode("ascii")

    with _client(_user("rewire-user")) as client:
        imported = client.post(
            "/api/v1/life/habits/import",
            json={"filename": "rewire.db", "content_base64": encoded},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["source"] == "rewire"
        listing = client.get("/api/v1/life/habits?days=7&end=2026-12-04").json()
        habit = listing["items"][0]
        assert habit["frequency"]["numerator"] == 3
        assert habit["frequency"]["denominator"] == 7
        assert habit["reminder"]["hour"] == 8
        assert habit["entries"]["2026-12-04"]["state"] == "yes"


def test_rename_category_updates_only_owned_habits() -> None:
    with _client(_user("category-user")) as client:
        client.post(
            "/api/v1/life/habits",
            json={**_boolean_payload("分类习惯一"), "category": "旧分类"},
        )
        client.post(
            "/api/v1/life/habits",
            json={**_boolean_payload("分类习惯二"), "category": "旧分类"},
        )
        renamed = client.put(
            "/api/v1/life/habits/categories",
            json={"old_name": "旧分类", "new_name": "新分类"},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["updated"] == 2
        listing = client.get("/api/v1/life/habits").json()
        assert "新分类" in listing["categories"]
        assert "旧分类" not in listing["categories"]


def test_habit_json_round_trip_restores_habits_entries_and_preferences() -> None:
    source_user = _user("json-source-user")
    with _client(source_user) as source:
        habit = source.post("/api/v1/life/habits", json=_boolean_payload("JSON 往返")).json()
        source.put(
            f"/api/v1/life/habits/{habit['id']}/entries/2026-12-04",
            json={"state": "yes", "notes": "可恢复备注"},
        )
        source.put(
            "/api/v1/life/habits/preferences",
            json={"skip_enabled": False, "first_weekday": 6},
        )
        exported = source.get("/api/v1/life/habits/export.json").json()

    target_user = _user("json-target-user")
    with _client(target_user) as target:
        imported = target.post("/api/v1/life/habits/import/json", json=exported)
        assert imported.status_code == 200, imported.text
        restored = target.get("/api/v1/life/habits/export.json").json()
        assert restored["habits"][0]["name"] == "JSON 往返"
        assert restored["entries"][0]["notes"] == "可恢复备注"
        assert restored["preferences"]["skip_enabled"] is False
        assert restored["preferences"]["first_weekday"] == 6
