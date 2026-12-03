from __future__ import annotations

import secrets
import threading

from app.auth.models import AuthUser


class ExperienceStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, AuthUser] = {}

    def ensure(self, session_id: str | None) -> AuthUser:
        sid = session_id or secrets.token_urlsafe(24)
        with self._lock:
            user = self._sessions.get(sid)
            if user is None:
                user_id = f"guest-{sid[:20]}"
                user = AuthUser(
                    user_id=user_id,
                    username=user_id,
                    name="体验同学",
                    display_name="体验同学",
                    role="student",
                    student_id=user_id,
                    status="active",
                )
                self._sessions[sid] = user
            return user

    def reset(self, user: AuthUser) -> str:
        with self._lock:
            for sid, candidate in list(self._sessions.items()):
                if candidate.user_id == user.user_id:
                    del self._sessions[sid]
        return user.user_id

