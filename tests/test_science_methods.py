from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from app.science.figures import CHART_TYPES, generate_figure
from app.science.methods import METHODS, METHOD_REGISTRY, list_methods, run_method, validate_method
from app.science.quality import preprocess_frame, quality_report
from app.science.units import convert_value, validate_unit


def test_every_method_has_complete_registry_metadata() -> None:
    public = list_methods()
    assert len(public) == len(METHODS) == 15
    required = {
        "id", "name", "category", "description", "input_requirements",
        "parameters_schema", "defaults", "formula", "formula_variables",
        "libraries", "output_fields", "unit_rules", "limitations",
        "version", "test_cases",
    }
    for method in public:
        assert required <= method.keys()
        assert method["version"]
        assert method["test_cases"]
        assert method["id"] in METHOD_REGISTRY


def test_descriptive_correlation_polynomial_and_prediction() -> None:
    frame = pd.DataFrame(
        {
            "x": [1, 2, 3, 4, 5],
            "y": [2, 4, 6, 8, 10],
            "group": ["a", "a", "b", "b", "b"],
        }
    )
    descriptive, _ = run_method(
        "descriptive_statistics", frame, {"columns": ["x", "group"]}
    )
    assert descriptive["columns"]["x"]["mean"] == 3
    assert descriptive["columns"]["x"]["median"] == 3
    assert descriptive["columns"]["group"]["frequencies"][0]["value"] == "b"

    correlation, _ = run_method(
        "correlation_analysis",
        frame,
        {"columns": ["x", "y"], "method": "spearman", "alpha": 0.05},
    )
    assert correlation["pairs"][0]["coefficient"] == pytest.approx(1.0)
    assert "因果关系" in correlation["causality_warning"]

    polynomial, _ = run_method(
        "polynomial_fit",
        pd.DataFrame({"x": [-2, -1, 0, 1, 2], "y": [4, 1, 0, 1, 4]}),
        {"x_columns": ["x"], "y_column": "y", "degree": 2, "alpha": 0.05},
    )
    assert polynomial["r_squared"] == pytest.approx(1.0)
    assert polynomial["degree"] == 2

    prediction, _ = run_method(
        "linear_prediction",
        frame,
        {"coefficients": {"x": 2}, "intercept": 1, "minimum": 3, "maximum": 11},
    )
    assert prediction["predictions"][0]["value"] == 3
    assert prediction["predictions"][-1]["value"] == 11
    assert prediction["objective_summary"]["all_constraints_satisfied"]


@pytest.mark.parametrize(
    ("form", "frame", "params", "parameter_names", "expected"),
    [
        (
            "exponential",
            pd.DataFrame({"x": [0, 1, 2, 3], "y": [2 * math.exp(0.5 * x) for x in [0, 1, 2, 3]]}),
            {"x_column": "x", "y_column": "y", "form": "exponential"},
            ["a", "b"],
            [2.0, 0.5],
        ),
        (
            "logarithmic",
            pd.DataFrame({"x": [1, 2, 3, 4], "y": [3 * math.log(x) + 1 for x in [1, 2, 3, 4]]}),
            {"x_column": "x", "y_column": "y", "form": "logarithmic"},
            ["a", "b"],
            [3.0, 1.0],
        ),
        (
            "power",
            pd.DataFrame({"x": [1, 2, 3, 4], "y": [2 * x**1.5 for x in [1, 2, 3, 4]]}),
            {"x_column": "x", "y_column": "y", "form": "power"},
            ["a", "b"],
            [2.0, 1.5],
        ),
    ],
)
def test_nonlinear_models_recover_known_parameters(
    form: str,
    frame: pd.DataFrame,
    params: dict,
    parameter_names: list[str],
    expected: list[float],
) -> None:
    result, _ = run_method("nonlinear_fit", frame, params)
    estimates = {item["name"]: item["estimate"] for item in result["parameters"]}
    for name, value in zip(parameter_names, expected):
        assert estimates[name] == pytest.approx(value, rel=1e-3, abs=1e-5)
    assert result["r_squared"] == pytest.approx(1.0, abs=1e-8)


def test_interpolation_modes_and_boundaries() -> None:
    frame = pd.DataFrame({"x": [0, 1, 2, 3], "y": [0, 1, 4, 9]})
    for kind, degree in (("linear", 1), ("polynomial", 2), ("spline", 2)):
        result, _ = run_method(
            "interpolation",
            frame,
            {
                "x_column": "x",
                "y_column": "y",
                "targets": [1.5],
                "kind": kind,
                "degree": degree,
                "allow_extrapolation": False,
            },
        )
        assert result["targets"][0]["x"] == 1.5
        assert result["targets"][0]["extrapolated"] is False
    with pytest.raises(ValueError, match="外推"):
        run_method(
            "interpolation",
            frame,
            {
                "x_column": "x",
                "y_column": "y",
                "targets": [-1],
                "kind": "linear",
                "allow_extrapolation": False,
            },
        )


def test_statistical_tests_and_normality() -> None:
    frame = pd.DataFrame(
        {
            "before": [10, 11, 12, 13, 14, 15],
            "after": [11, 12, 13, 14, 15, 16],
            "group_a": [1, 2, 3, 4, 5, 6],
            "group_b": [2, 3, 4, 5, 6, 7],
            "group": ["a", "a", "a", "b", "b", "b"],
            "value": [1, 2, 3, 4, 5, 6],
        }
    )
    paired, _ = run_method(
        "t_test",
        frame,
        {"test_type": "paired", "value_columns": ["before", "after"], "alpha": 0.05},
    )
    assert paired["p_value"] == pytest.approx(0.0, abs=1e-10)
    independent, _ = run_method(
        "t_test",
        frame,
        {
            "test_type": "independent",
            "value_column": "value",
            "group_column": "group",
            "groups": ["a", "b"],
            "alpha": 0.05,
        },
    )
    assert independent["sample_sizes"] == {"a": 3, "b": 3}
    one_sample, _ = run_method(
        "t_test",
        frame,
        {"test_type": "one_sample", "value_column": "value", "population_mean": 3.5},
    )
    assert one_sample["statistic"] == pytest.approx(0, abs=1e-8)
    anova, _ = run_method(
        "one_way_anova",
        frame,
        {"value_column": "value", "group_column": "group", "alpha": 0.05},
    )
    assert anova["statistic"] > 0
    normality, _ = run_method(
        "normality_test", frame, {"columns": ["before", "after"], "alpha": 0.05}
    )
    assert normality["test"] == "Shapiro-Wilk"
    assert normality["columns"]["before"]["valid"] is True


def test_missing_values_are_handled_pairwise_and_empty_data_is_rejected() -> None:
    frame = pd.DataFrame({"x": [1, 2, None, 4, 5, 6], "y": [2, None, 6, 8, 10, 12]})
    regression, _ = run_method(
        "linear_regression",
        frame,
        {"x_columns": ["x"], "y_column": "y", "alpha": 0.05},
    )
    assert regression["n"] == 4
    with pytest.raises(ValueError, match="少于"):
        run_method(
            "linear_regression",
            pd.DataFrame({"x": [], "y": []}),
            {"x_columns": ["x"], "y_column": "y"},
        )


def test_invalid_method_columns_parameters_and_units_are_reported_by_rules() -> None:
    frame = pd.DataFrame({"x": [1, 2, 3, 4], "y": [2, 4, 6, 8]})
    validation = validate_method(
        "linear_regression",
        frame,
        {"x_columns": ["missing"], "y_column": "y", "not_a_parameter": 1},
    )
    assert validation["valid"] is False
    assert any("列不存在" in item for item in validation["errors"])
    assert any("未注册参数" in item for item in validation["errors"])
    with pytest.raises(ValueError, match="未注册"):
        run_method("not-a-method", frame, {})


def test_units_are_validated_and_converted_by_pint() -> None:
    assert validate_unit("毫伏")["normalized"] == "mV"
    assert convert_value(1000, "mV", "V") == pytest.approx(1.0)
    assert convert_value(1, "m", "cm") == pytest.approx(100.0)
    with pytest.raises(ValueError):
        convert_value(1, "V", "m")


def test_uncertainty_propagation_uses_confirmed_linear_model() -> None:
    frame = pd.DataFrame({"I": [1.0, 2.0, 3.0], "R": [10.0, 10.0, 10.0]})
    result, _ = run_method(
        "uncertainty_propagation",
        frame,
        {
            "coefficients": {"I": 10.0, "R": 2.0},
            "standard_uncertainties": {"I": 0.1, "R": 0.2},
            "correlation": 0,
            "coverage_factor": 2,
        },
        {"I": "A", "R": "ohm"},
    )
    expected_combined = math.sqrt((10 * 0.1) ** 2 + (2 * 0.2) ** 2)
    assert result["nominal_value"] == pytest.approx(40.0)
    assert result["combined_standard_uncertainty"] == pytest.approx(expected_combined)
    assert result["expanded_uncertainty"] == pytest.approx(2 * expected_combined)


@pytest.mark.parametrize("rho", [0.0, 0.5, -0.5])
def test_uncertainty_propagation_full_correlation_matrix(rho: float) -> None:
    frame = pd.DataFrame({"x1": [1, 2, 3], "x2": [2, 3, 4]})
    result, _ = run_method(
        "uncertainty_propagation",
        frame,
        {
            "coefficients": {"x1": 2.0, "x2": -1.0},
            "standard_uncertainties": {"x1": 0.3, "x2": 0.2},
            "correlation_matrix": [[1.0, rho], [rho, 1.0]],
            "coverage_factor": 2,
        },
    )
    expected_variance = (
        (2 * 0.3) ** 2
        + (-1 * 0.2) ** 2
        + 2 * rho * (2 * 0.3) * (-1 * 0.2)
    )
    assert result["propagation_variance"] == pytest.approx(expected_variance)
    assert result["combined_standard_uncertainty"] == pytest.approx(
        math.sqrt(expected_variance)
    )


def test_uncertainty_propagation_rejects_invalid_matrices() -> None:
    frame = pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6], "c": [7, 8, 9]})
    base = {
        "coefficients": {"a": 1, "b": 1, "c": 1},
        "standard_uncertainties": {"a": 1, "b": 1, "c": 1},
    }
    with pytest.raises(ValueError, match="半正定"):
        run_method(
            "uncertainty_propagation",
            frame,
            {
                **base,
                "correlation_matrix": [
                    [1, 0.9, 0.9],
                    [0.9, 1, -0.9],
                    [0.9, -0.9, 1],
                ],
            },
        )
    with pytest.raises(ValueError, match="对称"):
        run_method(
            "uncertainty_propagation",
            frame,
            {
                **base,
                "correlation_matrix": [[1, 0.2, 0], [0.1, 1, 0], [0, 0, 1]],
            },
        )
    with pytest.raises(ValueError, match="维度"):
        run_method(
            "uncertainty_propagation",
            frame,
            {**base, "correlation_matrix": [[1, 0], [0, 1]]},
        )


def test_nonparametric_tests_and_anova_posthoc() -> None:
    frame = pd.DataFrame(
        {
            "value": [1, 2, 3, 10, 11, 12, 20, 21, 22],
            "group": ["a", "a", "a", "b", "b", "b", "c", "c", "c"],
            "before": [1, 2, 3, 4, 5, 6, 7, 8, 9],
            "after": [2, 3, 4, 5, 6, 7, 8, 9, 10],
        }
    )
    mann, _ = run_method(
        "nonparametric_test",
        frame.iloc[:6],
        {
            "test_type": "mann_whitney",
            "value_column": "value",
            "group_column": "group",
            "groups": ["a", "b"],
            "alpha": 0.05,
        },
    )
    assert mann["p_value"] <= 0.1000001
    wilcoxon, _ = run_method(
        "nonparametric_test",
        frame,
        {
            "test_type": "wilcoxon",
            "value_columns": ["before", "after"],
            "alpha": 0.05,
        },
    )
    assert wilcoxon["statistic"] is not None
    kruskal, _ = run_method(
        "nonparametric_test",
        frame,
        {
            "test_type": "kruskal",
            "value_column": "value",
            "group_column": "group",
            "groups": ["a", "b", "c"],
        },
    )
    assert kruskal["statistic"] > 0
    anova, _ = run_method(
        "one_way_anova",
        frame,
        {
            "value_column": "value",
            "group_column": "group",
            "groups": ["a", "b", "c"],
            "posthoc": "holm",
            "correction": "holm",
        },
    )
    assert anova["posthoc"]
    assert all("p_value_adjusted" in item for item in anova["posthoc"])


def test_linear_programming_optimal_infeasible_and_unbounded() -> None:
    frame = pd.DataFrame({"x": [1], "y": [1]})
    optimal, _ = run_method(
        "linear_programming",
        frame,
        {
            "objective_coefficients": {"x": 3, "y": 2},
            "sense": "max",
            "linear_inequalities": [
                {"coefficients": {"x": 1, "y": 1}, "upper": 4},
                {"coefficients": {"x": 1}, "upper": 2},
            ],
            "bounds": {"x": [0, None], "y": [0, None]},
        },
    )
    assert optimal["status"] == "optimal"
    assert optimal["objective_value"] == pytest.approx(10)
    infeasible, _ = run_method(
        "linear_programming",
        frame,
        {
            "objective_coefficients": {"x": 1},
            "sense": "min",
            "linear_inequalities": [
                {"coefficients": {"x": 1}, "upper": -1},
                {"coefficients": {"x": 1}, "lower": 1},
            ],
        },
    )
    assert infeasible["infeasible"] is True
    unbounded, _ = run_method(
        "linear_programming",
        frame,
        {
            "objective_coefficients": {"x": 1},
            "sense": "max",
            "bounds": {"x": [0, None]},
        },
    )
    assert unbounded["unbounded"] is True


def test_quality_and_all_preprocessing_categories() -> None:
    frame = pd.DataFrame(
        {
            "x": [1, 2, 2, 100],
            "y": [2.0, None, 4.0, 8.0],
            "group": ["a", "a", "a", "a"],
        }
    )
    quality = quality_report(frame)
    assert quality["missing_cells"] == 1
    assert quality["duplicate_rows"] == 0
    assert quality["columns"][2]["constant"] is True
    assert any(issue["type"] == "possible_outliers" for issue in quality["issues"])

    processed = preprocess_frame(
        frame,
        [
            {"type": "fill_missing", "columns": ["y"], "strategy": "median"},
            {"type": "flag_iqr", "columns": ["x"]},
            {"type": "rename_column", "column": "group", "new_name": "类别"},
            {"type": "convert_type", "column": "x", "target": "float"},
            {"type": "sort", "column": "x", "ascending": True},
            {"type": "select_columns", "columns": ["x", "y", "类别", "离群标记"]},
            {"type": "normalize_minmax", "columns": ["y"]},
        ],
    )
    assert processed.frame.shape[0] == 4
    assert "离群标记" in processed.frame.columns
    assert processed.frame["y"].min() >= 0
    assert processed.frame["y"].max() <= 1
    assert processed.diff["operations"][0]["missing_cells_after"] < 1

    converted = preprocess_frame(
        pd.DataFrame({"mV": [1000, 2000]}),
        [{"type": "convert_unit", "column": "mV", "from_unit": "mV", "to_unit": "V"}],
        units={"mV": "mV"},
    )
    assert converted.frame["mV"].tolist() == pytest.approx([1.0, 2.0])
    same_unit = preprocess_frame(
        pd.DataFrame({"mV": [1000, 2000]}),
        [{"type": "convert_unit", "column": "mV", "from_unit": "mV", "to_unit": "mV"}],
        units={"mV": "mV"},
    )
    assert same_unit.frame["mV"].tolist() == pytest.approx([1000, 2000])
    assert same_unit.units["mV"] == "mV"
    with pytest.raises(ValueError, match="来源单位"):
        preprocess_frame(
            pd.DataFrame({"U": [1, 2]}),
            [{"type": "convert_unit", "column": "U", "from_unit": "", "to_unit": "V"}],
        )


@pytest.mark.parametrize(
    "chart_type",
    ["line", "scatter", "bar", "histogram", "box", "pie", "heatmap", "correlation", "errorbar", "comparison"],
)
def test_plotly_and_matplotlib_figure_types(chart_type: str) -> None:
    frame = pd.DataFrame(
        {"x": [1, 2, 3, 4], "y": [2, 4, 6, 8], "z": [8, 6, 4, 2], "err": [0.1, 0.1, 0.1, 0.1]}
    )
    config = {
        "x": "x",
        "y": "y",
        "title": chart_type,
        "grid": True,
        "error_column": "err" if chart_type == "errorbar" else "",
        "error_type": "标准差 SD" if chart_type == "errorbar" else "",
    }
    plotly, files = generate_figure(frame, {**config, "chart_type": chart_type})
    assert plotly["data"]
    assert set(files) == {"png", "svg", "pdf"}
    assert all(payload.startswith(b"%PDF") if extension == "pdf" else len(payload) > 100 for extension, payload in files.items())


@pytest.mark.parametrize("chart_type", ["fit", "residual", "calibration"])
def test_run_linked_figure_types(chart_type: str) -> None:
    frame = pd.DataFrame({"x": [1, 2, 3], "y": [2, 4, 6]})
    run_results = {
        "points": [
            {"x": 1, "y": 2, "fitted": 1.9, "residual": 0.1},
            {"x": 2, "y": 4, "fitted": 4.0, "residual": 0.0},
            {"x": 3, "y": 6, "fitted": 6.1, "residual": -0.1},
        ]
    }
    plotly, files = generate_figure(
        frame,
        {"chart_type": chart_type, "title": chart_type, "grid": True},
        run_results=run_results,
    )
    assert plotly["data"]
    assert files["png"]
