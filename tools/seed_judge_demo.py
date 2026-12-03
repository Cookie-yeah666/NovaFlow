from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.auth.local_store import LocalAccountStore
from app.config import get_settings
from app.deps import get_container, reset_container
from app.demo.judge_seed import seed_judge_demo


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the fixed judge demo workspace")
    parser.add_argument("--owner", default="admin123")
    parser.add_argument("--password", default="88888888")
    parser.add_argument("--display-name", default="林晓舟")
    args = parser.parse_args()
    settings = get_settings()
    LocalAccountStore(
        settings.auth_db_path,
        demo_credentials=(args.owner, args.password, args.display_name),
    )
    reset_container()
    result = seed_judge_demo(get_container(), args.owner)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
