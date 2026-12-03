from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.experience.store import ExperienceStore
from app.runtime import RuntimeRole

router = APIRouter(prefix="/experience", tags=["体验会话"])


class LoginRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=100)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    display_name: str | None = Field(default=None, min_length=1, max_length=40)
    email: str | None = Field(default=None, max_length=120)
    college: str | None = Field(default=None, max_length=80)
    major: str | None = Field(default=None, max_length=80)


class PreferencesUpdate(BaseModel):
    visible_workspaces: list[str]
    workspace_order: list[str] = Field(default_factory=list)
    today_layout: dict[str, dict]
    view_copy: dict[str, dict] = Field(default_factory=dict)
    hidden_example_courses: list[str] = Field(default_factory=list)
    exam_countdown_mode: Literal["next", "all"] = "next"


class LocalSetupRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(min_length=1, max_length=40)


def _store() -> ExperienceStore:
    from app.main import experience_store

    return experience_store


def _accounts():
    from app.main import get_account_store

    return get_account_store()


def _local_setup_allowed(request: Request) -> bool:
    policy = getattr(request.app.state, "runtime_policy", None)
    if policy is None or policy.role is RuntimeRole.CLOUD:
        return False
    return not bool(getattr(request.app.state, "cloud_auth_enabled", False))


@router.get("/setup-status")
def setup_status(request: Request) -> dict:
    allowed = _local_setup_allowed(request)
    return {
        "allowed": allowed,
        "required": allowed and not _accounts().has_users(),
    }


@router.post("/setup")
def setup_local_account(
    payload: LocalSetupRequest,
    request: Request,
    response: Response,
) -> dict:
    if not _local_setup_allowed(request):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "local_setup_not_allowed",
                "message": "本机账号初始化仅在 Desktop 本地模式开放",
            },
        )
    accounts = _accounts()
    if accounts.has_users():
        raise HTTPException(
            status_code=409,
            detail={
                "code": "local_setup_already_completed",
                "message": "本机账号已经初始化，请直接登录",
            },
        )
    try:
        accounts.create_initial_user(
            student_id=payload.student_id,
            password=payload.password,
            display_name=payload.display_name,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "local_setup_conflict", "message": str(exc)},
        ) from exc
    result = accounts.login(payload.student_id.strip(), payload.password)
    if result is None:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "local_setup_login_failed",
                "message": "账号已创建，但自动登录失败，请使用新账号登录",
            },
        )
    user, token = result
    response.set_cookie(
        "studyforge_session",
        token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return {
        **user.model_dump(),
        "preferences": accounts.preferences(user.user_id),
    }


@router.get("/me")
def me(user: AuthUser = Depends(get_current_user)) -> dict:
    data = user.model_dump()
    if not user.anonymous:
        data["preferences"] = _accounts().preferences(user.user_id)
    return data


@router.post("/login")
def login(payload: LoginRequest, response: Response) -> dict:
    result = _accounts().login(payload.student_id, payload.password)
    if result is None:
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_login", "message": "学号或密码不正确"},
        )
    user, token = result
    response.set_cookie(
        "studyforge_session",
        token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return {
        **user.model_dump(),
        "preferences": _accounts().preferences(user.user_id),
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    _accounts().logout(getattr(request.state, "session_token", None))
    response.delete_cookie("studyforge_session", path="/")
    return {"logged_out": True}


@router.patch("/me")
def update_me(
    payload: ProfileUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    if user.anonymous:
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "请先登录"})
    updated = _accounts().update_profile(
        user.user_id, payload.model_dump(exclude_none=True)
    )
    if updated is None:
        raise HTTPException(status_code=404, detail={"code": "user_not_found", "message": "用户不存在"})
    return updated.model_dump()


@router.get("/preferences")
def get_preferences(user: AuthUser = Depends(get_current_user)) -> dict:
    if user.anonymous:
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "请先登录"})
    return _accounts().preferences(user.user_id)


@router.put("/preferences")
def save_preferences(
    payload: PreferencesUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    if user.anonymous:
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "请先登录"})
    return _accounts().save_preferences(user.user_id, payload.model_dump())


@router.post("/reset")
def reset(user: AuthUser = Depends(get_current_user)) -> dict:
    owner_id = _store().reset(user)
    from app.main import demo_service

    demo_service.reset(owner_id)
    return {"status": "reset", "owner_id": owner_id}

