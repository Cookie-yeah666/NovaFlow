from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "static" / "science-assets"
FIGURES = ASSETS / "figures"


def test_planck_figures_are_reproducibly_generated_with_source_data() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "generate_science_experiment_figures.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert len(payload["outputs"]) >= 8

    for name in (
        "planck_apparatus.svg",
        "planck_apparatus.png",
        "planck_stopping_voltage.svg",
        "planck_stopping_voltage.png",
    ):
        path = FIGURES / name
        assert path.is_file()
        assert path.stat().st_size > 10_000

    svg = (FIGURES / "planck_stopping_voltage.svg").read_text(encoding="utf-8")
    assert "<svg" in svg
    assert "watermark" not in svg.lower()
    assert "stroke-width: 1.65" in svg
    csv_text = (ASSETS / "planck_demo_measurements.csv").read_text(
        encoding="utf-8-sig"
    )
    assert len(csv_text.strip().splitlines()) == 26
    summary_csv = (ASSETS / "planck_measurement_summary.csv").read_text(
        encoding="utf-8-sig"
    )
    assert len(summary_csv.strip().splitlines()) == 6
    summary = json.loads(
        (ASSETS / "planck_stopping_voltage_summary.json").read_text(
            encoding="utf-8"
        )
    )
    assert summary["frequency_points"] == 5
    assert summary["repeats_per_point"] == 5
    assert summary["r_squared"] > 0.99
    assert summary["total_measurements"] == 25
    assert 6e-34 < summary["planck_constant_j_s"] < 7e-34
    contract = json.loads(
        (ASSETS / "planck_figure_contract.json").read_text(encoding="utf-8")
    )
    assert contract["backend"] == "Python / Matplotlib"
    assert contract["data_status"] == "illustrative"
