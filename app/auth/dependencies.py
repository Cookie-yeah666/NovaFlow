from fastapi import Request

from app.auth.models import AuthUser


def get_current_user(request: Request) -> AuthUser:
    return request.state.experience_user

