from __future__ import annotations

import shutil
import threading

from app.agent.mcp import McpManager
from app.agent.model import AgentModelGateway
from app.agent.permissions import PermissionManager
from app.agent.runtime import AgentRuntime
from app.agent.service import AgentService
from app.agent.skills import SkillRegistry
from app.agent.snapshots import WorkspaceSnapshotService
from app.agent.store import AgentStore
from app.agent.terminal import TerminalService
from app.agent.tools import ToolRegistry
from app.agent.workspace import WorkspaceService
from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.legacy_migration import LegacyMigrationService
from app.auth.verification import UnavailableVerificationSender
from app.config import Settings, get_settings
from app.exambank.store import ExamBankStore
from app.finance.service import FinanceService
from app.finance.store import FinanceStore
from app.growth.service import GrowthService
from app.growth.store import GrowthStore
from app.internships.service import InternshipService
from app.internships.store import InternshipStore
from app.internships.ai import InternshipAIService
from app.learning.service import LearningService
from app.learning.store import LearningStore
from app.library.service import LibraryService
from app.library.store import LibraryStore
from app.literature.model_client import build_literature_ai
from app.literature.service import LiteratureService
from app.literature.store import LiteratureStore
from app.life.service import LifeService
from app.life.watch.service import WatchService
from app.life.watch.store import WatchStore
from app.office.service import OfficeService
from app.science.service import ScienceService
from app.science.store import ScienceStore
from app.science.catalog import CatalogService
from app.science.textbooks import TextbookService
from app.science.templates import TemplateService
from app.science.generation import GenerationService
from app.science.backup import start_backup_scheduler
from app.storage.service import StorageService
from app.sync.service import SyncService
from app.sync.store import SyncStore
from app.desktop.runtime_manager import RuntimeManager


class AuditSink:
    """兼容独立学习版中可选的审计调用，不把审计日志写入学生学习数据。"""

    def record(self, *_args: object, **_kwargs: object) -> None:
        return None


class StudyForgeContainer:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.settings.ensure_directories()
        self.cloud_auth = initialize_cloud_auth(self.settings)
        self.cloud_auth_service = (
            CloudAuthService(
                self.settings,
                self.cloud_auth,
                UnavailableVerificationSender(),
            )
            if self.cloud_auth is not None
            else None
        )
        self.legacy_migration_service = (
            LegacyMigrationService(
                self.settings,
                self.cloud_auth,
                auth_control=self.cloud_auth_service.auth_control,
            )
            if (
                self.cloud_auth is not None
                and self.settings.cloud_auth_legacy_migration_enabled
            )
            else None
        )
        self.storage = StorageService(self.settings)
        self.sync_store = SyncStore(self.settings.sync_db_path)
        self.sync = SyncService(self.sync_store, device_id="local-device")
        self.runtime_manager = RuntimeManager(self.settings)
        self.learning_store = LearningStore(self.settings.learning_db_path)
        self.learning = LearningService(self.settings, self.learning_store)
        self.growth_store = GrowthStore(self.settings.learning_db_path)
        self.growth = GrowthService(
            self.settings,
            self.growth_store,
            self.learning_store,
        )
        self.internships = InternshipService(
            InternshipStore(self.settings.internship_db_path)
        )
        self.internship_ai = InternshipAIService(
            self.internships.store,
            complete=self.learning.complete,
        )
        self.science_store = ScienceStore(self.settings.learning_db_path)
        self.science = ScienceService(
            self.settings,
            self.science_store,
            learning_service=self.learning,
        )
        self.catalog = CatalogService(self.science_store)
        self.textbooks = TextbookService(
            self.science_store,
            self.science,
            self.catalog,
        )
        self.templates = TemplateService(self.science_store, self.science)
        self.generations = GenerationService(
            self.science_store,
            self.science,
            self.catalog,
            self.templates,
        )
        start_backup_scheduler()
        self.exam_store = ExamBankStore(self.settings.exams_db_path)
        self.library_store = LibraryStore(self.settings.library_db_path)
        self.library = LibraryService(self.settings, self.library_store)
        self.literature = LiteratureService(
            LiteratureStore(self.settings.data_dir / "literature.db"),
            ai=build_literature_ai(self.settings),
        )
        self.office = OfficeService(self.settings.office_db_path)
        self.finance = FinanceService(
            FinanceStore(self.settings.life_db_path),
            legacy_db_path=self.settings.life_db_path,
            sync_service=self.sync,
        )
        self.life = LifeService(
            self.settings.life_db_path,
            finance_service=self.finance,
        )
        self.watch_native = WatchService(
            WatchStore(self.settings.life_db_path)
        )
        self.agent_store = AgentStore(self.settings.agent_db_path)
        if self.settings.agent_worker_mode == "inline":
            self.agent_store.recover_interrupted(include_queued=True)
        self.agent_permissions = PermissionManager()
        self.agent_workspace = WorkspaceService(
            self.settings.agent_workspaces_root,
            max_files=self.settings.agent_workspace_max_files,
            max_bytes=self.settings.agent_workspace_max_bytes,
        )
        self.agent_terminal = TerminalService(
            self.agent_workspace,
            self.agent_permissions,
            default_timeout=self.settings.agent_command_timeout_seconds,
            enabled=self.settings.web_agent_enabled,
            docker_available=(
                self.settings.web_agent_enabled and bool(shutil.which("docker"))
            ),
            docker_image=self.settings.agent_docker_image,
            docker_cpus=self.settings.agent_docker_cpus,
            docker_memory=self.settings.agent_docker_memory,
        )
        self.agent_skills = SkillRegistry(
            self.agent_store,
            self.settings.agent_skills_root,
        )
        self.agent_snapshots = WorkspaceSnapshotService(
            self.settings.agent_snapshots_root,
            self.agent_workspace,
            retention_days=self.settings.agent_snapshot_retention_days,
        )
        self.agent_snapshots.prune()
        self.agent_mcp = McpManager(self.agent_store)
        self.agent_model = AgentModelGateway(self.learning)
        self.agent_tools = ToolRegistry(
            store=self.agent_store,
            workspace=self.agent_workspace,
            snapshots=self.agent_snapshots,
            terminal=self.agent_terminal,
            permissions=self.agent_permissions,
            model=self.agent_model,
            learning_store=self.learning_store,
            library_service=self.library,
            science_service=self.science,
        )
        self.agent_runtime = AgentRuntime(
            settings=self.settings,
            store=self.agent_store,
            tools=self.agent_tools,
            permissions=self.agent_permissions,
            terminal=self.agent_terminal,
            model=self.agent_model,
            mcp=self.agent_mcp,
            learning_store=self.learning_store,
            skill_catalog=self.agent_skills,
        )
        self.agent = AgentService(
            settings=self.settings,
            store=self.agent_store,
            workspace=self.agent_workspace,
            terminal=self.agent_terminal,
            permissions=self.agent_permissions,
            tools=self.agent_tools,
            model=self.agent_model,
            mcp=self.agent_mcp,
            skills=self.agent_skills,
            snapshots=self.agent_snapshots,
            runtime=self.agent_runtime,
            learning_store=self.learning_store,
        )
        self.audit = AuditSink()


_container: StudyForgeContainer | None = None
_container_lock = threading.RLock()


def get_container() -> StudyForgeContainer:
    global _container
    if _container is None:
        with _container_lock:
            if _container is None:
                _container = StudyForgeContainer()
    return _container


def get_internship_service() -> InternshipService:
    return get_container().internships


def get_internship_ai() -> InternshipAIService:
    return get_container().internship_ai


def reset_container() -> None:
    global _container
    with _container_lock:
        _container = None
