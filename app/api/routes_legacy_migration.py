from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.routes_cloud_auth import _access_token, _csrf_token
from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.legacy_migration import LegacyMigrationError, LegacyMigrationService
from app.runtime import RuntimeRole


router = APIRouter(prefix="/auth/legacy", tags=["旧账号迁移"])


class LegacyClaimRequest(BaseModel):
    source_scope: str = Field(min_length=3, max_length=200)
    legacy_user_id: str = Field(min_length=1, max_length=200)
    migration_code: str = Field(min_length=8, max_length=16)
    legacy_password: str = Field(min_length=1, max_length=256)


class LegacyMigrationCodeRequest(BaseModel):
    source_scope: str = Field(min_length=3, max_length=200)
    legacy_user_id: str = Field(min_length=1, max_length=200)
    cloud_user_id: str = Field(min_length=1, max_length=200)
    device_id: str = Field(min_length=1, max_length=120)


class LegacyScanRequest(BaseModel):
    source_scope: str = Field(min_length=3, max_length=200)


def get_cloud_auth_service(request: Request) -> CloudAuthService:
    service = getattr(request.app.state, "cloud_auth_service", None)
    if service is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "cloud_auth_not_enabled", "message": "Cloud 身份服务尚未启用"},
        )
    return service


def get_legacy_migration_service(request: Request) -> LegacyMigrationService:
    service = getattr(request.app.state, "legacy_migration_service", None)
    if service is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "legacy_migration_not_enabled",
                "message": "旧账号迁移功能尚未启用",
            },
        )
    return service


def _require_desktop_local(request: Request) -> None:
    policy = getattr(request.app.state, "runtime_policy", None)
    if policy is None or policy.role is not RuntimeRole.DESKTOP_LOCAL:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "desktop_required",
                "message": "旧账号迁移码只能在 Desktop 本地运行时生成",
            },
        )


@router.post("/migration-code")
def issue_migration_code(
    payload: LegacyMigrationCodeRequest,
    request: Request,
    migration: LegacyMigrationService = Depends(get_legacy_migration_service),
) -> dict:
    _require_desktop_local(request)
    try:
        return migration.issue_migration_code(
            source_scope=payload.source_scope,
            legacy_user_id=payload.legacy_user_id,
            cloud_user_id=payload.cloud_user_id,
            device_id=payload.device_id,
        )
    except LegacyMigrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.post("/scan")
def scan_legacy_accounts(
    payload: LegacyScanRequest,
    request: Request,
    migration: LegacyMigrationService = Depends(get_legacy_migration_service),
) -> dict:
    _require_desktop_local(request)
    try:
        return migration.scan(source_scope=payload.source_scope)
    except LegacyMigrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.post("/claim")
def claim_legacy_account(
    payload: LegacyClaimRequest,
    request: Request,
    cloud_auth: CloudAuthService = Depends(get_cloud_auth_service),
    migration: LegacyMigrationService = Depends(get_legacy_migration_service),
) -> dict:
    try:
        identity = cloud_auth.authenticate_access(_access_token(request))
        cloud_auth.validate_csrf(identity["session_id"], _csrf_token(request))
    except CloudAuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    try:
        return migration.confirm_legacy_account(
            source_scope=payload.source_scope,
            legacy_user_id=payload.legacy_user_id,
            cloud_user_id=identity["user_id"],
            migration_code=payload.migration_code,
            legacy_password=payload.legacy_password,
            device_id=identity.get("device_id") or "",
        )
    except LegacyMigrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
