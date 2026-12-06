from __future__ import annotations

from typing import Any

from app.finance.models import FinanceError


def _field_value(transaction: dict[str, Any], field: str) -> Any:
    if field == "amount":
        return int(transaction.get("amount_minor", 0))
    if field == "tags":
        return ",".join(str(item) for item in transaction.get("tags", []))
    return transaction.get(field, "")


def _compare(actual: Any, operator: str, expected: Any) -> bool:
    if operator in {"greater_than", "less_than"}:
        try:
            left = int(actual)
            right = int(expected)
        except (TypeError, ValueError):
            return False
        return left > right if operator == "greater_than" else left < right
    if operator in {"is_true", "is_false"}:
        value = bool(actual)
        return value if operator == "is_true" else not value
    if operator == "exists":
        return actual not in (None, "")
    if isinstance(actual, bool):
        actual = "true" if actual else "false"
        expected = "true" if bool(expected) else "false"
    left = str(actual or "")
    right = str(expected or "")
    normalized_left = left.casefold()
    normalized_right = right.casefold()
    if operator == "equals":
        return normalized_left == normalized_right
    if operator == "not_equals":
        return normalized_left != normalized_right
    if operator == "contains":
        return normalized_right in normalized_left
    if operator == "not_contains":
        return normalized_right not in normalized_left
    if operator == "starts_with":
        return normalized_left.startswith(normalized_right)
    if operator == "ends_with":
        return normalized_left.endswith(normalized_right)
    if operator == "before":
        return left < right
    if operator == "after":
        return left > right
    raise FinanceError(f"不支持的规则条件: {operator}", code="invalid_rule_operator")


def evaluate_rule(rule: dict[str, Any], transaction: dict[str, Any]) -> bool:
    conditions = rule.get("conditions") or []
    if not isinstance(conditions, list) or not conditions:
        raise FinanceError("规则至少需要一个条件", code="invalid_rule")
    results = []
    for condition in conditions:
        if not isinstance(condition, dict):
            raise FinanceError("规则条件格式无效", code="invalid_rule")
        results.append(
            _compare(
                _field_value(transaction, str(condition.get("field") or "")),
                str(condition.get("op") or "equals"),
                condition.get("value"),
            )
        )
    return all(results) if rule.get("match", "all") == "all" else any(results)


def apply_rule(
    rule: dict[str, Any],
    transaction: dict[str, Any],
) -> dict[str, Any]:
    result = dict(transaction)
    for action in rule.get("actions") or []:
        if not isinstance(action, dict) or not action.get("field"):
            raise FinanceError("规则动作格式无效", code="invalid_rule")
        field = str(action["field"])
        value = action.get("value")
        operator = str(action.get("op") or "set")
        if operator == "append":
            existing = str(result.get(field, "") or "")
            joiner = " " if existing else ""
            result[field] = f"{existing}{joiner}{value}"
        elif operator == "clear":
            result[field] = ""
        elif operator == "toggle":
            result[field] = not bool(result.get(field))
        else:
            result[field] = value
    return result
