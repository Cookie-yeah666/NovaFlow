from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="STUDYFORGE_",
        env_file=".env",
        extra="ignore",
    )

    app_name: str = "NovaFlow · 学研闭环 Copilot"
    app_version: str = "0.4.0"
    environment: Literal["development", "production"] = "development"
    runtime_role: Literal["cloud", "desktop-local", "development"] | None = None
    web_agent_enabled: bool = True
    runtime_token: str = ""
    data_dir: Path = BASE_DIR / "studyforge_data"
    static_dir: Path = BASE_DIR / "static"
    auth_enabled: bool = False
    local_demo_student_id: str = ""
    local_demo_password: str = ""
    local_demo_display_name: str = ""
    judge_demo_seed_enabled: bool = True
    judge_demo_owner: str = "admin123"

    chunk_min_chars: int = 300
    chunk_max_chars: int = 800
    chunk_overlap_chars: int = 50
    learning_db: str = "learning.db"
    exams_db: str = "exams.db"
    auth_db: str = "auth.db"
    cloud_auth_enabled: bool = False
    cloud_auth_invite_enabled: bool = True
    cloud_auth_phone_verification_enabled: bool = False
    cloud_auth_db: str = "cloud_auth.db"
    cloud_auth_checkpoint_dir: str = "cloud_auth_checkpoints"
    cloud_auth_control_db: Path | None = None
    cloud_auth_access_token_minutes: int = 15
    cloud_auth_refresh_token_days: int = 30
    cloud_auth_code_ttl_minutes: int = 10
    cloud_auth_code_cooldown_seconds: int = 60
    cloud_auth_code_max_attempts: int = 5
    cloud_auth_code_identifier_hourly_limit: int = 5
    cloud_auth_code_identifier_daily_limit: int = 10
    cloud_auth_code_ip_hourly_limit: int = 20
    cloud_auth_code_ip_daily_limit: int = 100
    cloud_auth_code_global_hourly_limit: int = 1000
    cloud_auth_login_max_attempts: int = 5
    cloud_auth_lockout_minutes: int = 15
    cloud_auth_login_ip_window_minutes: int = 15
    cloud_auth_login_ip_attempt_limit: int = 30
    cloud_auth_login_ip_daily_limit: int = 200
    cloud_auth_code_retention_days: int = 7
    cloud_auth_token_retention_days: int = 90
    cloud_auth_log_retention_days: int = 180
    cloud_auth_legacy_migration_enabled: bool = False
    cloud_auth_legacy_code_ttl_minutes: int = 10
    cloud_auth_legacy_code_max_attempts: int = 5
    learning_images_dir: str = "learning/images"
    learning_vision_mode: str = "per_user"
    learning_vision_base_url: str = "https://api.deepseek.com"
    learning_vision_api_key: str = ""
    learning_vision_model: str = "deepseek-flash"
    learning_vision_timeout_seconds: float = 120.0

    # Literature research can use a dedicated text/vision model, while also
    # falling back to the shared learning model credentials when appropriate.
    literature_text_base_url: str = ""
    literature_text_api_key: str = ""
    literature_text_model: str = ""
    literature_text_timeout_seconds: float = 120.0
    literature_text_max_input_chars: int = 120_000
    literature_vision_base_url: str = ""
    literature_vision_api_key: str = ""
    literature_vision_model: str = ""
    literature_vision_timeout_seconds: float = 120.0
    literature_vision_max_input_chars: int = 120_000
    literature_model_concurrency: int = 2
    preview_ai_mode: Literal["mock", "real"] = "real"

    library_db: str = "library.db"
    library_dir: str = "library"
    agent_db: str = "agent.db"
    agent_workspaces_dir: str = "agent_workspaces"
    agent_skills_dir: str = "agent_skills"
    agent_snapshots_dir: str = "agent_snapshots"
    agent_snapshot_retention_days: int = 7
    agent_max_iterations: int = 14
    agent_max_tool_calls: int = 30
    agent_max_task_seconds: int = 180
    agent_max_repairs: int = 4
    agent_command_timeout_seconds: int = 30
    agent_workspace_max_files: int = 500
    agent_workspace_max_bytes: int = 50 * 1024 * 1024
    agent_docker_image: str = ""
    agent_docker_cpus: float = 1.0
    agent_docker_memory: str = "1g"
    agent_worker_mode: Literal["inline", "queue"] = "inline"
    agent_worker_poll_seconds: float = 1.0
    agent_worker_lease_seconds: int = 30
    storage_quota_bytes: int = 10 * 1024 * 1024 * 1024
    sync_db: str = "sync.db"
    runtime_install_dir: Path = BASE_DIR / "runtime"
    runtime_public_key: str = ""
    desktop_release_manifest: str = ""
    secret_key_file: str = "secrets/master.json"

    # Scientific workbench. Tables live in the existing learning SQLite file;
    # bytes are isolated below data_dir/science.
    science_root_dir: str = "science"
    science_worker_mode: Literal["inline", "external"] = "inline"
    science_worker_poll_seconds: float = 0.6
    science_worker_lease_seconds: int = 45
    science_worker_heartbeat_seconds: float = 8.0
    science_process_grace_seconds: float = 2.0
    science_process_memory_mb: int = 2048
    science_process_cpu_seconds: int = 75
    science_max_upload_bytes: int = 50 * 1024 * 1024
    science_max_uncompressed_bytes: int = 200 * 1024 * 1024
    science_max_rows: int = 200_000
    science_max_columns: int = 200
    science_max_sheets: int = 20
    science_job_timeout_seconds: int = 90
    science_preview_page_size: int = 50
    science_auto_backup_enabled: bool = False
    science_backup_interval_hours: float = 24.0
    science_backup_retention: int = 7
    science_auto_backup_dir: str = "backups/automatic"
    science_moderation_bootstrap_first_user: bool = True

    internship_hub_enabled: bool = True
    internship_db: str = "internships.db"
    office_db: str = "office.db"
    life_db: str = "life.db"

    libretv_enabled: bool = False
    libretv_root: Path = BASE_DIR / "integrations" / "libretv"
    libretv_node: Path = BASE_DIR / "node.exe"
    libretv_port: int = 8110
    libretv_password: str = Field(default="", repr=False)
    libretv_proxy_secret: str = Field(default="", repr=False)


    integration_mode: str = "mock"
    integration_base_url: str = ""
    integration_api_key: str = ""
    integration_timeout_seconds: float = 8.0

    llm_model_name: str = "OpenAI-compatible"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 4096
    vector_top_k: int = 20
    keyword_top_k: int = 20
    final_top_k: int = 5
    high_confidence: float = 0.7
    low_confidence: float = 0.45

    def model_post_init(self, __context: object) -> None:
        self.validate_test_isolation()

    def validate_test_isolation(self) -> None:
        if os.environ.get("STUDYFORGE_TEST_MODE") != "1":
            return
        from app.test_isolation import IsolationGuard

        guard = IsolationGuard.from_environment()
        guard.assert_safe_path(self.data_dir, "Settings.data_dir")
        if self.cloud_auth_control_db is not None:
            guard.assert_safe_path(
                self.cloud_auth_control_db,
                "Settings.cloud_auth_control_db",
            )
        elif self.cloud_auth_enabled:
            guard.assert_safe_path(
                self.cloud_auth_control_db_path,
                "Settings.cloud_auth_control_db_path",
            )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def learning_db_path(self) -> Path:
        return self.data_dir / self.learning_db

    @property
    def exams_db_path(self) -> Path:
        return self.data_dir / self.exams_db

    @property
    def auth_db_path(self) -> Path:
        return self.data_dir / self.auth_db

    @property
    def cloud_auth_db_path(self) -> Path:
        return self.data_dir / self.cloud_auth_db

    @property
    def cloud_auth_checkpoint_path(self) -> Path:
        return self.data_dir / self.cloud_auth_checkpoint_dir

    @property
    def cloud_auth_control_db_path(self) -> Path:
        if self.cloud_auth_control_db is not None:
            return Path(self.cloud_auth_control_db).expanduser()
        base = Path(
            os.environ.get(
                "LOCALAPPDATA",
                str(Path.home() / ".local" / "share"),
            )
        )
        return base / "StudyForge" / "AuthControl" / "auth_control.db"

    @property
    def learning_images_path(self) -> Path:
        return self.data_dir / self.learning_images_dir

    @property
    def library_db_path(self) -> Path:
        return self.data_dir / self.library_db

    @property
    def library_root(self) -> Path:
        return self.data_dir / self.library_dir

    @property
    def agent_db_path(self) -> Path:
        return self.data_dir / self.agent_db

    @property
    def sync_db_path(self) -> Path:
        return self.data_dir / self.sync_db

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / self.secret_key_file

    @property
    def agent_workspaces_root(self) -> Path:
        return self.data_dir / self.agent_workspaces_dir

    @property
    def agent_skills_root(self) -> Path:
        return self.data_dir / self.agent_skills_dir

    @property
    def science_root(self) -> Path:
        return self.data_dir / self.science_root_dir

    @property
    def science_auto_backup_root(self) -> Path:
        return self.data_dir / self.science_auto_backup_dir

    @property
    def internship_db_path(self) -> Path:
        return self.data_dir / self.internship_db

    @property
    def office_db_path(self) -> Path:
        return self.data_dir / self.office_db

    @property
    def life_db_path(self) -> Path:
        return self.data_dir / self.life_db


    @property
    def agent_snapshots_root(self) -> Path:
        return self.data_dir / self.agent_snapshots_dir

    def ensure_directories(self) -> None:
        self.validate_test_isolation()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.learning_images_path.mkdir(parents=True, exist_ok=True)
        self.library_root.mkdir(parents=True, exist_ok=True)
        self.agent_workspaces_root.mkdir(parents=True, exist_ok=True)
        self.agent_skills_root.mkdir(parents=True, exist_ok=True)
        self.science_root.mkdir(parents=True, exist_ok=True)
        self.agent_snapshots_root.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()

