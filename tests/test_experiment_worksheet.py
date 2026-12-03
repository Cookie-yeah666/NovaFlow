from __future__ import annotations

import math

import pytest


def _repeated_planck_rows() -> list[dict[str, float]]:
    return [
        {"wavelength_nm": 577.0, "stopping_voltage_v": 0.438},
        {"wavelength_nm": 577.0, "stopping_voltage_v": 0.442},
        {"wavelength_nm": 546.1, "stopping_voltage_v": 0.568},
        {"wavelength_nm": 546.1, "stopping_voltage_v": 0.572},
        {"wavelength_nm": 435.8, "stopping_voltage_v": 1.155},
        {"wavelength_nm": 435.8, "stopping_voltage_v": 1.165},
        {"wavelength_nm": 404.7, "stopping_voltage_v": 1.292},
        {"wavelength_nm": 404.7, "stopping_voltage_v": 1.308},
        {"wavelength_nm": 365.0, "stopping_voltage_v": 1.696},
        {"wavelength_nm": 365.0, "stopping_voltage_v": 1.704},
    ]


def test_planck_analysis_groups_repeats_and_fits_a_linear_relation() -> None:
    from app.science.experiment_worksheet import analyze_planck_measurements

    analysis = analyze_planck_measurements(_repeated_planck_rows())

    assert analysis["measurement_count"] == 10
    assert len(analysis["groups"]) == 5
    first = analysis["groups"][0]
    assert first["wavelength_nm"] == pytest.approx(577.0)
    assert first["frequency_1e14_hz"] == pytest.approx(5.19570984)
    assert first["mean_stopping_voltage_v"] == pytest.approx(0.440)
    assert first["sample_sd_v"] == pytest.approx(math.sqrt(8e-6))
    assert first["repeats"] == 2

    fit = analysis["fit"]
    assert fit["slope_v_per_1e14_hz"] == pytest.approx(0.40938322, abs=1e-8)
    assert fit["intercept_v"] == pytest.approx(-1.68314197, abs=1e-8)
    assert fit["r_squared"] == pytest.approx(0.99667732, abs=1e-8)
    assert fit["planck_constant_j_s"] == pytest.approx(6.5585e-34, rel=1e-4)
    assert fit["residual_standard_deviation_v"] > 0
    assert fit["confidence_t_critical"] > 0
    assert (
        analysis["diagnostics"]["fitted_95ci_v"][0]
        > analysis["diagnostics"]["fitted_95ci_v"][2]
    )


def test_planck_analysis_keeps_single_repeat_groups_and_warns() -> None:
    from app.science.experiment_worksheet import analyze_planck_measurements

    analysis = analyze_planck_measurements(
        [
            {"wavelength_nm": 577.0, "stopping_voltage_v": 0.438},
            {"wavelength_nm": 365.0, "stopping_voltage_v": 1.704},
        ]
    )

    assert all(group["sample_sd_v"] == 0 for group in analysis["groups"])
    assert any("只有 1 次" in warning for warning in analysis["warnings"])


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "至少需要 2 行"),
        (
            [
                {"wavelength_nm": "", "stopping_voltage_v": 0.4},
                {"wavelength_nm": 365.0, "stopping_voltage_v": 1.7},
            ],
            "第 1 行的波长",
        ),
        (
            [
                {"wavelength_nm": 577.0, "stopping_voltage_v": "nan"},
                {"wavelength_nm": 365.0, "stopping_voltage_v": 1.7},
            ],
            "第 1 行的截止电压无效",
        ),
        (
            [
                {"wavelength_nm": 577.0, "stopping_voltage_v": 0.44},
                {"wavelength_nm": 577.0, "stopping_voltage_v": 0.45},
            ],
            "至少需要两个不同的波长",
        ),
    ],
)
def test_planck_analysis_rejects_invalid_worksheets(
    rows: list[dict[str, object]],
    message: str,
) -> None:
    from app.science.experiment_worksheet import analyze_planck_measurements

    with pytest.raises(ValueError, match=message):
        analyze_planck_measurements(rows)


def test_planck_renderer_returns_svg_and_png_with_medium_fit_line() -> None:
    from app.science.experiment_worksheet import (
        analyze_planck_measurements,
        render_planck_plot,
    )

    analysis = analyze_planck_measurements(_repeated_planck_rows())
    files = render_planck_plot(
        analysis,
        title="我的普朗克常数实验",
        data_status="用户输入",
    )

    assert files["png"].startswith(b"\x89PNG")
    svg = files["svg"].decode("utf-8")
    assert "<svg" in svg
    assert "我的普朗克常数实验" in svg
    assert "用户输入" in svg
    assert "<script" not in svg.lower()
    assert "stroke-width: 1.65" in svg


def test_planck_plot_api_returns_svg_and_analysis_for_user_rows() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/science/catalog/planck-constant/plot",
            json={"rows": _repeated_planck_rows()},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis"]["measurement_count"] == 10
    assert body["analysis"]["fit"]["r_squared"] == pytest.approx(
        0.99667732, abs=1e-8
    )
    assert "<svg" in body["svg"]
    assert "stroke-width: 1.65" in body["svg"]


def test_planck_plot_api_rejects_unknown_experiment_and_invalid_rows() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        unknown = client.post(
            "/api/v1/science/catalog/not-a-planck-experiment/plot",
            json={"rows": _repeated_planck_rows()},
        )
        invalid = client.post(
            "/api/v1/science/catalog/planck-constant/plot",
            json={
                "rows": [
                    {"wavelength_nm": 577.0, "stopping_voltage_v": ""},
                    {"wavelength_nm": 365.0, "stopping_voltage_v": 1.7},
                ]
            },
        )

    assert unknown.status_code == 404
    assert invalid.status_code == 400
    assert "第 1 行" in invalid.text
