from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FinanceError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "finance_error",
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def to_minor(
    value: str | int | float | Decimal,
    decimals: int = 2,
) -> int:
    """Convert an exact currency value to integer minor units."""
    if decimals < 0 or decimals > 6:
        raise FinanceError("货币小数位必须在 0–6 之间", code="invalid_currency_decimals")
    if isinstance(value, str) and not value.strip():
        raise FinanceError("金额不能为空", code="invalid_amount")
    if isinstance(value, bool):
        raise FinanceError("金额必须是数字", code="invalid_amount")
    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise FinanceError("金额格式无效", code="invalid_amount") from exc
    if not decimal_value.is_finite():
        raise FinanceError("金额必须是有限数字", code="invalid_amount")
    scaled = decimal_value * (Decimal(10) ** decimals)
    if scaled != scaled.to_integral_value():
        raise FinanceError(
            f"金额最多支持 {decimals} 位小数",
            code="invalid_currency_precision",
        )
    return int(scaled)


def _clean_required(value: Any, label: str, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise FinanceError(f"{label}不能为空", code="invalid_name")
    return text[:limit]


def _clean_optional(value: Any, limit: int = 1000) -> str:
    return " ".join(str(value or "").split())[:limit]


class FinanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MoneyRequest(FinanceRequest):
    amount_minor: int
    currency_decimals: int = 2

    @model_validator(mode="before")
    @classmethod
    def parse_amount(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        payload = dict(data)
        decimals = int(payload.get("currency_decimals", 2))
        minor = to_minor(payload.get("amount"), decimals)
        payload["amount_minor"] = minor
        payload["currency_decimals"] = decimals
        payload.pop("amount", None)
        return payload


class BudgetCreate(FinanceRequest):
    name: str = Field(min_length=1, max_length=120)
    currency: str = Field(default="CNY", min_length=3, max_length=3)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required(value, "账本名称")

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        normalized = value.upper()
        if not normalized.isalpha():
            raise FinanceError("币种必须是三位字母代码", code="invalid_currency")
        return normalized


class AccountCreate(FinanceRequest):
    budget_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    account_type: Literal[
        "cash",
        "checking",
        "savings",
        "credit",
        "investment",
        "loan",
        "mortgage",
        "debt",
        "other",
    ] = "cash"
    on_budget: bool = True
    group_id: str | None = Field(default=None, max_length=80)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required(value, "账户名称")


class CategoryCreate(FinanceRequest):
    budget_id: str = Field(min_length=1, max_length=80)
    group_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    hidden: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required(value, "分类名称")


class PayeeCreate(FinanceRequest):
    budget_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required(value, "收款方名称")


class TagCreate(FinanceRequest):
    budget_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#6D8B74", max_length=32)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required(value, "标签名称", 60)


class TransactionSplit(MoneyRequest):
    category_id: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def reject_zero(self) -> TransactionSplit:
        if self.amount_minor == 0:
            raise FinanceError("拆分金额不能为 0", code="invalid_amount")
        return self


class TransactionCreate(MoneyRequest):
    budget_id: str = Field(min_length=1, max_length=80)
    account_id: str = Field(min_length=1, max_length=80)
    occurred_on: date
    payee_id: str | None = Field(default=None, max_length=80)
    category_id: str | None = Field(default=None, max_length=80)
    note: str = Field(default="", max_length=1000)
    cleared: bool = False
    tag_ids: list[str] = Field(default_factory=list, max_length=20)
    splits: list[TransactionSplit] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def validate_transaction(self) -> TransactionCreate:
        if self.amount_minor == 0:
            raise FinanceError("交易金额不能为 0", code="invalid_amount")
        if self.splits:
            if self.category_id:
                raise FinanceError(
                    "拆分交易不能同时设置父分类",
                    code="split_parent_category",
                )
            split_total = sum(item.amount_minor for item in self.splits)
            if split_total != self.amount_minor:
                raise FinanceError(
                    "拆分金额之和必须等于交易金额",
                    code="invalid_split_total",
                    status_code=422,
                )
        return self

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str) -> str:
        return _clean_optional(value)


class BudgetAllocationUpdate(MoneyRequest):
    budget_id: str = Field(min_length=1, max_length=80)
    category_id: str = Field(min_length=1, max_length=80)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
