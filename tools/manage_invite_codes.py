from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TextIO

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.verification import UnavailableVerificationSender
from app.config import Settings


def _service(settings: Settings) -> CloudAuthService:
    store = initialize_cloud_auth(settings)
    if store is None:
        raise CloudAuthError(
            "Cloud Auth 未启用；请设置 STUDYFORGE_CLOUD_AUTH_ENABLED=true",
            code="cloud_auth_not_enabled",
            status_code=503,
        )
    return CloudAuthService(
        settings,
        store,
        UnavailableVerificationSender(),
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage StudyForge one-time beta invitation codes."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    issue = subparsers.add_parser("issue", help="Create one-time invitation codes.")
    issue.add_argument("--count", type=int, default=10)
    issue.add_argument("--prefix", default="BETA")

    subparsers.add_parser("list", help="List invitation codes with masked values.")

    replace = subparsers.add_parser(
        "replace",
        help="Replace an unused invitation with a newly generated code.",
    )
    replace.add_argument("invite_id")

    disable = subparsers.add_parser("disable", help="Disable an unused code.")
    disable.add_argument("invite_id")

    enable = subparsers.add_parser("enable", help="Enable a disabled code.")
    enable.add_argument("invite_id")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    settings: Settings | None = None,
    stream: TextIO | None = None,
) -> int:
    args = _parser().parse_args(argv)
    output = stream or sys.stdout
    try:
        service = _service(
            settings
            or Settings(
                cloud_auth_enabled=True,
                cloud_auth_invite_enabled=True,
            )
        )
        if args.command == "issue":
            issued = service.issue_invite_codes(
                count=args.count,
                prefix=args.prefix,
            )
            output.write(f"Generated {len(issued)} invitation codes.\n")
            output.write("Plaintext codes are shown only in this output.\n\n")
            for item in issued:
                output.write(
                    f"{item['label']}  {item['code']}  "
                    f"id={item['invite_id']}\n"
                )
            return 0

        if args.command == "list":
            items = service.list_invite_codes()
            if not items:
                output.write("No invitation codes found.\n")
                return 0
            output.write(
                "LABEL\tSTATUS\tHINT\tCLAIMED_BY\tINVITE_ID\n"
            )
            for item in items:
                output.write(
                    f"{item['label']}\t{item['status']}\t"
                    f"****-{item['code_hint']}\t"
                    f"{item['claimed_by_user_id'] or '-'}\t"
                    f"{item['invite_id']}\n"
                )
            return 0

        if args.command == "replace":
            item = service.replace_invite_code(args.invite_id)
            output.write(
                f"{item['label']}  {item['code']}  "
                f"id={item['invite_id']}\n"
            )
            output.write("The previous plaintext code is now invalid.\n")
            return 0

        status = "disabled" if args.command == "disable" else "active"
        item = service.set_invite_code_status(args.invite_id, status)
        output.write(
            f"{item['label']}\t{item['status']}\t****-{item['code_hint']}\n"
        )
        return 0
    except CloudAuthError as exc:
        output.write(f"Error: {exc.message} ({exc.code})\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
