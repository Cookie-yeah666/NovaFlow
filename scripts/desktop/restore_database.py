from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.desktop.backup import restore_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Restore a NovaFlow SQLite checkpoint")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--safety-dir", required=True)
    args = parser.parse_args()
    result = restore_database(
        Path(args.checkpoint),
        Path(args.database),
        Path(args.safety_dir),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
