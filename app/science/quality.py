from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.science.units import validate_unit_map


def json_number(value: Any, digits: int = 8) -> float | int | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if number.is_integer() and abs(number) < 1e15:
        return int(number)
    return round(number, digits)


def _column_kind(series: Any) -> tuple[str, float]:
    non_null = series.dropna()
    if len(non_null) == 0:
        return "empty", 0.0
    numeric = non_null.map(_to_number)
    numeric_ratio = float(numeric.notna().sum()) / len(non_null)
    if numeric_ratio >= 0.9:
        return "numeric", numeric_ratio
    lowered = set(non_null.astype(str).str.strip().str.lower().head(1000))
    bool_like = {"true", "false", "yes", "no", "是", "否", "0", "1"}
    if lowered and lowered.issubset(bool_like) and len(lowered) <= 2:
        return "boolean", numeric_ratio
    if len(non_null) >= 2:
        parsed = series.map(_to_datetime)
        datetime_ratio = float(parsed.notna().sum()) / len(non_null)
        if datetime_ratio >= 0.9:
            return "datetime", datetime_ratio
    unique_ratio = float(non_null.nunique()) / len(non_null)
    if unique_ratio <= 0.2 or non_null.nunique() <= 20:
        return "categorical", numeric_ratio
    return "text", numeric_ratio


def _to_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _to_datetime(value: Any) -> Any:
    import pandas as pd

    try:
        parsed = pd.to_datetime(value, errors="coerce")
    except Exception:  # noqa: BLE001
        return None
    return None if pd.isna(parsed) else parsed


def _outlier_examples(rows: list[int], values: list[Any]) -> list[dict[str, Any]]:
    return [
        {"row": int(index + 1), "value": json_number(values[index])}
        for index in rows[:8]
    ]


def quality_report(frame: Any, units: dict[str, str] | None = None) -> dict[str, Any]:
    import numpy as np
    import pandas as pd

    row_count = int(len(frame.index))
    columns: list[dict[str, Any]] = []
    numeric_frame = pd.DataFrame(index=frame.index)
    issues: list[dict[str, Any]] = []
    missing_total = 0
    duplicate_count = int(frame.duplicated().sum())

    for name in frame.columns:
        series = frame[name]
        missing = int(series.isna().sum()) + int(
            series.astype(str).str.strip().eq("").sum()
        )
        missing_total += missing
        kind, numeric_ratio = _column_kind(series)
        non_null = series.dropna()
        invalid_numeric = 0
        if kind == "numeric":
            invalid_numeric = int(
                sum(
                    _to_number(value) is None
                    for value in non_null
                    if str(value).strip() != ""
                )
            )
        constant = bool(non_null.nunique() <= 1)
        column: dict[str, Any] = {
            "name": str(name),
            "kind": kind,
            "missing": missing,
            "missing_rate": round(missing / row_count, 6) if row_count else 0,
            "unique": int(non_null.nunique()),
            "constant": constant,
            "numeric_ratio": round(numeric_ratio, 4),
            "invalid_numeric": invalid_numeric,
            "unit": (units or {}).get(str(name), ""),
        }
        if missing:
            issues.append(
                {
                    "severity": "warning",
                    "column": str(name),
                    "type": "missing_values",
                    "message": f"{missing} 个缺失单元格",
                }
            )
        if constant and row_count > 1:
            issues.append(
                {
                    "severity": "notice",
                    "column": str(name),
                    "type": "constant_column",
                    "message": "该列所有非空值相同，通常不能用于回归或相关分析",
                }
            )
        if invalid_numeric:
            issues.append(
                {
                    "severity": "warning",
                    "column": str(name),
                    "type": "mixed_numeric_values",
                    "message": f"数值列中有 {invalid_numeric} 个非数值文本",
                }
            )
        if kind == "numeric":
            numeric = series.map(_to_number)
            clean = numeric.dropna()
            numeric_frame[str(name)] = numeric
            if len(clean):
                q1 = float(clean.quantile(0.25))
                q3 = float(clean.quantile(0.75))
                iqr = q3 - q1
                lower = q1 - 1.5 * iqr
                upper = q3 + 1.5 * iqr
                iqr_indices = clean[(clean < lower) | (clean > upper)].index.tolist()
                positions = [frame.index.get_loc(index) for index in iqr_indices]
                std = float(clean.std(ddof=1)) if len(clean) > 1 else 0.0
                mean = float(clean.mean())
                z_indices = []
                if std > 0:
                    z_indices = clean[(clean - mean).abs() > 3 * std].index.tolist()
                z_positions = [frame.index.get_loc(index) for index in z_indices]
                column["summary"] = {
                    "count": int(len(clean)),
                    "mean": json_number(mean),
                    "median": json_number(clean.median()),
                    "std": json_number(std),
                    "standard_error": json_number(std / math.sqrt(len(clean)))
                    if len(clean) else None,
                    "min": json_number(clean.min()),
                    "max": json_number(clean.max()),
                    "range": json_number(clean.max() - clean.min()),
                    "q1": json_number(q1),
                    "q3": json_number(q3),
                    "iqr": json_number(iqr),
                    "coefficient_of_variation": json_number(std / abs(mean))
                    if mean != 0 else None,
                    "mode": [
                        json_number(value)
                        for value in clean.mode().head(5).tolist()
                    ],
                }
                column["outliers"] = {
                    "iqr_count": len(iqr_indices),
                    "iqr_limits": [json_number(lower), json_number(upper)],
                    "iqr_examples": _outlier_examples(positions, clean.tolist()),
                    "zscore_count": len(z_indices),
                    "zscore_examples": _outlier_examples(z_positions, clean.tolist()),
                    "automatic_removal": False,
                }
                if iqr_indices:
                    issues.append(
                        {
                            "severity": "notice",
                            "column": str(name),
                            "type": "possible_outliers",
                            "message": (
                                f"IQR 法识别到 {len(iqr_indices)} 个候选异常值，"
                                "系统未自动删除"
                            ),
                        }
                    )
        elif kind == "categorical":
            column["frequencies"] = [
                {"value": str(index), "count": int(value)}
                for index, value in non_null.astype(str).value_counts().head(20).items()
            ]
        elif kind == "datetime":
            datetimes = series.map(_to_datetime).dropna().sort_values()
            if len(datetimes) >= 3:
                gaps = datetimes.diff().dropna()
                median_gap = gaps.median()
                if pd.notna(median_gap) and median_gap.total_seconds() > 0:
                    abnormal = gaps[gaps > median_gap * 5]
                    column["time_summary"] = {
                        "start": datetimes.iloc[0].isoformat(),
                        "end": datetimes.iloc[-1].isoformat(),
                        "median_gap_seconds": json_number(
                            median_gap.total_seconds()
                        ),
                        "abnormal_gap_count": int(len(abnormal)),
                        "duplicate_timestamp_count": int(datetimes.duplicated().sum()),
                    }
                    if len(abnormal) or datetimes.duplicated().any():
                        issues.append(
                            {
                                "severity": "notice",
                                "column": str(name),
                                "type": "time_anomaly",
                                "message": (
                                    f"发现 {len(abnormal)} 个异常时间间隔、"
                                    f"{int(datetimes.duplicated().sum())} 个重复时间戳"
                                ),
                            }
                        )
        columns.append(column)

    if duplicate_count:
        issues.append(
            {
                "severity": "warning",
                "column": "",
                "type": "duplicate_rows",
                "message": f"发现 {duplicate_count} 行完全重复数据，系统未自动删除",
            }
        )

    correlations: list[dict[str, Any]] = []
    matrix: dict[str, dict[str, float | None]] = {}
    numeric_names = list(numeric_frame.columns)
    if len(numeric_names) >= 2:
        selected = numeric_names[:30]
        pearson = numeric_frame[selected].corr(method="pearson")
        matrix = {
            row: {
                column: json_number(pearson.loc[row, column], 6)
                for column in selected
            }
            for row in selected
        }
        for left_index, left in enumerate(selected):
            for right in selected[left_index + 1:]:
                value = pearson.loc[left, right]
                if pd.isna(value):
                    continue
                correlations.append(
                    {
                        "x": left,
                        "y": right,
                        "pearson": json_number(value, 6),
                        "pairwise_rows": int(
                            numeric_frame[[left, right]].dropna().shape[0]
                        ),
                    }
                )
        correlations.sort(
            key=lambda item: abs(float(item["pearson"] or 0)), reverse=True
        )
    unit_result = validate_unit_map(units, frame.columns)
    for unit_issue in unit_result["issues"]:
        issues.append(
            {
                "severity": "warning",
                "column": unit_issue["column"],
                "type": "unit_invalid",
                "message": unit_issue["issue"],
            }
        )
    if any(
        column["kind"] == "numeric" and not column["unit"]
        for column in columns
    ):
        issues.append(
            {
                "severity": "notice",
                "column": "",
                "type": "units_missing",
                "message": "部分数值列尚未设置单位；通用统计可执行，物理公式与单位换算会要求补充",
            }
        )
    return {
        "row_count": row_count,
        "column_count": int(len(frame.columns)),
        "missing_cells": missing_total,
        "missing_locations": [
            {
                "row": int(index + 1),
                "column": str(column),
            }
            for index, column in (
                (row_index, column)
                for row_index in range(min(row_count, 5000))
                for column in frame.columns
                if pd.isna(frame.iloc[row_index][column])
                or str(frame.iloc[row_index][column]).strip() == ""
            )
        ][:50],
        "duplicate_rows": duplicate_count,
        "columns": columns,
        "correlations": correlations[:30],
        "correlation_matrix": matrix,
        "units": unit_result["units"],
        "issues": issues,
        "outlier_policy": "仅识别并解释；必须由用户明确选择预处理操作后才会删除",
    }


@dataclass(frozen=True)
class PreprocessResult:
    frame: Any
    applied: list[dict[str, Any]]
    diff: dict[str, Any]
    units: dict[str, str]


def _columns_from(frame: Any, operation: dict[str, Any]) -> list[str]:
    raw = operation.get("columns") or []
    if isinstance(raw, str):
        raw = [raw]
    columns = [str(value) for value in raw if str(value)]
    if not columns:
        raise ValueError(f"操作 {operation.get('type')} 必须指定列")
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"列不存在：{', '.join(missing)}")
    return columns


def preprocess_frame(
    frame: Any,
    operations: list[dict[str, Any]],
    *,
    units: dict[str, str] | None = None,
) -> PreprocessResult:
    import pandas as pd

    if not operations:
        raise ValueError("至少需要一个预处理操作")
    if len(operations) > 30:
        raise ValueError("单次最多执行 30 个预处理操作")
    result = frame.copy(deep=True)
    original = frame.copy(deep=True)
    current_units = dict(units or {})
    applied: list[dict[str, Any]] = []
    before_rows = len(result.index)
    before_columns = list(result.columns)

    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError("预处理操作格式错误")
        kind = str(operation.get("type") or "")
        rows_before = len(result.index)
        cells_before = int(result.isna().sum().sum())
        detail: dict[str, Any] = {"type": kind, "parameters": operation}
        if kind == "drop_missing":
            columns = operation.get("columns") or []
            columns = [str(value) for value in columns if str(value) in result.columns]
            how = "all" if operation.get("how") == "all" else "any"
            subset = columns or None
            result = result.dropna(axis=0, how=how, subset=subset)
        elif kind == "fill_missing":
            strategy = str(operation.get("strategy") or "")
            columns = _columns_from(result, operation)
            if strategy == "mean":
                for column in columns:
                    numeric = pd.to_numeric(result[column], errors="coerce")
                    if numeric.notna().sum() == 0:
                        raise ValueError(f"{column} 没有可用于均值填充的数值")
                    result[column] = result[column].fillna(numeric.mean())
            elif strategy == "median":
                for column in columns:
                    numeric = pd.to_numeric(result[column], errors="coerce")
                    if numeric.notna().sum() == 0:
                        raise ValueError(f"{column} 没有可用于中位数填充的数值")
                    result[column] = result[column].fillna(numeric.median())
            elif strategy == "value":
                if "value" not in operation:
                    raise ValueError("指定值填充必须提供 value")
                result[columns] = result[columns].fillna(operation["value"])
            else:
                raise ValueError("缺失值填充方式必须为 mean、median 或 value")
            detail["strategy"] = strategy
        elif kind == "drop_duplicates":
            columns = operation.get("columns") or []
            columns = [str(value) for value in columns if str(value) in result.columns]
            result = result.drop_duplicates(subset=columns or None, keep="first")
        elif kind in {"flag_iqr", "remove_iqr", "flag_zscore", "remove_zscore"}:
            columns = _columns_from(result, operation)
            flagged = pd.Series(False, index=result.index)
            limits: dict[str, Any] = {}
            for column in columns:
                numeric = pd.to_numeric(result[column], errors="coerce")
                clean = numeric.dropna()
                if len(clean) < 4:
                    continue
                if "iqr" in kind:
                    q1, q3 = clean.quantile(0.25), clean.quantile(0.75)
                    iqr = q3 - q1
                    low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                else:
                    std = clean.std(ddof=1)
                    if std <= 0:
                        continue
                    low, high = clean.mean() - 3 * std, clean.mean() + 3 * std
                limits[column] = {
                    "lower": json_number(low),
                    "upper": json_number(high),
                }
                flagged |= (numeric < low) | (numeric > high)
            detail["limits"] = limits
            detail["flagged_rows"] = int(flagged.sum())
            if kind.startswith("flag_"):
                result["离群标记"] = flagged.map({True: "是", False: "否"})
            else:
                result = result.loc[~flagged]
        elif kind == "filter_range":
            column = str(operation.get("column") or "")
            if column not in result.columns:
                raise ValueError("范围过滤的列不存在")
            numeric = pd.to_numeric(result[column], errors="coerce")
            keep = pd.Series(True, index=result.index)
            if operation.get("minimum") is not None:
                keep &= numeric >= float(operation["minimum"])
            if operation.get("maximum") is not None:
                keep &= numeric <= float(operation["maximum"])
            result = result.loc[keep & numeric.notna()]
            detail["range"] = {
                "minimum": operation.get("minimum"),
                "maximum": operation.get("maximum"),
            }
        elif kind == "sort":
            column = str(operation.get("column") or "")
            if column not in result.columns:
                raise ValueError("排序列不存在")
            result = result.sort_values(
                by=column,
                ascending=operation.get("ascending", True) is not False,
                na_position="last",
            )
        elif kind == "select_columns":
            columns = _columns_from(result, operation)
            result = result[columns].copy()
        elif kind == "rename_column":
            column = str(operation.get("column") or "")
            new_name = str(operation.get("new_name") or "").strip()
            if column not in result.columns or not new_name:
                raise ValueError("重命名必须指定现有列和新列名")
            if new_name in result.columns and new_name != column:
                raise ValueError("新列名已经存在")
            result = result.rename(columns={column: new_name})
        elif kind == "convert_type":
            column = str(operation.get("column") or "")
            target = str(operation.get("target") or "")
            if column not in result.columns:
                raise ValueError("类型转换的列不存在")
            if target == "float":
                result[column] = pd.to_numeric(result[column], errors="raise")
            elif target == "integer":
                numeric = pd.to_numeric(result[column], errors="raise")
                if numeric.isna().any() or (numeric % 1 != 0).any():
                    raise ValueError(f"{column} 包含缺失值或非整数，不能无损转换为整数")
                result[column] = numeric.astype("int64")
            elif target == "string":
                result[column] = result[column].astype("string")
            elif target == "datetime":
                result[column] = pd.to_datetime(result[column], errors="raise")
            elif target == "boolean":
                result[column] = result[column].map(
                    {
                        True: True, False: False, "true": True, "false": False,
                        "是": True, "否": False, 1: True, 0: False,
                    }
                )
                if result[column].isna().any() and not frame[column].isna().all():
                    raise ValueError(f"{column} 含有无法识别的布尔值")
            else:
                raise ValueError("不支持的目标类型")
            detail["target"] = target
        elif kind == "convert_unit":
            from app.science.units import convert_value

            column = str(operation.get("column") or "")
            from_unit = str(operation.get("from_unit") or (units or {}).get(column) or "")
            to_unit = str(operation.get("to_unit") or "")
            if column not in result.columns or not from_unit or not to_unit:
                raise ValueError("单位转换需要现有列、来源单位和目标单位")
            result[column] = pd.to_numeric(result[column], errors="raise").map(
                lambda value: convert_value(float(value), from_unit, to_unit)
                if pd.notna(value) else value
            )
            current_units = {**current_units, column: to_unit}
            detail.update({"from_unit": from_unit, "to_unit": to_unit})
        elif kind == "normalize_minmax":
            columns = _columns_from(result, operation)
            for column in columns:
                numeric = pd.to_numeric(result[column], errors="raise")
                low, high = float(numeric.min()), float(numeric.max())
                if high == low:
                    raise ValueError(f"{column} 为常量列，不能归一化")
                result[column] = (numeric - low) / (high - low)
            detail["columns"] = columns
        else:
            raise ValueError(f"不支持的预处理操作：{kind}")
        detail["rows_before"] = rows_before
        detail["rows_after"] = len(result.index)
        detail["rows_affected"] = rows_before - len(result.index)
        detail["missing_cells_before"] = cells_before
        detail["missing_cells_after"] = int(result.isna().sum().sum())
        applied.append(detail)

    if len(result.index) == 0:
        raise ValueError("预处理后没有数据行，请调整过滤或缺失值规则")
    if len(result.columns) == 0:
        raise ValueError("预处理后没有数据列")
    row_diff = _build_row_diff(original, result, operations)
    return PreprocessResult(
        frame=result,
        applied=applied,
        diff={
            "before_rows": before_rows,
            "after_rows": len(result.index),
            "row_delta": len(result.index) - before_rows,
            "before_columns": [str(value) for value in before_columns],
            "after_columns": [str(value) for value in result.columns],
            "columns_added": [
                str(value) for value in result.columns if value not in before_columns
            ],
            "columns_removed": [
                str(value) for value in before_columns if value not in result.columns
            ],
            "column_types_before": {
                str(column): str(original[column].dtype)
                for column in original.columns
            },
            "column_types_after": {
                str(column): str(result[column].dtype)
                for column in result.columns
            },
            "unit_changes": [
                {
                    "column": item.get("column"),
                    "from_unit": item.get("from_unit"),
                    "to_unit": item.get("to_unit"),
                }
                for item in applied
                if item.get("type") == "convert_unit"
            ],
            **row_diff,
            "operations": applied,
        },
        units=current_units,
    )


def _build_row_diff(
    before: Any, after: Any, operations: list[dict[str, Any]]
) -> dict[str, Any]:
    """Build a bounded, JSON-safe preview of row and cell changes."""
    from collections import Counter

    def scalar(value: Any) -> Any:
        number = json_number(value)
        if number is not None:
            return number
        if value is None:
            return None
        return str(value)

    def signature(row: Any, columns: list[str]) -> tuple[str, ...]:
        return tuple(str(row.get(column, "")) for column in columns)

    def row_dicts(frame: Any, limit: int = 250) -> list[dict[str, Any]]:
        values = []
        for index, row in enumerate(frame.head(limit).to_dict(orient="records")):
            values.append(
                {
                    "row": index + 1,
                    **{
                        str(key): (
                            None
                            if value is None
                            or (isinstance(value, float) and value != value)
                            else str(value)
                            if not isinstance(value, (str, int, float, bool))
                            else value
                        )
                        for key, value in row.items()
                    },
                }
            )
        return values

    before_columns = [str(column) for column in before.columns]
    after_columns = [str(column) for column in after.columns]
    common_columns = [column for column in before_columns if column in after_columns]
    before_signatures = [
        signature(row, common_columns)
        for row in before.to_dict(orient="records")
    ]
    after_signatures = [
        signature(row, common_columns)
        for row in after.to_dict(orient="records")
    ]
    before_counter = Counter(before_signatures)
    after_counter = Counter(after_signatures)
    removed = before_counter - after_counter
    added = after_counter - before_counter
    removed_count = sum(removed.values())
    added_count = sum(added.values())
    deleted_rows = []
    added_rows = []
    for index, row in enumerate(before.head(250).to_dict(orient="records")):
        if removed.get(signature(row, common_columns), 0):
            deleted_rows.append(
                {
                    "row": index + 1,
                    **{str(key): scalar(value) for key, value in row.items()},
                }
            )
    for index, row in enumerate(after.head(250).to_dict(orient="records")):
        if added.get(signature(row, common_columns), 0):
            added_rows.append(
                {
                    "row": index + 1,
                    **{str(key): scalar(value) for key, value in row.items()},
                }
            )

    modified_cells = []
    operations_types = {str(item.get("type") or "") for item in operations}
    if (
        before_columns == after_columns
        and len(before.index) == len(after.index)
        and "sort" not in operations_types
    ):
        before_records = before.to_dict(orient="records")
        after_records = after.to_dict(orient="records")
        for row_index, (left_row, right_row) in enumerate(
            zip(before_records, after_records)
        ):
            for column in after_columns:
                left_value = left_row.get(column)
                right_value = right_row.get(column)
                left_missing = left_value is None or str(left_value) == ""
                right_missing = right_value is None or str(right_value) == ""
                if left_missing and right_missing:
                    continue
                if left_value != right_value:
                    modified_cells.append(
                        {
                            "row": row_index + 1,
                            "column": column,
                            "before": scalar(left_value),
                            "after": scalar(right_value),
                            "reason": "+".join(sorted(operations_types)),
                        }
                    )
                    if len(modified_cells) >= 500:
                        break
            if len(modified_cells) >= 500:
                break
    return {
        "row_difference": {
            "before_rows": int(len(before.index)),
            "after_rows": int(len(after.index)),
            "deleted_count": removed_count,
            "added_count": added_count,
            "deleted_samples": deleted_rows[:100],
            "added_samples": added_rows[:100],
        },
        "modified_cell_count": len(modified_cells),
        "modified_cells": modified_cells,
        "before_preview": row_dicts(before),
        "after_preview": row_dicts(after),
        "difference_truncated": (
            len(before.index) > 250
            or len(after.index) > 250
            or len(modified_cells) >= 500
        ),
    }
