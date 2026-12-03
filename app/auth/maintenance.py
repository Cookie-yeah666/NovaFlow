from __future__ import annotations

import argparse
import json

from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.control import AuthControlStore
from app.auth.verification import UnavailableVerificationSender
from app.config import Settings, get_settings


def run_auth_cleanup(settings: Settings | None = None) -> dict[str, object]:
    settings = settings or get_settings()
    if not settings.cloud_auth_enabled:
        return {"skipped": True, "reason": "cloud_auth_disabled"}
    store = initialize_cloud_auth(settings)
    if store is None:
        return {"skipped": True, "reason": "cloud_auth_disabled"}
    control = AuthControlStore(
        settings.cloud_auth_control_db_path,
        data_dir=settings.data_dir,
    )
    service = CloudAuthService(
        settings,
        store,
        UnavailableVerificationSender(),
        auth_control=control,
    )
    return {"skipped": False, **service.cleanup_expired()}


def main() -> None:
    parser = argparse.ArgumentParser(description="NovaFlow Cloud Auth maintenance")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one cleanup pass and exit.",
    )
    parser.parse_args()
    print(json.dumps(run_auth_cleanup(), ensure_ascii=False))


if __name__ == "__main__":
    main()
