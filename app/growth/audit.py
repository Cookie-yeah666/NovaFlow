"""Owner-scoped growth consistency audit command."""

from __future__ import annotations

import argparse
import json

from app.deps import get_container


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconcile one owner's growth events, sources, XP, and goals"
    )
    parser.add_argument("--owner-id", required=True)
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()
    result = get_container().growth.consistency_audit(args.owner_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.fail_on_error and result["status"] != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
