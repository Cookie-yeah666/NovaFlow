from __future__ import annotations

import sqlite3

from app.config import Settings
from app.demo.judge_seed import SEED_VERSION, seed_judge_demo
from app.deps import StudyForgeContainer


def test_judge_demo_seed_is_complete_idempotent_and_owner_scoped(tmp_path) -> None:
    container = StudyForgeContainer(
        Settings(
            data_dir=tmp_path / "judge-demo",
            judge_demo_seed_enabled=True,
        )
    )
    first = seed_judge_demo(container, "admin123")
    with sqlite3.connect(container.settings.learning_db_path) as db:
        db.execute(
            "UPDATE judge_demo_seed_runs SET seed_version = 'judge-demo-old' "
            "WHERE owner_id = 'admin123'"
        )
    second = seed_judge_demo(container, "admin123")
    third = seed_judge_demo(container, "admin123")

    assert first["already_seeded"] is False
    assert second["already_seeded"] is False
    assert second["upgrade"] is True
    assert third["already_seeded"] is True
    assert third["version"] == SEED_VERSION
    assert len(container.learning_store.list_tasks("admin123")) == 6
    assert len(container.learning_store.list_courses("admin123")) == 4
    assert len(container.learning_store.list_libraries("admin123")) == 1
    assert len(container.library.list_documents("admin123")) == 3
    assert container.exam_store.stats("admin123")["by_kind"] == {
        "wrong": 4,
        "bank": 6,
    }
    assert len(container.literature.bootstrap("admin123")["saved"]) == 3
    assert len(
        [
            item
            for item in container.literature.bootstrap("admin123")["items"]
            if item.get("is_local")
        ]
    ) == 3
    agents = container.agent.list_workspaces("admin123")
    assert len(agents) == 1
    assert agents[0]["name"] == "C++ 奇偶判断实验"
    cpp_conversation = container.learning_store.get_ai_conversation(
        "judge-demo-cpp-session", "admin123"
    )
    assert cpp_conversation is not None
    assert cpp_conversation["title"] == "生成 C++ 奇偶判断程序"
    assert len(cpp_conversation["messages"]) == 2
    assert "value % 2 == 0" in cpp_conversation["messages"][1]["content"]
    assert container.agent.store.list_tasks(
        "admin123", conversation_id="judge-demo-cpp-session"
    )[0]["status"] == "completed"
    assert container.exam_store.list_questions("admin123", kind="bank")["total"] == 6
    assert container.learning_store.list_tasks("ordinary-user") == []
    assert container.library.list_documents("ordinary-user") == []
    assert container.exam_store.stats("ordinary-user")["total"] == 0
