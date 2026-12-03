from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.desktop.backup import backup_databases


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up StudyForge SQLite databases")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            backup_databases(Path(args.data_dir), Path(args.output)),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
