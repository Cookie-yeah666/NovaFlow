from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.models import AuthUser
from app.auth.dependencies import get_current_user
from app.main import create_app
from app.office.service import OfficeError, OfficeService


def student(
    user_id: str = "user-a",
    student_id: str = "2025001001",
    college: str = "计算机科学与技术学院",
) -> AuthUser:
    return AuthUser(
        user_id=user_id,
        username=student_id,
        name="陈明" if user_id == "user-a" else "李清",
        display_name="陈明" if user_id == "user-a" else "李清",
        role="student",
        student_id=student_id,
        external_student_id=student_id,
        college=college,
        anonymous=False,
    )


def staff(role: str, user_id: str | None = None) -> AuthUser:
    user_id = user_id or f"{role}-1"
    return AuthUser(
        user_id=user_id,
        username=user_id,
        name="王老师" if role == "counselor" else "学院负责人",
        display_name="王老师" if role == "counselor" else "学院负责人",
        role=role,
        college="计算机科学与技术学院",
        anonymous=False,
    )


@pytest.fixture()
def office(tmp_path: Path) -> OfficeService:
    return OfficeService(tmp_path / "office.db")


def test_shell_exposes_study_office_switcher_and_assets() -> None:
    with TestClient(create_app()) as client:
        body = client.get("/app").text
        script = client.get("/static/office.js")
        styles = client.get("/static/office.css")

    assert 'data-workspace-mode="study"' in body
    assert 'data-workspace-mode="office"' in body
    assert 'id="office-nav"' in body
    assert "/static/office.js" in body
    assert "/static/office.css" in body
    assert "校园首页" in body
    assert 'data-office-section="services"' in body
    assert 'data-learning-group="research"' in body
    assert script.status_code == 200
    assert styles.status_code == 200
    assert "/api/v1/office" in script.text


def test_card_reissue_generates_receipt_and_is_idempotent(
    office: OfficeService,
) -> None:
    user = student()
    order = office.start_workflow(
        user,
        workflow_type="card_reissue",
        fields={"student_id": user.external_student_id, "campus": "独墅湖"},
    )
    assert order["status"] == "awaiting_confirm"
    assert order["result"]["fee"] == 20

    duplicate = office.start_workflow(
        user,
        workflow_type="card_reissue",
        fields={"student_id": user.external_student_id, "campus": "独墅湖"},
    )
    assert duplicate["id"] == order["id"]

    completed = office.confirm_workorder(user, order["id"], "confirm")
    assert completed["status"] == "completed"
    assert completed["receipt_number"].startswith("CARD")
    assert "回执" in completed["result"]["message"]


def test_network_repair_flow_creates_receipt(office: OfficeService) -> None:
    user = student()
    order = office.start_workflow(
        user,
        workflow_type="network_repair",
        fields={
            "student_id": user.external_student_id,
            "campus": "天赐庄",
            "repair_category": "WiFi",
            "description": "宿舍无线网络能连接但无法访问网页，已重启路由器。",
        },
    )
    assert order["status"] == "awaiting_confirm"
    completed = office.confirm_workorder(user, order["id"], "confirm")
    assert completed["status"] == "completed"
    assert completed["receipt_number"].startswith("RPR")
    assert "已派单" in completed["result"]["message"]


def test_leave_requires_two_level_approval_and_supports_return(
    office: OfficeService,
) -> None:
    owner = student()
    counselor = staff("counselor")
    college = staff("college")
    order = office.start_workflow(
        owner,
        workflow_type="leave_request",
        fields={
            "student_id": owner.external_student_id,
            "campus": "天赐庄",
            "leave_days": 5,
            "reason": "参加学院组织的校外学科竞赛。",
        },
    )
    assert order["status"] == "awaiting_approval"
    assert order["approval_role"] == "counselor"
    assert office.approval_queue(counselor)[0]["id"] == order["id"]

    after_counselor = office.act_on_approval(
        counselor,
        order["id"],
        approved=True,
        note="同意，注意课程安排。",
    )
    assert after_counselor["status"] == "awaiting_approval"
    assert after_counselor["approval_role"] == "college"

    approved = office.act_on_approval(
        college,
        order["id"],
        approved=True,
        note="学院同意。",
    )
    assert approved["status"] == "completed"
    assert approved["receipt_number"].startswith("LVE")

    returned = office.return_from_leave(owner, order["id"])
    assert returned["result"]["returned_at"]


def test_student_workorders_are_isolated(office: OfficeService) -> None:
    owner = student()
    other = student("user-b", "2025001002", "商学院")
    order = office.start_workflow(
        owner,
        workflow_type="card_reissue",
        fields={"student_id": owner.external_student_id, "campus": "阳澄湖"},
    )
    assert office.list_workorders(other) == []
    with pytest.raises(OfficeError) as exc:
        office.get_workorder(other, order["id"])
    assert exc.value.status_code == 403


def test_knowledge_lost_found_and_feedback(office: OfficeService) -> None:
    user = student()
    result = office.knowledge_search("补办校园卡多少钱")
    assert result["results"]
    assert any("20 元" in item["content"] for item in result["results"])

    lost = office.create_lost_found(
        user,
        kind="lost",
        campus="独墅湖",
        title="寻找白色耳机充电盒",
        keywords="白色 耳机 充电盒",
        place="炳麟图书馆三楼",
    )
    assert lost["is_mine"] is True
    found = office.create_lost_found(
        student("user-b", "2025001002", "商学院"),
        kind="found",
        campus="独墅湖",
        title="捡到白色耳机充电盒",
        keywords="白色 耳机 充电盒",
    )
    listing = office.list_lost_found(user, campus="独墅湖")
    assert any(match["lost"]["id"] == lost["id"] for match in listing["matches"])
    assert any(item["id"] == found["id"] for item in listing["items"])

    feedback = office.create_feedback(
        user,
        category="校园设施",
        content="图书馆三楼插座数量不足，希望增加。",
        anonymous=True,
    )
    assert feedback["created"] is True
    assert office.list_feedback(user)["items"][0]["anonymous"] is True


def test_handoff_queue_requires_staff_and_notifies_student(
    office: OfficeService,
) -> None:
    user = student()
    session = office.create_session(user, "人工协助")
    workorder = office.create_handoff(user, session["id"], "需要人工确认办理材料")

    with pytest.raises(OfficeError):
        office.handoff_queue(user)

    counselor = staff("counselor")
    queue = office.handoff_queue(counselor)
    assert queue[0]["id"] == workorder["id"]
    office.claim_handoff(counselor, workorder["id"])
    resolved = office.resolve_handoff(
        counselor,
        workorder["id"],
        note="已电话联系学生并补充材料说明。",
    )
    assert resolved["status"] == "completed"
    notifications = office.list_notifications(user)
    assert notifications["items"][0]["title"] == "人工处理完成"


def test_office_chat_separates_policy_question_from_workflow(
    office: OfficeService,
) -> None:
    user = student()
    response = office.send_message(user, message="请假 5 天怎么审批？")
    assert response["intent"] == "qa"
    assert response["workorder"] is None
    assert response["message"]["content"]


def test_leave_can_be_withdrawn_before_approval(office: OfficeService) -> None:
    user = student()
    order = office.start_workflow(
        user,
        workflow_type="leave_request",
        fields={
            "student_id": user.external_student_id,
            "campus": "未来校区",
            "leave_days": 2,
            "reason": "参加家庭重要事务。",
        },
    )
    withdrawn = office.withdraw_leave(user, order["id"])
    assert withdrawn["status"] == "cancelled"
    assert withdrawn["result"]["withdrawn"] is True


def test_staff_tools_cover_directory_evaluation_and_system(
    office: OfficeService,
) -> None:
    owner = student()
    counselor = staff("counselor")
    office.start_workflow(
        owner,
        workflow_type="network_repair",
        fields={
            "student_id": owner.external_student_id,
            "campus": "独墅湖",
            "repair_category": "网络",
            "description": "无线网络无法访问校内网站。",
        },
    )
    directory = office.directory(counselor)
    assert directory["items"][0]["student_id_masked"] == "202****001"

    evaluation = office.evaluation(counselor)
    assert evaluation["dataset_size"] == 10
    assert evaluation["hit_rate"] >= 0.8

    status = office.system_status(counselor)
    assert status["status"] == "ok"
    assert status["privacy"]["learning_tables_used"] is False

    with pytest.raises(OfficeError):
        office.directory(owner)

    anonymous = AuthUser(
        user_id="anonymous",
        username="anonymous",
        role="admin",
        anonymous=True,
    )
    assert office.overview(anonymous)["user"]["is_staff"] is False
    with pytest.raises(OfficeError):
        office.directory(anonymous)


def test_office_staff_api_is_role_gated() -> None:
    app = create_app()
    counselor = staff("counselor")
    app.dependency_overrides[get_current_user] = lambda: counselor
    with TestClient(app) as client:
        evaluation = client.get("/api/v1/office/evaluation")
        status = client.get("/api/v1/office/system/status")
        directory = client.get("/api/v1/office/directory")

    assert evaluation.status_code == 200
    assert evaluation.json()["dataset_size"] == 10
    assert status.status_code == 200
    assert status.json()["database_scope"] == "isolated-office-db"
    assert directory.status_code == 200

    app.dependency_overrides[get_current_user] = lambda: student()
    with TestClient(app) as client:
        forbidden = client.get("/api/v1/office/directory")
    assert forbidden.status_code == 403
