from __future__ import annotations

import hmac
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.cloud_service import CloudAuthError, CloudAuthService


router = APIRouter(prefix="/auth", tags=["Cloud 身份"])

ACCESS_COOKIE = "studyforge_cloud_access"
REFRESH_COOKIE = "studyforge_cloud_refresh"
CSRF_COOKIE = "studyforge_cloud_csrf"


class EmailCodeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class PhoneCodeRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=32)


class RegistrationConfirm(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=60)
    username: str | None = Field(default=None, max_length=32)
    school_code: str = Field(default="", max_length=40)
    student_id: str | None = Field(default=None, max_length=64)
    device_name: str = Field(default="Web browser", max_length=120)
    platform: str = Field(default="web", max_length=40)


class EmailRegistrationConfirm(RegistrationConfirm):
    email: str = Field(min_length=3, max_length=254)


class PhoneRegistrationConfirm(RegistrationConfirm):
    phone: str = Field(min_length=6, max_length=32)


class InviteRegistrationConfirm(BaseModel):
    invite_code: str = Field(min_length=1, max_length=32)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=60)
    username: str | None = Field(default=None, max_length=32)
    school_code: str = Field(default="", max_length=40)
    student_id: str | None = Field(default=None, max_length=64)
    device_name: str = Field(default="Web browser", max_length=120)
    platform: str = Field(default="web", max_length=40)


class PasswordLoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    device_name: str = Field(default="Web browser", max_length=120)
    platform: str = Field(default="web", max_length=40)


class VerificationSendRequest(BaseModel):
    purpose: Literal["register", "login"]
    channel: Literal["email", "phone"]
    identifier: str = Field(min_length=3, max_length=254)


class CodeLoginRequest(BaseModel):
    channel: Literal["email", "phone"]
    identifier: str = Field(min_length=3, max_length=254)
    code: str = Field(pattern=r"^[0-9]{6}$")
    device_name: str = Field(default="Web browser", max_length=120)
    platform: str = Field(default="web", max_length=40)


def get_cloud_auth_service(request: Request) -> CloudAuthService:
    service = getattr(request.app.state, "cloud_auth_service", None)
    if service is None:
        if not getattr(request.app.state, "cloud_auth_enabled", False):
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "cloud_auth_not_enabled",
                    "message": "Cloud 身份服务尚未启用",
                },
            )
        from app.deps import get_container

        service = get_container().cloud_auth_service
        request.app.state.cloud_auth_service = service
    if service is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "cloud_auth_unavailable",
                "message": "Cloud 身份服务暂不可用",
            },
        )
    return service


def _request_metadata(request: Request) -> tuple[str, str]:
    client = request.client.host if request.client else ""
    return client, request.headers.get("user-agent", "")


def _access_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    if authorization.casefold().startswith("bearer "):
        return authorization[7:].strip()
    return request.cookies.get(ACCESS_COOKIE, "")


def _csrf_token(request: Request) -> str:
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get("x-csrf-token", "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(
            status_code=403,
            detail={"code": "csrf_invalid", "message": "CSRF 凭证无效"},
        )
    return header


def _set_auth_cookies(
    response: Response,
    service: CloudAuthService,
    result: dict,
    *,
    include_csrf: bool = True,
) -> None:
    secure = service.settings.is_production
    response.set_cookie(
        ACCESS_COOKIE,
        result["access_token"],
        max_age=max(1, service.settings.cloud_auth_access_token_minutes) * 60,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        result["refresh_token"],
        max_age=max(1, service.settings.cloud_auth_refresh_token_days) * 86400,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    if include_csrf:
        response.set_cookie(
            CSRF_COOKIE,
            result["csrf_token"],
            max_age=max(1, service.settings.cloud_auth_refresh_token_days) * 86400,
            httponly=False,
            secure=secure,
            samesite="lax",
            path="/",
        )


def _clear_auth_cookies(response: Response) -> None:
    for name in (ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/")


def _public_session(result: dict) -> dict:
    return {
        "user": result["user"],
        "access_expires_at": result["access_expires_at"],
        "refresh_expires_at": result["refresh_expires_at"],
    }


def _cloud_error(exc: CloudAuthError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message, "detail": exc.detail},
    )


@router.get("/capabilities")
def capabilities(
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    sender = service.verification_sender
    delivery_configured = bool(getattr(sender, "is_configured", False))
    channels = set(getattr(sender, "channels", ("email", "phone")))
    phone_enabled = (
        service.settings.cloud_auth_phone_verification_enabled
        and delivery_configured
        and "phone" in channels
    )
    return {
        "enabled": True,
        "password_login": True,
        "registration": {
            "invite": (
                service.settings.cloud_auth_invite_enabled
                and service.has_active_invite_codes()
            ),
            "email": delivery_configured and "email" in channels,
            "phone": phone_enabled,
        },
        "code_login": {
            "email": delivery_configured and "email" in channels,
            "phone": phone_enabled,
        },
    }


@router.post("/register/email/request-code")
def request_email_registration_code(
    payload: EmailCodeRequest,
    request: Request,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, _user_agent = _request_metadata(request)
    try:
        service.request_registration_code(
            channel="email",
            identifier=payload.email,
            ip_address=ip_address,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    return {"status": "sent"}


@router.post("/register/phone/request-code")
def request_phone_registration_code(
    payload: PhoneCodeRequest,
    request: Request,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, _user_agent = _request_metadata(request)
    try:
        service.request_registration_code(
            channel="phone",
            identifier=payload.phone,
            ip_address=ip_address,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    return {"status": "sent"}


@router.post("/register/email/confirm")
def confirm_email_registration(
    payload: EmailRegistrationConfirm,
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, user_agent = _request_metadata(request)
    try:
        result = service.confirm_email_registration(
            email=payload.email,
            code=payload.code,
            password=payload.password,
            display_name=payload.display_name,
            username=payload.username,
            school_code=payload.school_code,
            student_id=payload.student_id,
            device_name=payload.device_name,
            platform=payload.platform,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _set_auth_cookies(response, service, result)
    return _public_session(result)


@router.post("/register/phone/confirm")
def confirm_phone_registration(
    payload: PhoneRegistrationConfirm,
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, user_agent = _request_metadata(request)
    try:
        result = service.confirm_phone_registration(
            phone=payload.phone,
            code=payload.code,
            password=payload.password,
            display_name=payload.display_name,
            username=payload.username,
            school_code=payload.school_code,
            student_id=payload.student_id,
            device_name=payload.device_name,
            platform=payload.platform,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _set_auth_cookies(response, service, result)
    return _public_session(result)


@router.post("/register/invite")
def confirm_invite_registration(
    payload: InviteRegistrationConfirm,
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, user_agent = _request_metadata(request)
    try:
        result = service.confirm_invite_registration(
            invite_code=payload.invite_code,
            email=payload.email,
            password=payload.password,
            display_name=payload.display_name,
            username=payload.username,
            school_code=payload.school_code,
            student_id=payload.student_id,
            device_name=payload.device_name,
            platform=payload.platform,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _set_auth_cookies(response, service, result)
    return _public_session(result)


@router.post("/verification/send")
def send_verification_code(
    payload: VerificationSendRequest,
    request: Request,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, _user_agent = _request_metadata(request)
    try:
        if payload.purpose == "register":
            service.request_registration_code(
                channel=payload.channel,
                identifier=payload.identifier,
                ip_address=ip_address,
            )
        else:
            service.request_login_code(
                channel=payload.channel,
                identifier=payload.identifier,
                ip_address=ip_address,
            )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    return {"status": "sent"}


@router.post("/login/password")
def login_password(
    payload: PasswordLoginRequest,
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, user_agent = _request_metadata(request)
    try:
        result = service.login_password(
            identifier=payload.identifier,
            password=payload.password,
            device_name=payload.device_name,
            platform=payload.platform,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _set_auth_cookies(response, service, result)
    return _public_session(result)


@router.post("/login/code")
def login_code(
    payload: CodeLoginRequest,
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    ip_address, user_agent = _request_metadata(request)
    try:
        result = service.login_with_code(
            channel=payload.channel,
            identifier=payload.identifier,
            code=payload.code,
            device_name=payload.device_name,
            platform=payload.platform,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _set_auth_cookies(response, service, result)
    return _public_session(result)


@router.post("/refresh")
def refresh(
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    refresh_token = request.cookies.get(REFRESH_COOKIE, "")
    csrf_cookie = request.cookies.get(CSRF_COOKIE, "")
    csrf_header = request.headers.get("x-csrf-token", "")
    csrf_token = (
        csrf_cookie
        if csrf_cookie
        and csrf_header
        and hmac.compare_digest(csrf_cookie, csrf_header)
        else ""
    )
    try:
        result = service.refresh_session(
            refresh_token=refresh_token,
            csrf_token=csrf_token,
            device_name="Web browser",
            platform="web",
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _set_auth_cookies(response, service, result, include_csrf=False)
    return _public_session(result)


@router.get("/me")
def me(
    request: Request,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    try:
        identity = service.authenticate_access(_access_token(request))
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    return {
        key: identity[key]
        for key in (
            "user_id",
            "status",
            "display_name",
            "school_code",
            "student_id",
            "created_at",
            "updated_at",
            "device_id",
        )
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    try:
        service.logout(
            access_token=_access_token(request),
            refresh_token=request.cookies.get(REFRESH_COOKIE, ""),
            csrf_token=_csrf_token(request),
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _clear_auth_cookies(response)
    return {"logged_out": True}


@router.post("/logout-all")
def logout_all(
    request: Request,
    response: Response,
    service: CloudAuthService = Depends(get_cloud_auth_service),
) -> dict:
    try:
        service.logout_all(
            access_token=_access_token(request),
            refresh_token=request.cookies.get(REFRESH_COOKIE, ""),
            csrf_token=_csrf_token(request),
        )
    except CloudAuthError as exc:
        raise _cloud_error(exc) from exc
    _clear_auth_cookies(response)
    return {"logged_out_all": True}
