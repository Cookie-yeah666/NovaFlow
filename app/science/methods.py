from __future__ import annotations

import importlib.metadata
import math
from dataclasses import dataclass, replace
from typing import Any, Callable

from app.science.quality import json_number
from app.science.units import (
    are_compatible,
    convert_scale,
    require_compatible,
    unit_from_map,
)


def _dependency_versions() -> dict[str, str]:
    result: dict[str, str] = {}
    for package in (
        "numpy", "pandas", "scipy", "statsmodels", "uncertainties", "pint",
        "matplotlib", "plotly",
    ):
        try:
            result[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            result[package] = "unavailable"
    return result


def _series(frame: Any, column: str, *, numeric: bool = True) -> Any:
    import pandas as pd

    if column not in frame.columns:
        raise ValueError(f"列不存在：{column}")
    values = pd.to_numeric(frame[column], errors="coerce") if numeric else frame[column]
    return values


def _clean_xy(frame: Any, x: str, y: str) -> tuple[Any, Any]:
    import pandas as pd

    pair = pd.DataFrame(
        {
            "x": pd.to_numeric(frame[x], errors="coerce"),
            "y": pd.to_numeric(frame[y], errors="coerce"),
        }
    ).dropna()
    if len(pair.index) < 2:
        raise ValueError("剔除缺失值后少于 2 组有效数据")
    return pair["x"].to_numpy(dtype=float), pair["y"].to_numpy(dtype=float)


def _round_vector(values: Any, digits: int = 8, limit: int = 5000) -> list[float | None]:
    return [
        json_number(value, digits)
        for value in list(values)[:limit]
    ]


def _model_warnings(residuals: Any, sample_size: int, parameter_count: int) -> list[str]:
    import numpy as np
    from scipy import stats

    warnings: list[str] = []
    if sample_size <= parameter_count + 1:
        raise ValueError(
            f"有效样本量 {sample_size} 不足以估计 {parameter_count} 个参数"
        )
    if sample_size < 10:
        warnings.append("样本量较小，参数标准误和残差诊断不稳定")
    residuals = np.asarray(residuals, dtype=float)
    if len(residuals) >= 3 and np.ptp(residuals) > 0:
        try:
            p_value = float(stats.shapiro(residuals).pvalue)
            if p_value < 0.05:
                warnings.append(
                    f"残差正态性 Shapiro-Wilk p={p_value:.4g}；"
                    "置信区间和 p 值解释需谨慎"
                )
        except Exception:  # noqa: BLE001
            pass
    return warnings


def descriptive_statistics(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import pandas as pd

    columns = params.get("columns") or list(frame.columns)
    if isinstance(columns, str):
        columns = [columns]
    if not columns:
        raise ValueError("至少选择一列")
    output: dict[str, Any] = {}
    for column in columns:
        if column not in frame.columns:
            raise ValueError(f"列不存在：{column}")
        series = frame[column]
        missing = int(series.isna().sum())
        numeric = pd.to_numeric(series, errors="coerce")
        item: dict[str, Any] = {
            "missing": missing,
            "non_missing": int(numeric.notna().sum()),
            "dtype": str(series.dtype),
            "unit": unit_from_map(units, str(column)),
        }
        if numeric.notna().sum():
            clean = numeric.dropna()
            std = float(clean.std(ddof=1)) if len(clean) > 1 else 0.0
            mean = float(clean.mean())
            item.update(
                {
                    "kind": "numeric",
                    "mean": json_number(mean),
                    "median": json_number(clean.median()),
                    "modes": [
                        json_number(value) for value in clean.mode().head(10)
                    ],
                    "variance": json_number(
                        clean.var(ddof=1) if len(clean) > 1 else 0
                    ),
                    "std": json_number(std),
                    "standard_error": json_number(std / math.sqrt(len(clean)))
                    if clean.any() else None,
                    "max": json_number(clean.max()),
                    "min": json_number(clean.min()),
                    "range": json_number(clean.max() - clean.min()),
                    "q1": json_number(clean.quantile(0.25)),
                    "median_q2": json_number(clean.quantile(0.5)),
                    "q3": json_number(clean.quantile(0.75)),
                    "iqr": json_number(clean.quantile(0.75) - clean.quantile(0.25)),
                    "coefficient_of_variation": json_number(std / abs(mean))
                    if mean != 0 else None,
                }
            )
        else:
            counts = series.dropna().astype(str).value_counts()
            item["kind"] = "categorical"
            item["frequencies"] = [
                {"value": str(label), "count": int(count)}
                for label, count in counts.head(100).items()
            ]
        output[str(column)] = item
    return {
        "columns": output,
        "definitions": {
            "variance": "样本方差，分母 n-1",
            "std": "样本标准差，分母 n-1",
            "standard_error": "样本标准差 / sqrt(n)",
            "coefficient_of_variation": "样本标准差 / |均值|",
        },
    }


def correlation_analysis(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import pandas as pd
    from scipy import stats

    columns = params.get("columns") or []
    if isinstance(columns, str):
        columns = [columns]
    if len(columns) < 2:
        numeric = [
            str(column)
            for column in frame.columns
            if pd.to_numeric(frame[column], errors="coerce").notna().sum() >= 2
        ][:30]
        columns = numeric
    if len(columns) < 2:
        raise ValueError("相关性分析至少需要两个数值列")
    method = str(params.get("method") or "pearson")
    if method not in {"pearson", "spearman"}:
        raise ValueError("相关方法必须为 pearson 或 spearman")
    alpha = float(params.get("alpha") or 0.05)
    numeric = pd.DataFrame(
        {column: pd.to_numeric(frame[column], errors="coerce") for column in columns}
    )
    matrix = numeric.corr(method=method)
    pairs: list[dict[str, Any]] = []
    for left_index, left in enumerate(columns):
        for right in columns[left_index + 1:]:
            pair = numeric[[left, right]].dropna()
            if len(pair.index) < 3:
                continue
            if method == "pearson":
                result = stats.pearsonr(pair[left], pair[right])
            else:
                result = stats.spearmanr(pair[left], pair[right])
            coefficient = float(result.statistic)
            p_value = float(result.pvalue)
            pairs.append(
                {
                    "x": left,
                    "y": right,
                    "coefficient": json_number(coefficient),
                    "p_value": json_number(p_value),
                    "n": int(len(pair.index)),
                    "significant_at_alpha": bool(p_value < alpha),
                    "strength": (
                        "很强" if abs(coefficient) >= 0.8
                        else "较强" if abs(coefficient) >= 0.6
                        else "中等" if abs(coefficient) >= 0.4
                        else "较弱" if abs(coefficient) >= 0.2
                        else "很弱"
                    ),
                }
            )
    return {
        "method": method,
        "alpha": alpha,
        "matrix": {
            row: {
                column: json_number(matrix.loc[row, column], 6)
                for column in columns
            }
            for row in columns
        },
        "pairs": pairs,
        "units": {column: unit_from_map(units, column) for column in columns},
        "causality_warning": "相关关系不等于因果关系；显著性也不等于效应有实际意义。",
    }


def _ols_regression(
    frame: Any,
    params: dict[str, Any],
    units: dict[str, str],
    *,
    polynomial: bool,
) -> dict[str, Any]:
    import numpy as np
    import pandas as pd
    import statsmodels.api as sm

    y_column = str(params.get("y_column") or "")
    if not y_column:
        raise ValueError("必须选择因变量")
    x_columns = params.get("x_columns") or []
    if isinstance(x_columns, str):
        x_columns = [x_columns]
    x_columns = [str(column) for column in x_columns]
    if polynomial:
        if len(x_columns) != 1:
            raise ValueError("多项式拟合需要一个自变量列")
        degree = int(params.get("degree") or 2)
        if degree < 2 or degree > 10:
            raise ValueError("多项式次数必须为 2 到 10")
    if not x_columns:
        raise ValueError("至少选择一个自变量")
    needed = x_columns + [y_column]
    data = frame[needed].apply(pd.to_numeric, errors="coerce").dropna()
    if len(data.index) < 3:
        raise ValueError("剔除缺失值后少于 3 行，无法进行回归")
    y = data[y_column].to_numpy(dtype=float)
    if polynomial:
        x_raw = data[x_columns[0]].to_numpy(dtype=float)
        X = np.column_stack([x_raw**power for power in range(1, degree + 1)])
        names = [f"{x_columns[0]}^{power}" for power in range(1, degree + 1)]
    else:
        X = data[x_columns].to_numpy(dtype=float)
        names = x_columns
    X = sm.add_constant(X, has_constant="add")
    names = ["const", *names]
    model = sm.OLS(y, X).fit()
    residual_values = np.asarray(model.resid, dtype=float)
    warnings = _model_warnings(residual_values, len(y), X.shape[1])
    condition_number = float(np.linalg.cond(X))
    if condition_number > 1e10:
        warnings.append("设计矩阵条件数很高，可能存在严重共线性")
    elif condition_number > 1e6:
        warnings.append("设计矩阵条件数偏高，请检查自变量共线性")
    confidence = model.conf_int(alpha=float(params.get("alpha") or 0.05))
    coefficients = []
    for index, name in enumerate(names):
        coefficients.append(
            {
                "name": name,
                "estimate": json_number(model.params[index]),
                "std_error": json_number(model.bse[index]),
                "ci_lower": json_number(confidence[index][0]),
                "ci_upper": json_number(confidence[index][1]),
                "p_value": json_number(model.pvalues[index]),
            }
        )
    predictions = np.asarray(model.fittedvalues)
    result = {
        "model": "polynomial_ols" if polynomial else "ordinary_least_squares",
        "n": int(len(y)),
        "parameter_count": int(X.shape[1]),
        "r_squared": json_number(model.rsquared),
        "adjusted_r_squared": json_number(model.rsquared_adj),
        "f_statistic": json_number(model.fvalue),
        "f_p_value": json_number(model.f_pvalue),
        "residual_std": json_number(np.std(residual_values, ddof=X.shape[1])),
        "aic": json_number(model.aic),
        "bic": json_number(model.bic),
        "condition_number": json_number(condition_number),
        "coefficients": coefficients,
        "predictions": [
            {
                "row": int(index + 1),
                "observed": json_number(observed),
                "fitted": json_number(fitted),
                "residual": json_number(residual),
            }
            for index, (observed, fitted, residual) in enumerate(
                zip(y, predictions, residual_values)
            )
        ][:5000],
        "residual_summary": {
            "mean": json_number(np.mean(residual_values)),
            "std": json_number(np.std(residual_values, ddof=1)),
            "min": json_number(np.min(residual_values)),
            "max": json_number(np.max(residual_values)),
        },
        "warnings": warnings,
        "units": {
            **{column: unit_from_map(units, column) for column in needed},
            "coefficient_unit_note": "系数单位取决于因变量与对应自变量，UI 不进行字符串替换",
        },
        "formula": (
            "y = β0 + β1 x + β2 x² + … + βp xᵖ"
            if polynomial
            else "y = β0 + β1 x1 + … + βp xp + ε"
        ),
        "limitations": "OLS 结果依赖模型形式、独立性与残差假设；相关或拟合不证明因果。",
    }
    if polynomial:
        result["degree"] = degree
        result["x_column"] = x_columns[0]
        result["y_column"] = y_column
    return result


def linear_regression(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    return _ols_regression(frame, params, units, polynomial=False)


def polynomial_fit(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    return _ols_regression(frame, params, units, polynomial=True)


def nonlinear_fit(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    from scipy.optimize import curve_fit

    x_column = str(params.get("x_column") or "")
    y_column = str(params.get("y_column") or "")
    form = str(params.get("form") or "")
    xs, ys = _clean_xy(frame, x_column, y_column)
    if form in {"logarithmic", "power"} and np.any(xs <= 0):
        raise ValueError("对数或幂函数拟合要求所有自变量大于 0")
    if form == "exponential" and np.any(ys <= 0):
        raise ValueError("指数函数 y=a*exp(b*x) 拟合要求因变量大于 0")
    if form not in {"exponential", "logarithmic", "power"}:
        raise ValueError("非线性拟合形式必须为 exponential、logarithmic 或 power")
    if len(xs) <= 3:
        raise ValueError("有效样本量不足以估计非线性模型参数")

    models = {
        "exponential": (
            lambda x, a, b: a * np.exp(b * x),
            "y = a * exp(b*x)",
            ["a", "b"],
            [float(np.median(ys)), 0.01],
        ),
        "logarithmic": (
            lambda x, a, b: a * np.log(x) + b,
            "y = a*ln(x) + b",
            ["a", "b"],
            [1.0, float(np.median(ys))],
        ),
        "power": (
            lambda x, a, b: a * x**b,
            "y = a*x^b",
            ["a", "b"],
            [1.0, 1.0],
        ),
    }
    func, formula, names, base_p0 = models[form]
    bounds_param = params.get("parameter_bounds") or {}
    lower_bounds = []
    upper_bounds = []
    for name, default in zip(names, base_p0):
        bound = bounds_param.get(name) if isinstance(bounds_param, dict) else None
        if isinstance(bound, list) and len(bound) == 2:
            lower_bounds.append(float(bound[0]))
            upper_bounds.append(float(bound[1]))
        else:
            lower_bounds.append(-np.inf)
            upper_bounds.append(np.inf)
    if any(lo >= hi for lo, hi in zip(lower_bounds, upper_bounds)):
        raise ValueError("参数边界下界必须小于上界")
    candidates = [
        base_p0,
        [base_p0[0], 0.1],
        [base_p0[0], -0.1],
        [max(base_p0[0] * 2, 1e-9), 1.0],
        [max(base_p0[0] / 2, 1e-9), 2.0],
    ]
    attempts = []
    best: tuple[float, Any, Any, list[float]] | None = None
    for initial in candidates:
        initial = [
            min(max(value, lower), upper)
            if np.isfinite(lower) and np.isfinite(upper) else value
            for value, lower, upper in zip(initial, lower_bounds, upper_bounds)
        ]
        try:
            estimated, covariance = curve_fit(
                func,
                xs,
                ys,
                p0=initial,
                bounds=(lower_bounds, upper_bounds),
                maxfev=30_000,
            )
            trial_fitted = func(xs, *estimated)
            sse = float(np.sum((ys - trial_fitted) ** 2))
            attempts.append({"initial": initial, "converged": True, "sse": sse})
            if best is None or sse < best[0]:
                best = (sse, estimated, covariance, initial)
        except (RuntimeError, ValueError) as exc:
            attempts.append(
                {
                    "initial": initial,
                    "converged": False,
                    "error": str(exc)[:300],
                }
            )
    if best is None:
        raise ValueError(
            "非线性拟合在多个初始值下均未收敛："
            + "；".join(str(item.get("error")) for item in attempts)[:1000]
        )
    _, estimated, covariance, selected_initial = best
    fitted = func(xs, *estimated)
    residuals = ys - fitted
    warnings = _model_warnings(residuals, len(xs), len(estimated))
    standard_errors = (
        np.sqrt(np.diag(covariance))
        if covariance is not None and np.all(np.diag(covariance) >= 0)
        else np.full(len(estimated), np.nan)
    )
    ss_res = float(np.sum(residuals**2))
    ss_total = float(np.sum((ys - np.mean(ys)) ** 2))
    r_squared = 1.0 - ss_res / ss_total if ss_total > 0 else None
    alpha = float(params.get("alpha") or 0.05)
    from scipy import stats

    dof = max(1, len(xs) - len(estimated))
    critical = float(stats.t.ppf(1 - alpha / 2, dof))
    parameter_rows = []
    for index, name in enumerate(names):
        estimate = float(estimated[index])
        standard_error = float(standard_errors[index])
        parameter_rows.append(
            {
                "name": name,
                "estimate": json_number(estimate),
                "std_error": json_number(standard_error),
                "ci_lower": json_number(estimate - critical * standard_error),
                "ci_upper": json_number(estimate + critical * standard_error),
            }
        )
    comparison = []
    if params.get("compare_models"):
        for candidate_form, (candidate_func, _, candidate_names, candidate_p0) in models.items():
            if candidate_form in {"logarithmic", "power"} and np.any(xs <= 0):
                continue
            if candidate_form == "exponential" and np.any(ys <= 0):
                continue
            try:
                candidate_params, _ = curve_fit(
                    candidate_func,
                    xs,
                    ys,
                    p0=candidate_p0,
                    maxfev=30_000,
                )
                candidate_residuals = ys - candidate_func(xs, *candidate_params)
                candidate_sse = float(np.sum(candidate_residuals**2))
                positive_sse = max(candidate_sse, 1e-300)
                comparison.append(
                    {
                        "form": candidate_form,
                        "converged": True,
                        "sse": json_number(candidate_sse),
                        "aic": json_number(
                            len(xs) * math.log(positive_sse / len(xs))
                            + 2 * len(candidate_names)
                        ),
                        "bic": json_number(
                            len(xs) * math.log(positive_sse / len(xs))
                            + math.log(len(xs)) * len(candidate_names)
                        ),
                        "parameters": [
                            {"name": name, "estimate": json_number(float(value))}
                            for name, value in zip(candidate_names, candidate_params)
                        ],
                    }
                )
            except Exception as exc:  # noqa: BLE001
                comparison.append(
                    {"form": candidate_form, "converged": False, "error": str(exc)[:300]}
                )
        comparison.sort(
            key=lambda item: item.get("aic")
            if item.get("converged") and item.get("aic") is not None else float("inf")
        )
    return {
        "form": form,
        "equation": formula,
        "algorithm": "scipy.optimize.curve_fit (Trust Region Reflective / Levenberg-Marquardt)",
        "converged": True,
        "selected_initial_values": {
            name: json_number(value) for name, value in zip(names, selected_initial)
        },
        "parameter_bounds": {
            name: [json_number(lower), json_number(upper)]
            for name, lower, upper in zip(names, lower_bounds, upper_bounds)
        },
        "attempts": attempts,
        "parameters": parameter_rows,
        "n": len(xs),
        "r_squared": json_number(r_squared),
        "adjusted_r_squared": json_number(
            1 - (1 - r_squared) * (len(xs) - 1) / (len(xs) - len(estimated) - 1)
            if r_squared is not None else None
        ),
        "residual_summary": {
            "mean": json_number(np.mean(residuals)),
            "std": json_number(np.std(residuals, ddof=1)),
            "min": json_number(np.min(residuals)),
            "max": json_number(np.max(residuals)),
        },
        "points": [
            {
                "x": json_number(x),
                "y": json_number(y),
                "fitted": json_number(pred),
                "residual": json_number(res),
            }
            for x, y, pred, res in zip(xs, ys, fitted, residuals)
        ][:5000],
        "warnings": warnings,
        "model_comparison": comparison,
        "model_comparison_policy": (
            "仅比较可定义且收敛的模型；AIC/BIC 只用于同一数据的相对比较，"
            "不代表样本外预测能力"
        ),
        "units": {
            x_column: unit_from_map(units, x_column),
            y_column: unit_from_map(units, y_column),
        },
        "limitations": "模型形式由用户指定；样本内拟合优度高不代表样本外预测可靠。",
    }


def interpolation(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    from scipy import interpolate

    x_column = str(params.get("x_column") or "")
    y_column = str(params.get("y_column") or "")
    targets = params.get("targets") or []
    if not isinstance(targets, list) or not targets:
        raise ValueError("至少提供一个插值目标")
    if len(targets) > 1000:
        raise ValueError("单次最多插值 1000 个目标")
    xs, ys = _clean_xy(frame, x_column, y_column)
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    if len(np.unique(xs)) != len(xs):
        raise ValueError("插值自变量存在重复值，请先聚合或去重")
    kind = str(params.get("kind") or "linear")
    allow_extrapolation = bool(params.get("allow_extrapolation", False))
    target_values = [float(value) for value in targets]
    outside = [
        value for value in target_values
        if value < float(np.min(xs)) or value > float(np.max(xs))
    ]
    if outside and not allow_extrapolation:
        raise ValueError(
            f"目标超出数据范围 {np.min(xs):.6g} 至 {np.max(xs):.6g}；"
            "外推结果不应被当作可靠预测。如确需外推，请显式允许"
        )
    if kind == "linear":
        if len(xs) < 2:
            raise ValueError("线性插值至少需要两个点")
        fn = interpolate.interp1d(
            xs, ys, kind="linear", bounds_error=False, fill_value="extrapolate"
        )
    elif kind == "polynomial":
        degree = int(params.get("degree") or min(3, len(xs) - 1))
        if degree < 1 or degree >= len(xs):
            raise ValueError("多项式插值次数必须小于不同自变量点数")
        fn = interpolate.make_interp_spline(xs, ys, k=degree)
    elif kind == "spline":
        degree = int(params.get("degree") or min(3, len(xs) - 1))
        if degree < 1 or degree >= len(xs):
            raise ValueError("样条次数必须小于不同自变量点数")
        fn = interpolate.make_interp_spline(xs, ys, k=degree)
    else:
        raise ValueError("插值类型必须为 linear、polynomial 或 spline")
    values = np.asarray(fn(target_values), dtype=float)
    return {
        "kind": kind,
        "x_column": x_column,
        "y_column": y_column,
        "x_range": [json_number(np.min(xs)), json_number(np.max(xs))],
        "targets": [
            {
                "x": json_number(target),
                "y": json_number(value),
                "extrapolated": bool(
                    target < float(np.min(xs)) or target > float(np.max(xs))
                ),
            }
            for target, value in zip(target_values, values)
        ],
        "extrapolation_allowed": allow_extrapolation,
        "warning": (
            "包含外推点；超出原始数据范围的结果只代表所选模型的数学延伸。"
            if outside else "所有目标均在原始数据范围内。"
        ),
        "units": {
            x_column: unit_from_map(units, x_column),
            y_column: unit_from_map(units, y_column),
        },
        "formula": {
            "linear": "分段连接相邻数据点",
            "polynomial": "通过全部数据点的多项式",
            "spline": f"{degree if kind != 'linear' else 3} 次 B 样条",
        }[kind],
    }


def uncertainty_analysis(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    from scipy import stats
    from uncertainties import ufloat

    column = str(params.get("value_column") or "")
    if not column:
        raise ValueError("必须选择重复测量列")
    values = _series(frame, column).dropna().to_numpy(dtype=float)
    if len(values) < 1:
        raise ValueError("测量列没有有效数值")
    instrument_error = float(params.get("instrument_error") or 0)
    if instrument_error < 0:
        raise ValueError("仪器误差不能为负数")
    distribution = str(params.get("distribution") or "rectangular")
    if distribution not in {"rectangular", "normal"}:
        raise ValueError("仪器误差分布必须为 rectangular 或 normal")
    coverage_factor = float(params.get("coverage_factor") or 2.0)
    if coverage_factor <= 0:
        raise ValueError("包含因子必须大于 0")
    measurement_unit = unit_from_map(units, column)
    error_unit = str(params.get("error_unit") or measurement_unit)
    if not measurement_unit:
        raise ValueError("不确定度分析要求为测量列设置单位")
    if not error_unit:
        raise ValueError("仪器误差必须声明单位")
    require_compatible(
        measurement_unit,
        error_unit,
        message="仪器误差单位与测量单位不兼容",
    )
    converted_error = convert_scale(instrument_error, error_unit, measurement_unit)
    average = float(np.mean(values))
    sample_std = float(np.std(values, ddof=1)) if len(values) > 1 else 0.0
    if len(values) < 2:
        raise ValueError("A 类不确定度至少需要两次重复测量")
    type_a = sample_std / math.sqrt(len(values))
    if distribution == "rectangular":
        b_divisor = math.sqrt(3)
        b_formula = "u_B = Δ / sqrt(3)"
    else:
        b_divisor = coverage_factor
        b_formula = "u_B = Δ / k"
    type_b = converted_error / b_divisor
    rho = float(params.get("ab_correlation") or 0)
    if not -1 <= rho <= 1:
        raise ValueError("相关系数必须在 -1 到 1 之间")
    combined = math.sqrt(type_a**2 + type_b**2 + 2 * rho * type_a * type_b)
    additional = params.get("additional_sources") or []
    if not isinstance(additional, list):
        raise ValueError("附加误差来源必须是数组")
    if len(additional) > 30:
        raise ValueError("附加误差来源最多 30 项")
    source_values: list[float] = []
    source_rows = []
    for item in additional:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "附加来源").strip()[:80]
        source_unit = str(item.get("unit") or measurement_unit)
        value = float(item.get("standard_uncertainty") or 0)
        if value < 0:
            raise ValueError(f"误差来源 {name} 的标准不确定度不能为负数")
        converted = convert_scale(value, source_unit, measurement_unit)
        source_values.append(converted)
        source_rows.append(
            {
                "name": name,
                "input_standard_uncertainty": json_number(value),
                "unit": source_unit,
                "converted_standard_uncertainty": json_number(converted),
            }
        )
    combined = math.sqrt(combined**2 + sum(value**2 for value in source_values))
    expanded = coverage_factor * combined
    relative = combined / abs(average) if average != 0 else None
    distribution_u = ufloat(average, combined)
    return {
        "column": column,
        "n": len(values),
        "mean": json_number(average),
        "sample_std": json_number(sample_std),
        "standard_error": json_number(type_a),
        "type_a_standard_uncertainty": json_number(type_a),
        "type_b_standard_uncertainty": json_number(type_b),
        "combined_standard_uncertainty": json_number(combined),
        "expanded_uncertainty": json_number(expanded),
        "coverage_factor": coverage_factor,
        "relative_uncertainty": json_number(relative),
        "measurement_result": (
            f"({average:.8g} ± {expanded:.3g}) {measurement_unit}"
            f"（k={coverage_factor:g}）"
        ),
        "uncertainties_package_result": f"{distribution_u:.10g}",
        "error_model": {
            "instrument_error": json_number(instrument_error),
            "error_unit": error_unit,
            "distribution": distribution,
            "divisor": json_number(b_divisor),
            "type_a_and_b_correlation": rho,
            "additional_sources": source_rows,
            "correlation_policy": (
                "A/B 类使用用户确认的相关系数；未提供的附加来源按彼此独立处理"
            ),
        },
        "formula": {
            "type_a": "u_A = s / sqrt(n)",
            "type_b": b_formula,
            "combined": "u_c = sqrt(u_A² + u_B² + 2ρu_Au_B + Σu_i²)",
            "expanded": "U = k*u_c",
            "relative": "u_c / |mean|",
        },
        "definitions": {
            "measurement_error": "单次测量偏离真值的误差，是概念性对象，不直接由重复测量标准差代替",
            "bias": "系统性偏离，可能需要校准标准才能估计；本方法不凭空估计偏差",
            "sample_std": "重复观测值的样本标准差",
            "type_a": "由重复测量统计得到的均值标准不确定度",
            "type_b": "由仪器信息或校准证书换算的标准不确定度",
            "combined": "合成标准不确定度",
            "expanded": "乘以包含因子后的扩展不确定度",
        },
        "warnings": (
            ["重复次数少于 5，A 类估计可能不稳定"] if len(values) < 5 else []
        )
        + (
            ["未提供仪器误差；B 类不确定度为 0"] if instrument_error == 0 else []
        ),
        "unit": measurement_unit,
        "limitations": "不确定度口径由用户确认；方法不自动估算未提供的偏差或相关性。",
    }


def t_test(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    from scipy import stats

    kind = str(params.get("test_type") or "one_sample")
    warnings: list[str] = []
    if kind == "one_sample":
        column = str(params.get("value_column") or "")
        values = _series(frame, column).dropna().to_numpy(dtype=float)
        if len(values) < 2:
            raise ValueError("单样本 t 检验至少需要 2 个有效值")
        population_mean = float(params.get("population_mean") or 0)
        result = stats.ttest_1samp(values, popmean=population_mean)
        groups = {"sample": values}
        effect = (np.mean(values) - population_mean) / np.std(values, ddof=1) if np.std(values, ddof=1) > 0 else None
        design = {"one_sample_mean": population_mean}
    elif kind == "independent":
        column = str(params.get("value_column") or "")
        group_column = str(params.get("group_column") or "")
        selected = params.get("groups") or []
        temp = frame[[column, group_column]].copy()
        temp[column] = __import__("pandas").to_numeric(temp[column], errors="coerce")
        temp = temp.dropna()
        labels = list(dict.fromkeys(temp[group_column].astype(str)))
        if selected:
            labels = [str(value) for value in selected]
        if len(labels) != 2:
            raise ValueError("独立样本 t 检验必须选择恰好两个组")
        groups = {
            label: temp.loc[temp[group_column].astype(str) == label, column]
            .to_numpy(dtype=float)
            for label in labels
        }
        if min(len(values) for values in groups.values()) < 2:
            raise ValueError("每个组至少需要 2 个有效值")
        levene = stats.levene(groups[labels[0]], groups[labels[1]], center="median")
        equal_var = bool(levene.pvalue >= 0.05)
        result = stats.ttest_ind(
            groups[labels[0]], groups[labels[1]], equal_var=equal_var
        )
        effect = _cohen_d(groups[labels[0]], groups[labels[1]])
        design = {"groups": labels, "equal_variance_assumed": equal_var}
        if not equal_var:
            warnings.append("Levene 检验提示方差不等，已使用 Welch t 检验")
    elif kind == "paired":
        columns = params.get("value_columns") or []
        if not isinstance(columns, list) or len(columns) != 2:
            raise ValueError("配对 t 检验必须选择两个配对列")
        pair = frame[columns].apply(__import__("pandas").to_numeric, errors="coerce").dropna()
        if len(pair.index) < 2:
            raise ValueError("配对 t 检验至少需要 2 对有效值")
        groups = {
            str(columns[0]): pair[columns[0]].to_numpy(dtype=float),
            str(columns[1]): pair[columns[1]].to_numpy(dtype=float),
        }
        result = stats.ttest_rel(groups[str(columns[0])], groups[str(columns[1])])
        difference = groups[str(columns[0])] - groups[str(columns[1])]
        effect = (
            float(np.mean(difference) / np.std(difference, ddof=1))
            if np.std(difference, ddof=1) > 0 else None
        )
        design = {"paired_columns": columns}
    else:
        raise ValueError("t 检验类型必须为 one_sample、independent 或 paired")
    for name, values in groups.items():
        if 3 <= len(values) <= 5000 and np.ptp(values) > 0:
            try:
                normality = stats.shapiro(values)
                if normality.pvalue < 0.05:
                    warnings.append(
                        f"{name} 的 Shapiro-Wilk 正态性检验 p={normality.pvalue:.4g}"
                    )
            except Exception:  # noqa: BLE001
                pass
    return {
        "test_type": kind,
        "statistic": json_number(result.statistic),
        "p_value": json_number(result.pvalue),
        "alpha": float(params.get("alpha") or 0.05),
        "significant": bool(result.pvalue < float(params.get("alpha") or 0.05)),
        "effect_size_cohen_d": json_number(effect),
        "sample_sizes": {name: int(len(values)) for name, values in groups.items()},
        "design": design,
        "warnings": warnings,
        "non_parametric_suggestion": (
            "若正态性/方差前提明显不满足，可改用 Mann-Whitney U、Wilcoxon 或 Kruskal-Wallis，"
            "但第一阶段不会自动替换方法。"
        ),
        "hypothesis": "原假设为组均值相等或样本均值等于给定值；备择假设为双侧不等。",
        "assumptions": {
            "independent_observations": "必须由实验设计和重复单位确认，程序无法仅凭数据证明",
            "normality_warnings": warnings,
            "sample_sizes": {name: int(len(values)) for name, values in groups.items()},
        },
        "interpretation": (
            "p 值是原假设成立时观察到当前或更极端结果的概率，"
            "不是原假设为真的概率，也不代表效应大小。"
        ),
        "formula": "t = (估计值 - 零假设值) / 估计值的标准误",
    }


def _cohen_d(a: Any, b: Any) -> float | None:
    import numpy as np

    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    pooled = math.sqrt(
        ((n1 - 1) * np.var(a, ddof=1) + (n2 - 1) * np.var(b, ddof=1))
        / (n1 + n2 - 2)
    )
    return float((np.mean(a) - np.mean(b)) / pooled) if pooled > 0 else None


def one_way_anova(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import pandas as pd
    from scipy import stats

    value_column = str(params.get("value_column") or "")
    group_column = str(params.get("group_column") or "")
    selected = params.get("groups") or []
    temp = frame[[value_column, group_column]].copy()
    temp[value_column] = pd.to_numeric(temp[value_column], errors="coerce")
    temp = temp.dropna()
    labels = [str(value) for value in selected] if selected else [
        str(value) for value in dict.fromkeys(temp[group_column].astype(str))
    ]
    if len(labels) < 2:
        raise ValueError("单因素方差分析至少需要两个组")
    if len(labels) > 20:
        raise ValueError("第一阶段单因素方差分析最多支持 20 个组")
    samples = [
        temp.loc[temp[group_column].astype(str) == label, value_column]
        .to_numpy(dtype=float)
        for label in labels
    ]
    if any(len(values) < 2 for values in samples):
        raise ValueError("每个组至少需要 2 个有效值")
    result = stats.f_oneway(*samples)
    levene = stats.levene(*samples, center="median")
    warnings = []
    if levene.pvalue < 0.05:
        warnings.append("Levene 检验提示方差不齐；F 检验结果需谨慎")
    posthoc = str(params.get("posthoc") or "none")
    correction = str(params.get("correction") or "holm")
    posthoc_result: list[dict[str, Any]] = []
    if posthoc == "tukey":
        from statsmodels.stats.multicomp import pairwise_tukeyhsd

        values = []
        tukey_labels = []
        for label, sample in zip(labels, samples):
            values.extend(sample.tolist())
            tukey_labels.extend([label] * len(sample))
        tukey = pairwise_tukeyhsd(values, tukey_labels)
        for row in tukey.summary().data[1:]:
            posthoc_result.append(
                {
                    "group1": str(row[0]),
                    "group2": str(row[1]),
                    "mean_difference": json_number(row[2]),
                    "p_value_adjusted": json_number(row[3]),
                    "ci_lower": json_number(row[4]),
                    "ci_upper": json_number(row[5]),
                    "reject": bool(row[6]),
                }
            )
    elif posthoc in {"bonferroni", "holm"}:
        from statsmodels.stats.multitest import multipletests

        raw = []
        pairs = []
        for left in range(len(labels)):
            for right in range(left + 1, len(labels)):
                result_pair = stats.ttest_ind(
                    samples[left], samples[right], equal_var=False
                )
                raw.append(float(result_pair.pvalue))
                pairs.append((left, right, float(result_pair.statistic)))
        adjusted = multipletests(raw, method=correction)[1]
        for (left, right, statistic), p_raw, p_adjusted in zip(pairs, raw, adjusted):
            posthoc_result.append(
                {
                    "group1": labels[left],
                    "group2": labels[right],
                    "statistic": json_number(statistic),
                    "p_value": json_number(p_raw),
                    "p_value_adjusted": json_number(p_adjusted),
                    "significant": bool(p_adjusted < float(params.get("alpha") or 0.05)),
                }
            )
    elif posthoc != "none":
        raise ValueError("事后比较必须为 none、tukey、bonferroni 或 holm")
    return {
        "statistic": json_number(result.statistic),
        "p_value": json_number(result.pvalue),
        "significant": bool(result.pvalue < float(params.get("alpha") or 0.05)),
        "alpha": float(params.get("alpha") or 0.05),
        "groups": {
            label: {
                "n": int(len(values)),
                "mean": json_number(values.mean()),
                "std": json_number(values.std(ddof=1)),
            }
            for label, values in zip(labels, samples)
        },
        "levene_p_value": json_number(levene.pvalue),
        "homogeneity_of_variance": bool(levene.pvalue >= 0.05),
        "warnings": warnings,
        "assumptions": {
            "independent_observations": "必须由实验设计确认，程序无法仅凭数据证明",
            "normality": "每组残差/观测值建议结合样本量和研究设计检查",
            "variance_homogeneity_levene_p": json_number(levene.pvalue),
        },
        "posthoc_method": posthoc,
        "multiple_comparison_correction": correction if posthoc in {"bonferroni", "holm"} else "",
        "posthoc": posthoc_result,
        "formula": "F = 组间均方 / 组内均方",
        "limitations": "单因素 ANOVA 只回答均值是否至少有一组不同，不定位具体组间差异。",
    }


def nonparametric_test(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import pandas as pd
    from scipy import stats

    kind = str(params.get("test_type") or "")
    alpha = float(params.get("alpha") or 0.05)
    warnings = [
        "非参数检验比较秩或分布位置，不能与均值差的 t 检验直接互换解释"
    ]
    if kind == "mann_whitney":
        value_column = str(params.get("value_column") or "")
        group_column = str(params.get("group_column") or "")
        groups = params.get("groups") or []
        temp = frame[[value_column, group_column]].copy()
        temp[value_column] = pd.to_numeric(temp[value_column], errors="coerce")
        temp = temp.dropna()
        labels = [str(value) for value in groups] if groups else list(
            dict.fromkeys(temp[group_column].astype(str))
        )
        if len(labels) != 2:
            raise ValueError("Mann-Whitney U 检验必须选择恰好两个组")
        a = temp.loc[temp[group_column].astype(str) == labels[0], value_column].to_numpy(dtype=float)
        b = temp.loc[temp[group_column].astype(str) == labels[1], value_column].to_numpy(dtype=float)
        result = stats.mannwhitneyu(a, b, alternative="two-sided")
        design = {"groups": labels, "sample_sizes": [len(a), len(b)]}
    elif kind == "wilcoxon":
        columns = params.get("value_columns") or []
        if len(columns) != 2:
            raise ValueError("Wilcoxon 符号秩检验需要两个配对列")
        pair = frame[columns].apply(pd.to_numeric, errors="coerce").dropna()
        if len(pair.index) < 2:
            raise ValueError("配对有效样本不足")
        result = stats.wilcoxon(pair[columns[0]], pair[columns[1]])
        design = {"paired_columns": columns, "sample_size": len(pair.index)}
    elif kind == "kruskal":
        value_column = str(params.get("value_column") or "")
        group_column = str(params.get("group_column") or "")
        groups = params.get("groups") or []
        temp = frame[[value_column, group_column]].copy()
        temp[value_column] = pd.to_numeric(temp[value_column], errors="coerce")
        temp = temp.dropna()
        labels = [str(value) for value in groups] if groups else list(
            dict.fromkeys(temp[group_column].astype(str))
        )
        samples = [
            temp.loc[temp[group_column].astype(str) == label, value_column].to_numpy(dtype=float)
            for label in labels
        ]
        result = stats.kruskal(*samples)
        design = {
            "groups": labels,
            "sample_sizes": [len(sample) for sample in samples],
        }
    else:
        raise ValueError(
            "非参数检验类型必须为 mann_whitney、wilcoxon 或 kruskal"
        )
    return {
        "test_type": kind,
        "statistic": json_number(result.statistic),
        "p_value": json_number(result.pvalue),
        "alpha": alpha,
        "significant": bool(result.pvalue < alpha),
        "design": design,
        "warnings": warnings,
        "formula": "基于观测值秩次的检验统计量",
        "limitations": "非参数检验不能替代实验设计和独立观测假设。",
    }


def normality_test(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    from scipy import stats

    columns = params.get("columns") or []
    if isinstance(columns, str):
        columns = [columns]
    if not columns:
        raise ValueError("至少选择一个数值列")
    output = {}
    alpha = float(params.get("alpha") or 0.05)
    for column in columns:
        values = _series(frame, column).dropna().to_numpy(dtype=float)
        if len(values) < 3:
            output[str(column)] = {"valid": False, "reason": "少于 3 个有效值"}
            continue
        if len(values) > 5000:
            output[str(column)] = {
                "valid": False,
                "reason": "Shapiro-Wilk 最多接收 5000 个值，请先说明抽样方案",
            }
            continue
        if not __import__("numpy").ptp(values) > 0:
            output[str(column)] = {"valid": False, "reason": "常量列无法进行正态性检验"}
            continue
        result = stats.shapiro(values)
        output[str(column)] = {
            "valid": True,
            "statistic": json_number(result.statistic),
            "p_value": json_number(result.pvalue),
            "normal_at_alpha": bool(result.pvalue >= alpha),
            "n": len(values),
        }
    return {
        "alpha": alpha,
        "test": "Shapiro-Wilk",
        "columns": output,
        "limitations": "未拒绝正态假设不等于证明数据服从正态分布。",
    }


def standard_curve(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    import pandas as pd
    import statsmodels.api as sm

    x_column = str(params.get("concentration_column") or "")
    y_column = str(params.get("response_column") or "")
    sample_responses = params.get("sample_responses") or []
    if not isinstance(sample_responses, list) or not sample_responses:
        raise ValueError("至少输入一个待测样本响应值")
    if len(sample_responses) > 200:
        raise ValueError("单次最多计算 200 个待测样本")
    xs, ys = _clean_xy(frame, x_column, y_column)
    if len(xs) < 3:
        raise ValueError("标准曲线至少需要 3 个校准点")
    model = sm.OLS(ys, sm.add_constant(xs, has_constant="add")).fit()
    slope, intercept = float(model.params[1]), float(model.params[0])
    if abs(slope) < 1e-15:
        raise ValueError("标准曲线斜率接近 0，无法反算浓度")
    residuals = np.asarray(model.resid)
    residual_std = float(np.sqrt(model.mse_resid))
    blank = params.get("blank_response")
    blank_value = float(blank) if blank not in (None, "") else None
    samples = []
    for index, value in enumerate(sample_responses):
        response = float(value)
        adjusted = response - blank_value if blank_value is not None else response
        concentration = (adjusted - intercept) / slope
        samples.append(
            {
                "sample": str(params.get("sample_names", [])[index])
                if index < len(params.get("sample_names", []))
                else f"样本 {index + 1}",
                "input_response": json_number(response),
                "blank_adjusted_response": json_number(adjusted),
                "concentration": json_number(concentration),
                "within_calibration_range": bool(
                    min(xs) <= concentration <= max(xs)
                ),
            }
        )
    confidence = model.conf_int()
    return {
        "equation": f"response = {slope:.10g} * concentration + {intercept:.10g}",
        "slope": json_number(slope),
        "intercept": json_number(intercept),
        "slope_std_error": json_number(model.bse[1]),
        "intercept_std_error": json_number(model.bse[0]),
        "intercept_ci": [
            json_number(confidence[0][0]),
            json_number(confidence[0][1]),
        ],
        "slope_ci": [
            json_number(confidence[1][0]),
            json_number(confidence[1][1]),
        ],
        "r_squared": json_number(model.rsquared),
        "adjusted_r_squared": json_number(model.rsquared_adj),
        "n": len(xs),
        "residual_std": json_number(residual_std),
        "residuals": [
            {
                "concentration": json_number(x),
                "response": json_number(y),
                "fitted": json_number(float(pred)),
                "residual": json_number(float(res)),
            }
            for x, y, pred, res in zip(xs, ys, model.fittedvalues, residuals)
        ],
        "blank_response": json_number(blank_value),
        "limit_of_detection": json_number(3.3 * residual_std / abs(slope)),
        "limit_of_quantification": json_number(10 * residual_std / abs(slope)),
        "calibration_range": [json_number(min(xs)), json_number(max(xs))],
        "samples": samples,
        "formula": {
            "curve": "response = slope * concentration + intercept",
            "sample": "concentration = (response - blank - intercept) / slope",
            "lod": "LOD = 3.3 * residual_std / |slope|",
            "loq": "LOQ = 10 * residual_std / |slope|",
        },
        "units": {
            x_column: unit_from_map(units, x_column),
            y_column: unit_from_map(units, y_column),
        },
        "warnings": (
            ["部分待测样本反算浓度超出校准范围，不应据此外推为可靠定量"]
            if any(not sample["within_calibration_range"] for sample in samples)
            else []
        )
        + _model_warnings(residuals, len(xs), 2),
        "limitations": "LOD/LOQ 是基于残差标准差的基础近似，正式方法学验证还需空白重复和独立验证样。",
    }


def linear_prediction(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    import pandas as pd

    coefficient_map = params.get("coefficients") or {}
    if not isinstance(coefficient_map, dict) or not coefficient_map:
        raise ValueError("必须提供自变量系数")
    intercept = float(params.get("intercept") or 0)
    columns = [str(column) for column in coefficient_map]
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"列不存在：{', '.join(missing)}")
    data = frame[columns].apply(pd.to_numeric, errors="coerce").dropna()
    if len(data.index) < 1:
        raise ValueError("没有可预测的有效行")
    coefficients = np.asarray([float(coefficient_map[column]) for column in columns])
    values = data.to_numpy(dtype=float)
    predicted = intercept + values @ coefficients
    minimum = params.get("minimum")
    maximum = params.get("maximum")
    constraints = []
    for value in predicted:
        constraints.append(
            {
                "value": json_number(value),
                "minimum_satisfied": minimum is None or value >= float(minimum),
                "maximum_satisfied": maximum is None or value <= float(maximum),
            }
        )
    return {
        "coefficients": {
            **{column: json_number(float(value)) for column, value in coefficient_map.items()},
            "intercept": json_number(intercept),
        },
        "predictions": constraints[:5000],
        "objective_summary": {
            "mean": json_number(np.mean(predicted)),
            "min": json_number(np.min(predicted)),
            "max": json_number(np.max(predicted)),
            "all_constraints_satisfied": all(
                item["minimum_satisfied"] and item["maximum_satisfied"]
                for item in constraints
            ),
        },
        "formula": "target = intercept + Σ(coefficient_i * x_i)",
        "limitations": "这是用户给定线性目标函数的计算，不是参数优化或因果模型。",
    }


def linear_programming(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np
    from scipy.optimize import linprog

    objective = params.get("objective_coefficients") or {}
    if not isinstance(objective, dict) or not objective:
        raise ValueError("线性规划必须提供目标函数系数")
    variables = [str(name) for name in objective]
    if len(variables) > 100:
        raise ValueError("第一阶段线性规划最多支持 100 个变量")
    sense = str(params.get("sense") or "min")
    if sense not in {"min", "max"}:
        raise ValueError("优化方向必须为 min 或 max")
    c = np.asarray([float(objective[name]) for name in variables], dtype=float)
    if not np.all(np.isfinite(c)):
        raise ValueError("目标函数系数必须为有限数值")
    if sense == "max":
        c = -c

    def vector(values: dict[str, Any]) -> Any:
        if not isinstance(values, dict):
            raise ValueError("约束系数必须是变量名到数值的对象")
        unknown = [name for name in values if str(name) not in variables]
        if unknown:
            raise ValueError(f"约束包含未定义变量：{', '.join(map(str, unknown))}")
        return np.asarray(
            [float(values.get(name, 0)) for name in variables], dtype=float
        )

    a_ub: list[Any] = []
    b_ub: list[float] = []
    inequalities = params.get("linear_inequalities") or []
    if len(inequalities) > 200:
        raise ValueError("不等式约束最多 200 条")
    for constraint in inequalities:
        if not isinstance(constraint, dict):
            raise ValueError("线性不等式约束格式错误")
        row = vector(constraint.get("coefficients") or {})
        if constraint.get("upper") is not None:
            a_ub.append(row)
            b_ub.append(float(constraint["upper"]))
        if constraint.get("lower") is not None:
            a_ub.append(-row)
            b_ub.append(-float(constraint["lower"]))
    a_eq: list[Any] = []
    b_eq: list[float] = []
    equalities = params.get("linear_equalities") or []
    if len(equalities) > 200:
        raise ValueError("等式约束最多 200 条")
    for constraint in equalities:
        if not isinstance(constraint, dict) or constraint.get("value") is None:
            raise ValueError("线性等式约束必须包含 coefficients 和 value")
        a_eq.append(vector(constraint.get("coefficients") or {}))
        b_eq.append(float(constraint["value"]))
    bounds_input = params.get("bounds") or {}
    if not isinstance(bounds_input, dict):
        raise ValueError("bounds 必须是变量名到 [下界, 上界] 的对象")
    bounds = []
    for name in variables:
        value = bounds_input.get(name, [0, None])
        if not isinstance(value, list) or len(value) != 2:
            raise ValueError(f"{name} 的边界必须是 [下界, 上界]")
        lower = None if value[0] is None else float(value[0])
        upper = None if value[1] is None else float(value[1])
        if lower is not None and upper is not None and lower > upper:
            raise ValueError(f"{name} 的下界不能大于上界")
        bounds.append((lower, upper))
    result = linprog(
        c,
        A_ub=np.asarray(a_ub) if a_ub else None,
        b_ub=np.asarray(b_ub) if b_ub else None,
        A_eq=np.asarray(a_eq) if a_eq else None,
        b_eq=np.asarray(b_eq) if b_eq else None,
        bounds=bounds,
        method="highs",
    )
    status_map = {
        0: "optimal",
        1: "iteration_limit",
        2: "infeasible",
        3: "unbounded",
        4: "numerical_error",
    }
    status = status_map.get(int(result.status), f"status_{result.status}")
    objective_value = (
        float(result.fun) * (-1 if sense == "max" else 1)
        if result.fun is not None
        else None
    )
    return {
        "status": status,
        "scipy_status": int(result.status),
        "message": str(result.message),
        "sense": sense,
        "variables": variables,
        "solution": (
            {
                name: json_number(float(value))
                for name, value in zip(variables, result.x)
            }
            if result.x is not None else {}
        ),
        "objective_value": json_number(objective_value),
        "infeasible": status == "infeasible",
        "unbounded": status == "unbounded",
        "constraint_counts": {
            "inequalities": len(a_ub),
            "equalities": len(a_eq),
            "bounds": len(bounds),
        },
        "algorithm": "SciPy optimize.linprog / HiGHS",
        "formula": "min或max cᵀx，满足 A_ub x≤b_ub、A_eq x=b_eq、lb≤x≤ub",
        "limitations": "只支持连续变量线性目标和线性约束；整数/混合整数规划尚未实现。",
    }


def uncertainty_propagation(
    frame: Any, params: dict[str, Any], units: dict[str, str]
) -> dict[str, Any]:
    import numpy as np

    coefficients = params.get("coefficients") or {}
    if not isinstance(coefficients, dict) or not coefficients:
        raise ValueError("至少提供一个变量及其系数")
    columns = [str(column) for column in coefficients]
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"列不存在：{', '.join(missing)}")
    count = len(columns)
    uncertainty_map = params.get("standard_uncertainties") or {}
    if uncertainty_map and not isinstance(uncertainty_map, dict):
        raise ValueError("standard_uncertainties 必须是对象")
    uncertainty_values = np.asarray(
        [
            float(uncertainty_map.get(column, 0))
            for column in columns
        ],
        dtype=float,
    )
    if np.any(uncertainty_values < 0) or not np.all(np.isfinite(uncertainty_values)):
        raise ValueError("标准不确定度必须是非负有限数值")
    intercept = float(params.get("intercept") or 0)
    means: dict[str, float] = {}
    coeff_values: list[float] = []
    for column in columns:
        means[column] = float(_series(frame, column).dropna().mean())
        coeff_values.append(float(coefficients[column]))
    gradient = np.asarray(coeff_values, dtype=float)
    nominal = intercept + sum(
        coeff_values[index] * means[column]
        for index, column in enumerate(columns)
    )

    def matrix_from(value: Any, label: str) -> Any:
        matrix = np.asarray(value, dtype=float)
        if matrix.shape != (count, count):
            raise ValueError(
                f"{label} 维度必须是 {count}×{count}，实际为 "
                f"{matrix.shape[0]}×{matrix.shape[1] if matrix.ndim > 1 else 0}"
            )
        if not np.all(np.isfinite(matrix)):
            raise ValueError(f"{label} 包含非有限数值")
        tolerance = max(1e-10, float(np.max(np.abs(matrix))) * 1e-9)
        if not np.allclose(matrix, matrix.T, atol=tolerance, rtol=1e-7):
            raise ValueError(f"{label} 必须对称")
        return matrix

    covariance_raw = params.get("covariance_matrix")
    correlation_raw = params.get("correlation_matrix")
    scalar_rho = float(params.get("correlation") or 0)
    if not -1 <= scalar_rho <= 1:
        raise ValueError("相关系数必须在 -1 到 1 之间")
    if covariance_raw is not None:
        covariance = matrix_from(covariance_raw, "协方差矩阵")
        diagonal_tolerance = max(1e-12, float(np.max(np.abs(covariance))) * 1e-9)
        if np.any(np.diag(covariance) < -diagonal_tolerance):
            raise ValueError("协方差矩阵对角元素必须非负")
        covariance = covariance.copy()
        covariance[np.diag_indices(count)] = np.maximum(
            0.0, np.diag(covariance)
        )
        if np.any(uncertainty_values > 0):
            expected_diagonal = uncertainty_values**2
            if not np.allclose(
                np.diag(covariance),
                expected_diagonal,
                rtol=1e-4,
                atol=max(1e-10, float(np.max(expected_diagonal)) * 1e-6),
            ):
                raise ValueError("协方差矩阵对角元素必须等于标准不确定度的平方")
        else:
            uncertainty_values = np.sqrt(np.diag(covariance))
        source = "covariance_matrix"
    else:
        if np.any(uncertainty_values <= 0):
            missing_u = [
                column for column, value in zip(columns, uncertainty_values)
                if value <= 0
            ]
            raise ValueError(f"缺少正数标准不确定度：{', '.join(missing_u)}")
        if correlation_raw is not None:
            correlation_matrix = matrix_from(
                correlation_raw, "相关系数矩阵"
            )
            if not np.allclose(
                np.diag(correlation_matrix),
                1.0,
                atol=1e-8,
                rtol=0,
            ):
                raise ValueError("相关系数矩阵对角元素必须为 1")
            source = "correlation_matrix"
        else:
            correlation_matrix = np.full((count, count), scalar_rho, dtype=float)
            np.fill_diagonal(correlation_matrix, 1.0)
            source = "single_correlation"
        covariance = (
            np.diag(uncertainty_values)
            @ correlation_matrix
            @ np.diag(uncertainty_values)
        )
    eigenvalues = np.linalg.eigvalsh(covariance)
    psd_tolerance = max(
        1e-10,
        float(np.max(np.abs(covariance))) * 1e-8 if count else 1e-10,
    )
    if float(np.min(eigenvalues)) < -psd_tolerance:
        raise ValueError(
            "协方差/相关系数矩阵不是半正定矩阵，请检查相关性假设"
        )
    variance = float(gradient @ covariance @ gradient)
    if variance < -psd_tolerance:
        raise ValueError("传播方差为负，输入矩阵非法")
    variance = max(0.0, variance)
    combined = math.sqrt(variance)
    coverage_factor = float(params.get("coverage_factor") or 2.0)
    if coverage_factor <= 0:
        raise ValueError("包含因子必须大于 0")
    expanded = coverage_factor * combined
    dimensional_units = [
        unit_from_map(units, column) for column in columns if unit_from_map(units, column)
    ]
    result_unit = dimensional_units[0] if dimensional_units else ""
    unit_warning = ""
    if len(dimensional_units) > 1:
        first = dimensional_units[0]
        if any(
            not are_compatible(first, unit)
            for unit in dimensional_units[1:]
        ):
            result_unit = ""
            unit_warning = "输入变量量纲不同；需结合用户给定系数单位解释输出量纲"
    if source == "correlation_matrix" or source == "covariance_matrix":
        effective_correlation = np.zeros_like(covariance)
        nonzero = uncertainty_values > 0
        if np.any(nonzero):
            inverse_std = np.zeros_like(uncertainty_values)
            inverse_std[nonzero] = 1.0 / uncertainty_values[nonzero]
            effective_correlation = (
                np.diag(inverse_std) @ covariance @ np.diag(inverse_std)
            )
            np.fill_diagonal(effective_correlation, np.where(nonzero, 1.0, 0.0))
    else:
        effective_correlation = correlation_matrix
    warnings = []
    if source == "single_correlation" and scalar_rho == 0:
        warnings.append("未提供逐相关变量矩阵，当前按变量间相关系数 0 计算")
    elif source == "single_correlation":
        warnings.append("所有变量对使用同一相关系数，需确认该假设符合实验设计")
    if unit_warning:
        warnings.append(unit_warning)
    return {
        "coefficients": {column: json_number(float(coefficients[column])) for column in columns},
        "standard_uncertainties": {
            column: json_number(float(uncertainty_values[index]))
            for index, column in enumerate(columns)
        },
        "input_means": {column: json_number(means[column]) for column in columns},
        "gradient": {
            column: json_number(float(gradient[index]))
            for index, column in enumerate(columns)
        },
        "covariance_matrix_source": source,
        "covariance_matrix": [
            [json_number(float(value), 12) for value in row]
            for row in covariance
        ],
        "correlation_matrix": [
            [json_number(float(value), 10) for value in row]
            for row in effective_correlation
        ],
        "covariance_eigenvalues": [
            json_number(float(value), 12) for value in eigenvalues
        ],
        "nominal_value": json_number(nominal),
        "propagation_variance": json_number(variance, 12),
        "combined_standard_uncertainty": json_number(combined),
        "expanded_uncertainty": json_number(expanded),
        "coverage_factor": coverage_factor,
        "correlation": scalar_rho,
        "measurement_result": (
            f"({nominal:.8g} ± {expanded:.3g}) {result_unit}"
            f"（k={coverage_factor:g}）"
            if result_unit else f"{nominal:.8g} ± {expanded:.3g}（k={coverage_factor:g}）"
        ),
        "formula": (
            "y = a0 + Σa_i x_i；"
            "J=[a1…an]；u_c² = J Σ Jᵀ；U=k u_c"
        ),
        "unit": result_unit,
        "warnings": warnings,
        "limitations": (
            "采用一阶线性近似；当前仅支持用户给定的线性函数灵敏度。"
            "协方差矩阵必须由可核验的误差来源与相关性假设得到。"
        ),
    }


@dataclass(frozen=True)
class MethodSpec:
    id: str
    name: str
    category: str
    description: str
    use_cases: tuple[str, ...]
    input_requirements: tuple[str, ...]
    parameters_schema: dict[str, Any]
    defaults: dict[str, Any]
    formula: str
    formula_variables: dict[str, str]
    libraries: tuple[str, ...]
    output_fields: tuple[str, ...]
    unit_rules: tuple[str, ...]
    limitations: str
    version: str
    execute: Callable[[Any, dict[str, Any], dict[str, str]], dict[str, Any]]
    test_cases: tuple[str, ...]

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "use_cases": list(self.use_cases),
            "input_requirements": list(self.input_requirements),
            "parameters_schema": self.parameters_schema,
            "defaults": self.defaults,
            "formula": self.formula,
            "formula_variables": self.formula_variables,
            "libraries": list(self.libraries),
            "output_fields": list(self.output_fields),
            "unit_rules": list(self.unit_rules),
            "limitations": self.limitations,
            "version": self.version,
            "test_cases": list(self.test_cases),
        }


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _column(description: str) -> dict[str, Any]:
    return {"type": "column", "description": description}


def _columns(description: str) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {"type": "column"},
        "description": description,
    }


METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        "descriptive_statistics",
        "描述统计与分布摘要",
        "基础统计",
        "计算均值、中位数、众数、方差、标准差、标准误、极值、四分位数和频数。",
        ("数据画像", "重复测量汇总", "构建论文描述统计表"),
        ("一个或多个数值列；分类列可生成频数",),
        _schema({"columns": _columns("参与统计的列")}, ["columns"]),
        {"columns": []},
        "s=sqrt(Σ(x-x̄)²/(n-1)); SE=s/sqrt(n)",
        {"x̄": "样本均值", "s": "样本标准差", "n": "有效观测数"},
        ("numpy", "pandas"),
        ("columns", "definitions"),
        ("通用统计不强制单位；结果继承列单位",),
        "众数可能不唯一；变异系数在均值接近 0 时没有稳定解释。",
        "1.0.0",
        descriptive_statistics,
        ("normal sample mean", "empty column", "categorical frequencies"),
    ),
    MethodSpec(
        "correlation_analysis",
        "相关性与显著性检验",
        "相关性",
        "计算 Pearson 或 Spearman 相关矩阵、成对系数和显著性 p 值。",
        ("变量关系探索", "数学建模数据探索", "筛选潜在预测变量"),
        ("至少两个数值列；成对完整观测",),
        _schema(
            {
                "columns": _columns("参与相关分析的数值列，至少两列"),
                "method": {"type": "string", "enum": ["pearson", "spearman"]},
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["columns"],
        ),
        {"columns": [], "method": "pearson", "alpha": 0.05},
        "r=Σ(x-x̄)(y-ȳ)/sqrt(Σ(x-x̄)²Σ(y-ȳ)²)",
        {"r": "Pearson 相关系数", "x̄/ȳ": "各自均值"},
        ("numpy", "pandas", "scipy"),
        ("matrix", "pairs", "causality_warning"),
        ("无单位列可参与；不改变单位",),
        "相关关系不等于因果关系；未校正多重比较。",
        "1.0.0",
        correlation_analysis,
        ("perfect positive correlation", "spearman monotonic", "missing pair alignment"),
    ),
    MethodSpec(
        "linear_regression",
        "一元/多元线性回归",
        "拟合与回归",
        "使用 Ordinary Least Squares 估计线性模型，返回系数、标准误、置信区间、R²、调整 R²和残差。",
        ("物理线性关系", "数学建模预测", "多变量解释"),
        ("至少一个数值自变量和一个数值因变量；完整观测数大于参数数",),
        _schema(
            {
                "x_columns": _columns("一个或多个自变量列"),
                "y_column": _column("因变量列"),
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["x_columns", "y_column"],
        ),
        {"x_columns": [], "y_column": "", "alpha": 0.05},
        "y=β0+β1x1+…+βpxp+ε",
        {"β": "模型参数", "ε": "误差项"},
        ("numpy", "pandas", "statsmodels", "scipy"),
        ("coefficients", "r_squared", "adjusted_r_squared", "predictions", "warnings"),
        ("系数单位需按模型公式推导；不通过前台字符串替换",),
        "OLS 不等于因果识别；外推预测风险随离原数据范围增加。",
        "1.0.0",
        linear_regression,
        ("known slope/intercept", "multiple regression", "singular design rejected"),
    ),
    MethodSpec(
        "polynomial_fit",
        "多项式拟合",
        "拟合与回归",
        "对单自变量使用指定次数的多项式最小二乘拟合，并给出残差诊断。",
        ("非线性趋势", "曲线拟合", "建模参数估计"),
        ("一个数值自变量和一个数值因变量；次数小于有效样本量",),
        _schema(
            {
                "x_columns": _columns("只需一个自变量列"),
                "y_column": _column("因变量列"),
                "degree": {"type": "integer", "minimum": 2, "maximum": 10},
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["x_columns", "y_column", "degree"],
        ),
        {"x_columns": [], "y_column": "", "degree": 2, "alpha": 0.05},
        "y=β0+β1x+…+βdx^d+ε",
        {"d": "多项式次数"},
        ("numpy", "pandas", "statsmodels", "scipy"),
        ("coefficients", "degree", "r_squared", "residual_summary", "warnings"),
        ("结果继承自变量/因变量单位",),
        "高次多项式容易过拟合，样本外表现可能很差。",
        "1.0.0",
        polynomial_fit,
        ("quadratic exact recovery", "degree boundary", "singular design"),
    ),
    MethodSpec(
        "nonlinear_fit",
        "指数/对数/幂函数拟合",
        "拟合与回归",
        "使用 SciPy 非线性最小二乘估计用户明确选择的模型形式。",
        ("指数衰减", "对数响应", "幂律关系"),
        ("一个数值自变量和一个数值因变量；模型定义域满足",),
        _schema(
            {
                "x_column": _column("自变量列"),
                "y_column": _column("因变量列"),
                "form": {
                    "type": "string",
                    "enum": ["exponential", "logarithmic", "power"],
                },
                "parameter_bounds": {
                    "type": "object",
                    "additionalProperties": {
                        "type": "array",
                        "items": {"type": "number"},
                    },
                },
                "compare_models": {"type": "boolean"},
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["x_column", "y_column", "form"],
        ),
        {
            "x_column": "", "y_column": "", "form": "exponential",
            "compare_models": False, "alpha": 0.05,
        },
        "由所选 form 决定",
        {"form": "指数、对数或幂函数形式"},
        ("numpy", "scipy"),
        ("parameters", "equation", "r_squared", "points", "warnings"),
        ("转换后的参数单位可能不是原始单位",),
        "非线性优化可能有多个局部解；当前只用于已注册模型。",
        "1.1.0",
        nonlinear_fit,
        ("exponential recovery", "log domain rejected", "power positive domain"),
    ),
    MethodSpec(
        "interpolation",
        "线性/多项式/样条插值",
        "插值",
        "在原始数据范围内估计目标自变量对应的因变量；外推必须显式确认。",
        ("补齐观测点", "曲线读数", "建模连续关系"),
        ("至少两个不同自变量点；目标值数组",),
        _schema(
            {
                "x_column": _column("插值自变量列"),
                "y_column": _column("插值因变量列"),
                "targets": {"type": "array", "items": {"type": "number"}},
                "kind": {"type": "string", "enum": ["linear", "polynomial", "spline"]},
                "degree": {"type": "integer", "minimum": 1, "maximum": 10},
                "allow_extrapolation": {"type": "boolean"},
            },
            ["x_column", "y_column", "targets", "kind"],
        ),
        {"kind": "linear", "targets": [], "allow_extrapolation": False},
        "由所选插值方法决定",
        {"target": "目标自变量"},
        ("numpy", "scipy"),
        ("targets", "warning", "units"),
        ("目标单位必须与自变量单位一致",),
        "插值只表达所选数学曲线，不补充真实观测证据。",
        "1.0.0",
        interpolation,
        ("linear midpoint", "extrapolation rejected", "duplicate x rejected"),
    ),
    MethodSpec(
        "uncertainty_analysis",
        "A/B 类合成不确定度",
        "不确定度",
        "计算重复测量 A 类、仪器信息 B 类、合成、扩展和相对不确定度。",
        ("大学物理实验", "仪器测量", "误差来源报告"),
        ("重复测量数值列；测量列单位；B 类所需仪器误差和分布假设",),
        _schema(
            {
                "value_column": _column("重复测量列"),
                "instrument_error": {"type": "number", "minimum": 0},
                "error_unit": {"type": "unit"},
                "distribution": {
                    "type": "string",
                    "enum": ["rectangular", "normal"],
                },
                "coverage_factor": {"type": "number", "minimum": 0.1, "maximum": 10},
                "ab_correlation": {"type": "number", "minimum": -1, "maximum": 1},
                "additional_sources": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "standard_uncertainty": {"type": "number"},
                            "unit": {"type": "string"},
                        },
                    },
                },
            },
            ["value_column", "instrument_error", "distribution"],
        ),
        {
            "instrument_error": 0,
            "distribution": "rectangular",
            "coverage_factor": 2,
            "ab_correlation": 0,
        },
        "u_A=s/sqrt(n); u_B=Δ/sqrt(3); u_c=sqrt(u_A²+u_B²); U=k u_c",
        {"s": "样本标准差", "Δ": "仪器误差半宽/证书信息", "k": "包含因子"},
        ("numpy", "scipy", "uncertainties", "pint"),
        ("type_a", "type_b", "combined", "expanded", "relative", "measurement_result"),
        ("测量列、仪器误差与附加来源必须量纲兼容",),
        "未提供校正/偏差依据时不做偏差修正；相关来源假设必须由用户确认。",
        "1.0.0",
        uncertainty_analysis,
        ("rectangular type B", "normal type B", "correlated A/B", "unit mismatch rejected"),
    ),
    MethodSpec(
        "t_test",
        "单样本/独立/配对 t 检验",
        "统计检验",
        "执行基础 t 检验，并检查方差与正态性提示。",
        ("组间均值比较", "配对前后比较", "单样本假设检验"),
        ("按检验类型提供单列、两个配对列或数值列加分组列",),
        _schema(
            {
                "test_type": {
                    "type": "string",
                    "enum": ["one_sample", "independent", "paired"],
                },
                "value_column": _column("单样本/独立样本数值列"),
                "population_mean": {"type": "number"},
                "group_column": _column("独立样本分组列"),
                "groups": {"type": "array", "items": {"type": "string"}},
                "value_columns": _columns("配对检验的两个列"),
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["test_type"],
        ),
        {"test_type": "one_sample", "alpha": 0.05, "population_mean": 0},
        "t=(估计值-假设值)/标准误",
        {"t": "检验统计量"},
        ("numpy", "pandas", "scipy"),
        ("statistic", "p_value", "effect_size", "warnings"),
        ("两组数值列量纲应一致",),
        "显著性不等于实际重要性；未实现复杂多重比较。",
        "1.0.0",
        t_test,
        ("paired known difference", "welch independent", "one-sample"),
    ),
    MethodSpec(
        "one_way_anova",
        "单因素方差分析",
        "统计检验",
        "比较两个或多个独立组的均值并检查方差齐性。",
        ("多组实验比较", "处理因素分析"),
        ("一个数值列、一个分类分组列",),
        _schema(
            {
                "value_column": _column("数值列"),
                "group_column": _column("分组列"),
                "groups": {"type": "array", "items": {"type": "string"}},
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
                "posthoc": {
                    "type": "string",
                    "enum": ["none", "tukey", "bonferroni", "holm"],
                },
                "correction": {
                    "type": "string",
                    "enum": ["holm", "bonferroni"],
                },
            },
            ["value_column", "group_column"],
        ),
        {
            "groups": [], "alpha": 0.05, "posthoc": "none",
            "correction": "holm",
        },
        "F=MS_between/MS_within",
        {"MS": "均方"},
        ("numpy", "pandas", "scipy"),
        (
            "statistic", "p_value", "groups", "levene_p_value",
            "posthoc", "warnings",
        ),
        ("各组测量值需使用同一单位",),
        "事后比较必须显式选择；Tukey、Holm/Bonferroni 只适用于对应设计。",
        "1.1.0",
        one_way_anova,
        ("three groups", "variance warning", "tukey", "holm"),
    ),
    MethodSpec(
        "nonparametric_test",
        "非参数组间与配对检验",
        "统计检验",
        "在参数检验前提不满足时执行 Mann-Whitney U、Wilcoxon 符号秩或 Kruskal-Wallis 检验。",
        ("非正态小样本", "等级数据", "稳健性对照"),
        ("根据检验类型提供两组数值、配对列或多组数据",),
        _schema(
            {
                "test_type": {
                    "type": "string",
                    "enum": ["mann_whitney", "wilcoxon", "kruskal"],
                },
                "value_column": _column("独立组或非参数 ANOVA 的数值列"),
                "group_column": _column("分组列"),
                "groups": {"type": "array", "items": {"type": "string"}},
                "value_columns": _columns("Wilcoxon 配对列"),
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["test_type"],
        ),
        {"test_type": "mann_whitney", "alpha": 0.05, "groups": []},
        "基于秩次的 U/W/H 检验统计量",
        {"U/W/H": "秩检验统计量"},
        ("numpy", "pandas", "scipy"),
        ("statistic", "p_value", "design", "warnings"),
        ("检验组内数据单位应一致",),
        "非参数检验同样依赖独立观测和研究设计；不能替代因果解释。",
        "1.0.0",
        nonparametric_test,
        ("mann whitney", "wilcoxon paired", "kruskal wallis"),
    ),
    MethodSpec(
        "normality_test",
        "Shapiro-Wilk 正态性检验",
        "统计检验",
        "对至多 5000 个有效值的数值列进行正态性检验。",
        ("检验 t/ANOVA 前提", "分布诊断"),
        ("一个或多个数值列，每列 3 到 5000 个有效值",),
        _schema(
            {
                "columns": _columns("参与检验的列"),
                "alpha": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
            },
            ["columns"],
        ),
        {"alpha": 0.05},
        "Shapiro-Wilk W 和对应 p 值",
        {"W": "正态性检验统计量"},
        ("scipy",),
        ("columns", "alpha", "limitations"),
        ("不要求单位",),
        "大样本下细小偏离也可能显著；未拒绝不等于证明正态。",
        "1.0.0",
        normality_test,
        ("normal sample not rejected", "constant rejected", "large sample limited"),
    ),
    MethodSpec(
        "standard_curve",
        "化学标准曲线与浓度反算",
        "化学实验",
        "拟合浓度-响应标准曲线，计算 R²、残差、基础 LOD/LOQ 和待测样本浓度。",
        ("分光光度法", "线性校准", "化学定量分析"),
        ("浓度列、响应列、至少 3 个校准点、待测响应值",),
        _schema(
            {
                "concentration_column": _column("标准品浓度列"),
                "response_column": _column("仪器响应列"),
                "sample_responses": {"type": "array", "items": {"type": "number"}},
                "sample_names": {"type": "array", "items": {"type": "string"}},
                "blank_response": {"type": "number"},
            },
            ["concentration_column", "response_column", "sample_responses"],
        ),
        {"sample_responses": [], "sample_names": []},
        "response=slope*concentration+intercept",
        {"slope": "校准灵敏度", "intercept": "标准曲线截距"},
        ("numpy", "pandas", "statsmodels"),
        ("slope", "intercept", "r_squared", "samples", "lod", "residuals"),
        ("浓度与响应单位独立记录；反算结果继承浓度单位",),
        "必须检查校准范围；基础 LOD/LOQ 不替代完整方法学验证。",
        "1.0.0",
        standard_curve,
        ("known calibration curve", "sample inverse", "range warning", "blank subtraction"),
    ),
    MethodSpec(
        "linear_prediction",
        "线性目标函数预测与约束检查",
        "数学建模",
        "在用户给定系数时计算线性目标值，并检查上下界约束。",
        ("参数估计后的预测", "目标函数计算", "基础约束验证"),
        ("自变量列与对应系数；可选目标上下界",),
        _schema(
            {
                "coefficients": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                },
                "intercept": {"type": "number"},
                "minimum": {"type": "number"},
                "maximum": {"type": "number"},
            },
            ["coefficients"],
        ),
        {"coefficients": {}, "intercept": 0},
        "target=intercept+Σ(coefficient_i*x_i)",
        {"coefficient": "用户给定系数"},
        ("numpy", "pandas"),
        ("predictions", "objective_summary"),
        ("系数单位由用户给定的模型公式决定",),
        "不执行任意表达式，也不替代优化求解器。",
        "1.0.0",
        linear_prediction,
        ("known objective", "bound violated", "missing column rejected"),
    ),
    MethodSpec(
        "uncertainty_propagation",
        "不确定度线性传播",
        "不确定度",
        "对用户确认的线性模型，根据自变量标准不确定度和相关系数计算合成与扩展不确定度。",
        ("间接测量量不确定度", "乘积/线性组合传播", "误差来源报告"),
        ("自变量列、系数、各自标准不确定度与相关性假设",),
        _schema(
            {
                "coefficients": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                },
                "standard_uncertainties": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                },
                "covariance_matrix": {
                    "type": "array",
                    "items": {
                        "type": "array",
                        "items": {"type": "number"},
                    },
                },
                "correlation_matrix": {
                    "type": "array",
                    "items": {
                        "type": "array",
                        "items": {"type": "number"},
                    },
                },
                "intercept": {"type": "number"},
                "correlation": {"type": "number", "minimum": -1, "maximum": 1},
                "coverage_factor": {"type": "number", "minimum": 0.1, "maximum": 10},
            },
            ["coefficients"],
        ),
        {"intercept": 0, "correlation": 0, "coverage_factor": 2},
        "u_c²=JΣJᵀ；Σ可为完整协方差矩阵",
        {"a": "灵敏度系数", "u": "标准不确定度", "ρ": "相关系数"},
        ("numpy", "uncertainties", "pint"),
        ("nominal_value", "combined", "expanded", "measurement_result"),
        ("参与传播的间接测量量需量纲兼容",),
        "当前只支持用户确认的线性传播；不自动猜测相关性或非线性灵敏度。",
        "1.1.0",
        uncertainty_propagation,
        (
            "independent propagation", "positive correlation",
            "negative correlation", "full covariance", "non-PSD rejection",
        ),
    ),
    MethodSpec(
        "linear_programming",
        "基础线性规划",
        "数学建模",
        "使用 HiGHS 求解连续变量线性目标、线性不等式、线性等式和变量边界。",
        ("资源分配", "生产计划", "约束优化基础"),
        ("目标系数、变量边界和可选线性约束；至少可作为统一优化接口入口",),
        _schema(
            {
                "objective_coefficients": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                },
                "sense": {"type": "string", "enum": ["min", "max"]},
                "linear_inequalities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "coefficients": {
                                "type": "object",
                                "additionalProperties": {"type": "number"},
                            },
                            "lower": {"type": "number"},
                            "upper": {"type": "number"},
                        },
                    },
                },
                "linear_equalities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "coefficients": {
                                "type": "object",
                                "additionalProperties": {"type": "number"},
                            },
                            "value": {"type": "number"},
                        },
                    },
                },
                "bounds": {
                    "type": "object",
                    "additionalProperties": {
                        "type": "array",
                        "items": {"type": ["number", "null"]},
                    },
                },
            },
            ["objective_coefficients", "sense"],
        ),
        {"sense": "min", "linear_inequalities": [], "linear_equalities": []},
        "min或max cᵀx；A_ub x≤b_ub；A_eq x=b_eq",
        {"c": "目标函数系数", "A": "线性约束矩阵"},
        ("numpy", "scipy"),
        ("status", "solution", "objective_value", "infeasible", "unbounded"),
        ("变量单位由目标函数与约束公式共同决定",),
        "只支持连续变量线性规划；不能用于整数或混合整数规划。",
        "1.0.0",
        linear_programming,
        ("optimal", "infeasible", "unbounded", "maximize"),
    ),
)

METHOD_REGISTRY = {spec.id: spec for spec in METHODS}


def list_methods() -> list[dict[str, Any]]:
    return [spec.public() for spec in METHODS]


def get_method(method_id: str) -> MethodSpec:
    spec = METHOD_REGISTRY.get(str(method_id))
    if spec is None:
        raise ValueError(f"未注册的科学计算方法：{method_id}")
    return spec


def _validate_schema(spec: MethodSpec, params: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    schema = spec.parameters_schema
    properties = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in params:
            errors.append(f"缺少参数：{key}")
    for key, value in params.items():
        definition = properties.get(key)
        if definition is None:
            errors.append(f"未注册参数：{key}")
            continue
        expected = definition.get("type")
        if expected == "string" and not isinstance(value, str):
            errors.append(f"{key} 必须是字符串")
        elif expected == "number":
            try:
                float(value)
            except (TypeError, ValueError):
                errors.append(f"{key} 必须是数值")
        elif expected == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                errors.append(f"{key} 必须是整数")
        elif expected == "array" and not isinstance(value, list):
            errors.append(f"{key} 必须是数组")
        elif expected == "object" and not isinstance(value, dict):
            errors.append(f"{key} 必须是对象")
        elif expected == "boolean" and not isinstance(value, bool):
            errors.append(f"{key} 必须是布尔值")
        if "minimum" in definition and isinstance(value, (int, float)):
            if value < definition["minimum"]:
                errors.append(f"{key} 小于允许最小值 {definition['minimum']}")
        if "maximum" in definition and isinstance(value, (int, float)):
            if value > definition["maximum"]:
                errors.append(f"{key} 大于允许最大值 {definition['maximum']}")
        if definition.get("enum") and value not in definition["enum"]:
            errors.append(f"{key} 不在允许选项中")
    return errors


def validate_method(
    method_id: str,
    frame: Any,
    params: dict[str, Any] | None,
    units: dict[str, str] | None = None,
) -> dict[str, Any]:
    spec = get_method(method_id)
    supplied = {**spec.defaults, **(params or {})}
    errors = _validate_schema(spec, supplied)
    warnings: list[str] = []
    required_columns: list[str] = []
    properties = spec.parameters_schema.get("properties", {})
    for key, definition in properties.items():
        value = supplied.get(key)
        if definition.get("type") == "column" and value:
            if str(value) not in frame.columns:
                errors.append(f"列不存在：{value}")
            else:
                required_columns.append(str(value))
        elif (
            definition.get("type") == "array"
            and definition.get("items", {}).get("type") == "column"
            and isinstance(value, list)
        ):
            for column in value:
                if str(column) not in frame.columns:
                    errors.append(f"列不存在：{column}")
                else:
                    required_columns.append(str(column))
        elif definition.get("type") == "object" and isinstance(value, dict):
            for key_name in value:
                if str(key_name) not in frame.columns:
                    errors.append(f"列不存在：{key_name}")
                else:
                    required_columns.append(str(key_name))
    for value in supplied.values():
        if isinstance(value, str) and value in frame.columns:
            required_columns.append(value)
        elif isinstance(value, list):
            required_columns.extend(
                item for item in value if isinstance(item, str) and item in frame.columns
            )
        elif isinstance(value, dict):
            required_columns.extend(
                key for key in value if isinstance(key, str) and key in frame.columns
            )
    if method_id == "descriptive_statistics" and not supplied.get("columns"):
        supplied["columns"] = list(frame.columns)
        required_columns = list(frame.columns)
    if method_id == "correlation_analysis" and len(supplied.get("columns") or []) < 2:
        import pandas as pd

        supplied["columns"] = [
            str(column)
            for column in frame.columns
            if pd.to_numeric(frame[column], errors="coerce").notna().sum() >= 2
        ][:30]
        required_columns = list(supplied["columns"])
    if len(frame.index) < 3 and method_id not in {
        "linear_programming",
        "linear_prediction",
    }:
        errors.append("数据集少于 3 行，无法执行大多数建模方法")
    observation_unit = unit_from_map(units, str(supplied.get("value_column") or ""))
    if method_id == "uncertainty_analysis":
        if not observation_unit:
            errors.append("不确定度分析要求为测量列设置单位")
        if not supplied.get("instrument_error"):
            warnings.append("未填写仪器误差，B 类不确定度将为 0")
        if int(len(frame.index)) < 5:
            warnings.append("重复次数少于 5，A 类不确定度可能不稳定")
    if method_id == "standard_curve":
        if not supplied.get("sample_responses"):
            errors.append("至少输入一个待测样本响应值")
        if not (
            unit_from_map(units, str(supplied.get("concentration_column") or ""))
            and unit_from_map(units, str(supplied.get("response_column") or ""))
        ):
            warnings.append("标准曲线建议为浓度列和响应列声明单位")
    if method_id == "interpolation" and not supplied.get("targets"):
        errors.append("至少提供一个插值目标")
    if method_id == "linear_regression":
        x_columns = supplied.get("x_columns") or []
        y_column = supplied.get("y_column")
        if not x_columns:
            errors.append("至少选择一个自变量")
        if y_column and y_column in x_columns:
            errors.append("因变量不能同时作为自变量")
    if method_id == "polynomial_fit" and len(supplied.get("x_columns") or []) != 1:
        errors.append("多项式拟合需要一个自变量列")
    if method_id == "t_test":
        test_type = supplied.get("test_type")
        if test_type == "one_sample" and not supplied.get("value_column"):
            errors.append("单样本 t 检验需要数值列")
        elif test_type == "independent" and not (
            supplied.get("value_column") and supplied.get("group_column")
        ):
            errors.append("独立样本 t 检验需要数值列和分组列")
        elif test_type == "paired" and len(supplied.get("value_columns") or []) != 2:
            errors.append("配对 t 检验需要两个配对列")
    return {
        "valid": not errors,
        "method_id": method_id,
        "method_version": spec.version,
        "parameters": supplied,
        "errors": list(dict.fromkeys(errors)),
        "warnings": list(dict.fromkeys(warnings)),
        "required_columns": list(dict.fromkeys(required_columns)),
        "method": spec.public(),
    }


def run_method(
    method_id: str,
    frame: Any,
    params: dict[str, Any] | None,
    units: dict[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    spec = get_method(method_id)
    validation = validate_method(method_id, frame, params, units)
    if not validation["valid"]:
        raise ValueError("；".join(validation["errors"]))
    supplied = validation["parameters"]
    result = spec.execute(frame, supplied, units or {})
    result = {
        **result,
        "method": {
            "id": spec.id,
            "name": spec.name,
            "version": spec.version,
            "formula": spec.formula,
            "formula_variables": spec.formula_variables,
            "limitations": spec.limitations,
        },
        "run_parameters": supplied,
        "units": {
            **(units or {}),
            **{
                key: value
                for key, value in result.get("units", {}).items()
                if value
            },
        },
        "dependencies": _dependency_versions(),
        "validation_warnings": validation["warnings"],
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(timespec="seconds"),
    }
    return result, validation
