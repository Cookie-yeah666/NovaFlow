from __future__ import annotations

from functools import lru_cache
from typing import Any, Iterable


CHINESE_UNIT_ALIASES = {
    "伏": "volt",
    "伏特": "volt",
    "毫伏": "millivolt",
    "安": "ampere",
    "安培": "ampere",
    "毫安": "milliampere",
    "欧": "ohm",
    "欧姆": "ohm",
    "秒": "second",
    "毫秒": "millisecond",
    "分钟": "minute",
    "小时": "hour",
    "米": "meter",
    "厘米": "centimeter",
    "毫米": "millimeter",
    "千米": "kilometer",
    "克": "gram",
    "千克": "kilogram",
    "毫克": "milligram",
    "摩尔每升": "mol/liter",
    "温度": "kelvin",
    "摄氏度": "degC",
    "开尔文": "kelvin",
    "帕": "pascal",
    "帕斯卡": "pascal",
    "焦": "joule",
    "焦耳": "joule",
    "瓦": "watt",
    "瓦特": "watt",
}


@lru_cache(maxsize=1)
def _registry():
    import pint

    return pint.UnitRegistry()


def _unit_text(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("单位不能为空")
    return CHINESE_UNIT_ALIASES.get(text, text)


def validate_unit(value: str) -> dict[str, Any]:
    text = _unit_text(value)
    try:
        unit = _registry().Unit(text)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"无法识别单位：{value}") from exc
    return {
        "input": str(value),
        "normalized": f"{unit:~}",
        "dimension": str(unit.dimensionality),
    }


def are_compatible(left: str, right: str) -> bool:
    try:
        return _registry().Unit(_unit_text(left)).dimensionality == _registry().Unit(
            _unit_text(right)
        ).dimensionality
    except Exception:  # noqa: BLE001
        return False


def require_compatible(left: str, right: str, *, message: str) -> None:
    if not are_compatible(left, right):
        raise ValueError(
            f"{message}：{left} 与 {right} 的量纲不兼容"
        )


def convert_value(value: float, from_unit: str, to_unit: str) -> float:
    try:
        return float(
            (float(value) * _registry().Unit(_unit_text(from_unit))).to(
                _unit_text(to_unit)
            ).magnitude
        )
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            f"无法将 {from_unit} 转换为 {to_unit}；请检查单位与量纲"
        ) from exc


def convert_scale(value: float, from_unit: str, to_unit: str) -> float:
    """Convert a scale such as an uncertainty or standard error."""
    if not are_compatible(from_unit, to_unit):
        raise ValueError(f"{from_unit} 与 {to_unit} 量纲不兼容")
    try:
        return convert_value(float(value), from_unit, to_unit)
    except ValueError:
        # Affine units (degC -> degF) must not use their offset for a scale.
        source = _registry().Unit(_unit_text(from_unit))
        target = _registry().Unit(_unit_text(to_unit))
        return float((1.0 * source).to(target).magnitude)


def convert_series(values: Iterable[Any], from_unit: str, to_unit: str) -> list[float]:
    return [convert_value(float(value), from_unit, to_unit) for value in values]


def unit_from_map(units: dict[str, str] | None, column: str) -> str:
    return str((units or {}).get(column) or "").strip()


def validate_unit_map(units: dict[str, str] | None, columns: Iterable[str]) -> dict[str, Any]:
    known = set(columns)
    normalized: dict[str, str] = {}
    issues: list[dict[str, str]] = []
    for column, value in (units or {}).items():
        if column not in known:
            issues.append(
                {"column": str(column), "issue": "数据集中不存在该列，单位设置未保存"}
            )
            continue
        try:
            normalized[column] = validate_unit(value)["normalized"]
        except ValueError as exc:
            issues.append({"column": str(column), "issue": str(exc)})
    return {"units": normalized, "issues": issues}
