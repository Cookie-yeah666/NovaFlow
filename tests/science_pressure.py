from __future__ import annotations

import argparse
import json
import tempfile
import time
import tracemalloc
from pathlib import Path

from app.science.datasets import csv_page_preview, quality_report_csv_chunked


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Exercise chunked science CSV preview and profiling"
    )
    parser.add_argument("--rows", type=int, default=150_000)
    parser.add_argument("--chunksize", type=int, default=25_000)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/science-pressure-result.json"),
    )
    args = parser.parse_args()
    rows = max(1, args.rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="studyforge-pressure-") as temp:
        path = Path(temp) / "pressure.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            handle.write("id,x,y,group\n")
            for index in range(rows):
                handle.write(
                    f"{index},{index % 1000},{(index * 3) % 997},"
                    f"{'a' if index % 2 else 'b'}\n"
                )
        started = time.perf_counter()
        preview = csv_page_preview(
            path,
            page=max(1, rows // 200),
            page_size=100,
            row_count=rows,
        )
        preview_seconds = time.perf_counter() - started
        tracemalloc.start()
        started = time.perf_counter()
        quality = quality_report_csv_chunked(
            path,
            chunksize=args.chunksize,
            sample_limit=20_000,
        )
        quality_seconds = time.perf_counter() - started
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        result = {
            "rows": rows,
            "file_bytes": path.stat().st_size,
            "preview_seconds": round(preview_seconds, 3),
            "preview_read_mode": preview["read_mode"],
            "preview_rows": len(preview["rows"]),
            "quality_seconds": round(quality_seconds, 3),
            "quality_read_mode": quality["read_mode"],
            "quality_sample_rows": quality["sample_rows"],
            "quality_peak_traced_bytes": peak,
            "quality_current_traced_bytes": current,
        }
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
