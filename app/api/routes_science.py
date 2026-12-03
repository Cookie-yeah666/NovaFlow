from __future__ import annotations

import base64
import os
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.auth.local_store import LocalAccountStore
from app.config import get_settings
from app.deps import get_container
from app.science.worker import enqueue_inline


router = APIRouter(prefix="/science", tags=["科学研究工作台"])


def _owner(user: AuthUser) -> str:
    if user.role not in {"student", "admin"}:
        raise HTTPException(
            403,
            detail={"code": "science_forbidden", "message": "科研工作台仅学生/管理员可用"},
        )
    return user.student_id or user.username or user.user_id


def _require_admin(user: AuthUser) -> None:
    if not _can_moderate(user):
        raise HTTPException(
            403,
            detail={
                "code": "moderation_forbidden",
                "message": "只有管理员可以审核公开模板",
            },
        )


def _can_moderate(user: AuthUser) -> bool:
    if user.role == "admin":
        return True
    settings = get_settings()
    if not settings.science_moderation_bootstrap_first_user or user.anonymous:
        return False
    first_user = LocalAccountStore(settings.auth_db_path).first_user_id()
    return bool(first_user and user.user_id == first_user)


def _service():
    return get_container().science


def _catalog():
    return get_container().catalog


def _textbooks():
    return get_container().textbooks


def _templates():
    return get_container().templates


def _generations():
    return get_container().generations


def _domain_call(callback, *args, **kwargs):
    try:
        return callback(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(
            404, detail={"code": "science_not_found", "message": str(exc)}
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400, detail={"code": "science_invalid", "message": str(exc)}
        ) from exc


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    subject: str = Field(default="", max_length=80)
    experiment_type: str = Field(default="other", max_length=40)
    objective: str = Field(default="", max_length=4000)
    experiment_date: str = Field(default="", max_length=20)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    subject: str | None = Field(default=None, max_length=80)
    experiment_type: str | None = Field(default=None, max_length=40)
    objective: str | None = Field(default=None, max_length=4000)
    experiment_date: str | None = Field(default=None, max_length=20)
    metadata: dict[str, Any] | None = None


class DatasetUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)
    name: str = Field(default="", max_length=120)
    source: str = Field(default="用户上传", max_length=500)
    sheet_name: str | None = Field(default=None, max_length=120)


class DatasetPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    source: str | None = Field(default=None, max_length=500)
    metadata: dict[str, Any] | None = None


class SheetImport(BaseModel):
    sheet_name: str = Field(min_length=1, max_length=120)


class DatasetMergeRequest(BaseModel):
    name: str = Field(default="合并数据集", max_length=120)
    mode: str = Field(default="append", max_length=20)
    dataset_ids: list[str] = Field(min_length=2, max_length=20)
    column_mappings: dict[str, dict[str, str]] = Field(default_factory=dict)
    target_units: dict[str, str] = Field(default_factory=dict)
    left_on: list[str] = Field(default_factory=list)
    right_on: list[str] = Field(default_factory=list)
    how: str = Field(default="inner", max_length=20)
    confirmation: bool = False


class UnitUpdate(BaseModel):
    units: dict[str, str]


class PreprocessRequest(BaseModel):
    operations: list[dict[str, Any]] = Field(min_length=1, max_length=30)


class ProfileRequest(BaseModel):
    version_id: str | None = None


class AssetUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)


class AssetOCRRequest(BaseModel):
    language: str = Field(default="eng", max_length=40)
    use_external_model: bool = False


class AssetTextSave(BaseModel):
    text: str = Field(min_length=1, max_length=500_000)
    source: str = Field(default="ocr_reviewed", max_length=40)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TextbookUpload(BaseModel):
    project_id: str = Field(min_length=1, max_length=100)
    experiment_slug: str = Field(min_length=1, max_length=120)
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)


class TextbookExcerptRequest(BaseModel):
    experiment_slug: str = Field(min_length=1, max_length=120)
    limit: int = Field(default=8, ge=1, le=30)


class TextbookSummaryRequest(BaseModel):
    experiment_slug: str = Field(min_length=1, max_length=120)
    target_characters: int = Field(default=1200, ge=120, le=12000)
    max_tokens: int = Field(default=1800, ge=128, le=32768)
    use_ai: bool = True


class TemplateUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)
    name: str = Field(default="", max_length=160)


class GenerationRequest(BaseModel):
    project_id: str = Field(default="", max_length=100)
    experiment_slug: str = Field(min_length=1, max_length=120)
    mode: str = Field(pattern="^(free|template)$")
    template_id: str = Field(default="", max_length=100)
    max_tokens: int = Field(default=4096, ge=128, le=32768)
    target_characters: int = Field(default=3000, ge=120, le=20000)
    sections: list[str] = Field(
        default_factory=lambda: ["title", "principle", "result", "discussion"],
        max_length=20,
    )
    use_ai: bool = True
    user_notes: str = Field(default="", max_length=20000)


class TemplateReviewRequest(BaseModel):
    approved: bool
    note: str = Field(default="", max_length=1000)


class TemplateAIPrecheckRequest(BaseModel):
    use_ai: bool = True


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=30)


class PlanRequest(BaseModel):
    dataset_id: str
    use_ai: bool = True
    user_context: str = Field(default="", max_length=8000)


class ProtocolRequest(BaseModel):
    dataset_id: str | None = None
    name: str = Field(default="分析方案", max_length=160)
    experiment_type: str = Field(default="", max_length=60)
    goal: str = Field(default="", max_length=4000)
    ai_plan: dict[str, Any]
    decisions: dict[str, Any] = Field(default_factory=dict)
    confirmed: bool = False


class ValidateRequest(BaseModel):
    dataset_id: str
    method_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    version_id: str | None = None


class RunRequest(BaseModel):
    dataset_id: str
    method_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    version_id: str | None = None
    protocol_id: str | None = None
    random_seed: int | None = Field(default=None, ge=0, le=2**32 - 1)


class FigureRequest(BaseModel):
    dataset_id: str
    chart_type: str
    config: dict[str, Any] = Field(default_factory=dict)
    dataset_version_id: str | None = None
    run_id: str | None = None
    name: str = Field(default="", max_length=160)
    render_static: bool = True


class ExperimentPlotRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(min_length=2, max_length=500)
    title: str = Field(default="截止电压与入射光频率呈线性关系", max_length=120)
    data_status: str = Field(default="用户输入数据", max_length=80)


class ReportRequest(BaseModel):
    report_type: str = Field(default="full", max_length=30)
    title: str = Field(default="", max_length=180)
    run_ids: list[str] = Field(default_factory=list, max_length=50)
    output_format: str = Field(default="md", max_length=10)
    scope: str = Field(default="selected", max_length=20)


class VersionRestoreRequest(BaseModel):
    reason: str = Field(default="", max_length=1000)


class ArchiveRestoreRequest(BaseModel):
    project_id: str = Field(default="", max_length=100)
    reason: str = Field(default="", max_length=1000)


def _decode(payload: str) -> bytes:
    try:
        return base64.b64decode(payload, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            400,
            detail={"code": "invalid_file_encoding", "message": "文件内容不是有效的 Base64"},
        ) from exc


@router.get("/capabilities")
def science_capabilities(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    _owner(user)
    settings = get_container().settings
    from app.science.ocr import local_ocr_status

    ocr = local_ocr_status()
    return {
        "backend": "FastAPI + SQLite",
        "calculation": "registered Python methods only",
        "worker_mode": settings.science_worker_mode,
        "independent_worker_command": "python -m app.science.worker",
        "max_upload_mb": round(settings.science_max_upload_bytes / 1024 / 1024, 1),
        "max_uncompressed_mb": round(
            settings.science_max_uncompressed_bytes / 1024 / 1024, 1
        ),
        "max_rows": settings.science_max_rows,
        "max_columns": settings.science_max_columns,
        "max_sheets": settings.science_max_sheets,
        "job_timeout_seconds": settings.science_job_timeout_seconds,
        "arbitrary_code_execution": False,
        "process_isolation": (
            "注册方法在可终止子进程中执行；Web 进程只监控心跳、超时和取消。"
            "当前未自动启用容器网络/文件系统隔离，生产环境仍建议独立容器。"
        ),
        "hard_timeout": True,
        "process_memory_limit_mb": settings.science_process_memory_mb,
        "process_cpu_limit_seconds": settings.science_process_cpu_seconds,
        "resource_limit_engine": (
            "Windows Job Object" if os.name == "nt"
            else "POSIX RLIMIT + parent-death signal"
        ),
        "worker_heartbeat_seconds": settings.science_worker_heartbeat_seconds,
        "worker_lease_seconds": settings.science_worker_lease_seconds,
        "local_ocr": ocr,
        "automatic_backup_enabled": settings.science_auto_backup_enabled,
        "automatic_backup_interval_hours": settings.science_backup_interval_hours,
        "sqlite_wal": "enabled when filesystem supports WAL",
        "container_isolation": "unverified/unconfigured",
        "qoder_sites_persistent_disk": "unverified",
        "qoder_sites_background_worker": "unverified",
        "moderation_access": _can_moderate(user),
    }


@router.get("/catalog", summary="实验目录与软搜索")
def search_experiment_catalog(
    q: str = Query(default="", max_length=120),
    category: str = Query(default="", max_length=80),
    discipline: str = Query(default="", max_length=80),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _catalog().search(
        _owner(user),
        q,
        category=category,
        discipline=discipline,
        limit=limit,
        offset=offset,
    )


@router.get("/catalog/{slug}", summary="实验详情")
def get_experiment_catalog_item(
    slug: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    item = _catalog().get(_owner(user), slug)
    if item is None:
        raise HTTPException(
            404,
            detail={"code": "experiment_not_found", "message": "实验不存在"},
        )
    return item


@router.post("/catalog/{slug}/plot", summary="根据实验工作表重新计算并绘图")
def plot_experiment_worksheet(
    slug: str,
    payload: ExperimentPlotRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)

    def run() -> dict[str, Any]:
        from app.science.experiment_worksheet import (
            analyze_planck_measurements,
            render_planck_plot,
        )

        if slug != "planck-constant":
            raise LookupError("该实验尚未配置数据处理配方")
        analysis = analyze_planck_measurements(payload.rows)
        files = render_planck_plot(
            analysis,
            title=payload.title,
            data_status=payload.data_status,
        )
        return {
            "analysis": analysis,
            "svg": files["svg"].decode("utf-8"),
        }

    return _domain_call(run)


@router.post("/catalog/import", summary="导入私人实验包")
def import_experiment_pack(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(_catalog().import_pack, _owner(user), payload)


@router.post("/catalog/{slug}/submit", summary="提交私人实验包公开审核")
def submit_experiment_pack(
    slug: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _catalog().submit_public,
        _owner(user),
        slug,
    )


@router.get("/catalog/moderation/pending", summary="待审核实验包")
def pending_experiment_packs(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _catalog().moderation_queue()


@router.get("/catalog/moderation/stats", summary="实验包生态统计")
def experiment_pack_stats(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _catalog().moderation_stats()


@router.post("/catalog/{experiment_id}/review", summary="管理员审核实验包")
def review_experiment_pack(
    experiment_id: str,
    payload: TemplateReviewRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _domain_call(
        _catalog().review,
        _owner(user),
        experiment_id,
        approved=payload.approved,
        note=payload.note,
    )


@router.post("/textbooks", summary="导入教材并提取原始文字")
def upload_textbook(
    payload: TextbookUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _textbooks().import_textbook,
        _owner(user),
        project_id=payload.project_id,
        experiment_slug=payload.experiment_slug,
        filename=payload.filename,
        data=_decode(payload.content_base64),
    )


@router.post("/textbooks/{asset_id}/excerpts", summary="定位实验相关教材片段")
def extract_textbook_excerpts(
    asset_id: str,
    payload: TextbookExcerptRequest,
    project_id: str = Query(min_length=1, max_length=100),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _textbooks().extract_excerpts,
        _owner(user),
        project_id=project_id,
        asset_id=asset_id,
        experiment_slug=payload.experiment_slug,
        limit=payload.limit,
    )


@router.post("/textbooks/{asset_id}/summary", summary="AI 或抽取式压缩教材")
def summarize_textbook_excerpts(
    asset_id: str,
    payload: TextbookSummaryRequest,
    project_id: str = Query(min_length=1, max_length=100),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _textbooks().summarize,
        _owner(user),
        project_id=project_id,
        asset_id=asset_id,
        experiment_slug=payload.experiment_slug,
        target_characters=payload.target_characters,
        max_tokens=payload.max_tokens,
        use_ai=payload.use_ai,
    )


@router.get("/templates", summary="本地报告模板库")
def list_report_templates(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _templates().list_templates(
        _owner(user),
        limit=limit,
        offset=offset,
    )


@router.post("/templates", summary="上传本地报告模板")
def upload_report_template(
    payload: TemplateUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _templates().upload,
        _owner(user),
        filename=payload.filename,
        data=_decode(payload.content_base64),
        name=payload.name,
    )


@router.post("/templates/{template_id}/recognize", summary="识别模板结构")
def recognize_report_template(
    template_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _templates().recognize,
        _owner(user),
        template_id,
    )


@router.get("/templates/{template_id}/download", summary="下载原始模板")
def download_report_template(
    template_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    path, filename = _domain_call(
        _templates().download,
        _owner(user),
        template_id,
    )
    return FileResponse(path, filename=filename)


@router.get("/templates/public", summary="公开模板库")
def list_public_report_templates(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)
    return _templates().list_public(
        query=q,
        limit=limit,
        offset=offset,
    )


@router.delete("/templates/{template_id}", summary="删除本地模板")
def delete_report_template(
    template_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    return _domain_call(
        _templates().delete,
        _owner(user),
        template_id,
    )


@router.post("/templates/{template_id}/submit", summary="提交模板公开审核")
def submit_report_template(
    template_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _templates().submit_public,
        _owner(user),
        template_id,
    )


@router.get("/templates/moderation/pending", summary="待审核模板")
def pending_report_templates(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _templates().moderation_queue()


@router.get("/templates/moderation/stats", summary="模板生态统计")
def report_template_moderation_stats(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _templates().moderation_stats()


@router.post("/templates/{template_id}/ai-review", summary="公开模板 AI 预审")
def ai_precheck_report_template(
    template_id: str,
    payload: TemplateAIPrecheckRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _domain_call(
        _templates().ai_precheck,
        _owner(user),
        template_id,
        use_ai=payload.use_ai,
    )


@router.post("/templates/{template_id}/review", summary="管理员审核公开模板")
def review_report_template(
    template_id: str,
    payload: TemplateReviewRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    return _domain_call(
        _templates().review,
        _owner(user),
        template_id,
        approved=payload.approved,
        note=payload.note,
    )


@router.get(
    "/templates/public/{template_id}/download",
    summary="下载公开模板",
)
def download_public_report_template(
    template_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    _owner(user)
    path, filename = _domain_call(
        _templates().public_download,
        template_id,
    )
    return FileResponse(path, filename=filename)


@router.post("/generations", summary="创建报告生成任务")
def start_report_generation(
    payload: GenerationRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    job = _domain_call(
        _generations().start,
        owner,
        payload.model_dump(),
    )
    background_tasks.add_task(
        _generations().run,
        owner,
        job["id"],
    )
    return job


@router.get("/generations/{job_id}", summary="读取生成进度与结果")
def get_report_generation(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(_generations().get, _owner(user), job_id)


@router.get("/generations/{job_id}/events", summary="读取生成阶段事件")
def get_report_generation_events(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    items = _domain_call(
        _generations().store.list_generation_events,
        job_id,
        _owner(user),
    )
    return {"items": items, "total": len(items)}


@router.post("/generations/{job_id}/cancel", summary="取消报告生成")
def cancel_report_generation(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _generations().cancel(_owner(user), job_id)
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "science_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            409,
            detail={"code": "generation_already_finished", "message": str(exc)},
        ) from exc


@router.get("/generations/{job_id}/download", summary="下载生成结果")
def download_report_generation(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    path, filename = _domain_call(
        _generations().download,
        _owner(user),
        job_id,
    )
    return FileResponse(path, filename=filename)


@router.get("/projects")
def list_projects(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().list_projects(_owner(user))


@router.post("/projects")
def create_project(
    payload: ProjectCreate, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().create_project, _owner(user), payload.model_dump())


@router.get("/projects/{project_id}")
def get_project(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(
        _service().project_overview, _owner(user), project_id
    )


@router.patch("/projects/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().update_project,
        _owner(user),
        project_id,
        payload.model_dump(exclude_none=True),
    )


@router.delete("/projects/{project_id}")
def delete_project(
    project_id: str,
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().delete_project, _owner(user), project_id, confirm
    )


@router.post("/projects/{project_id}/restore")
def restore_project(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().restore_project, _owner(user), project_id)


@router.get("/recycle")
def list_recycle(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().recycle(_owner(user))


@router.post("/recycle/{entity_type}/{entity_id}/restore")
def restore_recycle_item(
    entity_type: str,
    entity_id: str,
    payload: ArchiveRestoreRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().restore_archived,
        _owner(user),
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=payload.project_id,
        reason=payload.reason,
    )


@router.delete("/recycle/{entity_type}/{entity_id}")
def purge_recycle_item(
    entity_type: str,
    entity_id: str,
    project_id: str = "",
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().purge_archived,
        _owner(user),
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        confirm=confirm,
    )


@router.get("/projects/{project_id}/datasets")
def list_datasets(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().list_datasets, _owner(user), project_id)


@router.post("/projects/{project_id}/datasets")
def upload_dataset(
    project_id: str,
    payload: DatasetUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().import_dataset,
        _owner(user),
        project_id,
        filename=payload.filename,
        data=_decode(payload.content_base64),
        sheet_name=payload.sheet_name,
        name=payload.name,
        source=payload.source,
    )


@router.post("/projects/{project_id}/datasets/merge")
def merge_datasets(
    project_id: str,
    payload: DatasetMergeRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().merge_datasets,
        _owner(user),
        project_id,
        name=payload.name,
        mode=payload.mode,
        dataset_ids=payload.dataset_ids,
        column_mappings=payload.column_mappings,
        target_units=payload.target_units,
        left_on=payload.left_on,
        right_on=payload.right_on,
        how=payload.how,
        confirmation=payload.confirmation,
    )


@router.get("/projects/{project_id}/datasets/{dataset_id}")
def get_dataset(
    project_id: str,
    dataset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().get_dataset, _owner(user), project_id, dataset_id
    )


@router.patch("/projects/{project_id}/datasets/{dataset_id}")
def update_dataset(
    project_id: str,
    dataset_id: str,
    payload: DatasetPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().update_dataset,
        _owner(user),
        project_id,
        dataset_id,
        payload.model_dump(exclude_none=True),
    )


@router.delete("/projects/{project_id}/datasets/{dataset_id}")
def delete_dataset(
    project_id: str,
    dataset_id: str,
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().delete_dataset,
        _owner(user),
        project_id,
        dataset_id,
        confirm,
    )


@router.post("/projects/{project_id}/datasets/{dataset_id}/restore")
def restore_dataset(
    project_id: str,
    dataset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().restore_dataset, _owner(user), project_id, dataset_id
    )


@router.post("/projects/{project_id}/datasets/{dataset_id}/sheet")
def import_sheet(
    project_id: str,
    dataset_id: str,
    payload: SheetImport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().import_dataset_sheet,
        _owner(user),
        project_id,
        dataset_id,
        payload.sheet_name,
    )


@router.get("/projects/{project_id}/datasets/{dataset_id}/preview")
def preview_dataset(
    project_id: str,
    dataset_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    version_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().preview_dataset,
        _owner(user),
        project_id,
        dataset_id,
        page=page,
        page_size=page_size,
        version_id=version_id,
    )


@router.get("/projects/{project_id}/datasets/{dataset_id}/quality")
def dataset_quality(
    project_id: str,
    dataset_id: str,
    version_id: str | None = None,
    persist: bool = False,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().quality,
        _owner(user),
        project_id,
        dataset_id,
        version_id=version_id,
        persist=persist,
    )


@router.post("/projects/{project_id}/datasets/{dataset_id}/profile-jobs")
def start_profile_job(
    project_id: str,
    dataset_id: str,
    payload: ProfileRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().start_profile_job,
        _owner(user),
        project_id,
        dataset_id,
        version_id=payload.version_id,
    )


@router.get("/projects/{project_id}/profile-jobs/{job_id}")
def get_profile_job(
    project_id: str,
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().get_profile_job, _owner(user), project_id, job_id
    )


@router.put("/projects/{project_id}/datasets/{dataset_id}/units")
def set_units(
    project_id: str,
    dataset_id: str,
    payload: UnitUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().set_dataset_units,
        _owner(user),
        project_id,
        dataset_id,
        payload.units,
    )


@router.post("/projects/{project_id}/datasets/{dataset_id}/preprocess")
def preprocess_dataset(
    project_id: str,
    dataset_id: str,
    payload: PreprocessRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().preprocess,
        _owner(user),
        project_id,
        dataset_id,
        payload.operations,
    )


@router.get(
    "/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/diff"
)
def version_diff(
    project_id: str,
    dataset_id: str,
    version_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().version_diff,
        _owner(user),
        project_id,
        dataset_id,
        version_id,
    )


@router.post(
    "/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/restore"
)
def restore_version(
    project_id: str,
    dataset_id: str,
    version_id: str,
    payload: VersionRestoreRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().restore_version,
        _owner(user),
        project_id,
        dataset_id,
        version_id,
        reason=payload.reason,
    )


@router.delete(
    "/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}"
)
def delete_version(
    project_id: str,
    dataset_id: str,
    version_id: str,
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().delete_version,
        _owner(user),
        project_id,
        dataset_id,
        version_id,
        confirm,
    )


@router.get("/projects/{project_id}/datasets/{dataset_id}/download")
def download_dataset(
    project_id: str,
    dataset_id: str,
    version_id: str | None = None,
    original: bool = False,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    path, filename = _domain_call(
        _service().dataset_download,
        _owner(user),
        project_id,
        dataset_id,
        version_id=version_id,
        original=original,
    )
    return FileResponse(path, filename=filename)


@router.get("/projects/{project_id}/assets")
def list_assets(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().list_assets, _owner(user), project_id)


@router.post("/projects/{project_id}/assets")
def upload_asset(
    project_id: str,
    payload: AssetUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().upload_asset,
        _owner(user),
        project_id,
        filename=payload.filename,
        data=_decode(payload.content_base64),
    )


@router.get("/projects/{project_id}/assets/{asset_id}/download")
def download_asset(
    project_id: str,
    asset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    path, filename = _domain_call(
        _service().asset_download, _owner(user), project_id, asset_id
    )
    return FileResponse(path, filename=filename)


@router.delete("/projects/{project_id}/assets/{asset_id}")
def delete_asset(
    project_id: str,
    asset_id: str,
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().delete_asset, _owner(user), project_id, asset_id, confirm
    )


@router.post("/projects/{project_id}/assets/{asset_id}/restore")
def restore_asset(
    project_id: str,
    asset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().restore_asset, _owner(user), project_id, asset_id
    )


@router.post("/projects/{project_id}/assets/search")
def search_assets(
    project_id: str,
    payload: SearchRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().search_assets,
        _owner(user),
        project_id,
        payload.query,
        payload.limit,
    )


@router.get("/ocr/status")
def ocr_status(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    _owner(user)
    from app.science.ocr import local_ocr_status

    return local_ocr_status()


@router.post("/projects/{project_id}/assets/{asset_id}/ocr")
def ocr_asset(
    project_id: str,
    asset_id: str,
    payload: AssetOCRRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().ocr_asset,
        _owner(user),
        project_id,
        asset_id,
        language=payload.language,
        use_external_model=payload.use_external_model,
    )


@router.get("/projects/{project_id}/assets/{asset_id}/text-versions")
def asset_text_versions(
    project_id: str,
    asset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().asset_text_versions, _owner(user), project_id, asset_id
    )


@router.post("/projects/{project_id}/assets/{asset_id}/text")
def save_asset_text(
    project_id: str,
    asset_id: str,
    payload: AssetTextSave,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().save_asset_text,
        _owner(user),
        project_id,
        asset_id,
        text=payload.text,
        source=payload.source,
        metadata=payload.metadata,
    )


@router.post("/projects/{project_id}/plan")
def propose_plan(
    project_id: str,
    payload: PlanRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().propose_plan,
        _owner(user),
        project_id,
        payload.dataset_id,
        use_ai=payload.use_ai,
        user_context=payload.user_context,
    )


@router.get("/projects/{project_id}/protocols")
def list_protocols(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    owner = _owner(user)
    _domain_call(_service()._require_project, owner, project_id)
    return {"items": _service().store.list_protocols(project_id, owner)}


@router.post("/projects/{project_id}/protocols")
def create_protocol(
    project_id: str,
    payload: ProtocolRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().save_protocol,
        _owner(user),
        project_id,
        dataset_id=payload.dataset_id,
        name=payload.name,
        experiment_type=payload.experiment_type,
        goal=payload.goal,
        ai_plan=payload.ai_plan,
        decisions=payload.decisions,
        confirmed=payload.confirmed,
    )


@router.get("/methods")
def list_methods(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    _owner(user)
    return _service().list_methods()


@router.post("/projects/{project_id}/validate")
def validate_parameters(
    project_id: str,
    payload: ValidateRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().validate_run,
        _owner(user),
        project_id,
        payload.dataset_id,
        payload.method_id,
        payload.parameters,
        version_id=payload.version_id,
    )


@router.get("/projects/{project_id}/jobs")
def list_jobs(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().list_jobs, _owner(user), project_id)


@router.post("/projects/{project_id}/runs")
def create_run(
    project_id: str,
    payload: RunRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    job = _domain_call(
        _service().create_run,
        _owner(user),
        project_id,
        payload.dataset_id,
        method_id=payload.method_id,
        parameters=payload.parameters,
        version_id=payload.version_id,
        protocol_id=payload.protocol_id,
        random_seed=payload.random_seed,
    )
    if get_container().settings.science_worker_mode == "inline":
        enqueue_inline(_service(), job)
    return job


@router.get("/projects/{project_id}/jobs/{job_id}")
def get_job(
    project_id: str,
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().get_job, _owner(user), project_id, job_id
    )


@router.post("/projects/{project_id}/jobs/{job_id}/cancel")
def cancel_job(
    project_id: str,
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return _domain_call(
        _service().cancel_job, owner, project_id, job_id
    )


@router.get("/projects/{project_id}/runs")
def list_runs(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().list_runs, _owner(user), project_id)


@router.get("/projects/{project_id}/runs/{run_id}")
def get_run(
    project_id: str,
    run_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().get_run, _owner(user), project_id, run_id
    )


@router.post("/projects/{project_id}/runs/{run_id}/rerun")
def rerun(
    project_id: str,
    run_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    job = _domain_call(_service().rerun, _owner(user), project_id, run_id)
    if get_container().settings.science_worker_mode == "inline":
        enqueue_inline(_service(), job)
    return job


@router.get("/projects/{project_id}/run-comparison")
def compare_runs(
    project_id: str,
    left: str,
    right: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().compare_runs, _owner(user), project_id, left, right
    )


@router.post("/projects/{project_id}/runs/{run_id}/explain")
def explain_run(
    project_id: str,
    run_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().explain_run, _owner(user), project_id, run_id
    )


@router.get("/projects/{project_id}/figures")
def list_figures(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().list_figures, _owner(user), project_id)


@router.post("/projects/{project_id}/figures")
def generate_figure(
    project_id: str,
    payload: FigureRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().generate_figure,
        _owner(user),
        project_id,
        payload.dataset_id,
        chart_type=payload.chart_type,
        config=payload.config,
        run_id=payload.run_id,
        dataset_version_id=payload.dataset_version_id,
        name=payload.name,
        render_static=payload.render_static,
    )


@router.delete("/projects/{project_id}/figures/{figure_id}")
def delete_figure(
    project_id: str,
    figure_id: str,
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().delete_figure, _owner(user), project_id, figure_id, confirm
    )


@router.post("/projects/{project_id}/figures/{figure_id}/restore")
def restore_figure(
    project_id: str,
    figure_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().restore_figure, _owner(user), project_id, figure_id
    )


@router.get("/projects/{project_id}/artifacts/{artifact_id}/download")
def download_artifact(
    project_id: str,
    artifact_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    path, filename, mime = _domain_call(
        _service().artifact_download, _owner(user), project_id, artifact_id
    )
    return FileResponse(path, filename=filename, media_type=mime)


@router.get("/projects/{project_id}/completeness")
def completeness(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().completeness, _owner(user), project_id)


@router.get("/projects/{project_id}/reports")
def list_reports(
    project_id: str, user: AuthUser = Depends(get_current_user)
) -> dict[str, Any]:
    return _domain_call(_service().list_reports, _owner(user), project_id)


@router.post("/projects/{project_id}/reports")
def create_report(
    project_id: str,
    payload: ReportRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().create_report,
        _owner(user),
        project_id,
        report_type=payload.report_type,
        title=payload.title,
        run_ids=payload.run_ids or None,
        output_format=payload.output_format,
        scope=payload.scope,
    )


@router.delete("/projects/{project_id}/reports/{report_id}")
def delete_report(
    project_id: str,
    report_id: str,
    confirm: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().delete_report, _owner(user), project_id, report_id, confirm
    )


@router.post("/projects/{project_id}/reports/{report_id}/restore")
def restore_report(
    project_id: str,
    report_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _domain_call(
        _service().restore_report, _owner(user), project_id, report_id
    )


@router.get("/projects/{project_id}/reports/{report_id}/download")
def download_report(
    project_id: str,
    report_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    path, filename, mime = _domain_call(
        _service().report_download, _owner(user), project_id, report_id
    )
    return FileResponse(path, filename=filename, media_type=mime)
