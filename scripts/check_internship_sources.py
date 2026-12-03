from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.internships.worker import run_once


def main() -> None:
    parser = argparse.ArgumentParser(description="Check internship source health")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run_once()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"ok={result['ok']} failed={result['failed']}")


if __name__ == "__main__":
    main()
