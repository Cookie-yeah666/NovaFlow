from __future__ import annotations

import json
import hashlib
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from app.auth.models import AuthUser
from app.office import knowledge


STAFF_ROLES = {"counselor", "college", "auditor", "admin", "teacher"}
CAMPUSES = ("天赐庄", "独墅湖", "阳澄湖", "未来校区")
CAMPUS_LOCATIONS = {
    "天赐庄": "天赐庄校区敬文书院一楼校园卡服务中心",
    "独墅湖": "独墅湖校区炳麟图书馆北楼校园卡服务中心",
    "阳澄湖": "阳澄湖校区行政楼 A 座 108",
    "未来校区": "未来校区综合服务大厅",
}
WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
ACTIVE_STATUSES = {
    "draft",
    "awaiting_input",
    "awaiting_confirm",
    "awaiting_approval",
    "in_progress",
    "transferred_human",
}
TERMINAL_STATUSES = {"completed", "cancelled", "failed"}
CONFIRM_WORDS = {"确认", "确认提交", "提交", "可以", "好的", "同意", "继续", "yes", "y"}
CANCEL_WORDS = {"取消", "不办了", "算了", "不要了", "no", "n"}
HANDOFF_WORDS = ("转人工", "人工客服", "找人工", "人工咨询", "联系人工")

SCHEMA = """
CREATE TABLE IF NOT EXISTS office_schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS office_sessions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    owner_name TEXT NOT NULL DEFAULT '',
    owner_college TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    current_workorder_id TEXT,
    variables_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_sessions_owner
    ON office_sessions(owner_id, updated_at);

CREATE TABLE IF NOT EXISTS office_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_messages_session
    ON office_messages(session_id, created_at);

CREATE TABLE IF NOT EXISTS office_workorders (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    owner_name TEXT NOT NULL DEFAULT '',
    owner_college TEXT NOT NULL DEFAULT '',
    session_id TEXT,
    workflow_type TEXT NOT NULL,
    status TEXT NOT NULL,
    current_node TEXT NOT NULL,
    receipt_number TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT NOT NULL DEFAULT '',
    user_inputs_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    node_history_json TEXT NOT NULL DEFAULT '[]',
    approval_role TEXT,
    assignee_id TEXT,
    error_message TEXT,
    handoff_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_workorders_owner
    ON office_workorders(owner_id, updated_at);
CREATE INDEX IF NOT EXISTS ix_office_workorders_status
    ON office_workorders(status, updated_at);
CREATE UNIQUE INDEX IF NOT EXISTS ux_office_workorders_idempotency
    ON office_workorders(idempotency_key)
    WHERE idempotency_key <> '';

CREATE TABLE IF NOT EXISTS office_notifications (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    link TEXT NOT NULL DEFAULT '',
    dedupe_key TEXT NOT NULL DEFAULT '',
    read_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_notifications_owner
    ON office_notifications(owner_id, created_at);

CREATE TABLE IF NOT EXISTS office_lost_found (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    owner_name TEXT NOT NULL DEFAULT '',
    owner_college TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    campus TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    keywords TEXT NOT NULL DEFAULT '',
    place TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '',
    image_data TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_lost_found_campus
    ON office_lost_found(campus, status, created_at);

CREATE TABLE IF NOT EXISTS office_feedback (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    owner_name TEXT NOT NULL DEFAULT '',
    owner_college TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    anonymous INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_feedback_created
    ON office_feedback(created_at);

CREATE TABLE IF NOT EXISTS office_audit (
    id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL,
    actor_name TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL,
    session_id TEXT,
    workorder_id TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_office_audit_created
    ON office_audit(created_at);

CREATE TABLE IF NOT EXISTS office_card_state (
    student_id TEXT PRIMARY KEY,
    lost INTEGER NOT NULL DEFAULT 0,
    reported_at TEXT,
    balance REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS office_counters (
    name TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback


def _owner_id(user: AuthUser) -> str:
    return user.user_id or user.username or "anonymous"


def _student_id(user: AuthUser) -> str:
    return (
        user.external_student_id
        or user.student_id
        or (user.username if user.username.isdigit() else "")
    )


def _is_staff(user: AuthUser) -> bool:
    return user.role in STAFF_ROLES and not user.anonymous


def _normalize_campus(value: str) -> str:
    raw = str(value or "").strip()
    aliases = {
        "天赐庄校区": "天赐庄",
        "独墅湖校区": "独墅湖",
        "阳澄湖校区": "阳澄湖",
    }
    return aliases.get(raw, raw)


class OfficeError(ValueError):
    def __init__(self, message: str, *, code: str = "office_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class OfficeService:
    """Campus affairs domain backed by an isolated SQLite database."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript(SCHEMA)
            db.execute(
                "INSERT OR IGNORE INTO office_schema_meta(key, value) VALUES('schema_version', '1')"
            )

    # ------------------------------------------------------------------ audit
    def record_audit(
        self,
        actor: AuthUser,
        event_type: str,
        *,
        session_id: str | None = None,
        workorder_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        item = {
            "id": _id("audit"),
            "actor_id": _owner_id(actor),
            "actor_name": actor.name,
            "event_type": event_type,
            "session_id": session_id,
            "workorder_id": workorder_id,
            "payload": payload or {},
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO office_audit
                (id, actor_id, actor_name, event_type, session_id, workorder_id,
                 payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["id"],
                    item["actor_id"],
                    item["actor_name"],
                    item["event_type"],
                    item["session_id"],
                    item["workorder_id"],
                    _json(item["payload"]),
                    item["created_at"],
                ),
            )
        return item

    # ------------------------------------------------------------------ sessions
    def create_session(
        self,
        user: AuthUser,
        title: str = "新的校园事务会话",
    ) -> dict[str, Any]:
        now = _now()
        session_id = _id("office-chat")
        clean_title = str(title or "新的校园事务会话").strip()[:80] or "新的校园事务会话"
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO office_sessions
                (id, owner_id, owner_name, owner_college, title, variables_json,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, '{}', ?, ?)
                """,
                (
                    session_id,
                    _owner_id(user),
                    user.name,
                    user.college or "",
                    clean_title,
                    now,
                    now,
                ),
            )
        return self.get_session(user, session_id)

    def _session_row(self, db: sqlite3.Connection, session_id: str) -> sqlite3.Row | None:
        return db.execute(
            "SELECT * FROM office_sessions WHERE id = ?", (session_id,)
        ).fetchone()

    def _can_view_session(self, user: AuthUser, row: sqlite3.Row) -> bool:
        if _is_staff(user):
            if user.role in {"admin", "auditor"}:
                return True
            if user.role in {"counselor", "teacher"}:
                return row["owner_college"] in ("", user.college or "")
            return True
        return row["owner_id"] == _owner_id(user)

    def get_session(self, user: AuthUser, session_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = self._session_row(db, session_id)
            if row is None or not self._can_view_session(user, row):
                raise OfficeError(
                    "会话不存在或无权限",
                    code="office_session_not_found",
                    status_code=404,
                )
            messages = db.execute(
                "SELECT * FROM office_messages WHERE session_id = ? ORDER BY created_at, rowid",
                (session_id,),
            ).fetchall()
        item = dict(row)
        item["variables"] = _loads(item.pop("variables_json"), {})
        item["messages"] = [self._message_dict(message) for message in messages]
        return item

    def list_sessions(
        self,
        user: AuthUser,
        *,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM office_sessions ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(200, limit)),),
            ).fetchall()
        result = []
        for row in rows:
            if not self._can_view_session(user, row):
                continue
            payload = dict(row)
            variables = _loads(payload.pop("variables_json"), {})
            payload["variables"] = variables
            with self._connect() as db:
                payload["message_count"] = int(
                    db.execute(
                        "SELECT COUNT(*) FROM office_messages WHERE session_id = ?",
                        (row["id"],),
                    ).fetchone()[0]
                )
                latest = db.execute(
                    "SELECT content FROM office_messages WHERE session_id = ? "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
            payload["last_message_preview"] = latest["content"][:90] if latest else ""
            result.append(payload)
        return result

    def delete_session(self, user: AuthUser, session_id: str) -> bool:
        with self._connect() as db:
            row = self._session_row(db, session_id)
            if row is None or not self._can_view_session(user, row):
                raise OfficeError(
                    "会话不存在或无权限",
                    code="office_session_not_found",
                    status_code=404,
                )
            if row["owner_id"] != _owner_id(user) and user.role not in {"admin", "auditor"}:
                raise OfficeError("只能删除自己的会话", code="forbidden", status_code=403)
            db.execute("DELETE FROM office_messages WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM office_sessions WHERE id = ?", (session_id,))
        self.record_audit(
            user,
            "session_deleted",
            session_id=session_id,
            payload={"title": row["title"]},
        )
        return True

    def _save_message(
        self,
        user: AuthUser,
        session_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = _now()
        item = {
            "id": _id("office-message"),
            "session_id": session_id,
            "owner_id": _owner_id(user),
            "role": role,
            "content": content,
            "metadata": metadata or {},
            "created_at": now,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO office_messages
                (id, session_id, owner_id, role, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["id"],
                    session_id,
                    item["owner_id"],
                    role,
                    content,
                    _json(item["metadata"]),
                    now,
                ),
            )
            db.execute(
                "UPDATE office_sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
        return item

    @staticmethod
    def _message_dict(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["metadata"] = _loads(item.pop("metadata_json"), {})
        return item

    # ------------------------------------------------------------------ overview
    def overview(self, user: AuthUser) -> dict[str, Any]:
        orders = self.list_workorders(user)
        counts: dict[str, int] = {}
        for order in orders:
            counts[order["status"]] = counts.get(order["status"], 0) + 1
        unread = self.list_notifications(user, limit=100)["unread"]
        approvals = (
            len(self.approval_queue(user))
            if _is_staff(user)
            else 0
        )
        handoffs = len(self.handoff_queue(user)) if _is_staff(user) else 0
        return {
            "user": {
                "user_id": _owner_id(user),
                "name": user.name or user.display_name or "同学",
                "student_id": _student_id(user),
                "college": user.college or "",
                "role": user.role,
                "is_staff": _is_staff(user),
            },
            "counts": {
                "workorders": len(orders),
                "completed": counts.get("completed", 0),
                "pending": sum(counts.get(status, 0) for status in ACTIVE_STATUSES),
                "awaiting_approval": counts.get("awaiting_approval", 0),
                "notifications": unread,
                "approvals": approvals,
                "handoffs": handoffs,
            },
            "recent_workorders": orders[:5],
            "campuses": list(CAMPUSES),
            "workflow_types": [
                {"id": "card_reissue", "name": "校园卡补办"},
                {"id": "network_repair", "name": "网络报修"},
                {"id": "leave_request", "name": "请假申请"},
            ],
            "mode": "simulated",
            "mode_note": "当前办公流程连接 NovaFlow 的本地模拟校园服务，不会向真实学校系统提交数据。",
        }

    # ------------------------------------------------------------------ chat
    def send_message(
        self,
        user: AuthUser,
        *,
        message: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        text = str(message or "").strip()
        if not text:
            raise OfficeError("消息不能为空", code="empty_message", status_code=422)
        if session_id:
            session = self.get_session(user, session_id)
            if session["owner_id"] != _owner_id(user) and not _is_staff(user):
                raise OfficeError("无权限访问该会话", code="forbidden", status_code=403)
        else:
            title = text[:28] + ("…" if len(text) > 28 else "")
            session = self.create_session(user, title)
            session_id = session["id"]
        assert session_id
        self._save_message(user, session_id, "user", text)
        self.record_audit(
            user,
            "message",
            session_id=session_id,
            payload={"role": "user", "content": text[:300]},
        )

        active = self._active_workorder_for_session(user, session_id)
        if text in CONFIRM_WORDS and active and active["status"] == "awaiting_confirm":
            workorder = self.confirm_workorder(user, active["id"], "confirm")
            response = self._assistant_response(
                user,
                session_id,
                workorder["result"].get("message") or "已确认提交。",
                intent="workflow",
                workorder=workorder,
                suggested_actions=["查看工单"],
            )
            return response
        if text in CANCEL_WORDS and active and active["status"] == "awaiting_confirm":
            workorder = self.confirm_workorder(user, active["id"], "cancel")
            response = self._assistant_response(
                user,
                session_id,
                "已取消本次申请，没有向校园服务提交任何业务记录。",
                intent="workflow",
                workorder=workorder,
                suggested_actions=["重新办理"],
            )
            return response

        if any(word in text for word in HANDOFF_WORDS):
            workorder = self.create_handoff(user, session_id, text)
            return self._assistant_response(
                user,
                session_id,
                "已记录转人工请求。人工坐席可在办公工作台查看完整上下文并继续处理。",
                intent="human_handoff",
                workorder=workorder,
                suggested_actions=["查看工单"],
            )

        if active and active["status"] == "awaiting_approval":
            return self._assistant_response(
                user,
                session_id,
                "当前申请正在等待审批。审批完成后会写入工单并发送站内通知。",
                intent="workflow",
                workorder=active,
                suggested_actions=["查看工单"],
            )
        if active and active["status"] == "awaiting_input":
            return self._assistant_response(
                user,
                session_id,
                "当前申请还缺少必要信息，请在对应办理页面补齐后继续。",
                intent="workflow",
                workorder=active,
                suggested_actions=["继续办理"],
            )

        workflow_type = self._detect_workflow(text)
        if workflow_type and self._question_without_action(text):
            workflow_type = None
        if workflow_type:
            fields = self._extract_fields(text, workflow_type, user)
            missing = self._missing_fields(workflow_type, fields)
            if missing:
                return self._assistant_response(
                    user,
                    session_id,
                    "我已经判断出你要办理"
                    + self._workflow_name(workflow_type)
                    + "。还需要："
                    + "、".join(missing)
                    + "。也可以直接打开对应办理页面填写。",
                    intent="workflow",
                    suggested_actions=["打开办理页面"],
                    metadata={"workflow_type": workflow_type, "missing": missing},
                )
            workorder = self.start_workflow(
                user,
                workflow_type=workflow_type,
                fields=fields,
                session_id=session_id,
            )
            return self._assistant_response(
                user,
                session_id,
                workorder["result"].get("summary") or self._workorder_prompt(workorder),
                intent="workflow",
                workorder=workorder,
                suggested_actions=["确认提交", "取消"] if workorder["status"] == "awaiting_confirm" else ["查看工单"],
            )

        results = knowledge.search(text)
        if results:
            lines = ["根据办公制度库，找到以下可用依据：", ""]
            for index, item in enumerate(results[:3], start=1):
                lines.append(
                    f"- {item['content']} [{index}]《{item['doc_title']}》· {item['chapter']}"
                )
            lines.extend(["", "以上为本地模拟制度内容，正式办理请以学校最新通知为准。"])
            return self._assistant_response(
                user,
                session_id,
                "\n".join(lines),
                intent="qa",
                citations=results[:3],
                suggested_actions=["校园卡补办", "网络报修", "请假申请"],
            )

        return self._assistant_response(
            user,
            session_id,
            "我没有在办公制度库中找到可靠依据。你可以换一种说法，或输入“转人工”交给人工坐席处理。",
            intent="clarify",
            suggested_actions=["转人工", "查看制度库"],
        )

    def _assistant_response(
        self,
        user: AuthUser,
        session_id: str,
        content: str,
        *,
        intent: str,
        workorder: dict[str, Any] | None = None,
        citations: list[dict[str, Any]] | None = None,
        suggested_actions: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        meta = {
            **(metadata or {}),
            "intent": intent,
            "workorder_id": workorder["id"] if workorder else None,
            "citations": citations or [],
            "suggested_actions": suggested_actions or [],
        }
        assistant_message = self._save_message(
            user, session_id, "assistant", content, meta
        )
        if workorder:
            with self._connect() as db:
                db.execute(
                    "UPDATE office_sessions SET current_workorder_id = ?, updated_at = ? "
                    "WHERE id = ?",
                    (
                        workorder["id"] if workorder["status"] in ACTIVE_STATUSES else None,
                        _now(),
                        session_id,
                    ),
                )
        self.record_audit(
            user,
            "message",
            session_id=session_id,
            workorder_id=workorder["id"] if workorder else None,
            payload={"role": "assistant", "intent": intent, "content": content[:500]},
        )
        return {
            "session_id": session_id,
            "message": assistant_message,
            "intent": intent,
            "workorder": workorder,
            "suggested_actions": suggested_actions or [],
        }

    @staticmethod
    def _detect_workflow(text: str) -> str | None:
        if any(word in text for word in ("补办", "补卡", "校园卡丢", "校园卡坏", "挂失")):
            return "card_reissue"
        if any(word in text for word in ("报修", "断网", "没网", "WiFi", "wifi", "网线", "路由器", "网络故障")):
            return "network_repair"
        if any(word in text for word in ("请假", "请个假", "销假")):
            if "销假" in text:
                return None
            return "leave_request"
        return None

    @staticmethod
    def _question_without_action(text: str) -> bool:
        """Keep policy questions in Q&A unless the user explicitly asks to act."""
        action_words = ("我要", "我想", "帮我", "麻烦你", "请帮我", "给我办理")
        question_words = ("怎么", "如何", "多少", "多久", "什么", "哪些", "条件", "材料", "流程", "审批", "吗", "？", "?")
        return (
            any(word in text for word in question_words)
            and not any(word in text for word in action_words)
        )

    def _extract_fields(
        self,
        text: str,
        workflow_type: str,
        user: AuthUser,
    ) -> dict[str, Any]:
        student_match = re.search(r"(?<!\d)(\d{10})(?!\d)", text)
        campus = next((item for item in CAMPUSES if item in text), "")
        fields: dict[str, Any] = {
            "student_id": student_match.group(1) if student_match else _student_id(user),
            "campus": campus,
        }
        if workflow_type == "network_repair":
            fields["repair_category"] = (
                "生活设施"
                if any(word in text for word in ("水电", "空调", "门锁", "照明", "热水"))
                else "网络"
            )
            fields["description"] = text
        elif workflow_type == "leave_request":
            days = re.search(r"(\d+)\s*天", text)
            fields["leave_days"] = max(1, int(days.group(1))) if days else None
            fields["reason"] = re.sub(r"\d+\s*天", "", text).strip() or text
        return fields

    @staticmethod
    def _missing_fields(workflow_type: str, fields: dict[str, Any]) -> list[str]:
        labels = {
            "student_id": "10 位学号",
            "campus": "校区",
            "description": "故障描述",
            "leave_days": "请假天数",
            "reason": "请假原因",
        }
        required = {
            "card_reissue": ("student_id", "campus"),
            "network_repair": ("student_id", "campus", "description"),
            "leave_request": ("student_id", "campus", "leave_days", "reason"),
        }[workflow_type]
        return [labels[field] for field in required if not fields.get(field)]

    @staticmethod
    def _workflow_name(workflow_type: str) -> str:
        return {
            "card_reissue": "校园卡补办",
            "network_repair": "网络报修",
            "leave_request": "请假申请",
            "general_handoff": "人工协助",
        }.get(workflow_type, workflow_type)

    # ------------------------------------------------------------------ workflow
    def start_workflow(
        self,
        user: AuthUser,
        *,
        workflow_type: str,
        fields: dict[str, Any],
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if workflow_type not in {"card_reissue", "network_repair", "leave_request"}:
            raise OfficeError("未知的办公流程", code="invalid_workflow", status_code=422)
        student_id = str(fields.get("student_id") or _student_id(user)).strip()
        if not re.fullmatch(r"\d{10}", student_id):
            raise OfficeError("学号应为 10 位数字", code="invalid_student_id", status_code=422)
        if (
            not _is_staff(user)
            and _student_id(user)
            and student_id != _student_id(user)
        ):
            raise OfficeError(
                "只能使用当前账号绑定的学号办理",
                code="student_identity_mismatch",
                status_code=403,
            )
        campus = _normalize_campus(str(fields.get("campus") or ""))
        if campus not in CAMPUSES:
            raise OfficeError("请选择有效校区", code="invalid_campus", status_code=422)
        if not session_id:
            session = self.create_session(
                user,
                f"{self._workflow_name(workflow_type)} · {campus}",
            )
            session_id = session["id"]
        else:
            self.get_session(user, session_id)

        now = _now()
        order_id = _id("office-workorder")
        day_key = date.today().strftime("%Y%m%d")
        base_inputs = {
            "student_id": student_id,
            "campus": campus,
            "student_name": user.name,
        }
        nodes: list[dict[str, Any]] = [
            self._node("start", "开始", "start", now),
            self._node("extract_params", "填写信息", "parameter_extract", now),
        ]
        result: dict[str, Any]
        current_node: str
        status: str
        if workflow_type == "card_reissue":
            with self._connect() as db:
                card = db.execute(
                    "SELECT * FROM office_card_state WHERE student_id = ?",
                    (student_id,),
                ).fetchone()
                balance = float(card["balance"]) if card else 0.0
                if card is None:
                    db.execute(
                        """
                        INSERT INTO office_card_state
                        (student_id, lost, reported_at, balance, updated_at)
                        VALUES (?, 1, ?, 0, ?)
                        """,
                        (student_id, now, now),
                    )
                elif not card["lost"]:
                    db.execute(
                        "UPDATE office_card_state SET lost = 1, reported_at = ?, updated_at = ? "
                        "WHERE student_id = ?",
                        (now, now, student_id),
                    )
            if balance < 0:
                status = "failed"
                current_node = "result_arrears"
                result = {
                    "summary": f"校园卡存在 {abs(balance):.2f} 元欠费，请先缴清后再补办。",
                    "message": f"校园卡存在 {abs(balance):.2f} 元欠费，请先缴清后再补办。",
                    "reason": "arrears",
                }
            else:
                slots = self._available_slots(campus)
                recommended = slots[0]
                inputs = {
                    **base_inputs,
                    "slot_id": recommended["slot_id"],
                    "loss_report": "已挂失",
                }
                status = "awaiting_confirm"
                current_node = "confirm"
                result = {
                    "summary": (
                        f"前置校验完成：已挂失，无欠费。推荐预约 "
                        f"{recommended['date']} {recommended['weekday']} "
                        f"{recommended['time']}，工本费 20 元。"
                    ),
                    "fee": 20,
                    "slot": recommended,
                    "slots": slots,
                    "location": CAMPUS_LOCATIONS[campus],
                    "materials": ["本人身份证或学生证"],
                }
                nodes.extend(
                    [
                        self._node("query_profile", "校验学籍", "tool_call", now),
                        self._node("query_loss", "查询挂失状态", "tool_call", now),
                        self._node("report_loss", "办理挂失", "tool_call", now),
                        self._node("query_balance", "检查欠费", "tool_call", now),
                        self._node("query_slots", "查询预约时段", "tool_call", now),
                        self._node("confirm", "等待确认", "confirmation", now),
                    ]
                )
        elif workflow_type == "network_repair":
            description = str(fields.get("description") or "").strip()
            if len(description) < 4:
                raise OfficeError("请补充具体网络故障", code="description_required", status_code=422)
            inputs = {
                **base_inputs,
                "repair_category": str(fields.get("repair_category") or "网络"),
                "description": description,
            }
            status = "awaiting_confirm"
            current_node = "confirm"
            result = {
                "summary": (
                    f"报修信息已整理：{campus} · {inputs['repair_category']} · {description}。"
                    "确认后提交并派单。"
                ),
                "repair_ticket_id": f"DRAFT-{day_key}-{uuid.uuid4().hex[:6].upper()}",
                "assigned_to": f"{campus}网络维护组",
            }
            nodes.extend(
                [
                    self._node("create_ticket", "生成待确认报修单", "tool_call", now),
                    self._node("confirm", "等待确认", "confirmation", now),
                ]
            )
        else:
            try:
                days = max(1, int(fields.get("leave_days") or 1))
            except (TypeError, ValueError) as exc:
                raise OfficeError("请假天数应为正整数", code="invalid_days", status_code=422) from exc
            reason = str(fields.get("reason") or "").strip()
            if len(reason) < 2:
                raise OfficeError("请填写请假原因", code="reason_required", status_code=422)
            inputs = {
                **base_inputs,
                "leave_days": days,
                "reason": reason,
            }
            status = "awaiting_approval"
            current_node = "approval_counselor"
            result = {
                "summary": (
                    f"请假申请已提交：{days} 天，原因：{reason}。"
                    + ("当前等待辅导员审批。" if days <= 3 else "超过 3 天，辅导员审批后还需学院审批。")
                ),
                "approval_level": "辅导员",
            }
            nodes.extend(
                [
                    self._node("create_request", "生成请假单", "tool_call", now),
                    self._node("approval_counselor", "等待辅导员审批", "approval", now),
                ]
            )

        approval_role = "counselor" if workflow_type == "leave_request" else None
        idempotency_key = (
            f"{workflow_type}:{_owner_id(user)}:{student_id}:{day_key}:"
            + hashlib.sha256(_json(inputs).encode("utf-8")).hexdigest()[:20]
        )
        with self._connect() as db:
            existing = db.execute(
                "SELECT * FROM office_workorders WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                return self._workorder_dict(existing, include_owner=_is_staff(user))
            db.execute(
                """
                INSERT INTO office_workorders
                (id, owner_id, owner_name, owner_college, session_id, workflow_type,
                 status, current_node, receipt_number, idempotency_key,
                 user_inputs_json, result_json, node_history_json, approval_role,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    _owner_id(user),
                    user.name,
                    user.college or "",
                    session_id,
                    workflow_type,
                    status,
                    current_node,
                    idempotency_key,
                    _json(inputs),
                    _json(result),
                    _json(nodes),
                    approval_role,
                    now,
                    now,
                ),
            )
            db.execute(
                "UPDATE office_sessions SET current_workorder_id = ?, updated_at = ? WHERE id = ?",
                (order_id if status in ACTIVE_STATUSES else None, now, session_id),
            )
        self.record_audit(
            user,
            "workflow_started",
            session_id=session_id,
            workorder_id=order_id,
            payload={"workflow_type": workflow_type, "status": status},
        )
        return self.get_workorder(user, order_id)

    @staticmethod
    def _node(node_id: str, name: str, node_type: str, started_at: str) -> dict[str, Any]:
        return {
            "node_id": node_id,
            "node_name": name,
            "node_type": node_type,
            "status": "success",
            "started_at": started_at,
            "duration_ms": 0,
        }

    @staticmethod
    def _available_slots(campus: str) -> list[dict[str, Any]]:
        slots = []
        today = date.today()
        for offset in range(1, 4):
            day = today + timedelta(days=offset)
            for period, value in (("AM", "09:00-11:30"), ("PM", "13:30-16:30")):
                slots.append(
                    {
                        "slot_id": f"{day.isoformat()}-{period}",
                        "date": day.isoformat(),
                        "weekday": WEEKDAYS[day.weekday()],
                        "time": value,
                        "location": CAMPUS_LOCATIONS[campus],
                        "remaining": 6 if period == "AM" else 4,
                    }
                )
        return slots

    def _workorder_prompt(self, workorder: dict[str, Any]) -> str:
        if workorder["status"] == "awaiting_confirm":
            return workorder["result"].get("summary", "请确认办理信息。")
        if workorder["status"] == "awaiting_approval":
            return workorder["result"].get("summary", "申请正在等待审批。")
        return workorder["result"].get("summary", "办公流程已处理。")

    # ------------------------------------------------------------------ workorders
    def _workorder_dict(
        self,
        row: sqlite3.Row,
        *,
        include_owner: bool = False,
    ) -> dict[str, Any]:
        item = dict(row)
        item["user_inputs"] = _loads(item.pop("user_inputs_json"), {})
        item["result"] = _loads(item.pop("result_json"), {})
        item["node_history"] = _loads(item.pop("node_history_json"), [])
        if not include_owner:
            item.pop("owner_id", None)
            item.pop("owner_name", None)
            item.pop("owner_college", None)
        else:
            item["owner"] = {
                "id": item.pop("owner_id", ""),
                "name": item.pop("owner_name", ""),
                "college": item.pop("owner_college", ""),
            }
        return item

    def _can_view_workorder(self, user: AuthUser, row: sqlite3.Row) -> bool:
        if user.role in {"admin", "auditor"} and not user.anonymous:
            return True
        if user.role in {"counselor", "teacher"}:
            return row["owner_college"] in ("", user.college or "")
        if user.role == "college":
            return True
        return row["owner_id"] == _owner_id(user)

    def _workorder_row(self, db: sqlite3.Connection, workorder_id: str) -> sqlite3.Row:
        row = db.execute(
            "SELECT * FROM office_workorders WHERE id = ?", (workorder_id,)
        ).fetchone()
        if row is None:
            raise OfficeError(
                "工单不存在",
                code="office_workorder_not_found",
                status_code=404,
            )
        return row

    def get_workorder(self, user: AuthUser, workorder_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if not self._can_view_workorder(user, row):
                raise OfficeError("无权限查看该工单", code="forbidden", status_code=403)
        return self._workorder_dict(row, include_owner=_is_staff(user))

    def list_workorders(
        self,
        user: AuthUser,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM office_workorders ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(500, limit * 3)),),
            ).fetchall()
        result = []
        for row in rows:
            if not self._can_view_workorder(user, row):
                continue
            if status and row["status"] != status:
                continue
            result.append(self._workorder_dict(row, include_owner=_is_staff(user)))
            if len(result) >= limit:
                break
        return result

    def _active_workorder_for_session(
        self,
        user: AuthUser,
        session_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            session = self._session_row(db, session_id)
            if session is None:
                return None
            workorder_id = session["current_workorder_id"]
            if not workorder_id:
                return None
            row = db.execute(
                "SELECT * FROM office_workorders WHERE id = ?", (workorder_id,)
            ).fetchone()
            if row is None or row["status"] not in ACTIVE_STATUSES:
                db.execute(
                    "UPDATE office_sessions SET current_workorder_id = NULL WHERE id = ?",
                    (session_id,),
                )
                return None
        return self._workorder_dict(row)

    def confirm_workorder(
        self,
        user: AuthUser,
        workorder_id: str,
        action: str,
    ) -> dict[str, Any]:
        if action not in {"confirm", "cancel"}:
            raise OfficeError("确认动作无效", code="invalid_action", status_code=422)
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if row["owner_id"] != _owner_id(user) and user.role not in {"admin", "auditor"}:
                raise OfficeError("只能确认自己的申请", code="forbidden", status_code=403)
            if row["status"] != "awaiting_confirm":
                raise OfficeError(
                    "当前工单不在待确认状态",
                    code="workorder_not_pending_confirmation",
                    status_code=409,
                )
            inputs = _loads(row["user_inputs_json"], {})
            result = _loads(row["result_json"], {})
            nodes = _loads(row["node_history_json"], [])
            now = _now()
            if action == "cancel":
                status = "cancelled"
                result = {**result, "message": "已取消本次申请。", "reason": "cancelled"}
                receipt = ""
                current_node = "result_cancelled"
            elif row["workflow_type"] == "card_reissue":
                receipt = self._next_receipt(db, "CARD", "card")
                status = "completed"
                current_node = "result_success"
                result = {
                    **result,
                    "receipt_number": receipt,
                    "status": "submitted",
                    "message": (
                        f"校园卡补办已提交，回执 {receipt}。请按预约时段携带证件前往 "
                        f"{result.get('location', CAMPUS_LOCATIONS[inputs['campus']])}。"
                    ),
                }
            else:
                receipt = self._next_receipt(db, "RPR", "repair")
                status = "completed"
                current_node = "result_success"
                result = {
                    **result,
                    "receipt_number": receipt,
                    "status": "submitted",
                    "message": (
                        f"网络报修已受理，报修单号 {receipt}。"
                        f"已派单至{result.get('assigned_to', '校园网络维护组')}。"
                    ),
                }
            nodes.append(self._node(current_node, "提交结果", "result", now))
            db.execute(
                """
                UPDATE office_workorders
                SET status = ?, current_node = ?, receipt_number = ?,
                    result_json = ?, node_history_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    current_node,
                    receipt,
                    _json(result),
                    _json(nodes),
                    now,
                    workorder_id,
                ),
            )
            db.execute(
                "UPDATE office_sessions SET current_workorder_id = NULL, updated_at = ? "
                "WHERE id = ?",
                (now, row["session_id"]),
            )
        self.record_audit(
            user,
            "workflow_confirmed" if action == "confirm" else "workflow_cancelled",
            session_id=row["session_id"],
            workorder_id=workorder_id,
            payload={"receipt": receipt, "action": action},
        )
        if action == "confirm":
            self.add_notification(
                row["owner_id"],
                title="办公事项已提交",
                message=result["message"],
                link="office:workorders",
                dedupe_key=f"{workorder_id}:submitted",
            )
        return self.get_workorder(user, workorder_id)

    @staticmethod
    def _next_receipt(db: sqlite3.Connection, prefix: str, name: str) -> str:
        day = date.today().strftime("%Y%m%d")
        key = f"{name}:{day}"
        row = db.execute(
            "SELECT value FROM office_counters WHERE name = ?", (key,)
        ).fetchone()
        value = (int(row["value"]) if row else 0) + 1
        db.execute(
            """
            INSERT INTO office_counters(name, value) VALUES (?, ?)
            ON CONFLICT(name) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        return f"{prefix}{day}{value:03d}"

    # ------------------------------------------------------------------ approvals
    def approval_queue(self, user: AuthUser) -> list[dict[str, Any]]:
        if not _is_staff(user):
            raise OfficeError("仅工作人员可查看审批队列", code="staff_only", status_code=403)
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM office_workorders WHERE status = 'awaiting_approval' "
                "ORDER BY updated_at"
            ).fetchall()
        result = []
        for row in rows:
            if not self._can_view_workorder(user, row):
                continue
            if user.role == "counselor" and row["approval_role"] not in {"counselor"}:
                continue
            result.append(self._workorder_dict(row, include_owner=True))
        return result

    def act_on_approval(
        self,
        user: AuthUser,
        workorder_id: str,
        *,
        approved: bool,
        note: str = "",
    ) -> dict[str, Any]:
        if not _is_staff(user):
            raise OfficeError("仅工作人员可审批", code="staff_only", status_code=403)
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if not self._can_view_workorder(user, row):
                raise OfficeError("无权限审批该工单", code="forbidden", status_code=403)
            if row["status"] != "awaiting_approval":
                raise OfficeError(
                    "工单不在待审批状态",
                    code="workorder_not_pending_approval",
                    status_code=409,
                )
            role = row["approval_role"] or "counselor"
            if user.role not in {"admin", "auditor"} and user.role != role:
                raise OfficeError(
                    f"当前工单需要 {role} 审批",
                    code="approval_role_mismatch",
                    status_code=403,
                )
            inputs = _loads(row["user_inputs_json"], {})
            result = _loads(row["result_json"], {})
            nodes = _loads(row["node_history_json"], [])
            now = _now()
            if not approved:
                status = "cancelled"
                current_node = "result_rejected"
                approval_role = None
                receipt = ""
                result = {
                    **result,
                    "approval_status": "rejected",
                    "approval_note": note,
                    "message": "请假申请未通过审批。" + (f"审批说明：{note}" if note else ""),
                }
                nodes.append(self._node(current_node, "审批驳回", "result", now))
            elif role == "counselor" and int(inputs.get("leave_days", 0)) > 3:
                status = "awaiting_approval"
                current_node = "approval_college"
                approval_role = "college"
                receipt = ""
                result = {
                    **result,
                    "approval_status": "counselor_approved",
                    "approval_note": note,
                    "summary": "辅导员已通过，请假超过 3 天，当前等待学院审批。",
                    "message": "辅导员已通过，请假超过 3 天，当前等待学院审批。",
                }
                nodes.append(self._node(current_node, "等待学院审批", "approval", now))
            else:
                receipt = self._next_receipt(db, "LVE", "leave")
                status = "completed"
                current_node = "result_success"
                approval_role = None
                result = {
                    **result,
                    "approval_status": "approved",
                    "approval_note": note,
                    "receipt_number": receipt,
                    "message": f"请假申请已通过，回执 {receipt}。返校后请及时销假。",
                }
                nodes.append(self._node(current_node, "审批完成", "result", now))
            db.execute(
                """
                UPDATE office_workorders
                SET status = ?, current_node = ?, receipt_number = ?, approval_role = ?,
                    result_json = ?, node_history_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    current_node,
                    receipt,
                    approval_role,
                    _json(result),
                    _json(nodes),
                    now,
                    workorder_id,
                ),
            )
        self.record_audit(
            user,
            "approval",
            session_id=row["session_id"],
            workorder_id=workorder_id,
            payload={
                "approved": approved,
                "note": note,
                "role": role,
                "result_status": status,
            },
        )
        self.add_notification(
            row["owner_id"],
            title="审批状态更新",
            message=result["message"],
            link="office:workorders",
            dedupe_key=f"{workorder_id}:approval:{status}:{role}",
        )
        return self.get_workorder(user, workorder_id)

    def withdraw_leave(self, user: AuthUser, workorder_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if row["workflow_type"] != "leave_request":
                raise OfficeError("只有请假申请可以撤回", code="not_leave", status_code=409)
            if row["owner_id"] != _owner_id(user) and user.role not in {"admin", "auditor"}:
                raise OfficeError("只能撤回自己的申请", code="forbidden", status_code=403)
            if row["status"] != "awaiting_approval":
                raise OfficeError("当前申请不在审批中", code="not_pending", status_code=409)
            result = _loads(row["result_json"], {})
            nodes = _loads(row["node_history_json"], [])
            now = _now()
            result = {**result, "withdrawn": True, "message": "请假申请已撤回。"}
            nodes.append(self._node("withdrawn", "学生撤回", "result", now))
            db.execute(
                """
                UPDATE office_workorders
                SET status = 'cancelled', current_node = 'withdrawn',
                    approval_role = NULL, result_json = ?, node_history_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (_json(result), _json(nodes), now, workorder_id),
            )
        self.record_audit(
            user,
            "leave_withdrawn",
            session_id=row["session_id"],
            workorder_id=workorder_id,
        )
        return self.get_workorder(user, workorder_id)

    def return_from_leave(self, user: AuthUser, workorder_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if row["workflow_type"] != "leave_request":
                raise OfficeError("只有请假申请可以销假", code="not_leave", status_code=409)
            if row["owner_id"] != _owner_id(user) and user.role not in {"admin", "auditor"}:
                raise OfficeError("只能为自己的请假销假", code="forbidden", status_code=403)
            if row["status"] != "completed":
                raise OfficeError("请假尚未审批通过", code="not_completed", status_code=409)
            result = _loads(row["result_json"], {})
            if result.get("returned_at"):
                raise OfficeError("已经完成销假", code="already_returned", status_code=409)
            nodes = _loads(row["node_history_json"], [])
            now = _now()
            result = {
                **result,
                "returned_at": now,
                "returned_by": user.name,
                "message": "销假完成。",
            }
            nodes.append(self._node("return_from_leave", "返校销假", "result", now))
            db.execute(
                "UPDATE office_workorders SET result_json = ?, node_history_json = ?, "
                "updated_at = ? WHERE id = ?",
                (_json(result), _json(nodes), now, workorder_id),
            )
        self.record_audit(
            user,
            "leave_returned",
            session_id=row["session_id"],
            workorder_id=workorder_id,
        )
        return self.get_workorder(user, workorder_id)

    # ------------------------------------------------------------------ handoff
    def create_handoff(
        self,
        user: AuthUser,
        session_id: str,
        reason: str,
    ) -> dict[str, Any]:
        now = _now()
        workorder_id = _id("office-handoff")
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO office_workorders
                (id, owner_id, owner_name, owner_college, session_id, workflow_type,
                 status, current_node, receipt_number, idempotency_key,
                 user_inputs_json, result_json, node_history_json, handoff_reason,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'general_handoff', 'transferred_human',
                        'handoff', '', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workorder_id,
                    _owner_id(user),
                    user.name,
                    user.college or "",
                    session_id,
                    _id("handoff-key"),
                    _json({"reason": reason}),
                    _json({"summary": "用户请求人工协助。", "reason": reason}),
                    _json([self._node("handoff", "转人工", "handoff", now)]),
                    reason,
                    now,
                    now,
                ),
            )
        self.record_audit(
            user,
            "handoff_requested",
            session_id=session_id,
            workorder_id=workorder_id,
            payload={"reason": reason},
        )
        return self.get_workorder(user, workorder_id)

    def handoff_queue(self, user: AuthUser) -> list[dict[str, Any]]:
        if not _is_staff(user):
            raise OfficeError("仅工作人员可查看人工坐席", code="staff_only", status_code=403)
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM office_workorders WHERE status = 'transferred_human' "
                "ORDER BY updated_at"
            ).fetchall()
        return [
            self._workorder_dict(row, include_owner=True)
            for row in rows
            if self._can_view_workorder(user, row)
        ]

    def claim_handoff(self, user: AuthUser, workorder_id: str) -> dict[str, Any]:
        if not _is_staff(user):
            raise OfficeError("仅工作人员可认领工单", code="staff_only", status_code=403)
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if not self._can_view_workorder(user, row):
                raise OfficeError("无权限处理该工单", code="forbidden", status_code=403)
            if row["status"] != "transferred_human":
                raise OfficeError("工单不在待认领状态", code="not_pending", status_code=409)
            if row["assignee_id"] and row["assignee_id"] != _owner_id(user):
                raise OfficeError("工单已被其他坐席认领", code="already_claimed", status_code=409)
            now = _now()
            db.execute(
                "UPDATE office_workorders SET assignee_id = ?, updated_at = ? WHERE id = ?",
                (_owner_id(user), now, workorder_id),
            )
        self.record_audit(
            user,
            "handoff_claimed",
            session_id=row["session_id"],
            workorder_id=workorder_id,
        )
        return self.get_workorder(user, workorder_id)

    def resolve_handoff(
        self,
        user: AuthUser,
        workorder_id: str,
        *,
        note: str,
        result_status: str = "completed",
    ) -> dict[str, Any]:
        if not _is_staff(user):
            raise OfficeError("仅工作人员可办结工单", code="staff_only", status_code=403)
        if len(note.strip()) < 2:
            raise OfficeError("请填写处理说明", code="note_required", status_code=422)
        if result_status not in {"completed", "cancelled"}:
            raise OfficeError("办结状态无效", code="invalid_resolution", status_code=422)
        with self._connect() as db:
            row = self._workorder_row(db, workorder_id)
            if not self._can_view_workorder(user, row):
                raise OfficeError("无权限处理该工单", code="forbidden", status_code=403)
            if row["status"] != "transferred_human":
                raise OfficeError("工单不在待处理状态", code="not_pending", status_code=409)
            payload = _loads(row["result_json"], {})
            now = _now()
            payload = {
                **payload,
                "resolution": note.strip(),
                "resolved_by": user.name,
                "resolved_at": now,
                "message": note.strip(),
            }
            db.execute(
                """
                UPDATE office_workorders
                SET status = ?, current_node = 'resolved', assignee_id = ?,
                    result_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (result_status, _owner_id(user), _json(payload), now, workorder_id),
            )
        self.record_audit(
            user,
            "handoff_resolved",
            session_id=row["session_id"],
            workorder_id=workorder_id,
            payload={"note": note, "status": result_status},
        )
        self.add_notification(
            row["owner_id"],
            title="人工处理完成",
            message=note.strip(),
            link="office:workorders",
            dedupe_key=f"{workorder_id}:resolved",
        )
        return self.get_workorder(user, workorder_id)

    # ------------------------------------------------------------------ notifications
    def add_notification(
        self,
        owner_id: str,
        *,
        title: str,
        message: str,
        link: str = "",
        dedupe_key: str = "",
    ) -> dict[str, Any] | None:
        if not owner_id:
            return None
        now = _now()
        with self._connect() as db:
            if dedupe_key:
                existing = db.execute(
                    "SELECT * FROM office_notifications WHERE owner_id = ? AND dedupe_key = ?",
                    (owner_id, dedupe_key),
                ).fetchone()
                if existing:
                    return dict(existing)
            item = {
                "id": _id("office-notification"),
                "owner_id": owner_id,
                "title": title,
                "message": message,
                "link": link,
                "dedupe_key": dedupe_key,
                "read_at": None,
                "created_at": now,
            }
            db.execute(
                """
                INSERT INTO office_notifications
                (id, owner_id, title, message, link, dedupe_key, read_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    item["id"],
                    owner_id,
                    title,
                    message,
                    link,
                    dedupe_key,
                    now,
                ),
            )
        return item

    def list_notifications(
        self,
        user: AuthUser,
        *,
        limit: int = 30,
    ) -> dict[str, Any]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM office_notifications WHERE owner_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (_owner_id(user), max(1, min(100, limit))),
            ).fetchall()
            unread = int(
                db.execute(
                    "SELECT COUNT(*) FROM office_notifications "
                    "WHERE owner_id = ? AND read_at IS NULL",
                    (_owner_id(user),),
                ).fetchone()[0]
            )
        return {
            "items": [dict(row) for row in rows],
            "unread": unread,
        }

    def mark_notifications_read(
        self,
        user: AuthUser,
        notification_id: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as db:
            if notification_id:
                cursor = db.execute(
                    "UPDATE office_notifications SET read_at = ? "
                    "WHERE id = ? AND owner_id = ? AND read_at IS NULL",
                    (_now(), notification_id, _owner_id(user)),
                )
            else:
                cursor = db.execute(
                    "UPDATE office_notifications SET read_at = ? "
                    "WHERE owner_id = ? AND read_at IS NULL",
                    (_now(), _owner_id(user)),
                )
            changed = int(cursor.rowcount)
            unread = int(
                db.execute(
                    "SELECT COUNT(*) FROM office_notifications "
                    "WHERE owner_id = ? AND read_at IS NULL",
                    (_owner_id(user),),
                ).fetchone()[0]
            )
        return {"changed": changed, "unread": unread}

    # ------------------------------------------------------------------ knowledge
    def knowledge_documents(self, category: str = "") -> dict[str, Any]:
        items = knowledge.list_documents()
        if category:
            items = [item for item in items if item["category"] == category]
        return {
            "items": items,
            "total": len(items),
            "categories": [
                {"name": name, "count": count}
                for name, count in knowledge.categories().items()
            ],
        }

    def knowledge_document(self, doc_id: str) -> dict[str, Any]:
        item = knowledge.get_document(doc_id)
        if item is None:
            raise OfficeError(
                "制度文档不存在",
                code="office_knowledge_not_found",
                status_code=404,
            )
        return item

    def knowledge_search(self, query: str, limit: int = 6) -> dict[str, Any]:
        return {"query": query, "results": knowledge.search(query, limit=limit)}

    # ------------------------------------------------------------------ community
    def create_lost_found(
        self,
        user: AuthUser,
        *,
        kind: str,
        campus: str,
        title: str,
        description: str = "",
        category: str = "",
        keywords: str = "",
        place: str = "",
        contact: str = "",
        image_data: str = "",
    ) -> dict[str, Any]:
        if kind not in {"lost", "found"}:
            raise OfficeError("类型必须为寻物或招领", code="invalid_kind", status_code=422)
        campus = _normalize_campus(campus)
        if campus not in CAMPUSES:
            raise OfficeError("请选择有效校区", code="invalid_campus", status_code=422)
        if not title.strip():
            raise OfficeError("请填写物品标题", code="title_required", status_code=422)
        if image_data and not image_data.startswith("data:image/"):
            raise OfficeError("图片格式不正确", code="invalid_image", status_code=422)
        item_id = _id("office-lost")
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO office_lost_found
                (id, owner_id, owner_name, owner_college, kind, campus, title,
                 description, category, keywords, place, contact, image_data,
                 status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    item_id,
                    _owner_id(user),
                    user.name,
                    user.college or "",
                    kind,
                    campus,
                    title.strip(),
                    description.strip(),
                    category.strip(),
                    keywords.strip(),
                    place.strip(),
                    contact.strip(),
                    image_data,
                    now,
                ),
            )
        self.record_audit(
            user,
            "lost_found_created",
            payload={"id": item_id, "kind": kind, "campus": campus, "title": title[:120]},
        )
        return self._lost_found_item(item_id, user)

    def list_lost_found(
        self,
        user: AuthUser,
        *,
        campus: str = "",
        kind: str = "",
        query: str = "",
    ) -> dict[str, Any]:
        clauses = ["status = 'open'"]
        params: list[Any] = []
        campus = _normalize_campus(campus)
        if campus:
            clauses.append("campus = ?")
            params.append(campus)
        if kind in {"lost", "found"}:
            clauses.append("kind = ?")
            params.append(kind)
        if query.strip():
            like = f"%{query.strip()}%"
            clauses.append(
                "(title LIKE ? OR description LIKE ? OR keywords LIKE ? "
                "OR category LIKE ? OR place LIKE ?)"
            )
            params.extend([like] * 5)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT id FROM office_lost_found WHERE {' AND '.join(clauses)} "
                "ORDER BY created_at DESC LIMIT 80",
                params,
            ).fetchall()
        items = [self._lost_found_item(row["id"], user) for row in rows]
        return {"items": items, "campuses": list(CAMPUSES), "matches": self._lost_found_matches(items)}

    def _lost_found_item(self, item_id: str, user: AuthUser) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM office_lost_found WHERE id = ?", (item_id,)
            ).fetchone()
        if row is None:
            raise OfficeError("记录不存在", code="lost_found_not_found", status_code=404)
        item = dict(row)
        item["image_url"] = item.pop("image_data", "")
        item["is_mine"] = item["owner_id"] == _owner_id(user)
        item.pop("owner_id", None)
        return item

    def close_lost_found(self, user: AuthUser, item_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT owner_id FROM office_lost_found WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None:
                raise OfficeError("记录不存在", code="lost_found_not_found", status_code=404)
            if row["owner_id"] != _owner_id(user) and user.role not in {"admin", "auditor"}:
                raise OfficeError("只能关闭自己发布的记录", code="forbidden", status_code=403)
            db.execute(
                "UPDATE office_lost_found SET status = 'closed' WHERE id = ?",
                (item_id,),
            )
        self.record_audit(user, "lost_found_closed", payload={"id": item_id})
        return {"closed": True}

    @staticmethod
    def _lost_found_matches(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        matches = []
        seen: set[tuple[str, str]] = set()
        for left in items:
            if left["kind"] != "lost":
                continue
            for right in items:
                if right["kind"] != "found" or right["campus"] != left["campus"]:
                    continue
                pair = (left["id"], right["id"])
                if pair in seen:
                    continue
                left_text = f"{left['title']} {left['description']} {left['keywords']} {left['category']}".lower()
                right_text = f"{right['title']} {right['description']} {right['keywords']} {right['category']}".lower()
                reasons = [
                    term
                    for term in re.split(r"[\s,，、;；/|]+", left_text)
                    if len(term) >= 2 and term in right_text
                ]
                if not reasons:
                    grams = {
                        left_text[index : index + 2]
                        for index in range(max(0, len(left_text) - 1))
                        if re.match(r"[\u4e00-\u9fff]{2}", left_text[index : index + 2])
                    }
                    reasons = [gram for gram in grams if gram in right_text][:3]
                if reasons:
                    seen.add(pair)
                    matches.append(
                        {
                            "score": min(100, 28 + len(reasons) * 12),
                            "reasons": reasons[:4],
                            "lost": left,
                            "found": right,
                        }
                    )
        matches.sort(key=lambda item: item["score"], reverse=True)
        return matches[:10]

    def create_feedback(
        self,
        user: AuthUser,
        *,
        category: str,
        content: str,
        anonymous: bool = False,
    ) -> dict[str, Any]:
        if len(content.strip()) < 2:
            raise OfficeError("请填写反馈内容", code="content_required", status_code=422)
        item_id = _id("office-feedback")
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO office_feedback
                (id, owner_id, owner_name, owner_college, category, content,
                 anonymous, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    item_id,
                    _owner_id(user),
                    user.name,
                    user.college or "",
                    category.strip() or "其他",
                    content.strip(),
                    1 if anonymous else 0,
                    now,
                ),
            )
        self.record_audit(
            user,
            "feedback_created",
            payload={"id": item_id, "category": category, "anonymous": anonymous},
        )
        return {"id": item_id, "created": True}

    def list_feedback(self, user: AuthUser) -> dict[str, Any]:
        staff_view = _is_staff(user)
        clauses = ["1 = 1"]
        params: list[Any] = []
        if user.role in {"admin", "auditor"} and not user.anonymous:
            pass
        elif user.role in {"counselor", "teacher"}:
            if user.college:
                clauses.append("owner_college = ?")
                params.append(user.college)
        else:
            clauses.append("owner_id = ?")
            params.append(_owner_id(user))
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM office_feedback WHERE {' AND '.join(clauses)} "
                "ORDER BY created_at DESC LIMIT 100",
                params,
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            hidden = staff_view and bool(item["anonymous"])
            item["anonymous"] = bool(item["anonymous"])
            item["is_mine"] = item["owner_id"] == _owner_id(user)
            item["owner_name"] = "匿名同学" if hidden else item["owner_name"]
            item["owner_college"] = "" if hidden else item["owner_college"]
            item.pop("owner_id", None)
            items.append(item)
        return {"items": items, "staff_view": staff_view}

    # ------------------------------------------------------------------ audit
    def recent_audit(
        self,
        user: AuthUser,
        *,
        limit: int = 120,
    ) -> dict[str, Any]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM office_audit ORDER BY created_at DESC LIMIT ?",
                (max(1, min(500, limit)),),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            if not _is_staff(user) and item["actor_id"] != _owner_id(user):
                continue
            item["payload"] = _loads(item.pop("payload_json"), {})
            items.append(item)
        return {"items": items, "total": len(items)}

    # ------------------------------------------------------------------ staff tools
    def directory(self, user: AuthUser) -> dict[str, Any]:
        """Aggregate office participants without exposing full student identifiers."""
        if not _is_staff(user):
            raise OfficeError("仅工作人员可查看学生目录", code="staff_only", status_code=403)
        orders = self.list_workorders(user, limit=500)
        people: dict[str, dict[str, Any]] = {}
        for order in orders:
            owner = order.get("owner") or {}
            owner_id = str(owner.get("id") or order.get("owner_id") or "")
            if not owner_id:
                continue
            student_id = str(order.get("user_inputs", {}).get("student_id") or "")
            masked = (
                f"{student_id[:3]}****{student_id[-3:]}"
                if len(student_id) >= 7
                else ("—" if not student_id else student_id)
            )
            entry = people.setdefault(
                owner_id,
                {
                    "owner_id": owner_id,
                    "name": owner.get("name") or "学生",
                    "college": owner.get("college") or "",
                    "student_id_masked": masked,
                    "workorders": 0,
                    "pending": 0,
                    "completed": 0,
                    "last_seen_at": "",
                },
            )
            entry["workorders"] += 1
            if order["status"] in ACTIVE_STATUSES:
                entry["pending"] += 1
            elif order["status"] == "completed":
                entry["completed"] += 1
            entry["last_seen_at"] = max(entry["last_seen_at"], order["updated_at"])
            if entry["student_id_masked"] == "—" and masked != "—":
                entry["student_id_masked"] = masked
        items = sorted(
            people.values(),
            key=lambda item: (item["last_seen_at"], item["workorders"]),
            reverse=True,
        )
        return {
            "items": items,
            "total": len(items),
            "colleges": len({item["college"] for item in items if item["college"]}),
        }

    def evaluation(self, user: AuthUser) -> dict[str, Any]:
        """Run a deterministic retrieval smoke evaluation over the office policy set."""
        if not _is_staff(user):
            raise OfficeError("仅工作人员可运行制度检索评测", code="staff_only", status_code=403)
        cases = [
            ("补办校园卡多少钱", {"office-card"}),
            ("校园卡丢了怎么处理", {"office-card"}),
            ("宿舍网络断了怎么报修", {"office-network"}),
            ("请假超过三天谁审批", {"office-leave"}),
            ("返校以后怎么销假", {"office-leave"}),
            ("奖学金需要哪些材料", {"office-scholarship"}),
            ("转专业需要什么条件", {"office-transfer"}),
            ("图书可以借多久", {"office-library"}),
            ("考试作弊怎么处分", {"office-conduct"}),
            ("失物招领怎么写联系方式", {"office-community"}),
        ]
        details = []
        reciprocal_ranks: list[float] = []
        hits = 0
        for query, expected in cases:
            ranked = knowledge.search(query, limit=5)
            top_ids = [item["doc_id"] for item in ranked]
            rank = next(
                (index for index, doc_id in enumerate(top_ids, start=1) if doc_id in expected),
                None,
            )
            hit = rank is not None
            hits += int(hit)
            reciprocal_ranks.append(1 / rank if rank else 0)
            details.append(
                {
                    "query": query,
                    "expected": sorted(expected),
                    "rank": rank,
                    "hit": hit,
                    "top_doc_ids": top_ids,
                }
            )
        total = len(cases)
        return {
            "run_at": _now(),
            "dataset_size": total,
            "hit_rate": round(hits / total, 4) if total else 0,
            "mrr": round(sum(reciprocal_ranks) / total, 4) if total else 0,
            "details": details,
            "mode": "deterministic-local-evaluation",
        }

    def system_status(self, user: AuthUser) -> dict[str, Any]:
        if not _is_staff(user):
            raise OfficeError("仅工作人员可查看办公系统状态", code="staff_only", status_code=403)
        with self._connect() as db:
            counts = {
                table: int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "office_sessions",
                    "office_messages",
                    "office_workorders",
                    "office_notifications",
                    "office_lost_found",
                    "office_feedback",
                    "office_audit",
                )
            }
            schema = db.execute(
                "SELECT value FROM office_schema_meta WHERE key = 'schema_version'"
            ).fetchone()
        return {
            "status": "ok",
            "schema_version": schema["value"] if schema else "unknown",
            "database_scope": "isolated-office-db",
            "campus_integration": "simulated",
            "counts": counts,
            "privacy": {
                "learning_tables_used": False,
                "raw_files_uploaded": False,
                "full_student_id_public": False,
            },
        }
