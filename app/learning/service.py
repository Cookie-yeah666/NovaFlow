"""学习空间业务逻辑：计划解析、图片预处理、错题提取、批改与专注反馈。"""

from __future__ import annotations

import base64
import calendar
import hashlib
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageOps

from app.config import Settings
from app.learning.experiments import (
    analyze_experiment_file,
    linear_fit,
    markdown_to_docx,
    markdown_to_pdf,
    parse_table_text,
    process_experiment_table,
    uncertainty_summary,
)
from app.learning.secrets import SecretStore
from app.learning.store import LearningStore
from app.models.domain import KnowledgeChunk
from app.retrieval.vector_search import TfidfVectorIndex


PRIORITY_LABELS = {
    "high": "高优先级",
    "medium": "中优先级",
    "low": "低优先级",
    "none": "无优先级",
}

DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(小时|h|分钟|min|分)", re.IGNORECASE)
MONTH_DAY_RE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")
WEEKDAY_RE = re.compile(r"(?:周|星期)([一二三四五六日天])")
PRIORITY_WORDS = {
    "high": ("高优先级", "重要", "紧急", "必须", "考试"),
    "medium": ("中优先级", "一般"),
    "low": ("低优先级", "有空", "可选"),
}

WEEKDAY_MAP = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
COURSE_PERIODS = (
    ("08:00", "08:45"),
    ("08:55", "09:40"),
    ("10:00", "10:45"),
    ("10:55", "11:40"),
    ("14:00", "14:45"),
    ("14:55", "15:40"),
    ("16:00", "16:45"),
    ("16:55", "17:40"),
    ("19:00", "19:45"),
    ("19:55", "20:40"),
)

# 「智能拆解」的本地分段规则：
# - 强分隔：换行、分号、句号；
# - 逗号前后根据“时间词 / 新任务动词”判断是否是新任务；
# - “重点看…”“明天交…”等补充说明留在原任务里。
PLAN_LINE_SPLIT_RE = re.compile(r"[\n;；。!?！？]+")
PLAN_CLAUSE_SPLIT_RE = re.compile(r"[,，、]+")
PLAN_CONNECTOR_SPLIT_RE = re.compile(
    r"(?:，|,)?\s*(?:然后|接着|之后|随后|再|另外|还有|以及|同时|最后|最终)(?=\S)"
)
PLAN_TASK_CUE_RE = re.compile(
    r"(学|复习|预习|看|读|背|写|做|刷|练|听|整理|完成|准备|提交|交|"
    r"改|总结|记|查|翻译|计算|推导|画|编程|实验|论文|报告|作业|"
    r"单词|题|卷|PPT|ppt|项目|网课|作文|习题|试卷|错题|海报|方案|"
    r"展示|汇报|笔记|听力|口语|代码|课程|章节|知识点|实验报告)"
)
PLAN_CONTINUATION_RE = re.compile(
    r"^(重点|主要|尤其|特别是|比如|例如|包括|其中|要求|注意|具体|"
    r"先|最好|尽量|至少|再|然后|接着|顺便)"
)
PLAN_TIME_START_RE = re.compile(
    r"^(今天|明天|后天|今晚|明早|上午|下午|晚上|中午|下周|这周|本周|"
    r"周[一二三四五六日天]|星期[一二三四五六日天]|\d{1,2}月\d{1,2}日)"
)
PLAN_DEADLINE_ONLY_RE = re.compile(
    r"^(?:(?:今天|明天|后天|下周[一二三四五六日天]?|周[一二三四五六日天])?"
    r"(?:交|提交|截止|考试|考))$"
)


class CourseConflictError(ValueError):
    def __init__(self, conflict: dict[str, Any]) -> None:
        super().__init__("课程时间冲突")
        self.conflict = conflict
# 无标点长列表的兜底边界；不把“实验”单列，避免把“实验报告”切坏。
PLAN_TASK_NOUN_RE = re.compile(
    r"(作业|作文|报告|习题|试卷|错题|海报|方案|论文|项目|单词|笔记|"
    r"课程|章节|知识点|网课|ppt|PPT)"
)
# “还有一个二 / 加二”这类不是任务，是连接词后面的序号残片。
PLAN_NUMERIC_FRAGMENT_RE = re.compile(
    r"^(?:还?有?|一?个?)?(?:加)?[一二三四五六七八九十百0-9]+(?:个|条|项)?$"
)
# 只在“分句开头/结尾”清口水词，保留正文里的“那个作业”等实义表达。
PLAN_FILLER_PREFIX_RE = re.compile(
    r"^(?:(?:嗯+|啊+|呃+|额+|唔+|诶+|哎+|那个|就是说|怎么说呢|"
    r"你知道吧|对吧|然后就是|就是|然后|接着|再|最后)+[，,\s]*)+"
)
PLAN_FILLER_SUFFIX_RE = re.compile(
    r"(?:[，,\s]*(?:嗯+|啊+|呃+|额+|对吧|你知道吗|你知道吧|怎么说呢))+$"
)
PLAN_INLINE_INTERJECTION_RE = re.compile(
    r"(?<=[\u4e00-\u9fff])(?:嗯+|啊+|呃+|额+|唔+|诶+|哎+)(?=[\u4e00-\u9fff])"
)


def clean_plan_transcript(text: str) -> str:
    """转写清洗：处理语气词、重复连接词和口水式停顿，不删除正文实词。"""
    text = re.sub(r"([，,。；;！？!?])\1+", r"\1", text)
    # 只压缩行内空白，保留换行作为任务边界。
    text = re.sub(r"[ \t]+", " ", text)
    # 词中间的单个语气词（如“我嗯明天”）不属于任务内容。
    text = PLAN_INLINE_INTERJECTION_RE.sub("", text)
    clauses = []
    for clause in re.split(r"[，,。；;！？!?]+", text):
        cleaned = PLAN_FILLER_PREFIX_RE.sub("", clause.strip())
        cleaned = PLAN_FILLER_SUFFIX_RE.sub("", cleaned).strip()
        if cleaned:
            clauses.append(cleaned)
    return "，".join(clauses).strip()

HOLIDAYS_2026 = {
    "2026-01-01": "元旦",
    "2026-02-16": "春节假期",
    "2026-02-17": "春节",
    "2026-02-18": "春节假期",
    "2026-02-19": "春节假期",
    "2026-02-20": "春节假期",
    "2026-02-21": "春节假期",
    "2026-02-22": "春节假期",
    "2026-04-05": "清明节",
    "2026-05-01": "劳动节",
    "2026-06-19": "端午节",
    "2026-09-25": "中秋节",
    "2026-10-01": "国庆节",
    "2026-10-02": "国庆假期",
    "2026-10-03": "国庆假期",
    "2026-10-04": "国庆假期",
    "2026-10-05": "国庆假期",
    "2026-10-06": "国庆假期",
    "2026-10-07": "国庆假期",
}


def _clean_title(text: str) -> str:
    title = DURATION_RE.sub("", text)
    title = MONTH_DAY_RE.sub("", title)
    title = WEEKDAY_RE.sub("", title)
    title = re.sub(
        r"(今天|明天|后天|今晚|明早|上午|下午|晚上|中午|下周|这周|本周|"
        r"周[一二三四五六日天]|星期[一二三四五六日天]|高优先级|中优先级|"
        r"低优先级|重要|紧急|必须)",
        "",
        title,
    )
    # 标题只取第一个任务短语；逗号后的“重点/要求”留在 detail。
    title = re.split(r"[,，]", title, maxsplit=1)[0]
    title = re.sub(r"^(然后|接着|之后|随后|再|另外|还有|以及|同时|最后|最终)", "", title)
    title = re.sub(r"^[\s,，。；;、\-—:：]+|[\s,，。；;、\-—:：]+$", "", title)
    return title.strip()[:60] or "学习任务"


def _split_plan_segments(text: str) -> list[str]:
    """把一段中文计划拆成任务段，而不是只按换行/分号切。"""
    segments: list[str] = []
    for raw_line in PLAN_LINE_SPLIT_RE.split(text):
        for line in PLAN_CONNECTOR_SPLIT_RE.split(raw_line):
            line = line.strip(" -•\t")
            if not line:
                continue
            clauses = [item.strip() for item in PLAN_CLAUSE_SPLIT_RE.split(line) if item.strip()]
            current = ""
            for clause in clauses:
                if not current:
                    current = clause
                    continue
                continuation = bool(PLAN_CONTINUATION_RE.search(clause))
                deadline_only = bool(PLAN_DEADLINE_ONLY_RE.match(clause))
                starts_new = bool(PLAN_TIME_START_RE.search(clause)) or bool(
                    PLAN_TASK_CUE_RE.search(clause)
                )
                if continuation or deadline_only:
                    current += "，" + clause
                elif starts_new:
                    segments.append(current)
                    current = clause
                else:
                    current += "，" + clause
            if current:
                segments.append(current)
    # 完全没有标点/连接词的长列表兜底：
    # “高数作业英语作文物理报告线代习题社团海报Python项目”按任务名词边界切开。
    # 过滤连接词后的纯序号残片，例如“还有一个二”里的“二”。
    if len(segments) > 1:
        filtered = [
            segment
            for segment in segments
            if not PLAN_NUMERIC_FRAGMENT_RE.fullmatch(segment.strip(" ，,、"))
        ]
        if filtered:
            segments = filtered
    if len(segments) == 1 and len(segments[0]) >= 20:
        text_value = segments[0]
        matches = list(PLAN_TASK_NOUN_RE.finditer(text_value))
        if len(matches) >= 3:
            pieces: list[str] = []
            start = 0
            for match in matches:
                end = match.end()
                piece = text_value[start:end].strip(" ，,、和与及")
                if piece:
                    pieces.append(piece)
                start = end
            tail = text_value[start:].strip(" ，,、和与及")
            if tail:
                pieces.append(tail)
            if len(pieces) >= 3:
                segments = pieces
    return segments


def _parse_date(text: str) -> date:
    today = date.today()
    if "后天" in text:
        return today + timedelta(days=2)
    if "明天" in text:
        return today + timedelta(days=1)
    if "今天" in text:
        return today
    match = MONTH_DAY_RE.search(text)
    if match:
        month, day = int(match.group(1)), int(match.group(2))
        year = today.year
        candidate = date(year, month, day)
        return candidate if candidate >= today else date(year + 1, month, day)
    match = WEEKDAY_RE.search(text)
    if match:
        target = WEEKDAY_MAP[match.group(1)]
        delta = (target - today.weekday()) % 7
        return today + timedelta(days=delta or 7)
    return today


def _parse_minutes(text: str) -> int:
    match = DURATION_RE.search(text)
    if not match:
        return 60
    value = float(match.group(1))
    unit = match.group(2).lower()
    if unit in {"小时", "h"}:
        return max(5, int(round(value * 60)))
    return max(5, int(round(value)))


def _parse_priority(text: str) -> str:
    for priority, words in PRIORITY_WORDS.items():
        if any(word in text for word in words):
            return priority
    return "none"


class LearningService:
    """学习空间服务。"""

    def __init__(self, settings: Settings, store: LearningStore) -> None:
        self.settings = settings
        self.store = store
        self._secret_store = SecretStore(settings.secret_key_path)

    def active_profile(self, owner_id: str) -> dict[str, Any] | None:
        return self.store.active_vision_profile(owner_id)

    def credentials(self, owner_id: str) -> dict[str, str] | None:
        """解密当前启用配置的 Key；只在请求内存中使用。"""
        row = self.store.active_vision_profile(owner_id)
        if not row:
            return None
        if row["status"] != "ok":
            return None
        try:
            api_key = self._secret_store.unprotect(row["key_cipher"])
        except Exception:  # noqa: BLE001
            return None
        return {
            "api_key": api_key,
            "base_url": row["base_url"],
            "model": row["model"],
        }

    def profile_credentials(self, owner_id: str, profile_id: str) -> dict[str, str]:
        """解析用户明确选择的模型，避免请求悄悄退回旧的活动模型。"""
        row = self.store.get_vision_profile(profile_id, owner_id)
        if row is None:
            raise LookupError("模型配置不存在")
        if row["status"] != "ok":
            raise ValueError("所选模型尚未测试成功，请先测试连接")
        try:
            api_key = self._secret_store.unprotect(row["key_cipher"])
        except Exception as exc:  # noqa: BLE001
            raise ValueError("模型 Key 无法解密，请重新添加配置") from exc
        return {
            "api_key": api_key,
            "base_url": row["base_url"],
            "model": row["model"],
        }

    def vision_mode(self, owner_id: str) -> str:
        profile = self.store.active_vision_profile(owner_id)
        if profile is None:
            return "unconfigured"
        if profile["status"] != "ok":
            return "untested"
        return "http" if self.credentials(owner_id) else "unconfigured"

    def vision_model(self, owner_id: str) -> str:
        credentials = self.credentials(owner_id)
        return credentials["model"] if credentials else self.settings.learning_vision_model

    def public_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": profile["id"],
            "name": profile["name"],
            "provider": profile["provider"],
            "model": profile["model"],
            "base_url": profile["base_url"],
            "official_url": profile["official_url"],
            "note": profile["note"],
            "key_masked": profile["key_mask"],
            "key_fingerprint": profile["key_fingerprint"],
            "status": profile["status"],
            "last_tested_at": profile["last_tested_at"],
            "last_test_message": profile["last_test_message"],
            "is_active": bool(profile["is_active"]),
            "created_at": profile["created_at"],
            "one_way": True,
        }

    def list_profiles(self, owner_id: str) -> list[dict[str, Any]]:
        return [
            self.public_profile(profile)
            for profile in self.store.list_vision_profiles(owner_id)
        ]

    def create_profile(
        self,
        owner_id: str,
        *,
        name: str,
        provider: str,
        model: str,
        base_url: str,
        official_url: str,
        note: str,
        api_key: str,
    ) -> dict[str, Any]:
        key = api_key.strip()
        if not key:
            raise ValueError("必须填写 API Key")
        if not base_url.strip():
            raise ValueError("必须填写 Base URL")
        if not model.strip():
            raise ValueError("必须填写模型名称")
        duplicate = next(
            (
                item
                for item in self.store.list_vision_profiles(owner_id)
                if item["provider"].casefold() == provider.strip().casefold()
                and item["model"].casefold() == model.strip().casefold()
            ),
            None,
        )
        if duplicate is not None:
            raise ValueError(
                f"{duplicate['provider']} 的 {duplicate['model']} 已经配置过，"
                "同一模型只能保留一份配置"
            )
        cipher = self._secret_store.protect(key)
        mask = f"{key[:3]}****{key[-4:]}" if len(key) >= 8 else "****"
        profile = self.store.create_vision_profile(
            owner_id,
            {
                "name": name or provider or "模型配置",
                "provider": provider or "custom",
                "model": model,
                "base_url": base_url,
                "official_url": official_url,
                "note": note,
                "key_cipher": cipher,
                "key_mask": mask,
                "key_fingerprint": hashlib.sha256(key.encode("utf-8")).hexdigest()[:16],
            },
        )
        return self.public_profile(profile)

    def update_profile(
        self,
        owner_id: str,
        profile_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        profile = self.store.get_vision_profile(profile_id, owner_id)
        if profile is None:
            raise LookupError("配置不存在")
        allowed = {"name", "provider", "model", "base_url", "official_url", "note"}
        clean = {key: value for key, value in updates.items() if key in allowed}
        next_provider = str(clean.get("provider", profile["provider"])).strip()
        next_model = str(clean.get("model", profile["model"])).strip()
        duplicate = next(
            (
                item
                for item in self.store.list_vision_profiles(owner_id)
                if item["id"] != profile_id
                and item["provider"].casefold() == next_provider.casefold()
                and item["model"].casefold() == next_model.casefold()
            ),
            None,
        )
        if duplicate is not None:
            raise ValueError(
                f"{duplicate['provider']} 的 {duplicate['model']} 已经配置过，"
                "同一模型只能保留一份配置"
            )
        if "model" in clean and clean["model"] != profile["model"]:
            clean["status"] = "unknown"
        if "base_url" in clean and clean["base_url"] != profile["base_url"]:
            clean["status"] = "unknown"
        updated = self.store.update_vision_profile(profile_id, owner_id, clean)
        return self.public_profile(updated or profile)

    def delete_profile(self, owner_id: str, profile_id: str) -> dict[str, Any]:
        profile = self.store.get_vision_profile(profile_id, owner_id)
        if profile is None:
            raise LookupError("配置不存在")
        was_active = bool(profile["is_active"])
        self.store.delete_vision_profile(profile_id, owner_id)
        new_active = None
        if was_active:
            remaining = self.store.list_vision_profiles(owner_id)
            tested = [item for item in remaining if item["status"] == "ok"]
            if tested:
                self.store.activate_vision_profile(tested[0]["id"], owner_id)
                new_active = self.public_profile(self.store.get_vision_profile(tested[0]["id"], owner_id))
        return {"deleted": True, "active": new_active}

    def activate_profile(self, owner_id: str, profile_id: str) -> dict[str, Any]:
        profile = self.store.get_vision_profile(profile_id, owner_id)
        if profile is None:
            raise LookupError("配置不存在")
        if profile["status"] != "ok":
            raise ValueError("请先测试连接，成功后才能设为当前配置")
        self.store.activate_vision_profile(profile_id, owner_id)
        return self.public_profile(profile)

    def discover_models(
        self,
        *,
        base_url: str,
        api_key: str,
    ) -> dict[str, Any]:
        base = str(base_url or "").strip().rstrip("/")
        key = str(api_key or "").strip()
        parsed = urlsplit(base)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Base URL 必须是以 http:// 或 https:// 开头的有效地址")
        if not key:
            raise ValueError("请先填写 API Key")
        try:
            with httpx.Client(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
                response = client.get(
                    f"{base}/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
        except httpx.TimeoutException as exc:
            raise ValueError("读取模型列表超时，请检查网络或 Base URL") from exc
        except httpx.HTTPError as exc:
            raise ValueError(f"无法连接模型服务：{exc}") from exc
        if response.status_code in {401, 403}:
            raise ValueError(f"鉴权失败（{response.status_code}），请检查 API Key")
        if response.status_code >= 400:
            raise ValueError(
                f"模型服务返回 HTTP {response.status_code}，请检查 Base URL 和账户权限"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError("模型服务返回的内容不是有效 JSON") from exc
        rows = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise ValueError("模型服务返回格式中没有模型列表")
        models: list[dict[str, str]] = []
        seen: set[str] = set()
        for row in rows:
            if isinstance(row, str):
                model_id = row.strip()
            elif isinstance(row, dict):
                model_id = str(row.get("id") or row.get("name") or "").strip()
            else:
                continue
            if not model_id or model_id in seen:
                continue
            seen.add(model_id)
            models.append({"id": model_id, "label": model_id})
        return {
            "base_url": base,
            "models": models,
            "count": len(models),
            "real_call": True,
        }

    def test_profile(self, owner_id: str, profile_id: str) -> dict[str, Any]:
        profile = self.store.get_vision_profile(profile_id, owner_id)
        if profile is None:
            raise LookupError("配置不存在")
        try:
            api_key = self._secret_store.unprotect(profile["key_cipher"])
        except Exception as exc:  # noqa: BLE001
            raise ValueError("Key 无法解密，请删除后重新录入") from exc
        started = datetime.now()
        try:
            content = self._chat(
                {
                    "api_key": api_key,
                    "base_url": profile["base_url"],
                    "model": profile["model"],
                },
                messages=[{"role": "user", "content": "只回复两个字：正常"}],
                max_tokens=256,
            )
            latency = round((datetime.now() - started).total_seconds() * 1000)
            updated = self.store.update_vision_profile_test(
                profile_id,
                owner_id,
                status="ok",
                message=f"连接正常 · {latency}ms · {content[:30]}",
            )
            return {
                "ok": True,
                "model": profile["model"],
                "reply": content[:50],
                "latency_ms": latency,
                "profile": self.public_profile(updated or profile),
            }
        except Exception as exc:  # noqa: BLE001
            self.store.update_vision_profile_test(
                profile_id,
                owner_id,
                status="error",
                message=str(exc),
            )
            raise ValueError(f"连接失败：{exc}") from exc

    def test_vision(self, owner_id: str) -> dict[str, Any]:
        profile = self.store.active_vision_profile(owner_id)
        if profile is None:
            raise ValueError("请先新增并测试一个模型配置")
        return self.test_profile(owner_id, profile["id"])

    def save_vision_settings(
        self,
        owner_id: str,
        *,
        api_key: str,
        base_url: str,
        model: str,
    ) -> dict[str, Any]:
        """兼容旧接口：创建第一个配置；已有配置时拒绝覆盖。"""
        existing = self.store.list_vision_profiles(owner_id)
        if existing:
            raise ValueError("已保存配置。为保护 Key，不能覆盖；请删除旧配置后重新录入。")
        return self.create_profile(
            owner_id,
            name="默认配置",
            provider="custom",
            model=model,
            base_url=base_url,
            official_url="",
            note="",
            api_key=api_key,
        )

    def delete_vision_settings(self, owner_id: str) -> bool:
        profile = self.store.active_vision_profile(owner_id)
        if profile is None:
            return False
        self.store.delete_vision_profile(profile["id"], owner_id)
        return True

    def vision_settings_public(self, owner_id: str) -> dict[str, Any]:
        profile = self.store.active_vision_profile(owner_id)
        credentials = self.credentials(owner_id)
        if profile is None:
            return {
                "configured": False,
                "mode": "unconfigured",
                "model": self.settings.learning_vision_model,
                "base_url": self.settings.learning_vision_base_url,
                "key_masked": "",
                "key_fingerprint": "",
                "one_way": True,
                "profile": None,
            }
        return {
            "configured": True,
            "ready": credentials is not None,
            "mode": "http" if credentials else "untested",
            "model": profile["model"],
            "base_url": profile["base_url"],
            "key_masked": profile["key_mask"],
            "key_fingerprint": profile["key_fingerprint"],
            "one_way": True,
            "profile": self.public_profile(profile),
        }

    # ------------------------------------------------------------------
    # 通用 AI 对话
    # ------------------------------------------------------------------
    def complete(
        self,
        owner_id: str,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1200,
        timeout_seconds: float = 60.0,
    ) -> str:
        """Run one bounded completion without creating a stored conversation."""
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先在「账号与设置 → 模型设置」中配置并测试模型")
        answer = self._chat(
            credentials,
            messages=messages,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        ).strip()
        if not answer:
            raise ValueError("模型返回了空内容")
        return answer

    def chat(
        self,
        owner_id: str,
        *,
        message: str,
        conversation_id: str = "",
        context: str = "",
        model_profile_id: str = "",
    ) -> dict[str, Any]:
        question = message.strip()
        if not question:
            raise ValueError("请输入问题")
        conversation = (
            self.store.get_ai_conversation(conversation_id, owner_id)
            if conversation_id
            else None
        )
        if conversation_id and conversation is None:
            raise LookupError("对话不存在")
        credentials = (
            self.profile_credentials(owner_id, model_profile_id)
            if model_profile_id
            else self.credentials(owner_id)
        )
        if credentials is None:
            raise ValueError("请先在「账号与设置 → 模型设置」中配置并测试模型")
        if conversation is None:
            conversation = self.store.create_ai_conversation(
                owner_id,
                title=question[:64],
            )
        user_message = self.store.append_ai_message(
            conversation["id"],
            owner_id,
            "user",
            question,
        )
        history = [*conversation.get("messages", []), user_message][-20:]
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "你是 NovaFlow 的学习助手。回答大学生在学习、课程规划、"
                    "文献阅读、错题复盘和实验数据处理中的问题。使用清晰的中文 Markdown，"
                    "公式使用 $...$ 或 $$...$$，代码使用代码块。不要编造论文、数据或引用；"
                    "缺少依据时明确说明，并给出下一步可执行做法。"
                    + (f"\n\n当前用户选择的工作上下文：\n{context[:30000]}" if context.strip() else "")
                ),
            },
            *[
                {"role": item["role"], "content": item["content"]}
                for item in history
            ],
        ]
        try:
            answer = self._chat(
                credentials,
                messages=messages,
                max_tokens=2400,
                timeout_seconds=120,
            ).strip()
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"模型调用失败：{exc}") from exc
        assistant_message = self.store.append_ai_message(
            conversation["id"],
            owner_id,
            "assistant",
            answer,
        )
        questions = [
            item["content"]
            for item in history
            if item["role"] == "user"
        ]
        if len(questions) == 2 and conversation["title"] == questions[0][:64]:
            try:
                generated_title = self._chat(
                    credentials,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "根据用户前两个问题生成一个 8 到 18 个汉字的对话标题。"
                                "只输出标题，不要解释、序号、引号或 Markdown。"
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"问题一：{questions[0]}\n问题二：{questions[1]}",
                        },
                    ],
                    max_tokens=48,
                    timeout_seconds=30,
                ).strip()
            except Exception:  # noqa: BLE001
                generated_title = f"{questions[0][:28]}与{questions[1][:28]}"
            generated_title = re.sub(r"^[#>*\-\d.\s]+", "", generated_title)
            generated_title = re.sub(r"\s+", " ", generated_title).strip("\"'“”‘’")
            if generated_title:
                self.store.update_ai_conversation_title(
                    conversation["id"],
                    owner_id,
                    generated_title[:64],
                )
        updated = self.store.get_ai_conversation(conversation["id"], owner_id)
        return {
            "conversation": updated,
            "user_message": user_message,
            "assistant_message": assistant_message,
        }

    # ------------------------------------------------------------------
    # 实验数据工作台
    # ------------------------------------------------------------------
    def analyze_experiment_upload(
        self,
        owner_id: str,
        *,
        filename: str,
        data: bytes,
        use_model: bool = True,
    ) -> dict[str, Any]:
        result = analyze_experiment_file(filename, data)
        if result.get("kind") != "image":
            return result
        if not use_model:
            raise ValueError("图片识别需要启用模型")
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("图片识别需要先在「模型设置」中配置并测试视觉模型")
        _path, image_data = self.preprocess_image(
            base64.b64encode(data).decode("ascii"),
            owner_id,
        )
        encoded = base64.b64encode(image_data).decode("ascii")
        prompt = (
            "读取实验截图中的表格或实验要求，严格返回 JSON："
            '{"kind":"table|document","columns":["列名"],"rows":[{"列名":"值"}],'
            '"text":"无法结构化为表格时保留可核验文字"}。'
            "不要补造看不清的数字；缺失值留空。只返回 JSON。"
        )
        content = self._chat(
            credentials,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        },
                    ],
                }
            ],
            max_tokens=3000,
        ).strip()
        if content.startswith("```"):
            content = content.split("```", 2)[1]
            if content.lstrip().startswith("json"):
                content = content.lstrip()[4:]
        decoded = json.loads(content)
        if decoded.get("kind") == "table" and decoded.get("columns") and decoded.get("rows"):
            dataset = self.build_experiment_dataset(
                decoded["columns"],
                decoded["rows"],
                filename=filename,
            )
            return {"kind": "table", "dataset": dataset, "extracted_text": ""}
        return {
            "kind": "document",
            "extracted_text": str(decoded.get("text") or "").strip(),
        }

    def build_experiment_dataset(
        self,
        columns: list[str],
        rows: list[dict[str, Any]],
        *,
        filename: str,
    ) -> dict[str, Any]:
        from app.learning.experiments import build_table_dataset

        return build_table_dataset(
            [str(column) for column in columns],
            [dict(row) for row in rows if isinstance(row, dict)],
            filename=filename,
        )

    def analyze_experiment_table(self, csv_text: str) -> dict[str, Any]:
        return parse_table_text(csv_text, filename="手动粘贴数据.csv")

    def process_experiment_table(
        self,
        csv_text: str,
        *,
        protocol: dict[str, Any],
        filename: str = "实验数据处理.csv",
    ) -> dict[str, Any]:
        return process_experiment_table(
            csv_text,
            protocol=protocol,
            filename=filename,
        )

    def experiment_uncertainty(
        self,
        values: list[float],
        *,
        instrument_error: float,
        distribution: str,
        coverage_factor: float,
    ) -> dict[str, Any]:
        return uncertainty_summary(
            values,
            instrument_error=instrument_error,
            distribution=distribution,
            coverage_factor=coverage_factor,
        )

    def experiment_linear_fit(
        self,
        xs: list[float],
        ys: list[float],
    ) -> dict[str, Any]:
        return linear_fit(xs, ys)

    def experiment_report(
        self,
        owner_id: str,
        *,
        title: str,
        template_text: str,
        requirements: str,
        analysis: dict[str, Any],
        use_model: bool,
    ) -> dict[str, Any]:
        fallback = self._experiment_report_skeleton(
            title=title,
            template_text=template_text,
            requirements=requirements,
            analysis=analysis,
        )
        if not use_model:
            return {"markdown": fallback, "mode": "local"}
        credentials = self.credentials(owner_id)
        if credentials is None:
            return {
                "markdown": fallback,
                "mode": "local",
                "warning": "尚未配置模型，已生成可编辑的报告骨架。",
            }
        prompt = (
            "你是大学实验报告写作助手。根据实验要求、教师模板和已经计算出的真实结果，"
            "生成中文 Markdown 报告草稿。不得改动数字，不得编造未提供的结果或参考文献。"
            "对缺失信息保留【待补充】。结构尽量遵循模板。只输出 Markdown 正文。\n\n"
            f"实验题目：{title}\n\n实验要求：\n{requirements[:8000]}\n\n"
            f"教师模板：\n{template_text[:8000]}\n\n"
            f"已计算数据：\n{json.dumps(analysis, ensure_ascii=False)[:16000]}"
        )
        try:
            markdown = self._chat(
                credentials,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=4200,
                timeout_seconds=120,
            ).strip()
            return {"markdown": markdown or fallback, "mode": "model"}
        except Exception as exc:  # noqa: BLE001
            return {
                "markdown": fallback,
                "mode": "local",
                "warning": f"模型生成失败，已保留可编辑骨架：{exc}",
            }

    def _experiment_report_skeleton(
        self,
        *,
        title: str,
        template_text: str,
        requirements: str,
        analysis: dict[str, Any],
    ) -> str:
        dataset = analysis.get("dataset") or {}
        uncertainty = analysis.get("uncertainty") or {}
        fit = analysis.get("fit") or {}
        protocol = analysis.get("protocol") or {}
        protocol_labels = {
            "experiment_type": {
                "physics": "物理实验",
                "chemistry": "化学实验",
                "biology": "生物/医学实验",
                "engineering": "工程/计算机实验",
                "math_modeling": "数学建模",
                "other": "其他实验",
            },
            "replicate_unit": {
                "same_sample": "同一样本重复测量",
                "biological": "生物学独立重复",
                "technical": "技术重复",
                "single": "不设重复",
            },
            "missing_strategy": {
                "stop": "保留缺失并停止计算",
                "drop_rows": "删除含缺失的行",
                "mean": "数值列用均值填补",
                "median": "数值列用中位数填补",
            },
            "outlier_strategy": {
                "none": "不处理，只报告",
                "flag_iqr": "IQR 标记，不删除",
                "remove_iqr_rows": "IQR 识别后删除整行",
            },
            "uncertainty_mode": {
                "a": "仅 A 类",
                "b": "仅 B 类",
                "combined": "A、B 类合成",
                "not_applicable": "本实验不计算不确定度",
            },
            "analysis_method": {
                "descriptive": "描述统计",
                "linear_fit": "线性拟合",
                "uncertainty": "不确定度分析",
                "combined": "拟合 + 不确定度",
            },
        }

        def protocol_text(field: str) -> str:
            value = protocol.get(field)
            return protocol_labels.get(field, {}).get(value, value or "【待补充】")

        lines = [
            f"# {title or '实验报告'}",
            "",
            "## 分析口径",
            "",
            f"- 口径版本：{protocol.get('version') or '【未确认】'}",
            f"- 实验类型：{protocol_text('experiment_type')}",
            f"- 样本单位：{protocol.get('sample_unit') or '【待补充】'}",
            f"- 单位 / 量纲：{protocol.get('unit_note') or '【待补充】'}",
            f"- 重复单位：{protocol_text('replicate_unit')}",
            f"- 缺失值处理：{protocol_text('missing_strategy')}",
            f"- 异常值处理：{protocol_text('outlier_strategy')}",
            f"- 不确定度口径：{protocol_text('uncertainty_mode')}",
            f"- 分析方法：{protocol_text('analysis_method')}",
            "",
            "## 实验目的",
            "",
            requirements.strip() or "【待补充：从教师要求中摘录实验目的】",
            "",
            "## 实验数据",
            "",
        ]
        if dataset:
            lines.append(
                f"共 {dataset.get('row_count', 0)} 行、{dataset.get('column_count', 0)} 列，"
                f"文件为 `{dataset.get('filename', '未命名数据')}`。"
            )
            for name, profile in (dataset.get("numeric_columns") or {}).items():
                lines.append(
                    f"- **{name}**：均值 {profile.get('mean')}，中位数 "
                    f"{profile.get('median')}，范围 {profile.get('min')}–{profile.get('max')}，"
                    f"样本标准差 {profile.get('std')}。"
                )
        else:
            lines.append("【待补充：导入实验数据或粘贴表格】")
        lines.extend(["", "## 数据处理与不确定度", ""])
        if uncertainty:
            lines.extend(
                [
                    f"- 测量次数：{uncertainty.get('count')}",
                    f"- 平均值：{uncertainty.get('mean'):.6g}",
                    f"- A 类不确定度：{uncertainty.get('type_a'):.6g}",
                    f"- B 类不确定度：{uncertainty.get('type_b'):.6g}",
                    f"- 合成标准不确定度：{uncertainty.get('combined'):.6g}",
                ]
            )
        else:
            lines.append("【待补充：选择测量列并填写仪器误差】")
        if fit:
            lines.extend(
                [
                    "",
                    "## 拟合结果",
                    "",
                    f"- 拟合式：`{fit.get('equation')}`",
                    f"- 决定系数 R²：{float(fit.get('r_squared') or 0):.6f}",
                ]
            )
        lines.extend(["", "## 结果与讨论", "", "【结合图表、误差来源和实验条件填写】"])
        if template_text.strip():
            lines.extend(
                [
                    "",
                    "## 教师模板原文（请核对后删除）",
                    "",
                    template_text.strip()[:8000],
                ]
            )
        lines.extend(
            [
                "",
                "## 结论",
                "",
                "【只写由当前数据支持、且能回查到原始记录的结论】",
            ]
        )
        return "\n".join(lines)

    def export_experiment_report(
        self,
        *,
        markdown: str,
        title: str,
        output_format: str,
    ) -> tuple[bytes, str, str]:
        fmt = output_format.lower()
        safe_title = re.sub(r'[\\/:*?"<>|]+', "-", title.strip() or "实验报告")
        if fmt == "docx":
            return (
                markdown_to_docx(markdown, title=safe_title),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                f"{safe_title}.docx",
            )
        if fmt == "pdf":
            return (
                markdown_to_pdf(markdown, title=safe_title),
                "application/pdf",
                f"{safe_title}.pdf",
            )
        return (
            markdown.encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"{safe_title}.md",
        )

    # ------------------------------------------------------------------
    # 任务计划
    # ------------------------------------------------------------------
    def parse_plan(self, text: str) -> list[dict[str, Any]]:
        """把自然语言计划拆成任务草稿（本地规则；可替换为 LLM）。"""
        lines = _split_plan_segments(clean_plan_transcript(text))
        tasks: list[dict[str, Any]] = []
        for line in lines:
            due = _parse_date(line)
            tasks.append(
                {
                    "title": _clean_title(line),
                    "detail": line,
                    "duration_min": _parse_minutes(line),
                    "priority": _parse_priority(line),
                    "start_date": date.today().isoformat(),
                    "due_date": due.isoformat(),
                    "remind_at": None,
                }
            )
        return tasks

    def parse_plan_with_model(self, owner_id: str, text: str) -> list[dict[str, Any]]:
        """用学生自己的模型做语义拆解；未配置/未测试时明确报错。"""
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先在「模型设置」中配置并测试模型，或关闭“用模型提炼”")
        cleaned = clean_plan_transcript(text)
        prompt = (
            "你是学习计划拆解器。把用户的一段口语计划拆成可执行任务。"
            "先忽略语气词、口头禅、重复和自我纠正；不要把“嗯、那个、就是说、然后”当作任务内容。"
            f"今天是 {date.today().isoformat()}。"
            "严格返回 JSON 数组，不要 Markdown："
            '[{"title":"简短任务名","detail":"具体要求/重点","duration_min":60,'
            '"priority":"high|medium|low|none","start_date":"YYYY-MM-DD",'
            '"due_date":"YYYY-MM-DD"}]。'
            "每个独立任务一条；同一任务的补充说明不要拆开。\n\n"
            f"用户原话：{cleaned}"
        )
        content = self._chat(
            credentials,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=1600,
        )
        value = content.strip()
        if value.startswith("```"):
            value = value.split("```", 2)[1]
            if value.startswith("json"):
                value = value[4:]
        data = json.loads(value.strip())
        if isinstance(data, dict):
            data = data.get("items") or data.get("tasks") or []
        today = date.today().isoformat()
        results: list[dict[str, Any]] = []
        for item in data if isinstance(data, list) else []:
            if not isinstance(item, dict):
                continue
            detail = str(item.get("detail") or "").strip()[:1000]
            title = str(item.get("title") or "").strip()[:80]
            if not title:
                title = _clean_title(detail)
            try:
                duration = max(5, min(600, int(item.get("duration_min") or 60)))
            except (TypeError, ValueError):
                duration = 60
            priority = str(item.get("priority") or "none")
            if priority not in PRIORITY_LABELS:
                priority = "none"
            start = str(item.get("start_date") or today)
            due = str(item.get("due_date") or "")
            try:
                date.fromisoformat(start)
            except ValueError:
                start = today
            try:
                date.fromisoformat(due)
            except ValueError:
                due = _parse_date(detail or title).isoformat()
            results.append(
                {
                    "title": title,
                    "detail": detail or title,
                    "duration_min": duration,
                    "priority": priority,
                    "start_date": start,
                    "due_date": due,
                    "remind_at": None,
                }
            )
        if not results:
            raise ValueError("模型没有提取到任务，请换个说法或关闭模型开关")
        return results

    def public_task(self, task: dict[str, Any]) -> dict[str, Any]:
        item = dict(task)
        item["priority_label"] = PRIORITY_LABELS.get(item.get("priority"), "无优先级")
        if (
            item.get("status") == "pending"
            and item.get("due_date")
            and item["due_date"] <= date.today().isoformat()
        ):
            item["priority"] = "high"
            item["priority_label"] = (
                "高优先级（已逾期）"
                if item["due_date"] < date.today().isoformat()
                else "高优先级（今日截止）"
            )
        risk_level = "safe"
        risk_label = "时间充裕"
        try:
            days_left = (
                date.fromisoformat(str(item.get("due_date") or "")) - date.today()
            ).days
        except ValueError:
            days_left = 99
        if item.get("status") == "completed":
            risk_level = "done"
            risk_label = "已完成"
        elif days_left <= 0 or item.get("priority") == "high":
            risk_level = "critical"
            risk_label = (
                "今天截止"
                if days_left == 0
                else "已逾期"
                if days_left < 0
                else "高优先级"
            )
        elif days_left <= 3 or item.get("priority") == "medium":
            risk_level = "warning"
            risk_label = "即将到期" if days_left <= 3 else "需要关注"
        item["risk_level"] = risk_level
        item["risk_label"] = risk_label
        item["days_left"] = days_left
        return item

    # ------------------------------------------------------------------
    # 图片预处理（混合模式：只保存去元数据后的校内图片）
    # ------------------------------------------------------------------
    def preprocess_image(self, image_base64: str, owner_id: str) -> tuple[Path, bytes]:
        payload = image_base64.split(",", 1)[-1]
        try:
            raw = base64.b64decode(payload, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("图片编码不正确") from exc
        if len(raw) > 12 * 1024 * 1024:
            raise ValueError("图片不能超过 12MB")
        try:
            image = Image.open(io.BytesIO(raw))
            image = ImageOps.exif_transpose(image).convert("RGB")
        except Exception as exc:  # noqa: BLE001
            raise ValueError("无法读取图片，请换一张 JPG/PNG") from exc
        image.thumbnail((1600, 1600))
        owner_dir = self.settings.learning_images_path / owner_id
        owner_dir.mkdir(parents=True, exist_ok=True)
        target = owner_dir / f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{id(image)}.jpg"
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=88, optimize=True)
        data = buffer.getvalue()
        target.write_bytes(data)
        return target, data

    def _image_data_url(self, path: str | None) -> str | None:
        if not path:
            return None
        file = Path(path)
        if not file.exists():
            return None
        encoded = base64.b64encode(file.read_bytes()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"

    # ------------------------------------------------------------------
    # 视觉提取
    # ------------------------------------------------------------------
    def _chat(
        self,
        credentials: dict[str, str],
        *,
        messages: list[dict[str, Any]],
        max_tokens: int = 1200,
        timeout_seconds: float | None = None,
        reasoning_effort: str | None = None,
    ) -> str:
        base = credentials["base_url"].rstrip("/")
        read_timeout = float(timeout_seconds or self.settings.learning_vision_timeout_seconds)
        request_timeout = httpx.Timeout(
            connect=10.0,
            read=read_timeout,
            write=30.0,
            pool=10.0,
        )
        payload: dict[str, Any] = {
            "model": credentials["model"],
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        with httpx.Client(timeout=request_timeout) as client:
            try:
                response = client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {credentials['api_key']}"},
                    json=payload,
                )
            except httpx.TimeoutException as exc:
                raise ValueError(
                    f"视觉模型响应超时（读取上限 {read_timeout:g} 秒）；"
                    "复杂题请重试，或把识别上限调到 32768"
                ) from exc
            response.raise_for_status()
            data = response.json()
            choice = data["choices"][0]
            content = str(choice["message"].get("content") or "")
            if not content.strip():
                finish = choice.get("finish_reason") or "unknown"
                reasoning = len(choice["message"].get("reasoning_content") or "")
                raise ValueError(
                    f"模型未返回正文（finish_reason={finish}，reasoning_chars={reasoning}）；"
                    "可能是推理 token 用尽或当前模型不支持图片输入"
                )
            return content

    def _http_extraction(
        self,
        image_data: bytes,
        text: str | None,
        credentials: dict[str, str],
        max_tokens: int | None = None,
        timeout_seconds: int | None = None,
    ) -> dict[str, Any]:
        encoded = base64.b64encode(image_data).decode("ascii")
        prompt = (
            "你是校园错题本助手。识别图片中的一道题目，返回严格 JSON："
            '{"question_text":"题干","options":["A...","B..."],'
            '"question_bbox":[x1,y1,x2,y2],'
            '"reference_answer":"答案","analysis":"逐步解析",'
            '"knowledge_points":"知识点","difficulty":"简单/中等/困难"}。'
            "解析要分步骤、换行清晰；数学公式用 $...$ LaTeX，"
            "化学式用 \\ce{...}（例如 \\ce{H2SO4}），不要输出乱码。"
            "question_bbox 是题目区域在原图中的归一化坐标（0-1），没有则为 null。"
            "只返回 JSON，不要 Markdown。图片可能包含多题，只取最清晰的一题。"
        )
        if text:
            prompt += f"\n学生补充文字：{text}"
        content = self._chat(
            credentials,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        },
                    ],
                }
            ],
            # DeepSeek 推理型模型会先消耗 reasoning token；1400 会被推理吃光，
            # 正文变空。默认给足额度，前端可按图片调整。
            max_tokens=max(512, min(32768, int(max_tokens or 16384))),
            timeout_seconds=timeout_seconds,
        )
        content = content.strip()
        if content.startswith("```"):
            content = content.split("```", 2)[1]
            if content.startswith("json"):
                content = content[4:]
        data = json.loads(content.strip())
        return {
            "question_text": str(data.get("question_text") or "未识别出题干"),
            "options": list(data.get("options") or []),
            "question_bbox": data.get("question_bbox"),
            "reference_answer": str(data.get("reference_answer") or ""),
            "analysis": str(data.get("analysis") or ""),
            "knowledge_points": str(data.get("knowledge_points") or ""),
            "difficulty": str(data.get("difficulty") or "中等"),
        }

    def _http_text_extraction(self, text: str, credentials: dict[str, str]) -> dict[str, Any]:
        prompt = (
            "你是校园错题本助手。把下面的题目整理成严格 JSON："
            '{"question_text":"题干","options":["A...","B..."],'
            '"reference_answer":"答案","analysis":"逐步解析",'
            '"knowledge_points":"知识点","difficulty":"简单/中等/困难"}。'
            "解析要分步骤、换行清晰；数学公式用 $...$ LaTeX，"
            "化学式用 \\ce{...}（例如 \\ce{H2SO4}），不要输出乱码。"
            "只返回 JSON，不要 Markdown。\n\n题目："
            f"{text}"
        )
        content = self._chat(
            credentials,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=2500,
        )
        return self._parse_extraction(content)

    def _parse_extraction(self, content: str) -> dict[str, Any]:
        value = content.strip()
        if value.startswith("```"):
            value = value.split("```", 2)[1]
            if value.startswith("json"):
                value = value[4:]
        data = json.loads(value.strip())
        return {
            "question_text": str(data.get("question_text") or "未识别出题干"),
            "options": list(data.get("options") or []),
            "question_bbox": data.get("question_bbox"),
            "reference_answer": str(data.get("reference_answer") or ""),
            "analysis": str(data.get("analysis") or ""),
            "knowledge_points": str(data.get("knowledge_points") or ""),
            "difficulty": str(data.get("difficulty") or "中等"),
        }

    def _crop_question(
        self,
        image_path: Path,
        bbox: Any,
        suffix: str = "question",
        *,
        padding: float = 0.0,
        bottom_padding: float | None = None,
    ) -> Path | None:
        """按模型返回的归一化 bbox 裁出题图；失败则保留原图。

        padding 给题图留边，避免题干/公式贴边；bottom_padding 可单独
        给图形下方多留一点，防止把 ``C)`` 这类图注编号裁掉。
        """
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            return None
        try:
            x1, y1, x2, y2 = (float(value) for value in bbox)
        except (TypeError, ValueError):
            return None
        try:
            image = Image.open(image_path).convert("RGB")
        except Exception:  # noqa: BLE001
            return None
        width, height = image.size
        left, right = sorted((max(0, x1), min(1, x2)))
        top, bottom = sorted((max(0, y1), min(1, y2)))
        if right - left < 0.05 or bottom - top < 0.05:
            return None
        pad = max(0.0, min(0.08, float(padding or 0.0)))
        bottom_pad = pad if bottom_padding is None else max(0.0, min(0.15, float(bottom_padding)))
        left = max(0.0, left - pad)
        right = min(1.0, right + pad)
        top = max(0.0, top - pad)
        bottom = min(1.0, bottom + bottom_pad)
        if right - left < 0.05 or bottom - top < 0.05:
            return None
        crop = image.crop(
            (
                int(left * width),
                int(top * height),
                int(right * width),
                int(bottom * height),
            )
        )
        target = image_path.with_name(f"{image_path.stem}-{suffix}.jpg")
        crop.save(target, format="JPEG", quality=94, optimize=True)
        return target

    def create_question(
        self,
        owner_id: str,
        *,
        library_id: str,
        text: str | None = None,
        image_base64: str | None = None,
        max_tokens: int | None = None,
        timeout_seconds: int | None = None,
    ) -> dict[str, Any]:
        library = self.store.get_library(library_id, owner_id)
        if library is None:
            raise LookupError("错题本不存在")
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先在「模型设置」中新增配置并测试连接，测试通过后才能识别")
        image_path: Path | None = None
        image_data: bytes | None = None
        if image_base64:
            image_path, image_data = self.preprocess_image(image_base64, owner_id)
        try:
            if image_data:
                extracted = self._http_extraction(
                    image_data,
                    text,
                    credentials,
                    max_tokens=max_tokens,
                    timeout_seconds=timeout_seconds,
                )
            else:
                extracted = self._http_text_extraction(text or "", credentials)
        except Exception as exc:  # noqa: BLE001
            detail = str(exc).strip()[:240]
            raise ValueError(
                f"视觉模型调用失败：{detail or '请检查 Key、Base URL 与模型名'}"
            ) from exc
        if image_path and extracted.get("question_bbox"):
            cropped = self._crop_question(image_path, extracted["question_bbox"])
            if cropped is not None:
                image_path = cropped
        question = self.store.create_question(
            library_id=library_id,
            owner_id=owner_id,
            question_text=extracted["question_text"],
            image_path=str(image_path) if image_path else None,
            options=extracted["options"],
            reference_answer=extracted["reference_answer"],
            analysis=extracted["analysis"],
            knowledge_points=extracted["knowledge_points"],
            difficulty=extracted["difficulty"],
        )
        return self.public_question(question)

    def public_question(self, question: dict[str, Any], *, include_answer: bool = False) -> dict[str, Any]:
        item = {
            "id": question["id"],
            "library_id": question["library_id"],
            "question_text": question["question_text"],
            "options": json.loads(question.get("options_json") or "[]"),
            "knowledge_points": question.get("knowledge_points") or "",
            "difficulty": question.get("difficulty") or "中等",
            "image_url": self._image_data_url(question.get("image_path")),
            "created_at": question.get("created_at"),
            "review_due": question.get("review_due") or "",
            "review_streak": int(question.get("review_streak") or 0),
            "last_reviewed_at": question.get("last_reviewed_at"),
            "deleted_at": question.get("deleted_at"),
            "purge_at": question.get("purge_at"),
            "vision_mode": self.vision_mode(question["owner_id"]),
        }
        if include_answer:
            item.update(
                {
                    "reference_answer": question.get("reference_answer") or "",
                    "analysis": question.get("analysis") or "",
                    "vision_mode": self.vision_mode(question["owner_id"]),
                }
            )
        return item

    def grade(
        self,
        question: dict[str, Any],
        answer_text: str,
        owner_id: str,
    ) -> dict[str, Any]:
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先在「模型设置」中新增配置并测试连接，测试通过后才能批改")
        if not answer_text.strip():
            raise ValueError("还没有写解答，先写下你的思路")
        prompt = (
            "你是严谨的校园错题批改老师。根据题目、参考答案和解析，批改学生作答。"
            "必须返回严格 JSON："
            '{"correctness":"correct|partial|incorrect","score":0到1,'
            '"feedback":"总体反馈","steps":[{"step":"步骤","status":"done|needs_work",'
            '"comment":"具体点评"}]}。只返回 JSON。\n\n'
            f"题目：{question.get('question_text')}\n"
            f"参考答案：{question.get('reference_answer')}\n"
            f"参考解析：{question.get('analysis')}\n"
            f"学生作答：{answer_text}"
        )
        try:
            content = self._chat(
                credentials,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1000,
            )
        except Exception as exc:  # noqa: BLE001
            raise ValueError("批改模型调用失败，请检查 Key、Base URL 与模型名") from exc
        value = content.strip()
        if value.startswith("```"):
            value = value.split("```", 2)[1]
            if value.startswith("json"):
                value = value[4:]
        data = json.loads(value.strip())
        correctness = str(data.get("correctness") or "partial")
        if correctness not in {"correct", "partial", "incorrect"}:
            correctness = "partial"
        score = max(0.0, min(1.0, float(data.get("score") or 0)))
        return {
            "correctness": correctness,
            "score": score,
            "feedback": str(data.get("feedback") or ""),
            "steps": list(data.get("steps") or []),
            "reference_answer": question.get("reference_answer") or "",
            "analysis": question.get("analysis") or "",
            "mode": "http",
        }

    # ------------------------------------------------------------------
    # 专注
    # ------------------------------------------------------------------
    def encouragement(self, actual_min: int, planned_min: int) -> str:
        now = datetime.now()
        if now.hour >= 23 or now.hour < 4:
            return "已经这么晚了，今天的专注先到这里，去睡觉吧。"
        if 4 <= now.hour < 6:
            return "这么早就开始学了，今天的状态会很不一样。"
        if actual_min < planned_min:
            return f"比计划提前 {planned_min - actual_min} 分钟完成，保持这个节奏。"
        if actual_min > planned_min:
            return f"比计划多用了 {actual_min - planned_min} 分钟，记下来，下次估时更准。"
        return "刚好按计划完成，节奏很稳。"

    def parse_courses(self, text: str) -> list[dict[str, Any]]:
        """从简单课表文本解析课程，例如：周一 08:00-09:40 高等数学 A101。"""
        pattern = re.compile(
            r"(?:周|星期)([一二三四五六日天])\s*"
            r"(\d{1,2}:\d{2})\s*[-~至]\s*(\d{1,2}:\d{2})\s+(.+)"
        )
        courses: list[dict[str, Any]] = []
        for line in re.split(r"[\n;；]+", text):
            match = pattern.search(line.strip())
            if not match:
                continue
            weekday = WEEKDAY_MAP[match.group(1)] + 1
            rest = match.group(4).strip()
            week_match = re.search(
                r"(?:第)?(\d{1,2})\s*[-~到]\s*(\d{1,2})\s*周", rest
            ) or re.search(r"(?:第)?(\d{1,2})\s*周", rest)
            weeks = ""
            if week_match:
                weeks = (
                    f"{week_match.group(1)}-{week_match.group(2)}"
                    if week_match.lastindex and week_match.lastindex >= 2
                    else week_match.group(1)
                )
            parity = "odd" if "单周" in rest else "even" if "双周" in rest else "all"
            rest = re.sub(
                r"(?:第)?\d{1,2}\s*(?:[-~到]\s*\d{1,2})?\s*周|单周|双周",
                "",
                rest,
            ).strip()
            parts = re.split(r"\s+", rest, maxsplit=1)
            courses.append(
                {
                    "name": parts[0][:60],
                    "teacher": "",
                    "weekday": weekday,
                    "start_time": match.group(2),
                    "end_time": match.group(3),
                    "location": parts[1][:60] if len(parts) > 1 else "",
                    "weeks": weeks,
                    "week_parity": parity,
                    "assignment": "",
                }
            )
        return courses

    @staticmethod
    def _minutes(value: str) -> int | None:
        match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value or "").strip())
        if not match:
            return None
        hour, minute = int(match.group(1)), int(match.group(2))
        if hour > 23 or minute > 59:
            return None
        return hour * 60 + minute

    @staticmethod
    def _course_identity(course: dict[str, Any]) -> tuple[str, str, str, str, str]:
        return (
            re.sub(r"\s+", "", str(course.get("name") or "")).casefold(),
            str(course.get("teacher") or "").strip().casefold(),
            str(course.get("course_code") or "").strip().casefold(),
            str(course.get("teaching_class") or "").strip().casefold(),
            "" if course.get("credits") in (None, "") else f"{float(course['credits']):g}",
        )

    def public_course(self, course: dict[str, Any]) -> dict[str, Any]:
        item = dict(course)
        try:
            sessions = json.loads(item.get("sessions_json") or "[]")
        except json.JSONDecodeError:
            sessions = []
        try:
            weeks = json.loads(item.get("week_numbers_json") or "[]")
        except json.JSONDecodeError:
            weeks = []
        item["sessions"] = sessions if isinstance(sessions, list) else []
        item["week_numbers"] = weeks if isinstance(weeks, list) else []
        return item

    def _course_weeks(self, course: dict[str, Any]) -> set[int]:
        raw = course.get("week_numbers")
        if raw is None:
            try:
                raw = json.loads(course.get("week_numbers_json") or "[]")
            except json.JSONDecodeError:
                raw = []
        if not raw:
            week_text = str(course.get("weeks") or "").strip()
            values: list[int] = []
            for part in week_text.split(","):
                match = re.fullmatch(r"\s*(\d{1,2})(?:\s*-\s*(\d{1,2}))?\s*", part)
                if not match:
                    continue
                start = int(match.group(1))
                end = int(match.group(2) or start)
                values.extend(range(start, end + 1))
            raw = values
        source = {int(value) for value in raw or [] if 1 <= int(value) <= 60}
        if not source:
            source = set(range(1, 53))
        parity = course.get("week_parity") or "all"
        if parity == "odd":
            return {week for week in source if week % 2 == 1}
        if parity == "even":
            return {week for week in source if week % 2 == 0}
        return source

    def _sessions_for(self, course: dict[str, Any]) -> list[dict[str, Any]]:
        sessions = course.get("sessions")
        if not isinstance(sessions, list):
            try:
                sessions = json.loads(course.get("sessions_json") or "[]")
            except json.JSONDecodeError:
                sessions = []
        if not sessions:
            sessions = [
                {
                    "weekday": course.get("weekday") or 1,
                    "start_time": course.get("start_time") or "08:00",
                    "end_time": course.get("end_time") or "09:40",
                    "location": course.get("location") or "",
                }
            ]
        return [dict(session) for session in sessions if isinstance(session, dict)]

    def _normalise_sessions(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        sessions = data.get("sessions") or [
            {
                "weekday": data.get("weekday") or 1,
                "start_time": data.get("start_time") or "08:00",
                "end_time": data.get("end_time") or "09:40",
                "location": data.get("location") or "",
            }
        ]
        normalised: list[dict[str, Any]] = []
        seen: set[tuple] = set()
        for session in sessions:
            weekday = max(1, min(7, int(session.get("weekday") or 1)))
            start = str(session.get("start_time") or "08:00")
            end = str(session.get("end_time") or "09:40")
            if self._minutes(start) is None or self._minutes(end) is None:
                raise ValueError("课程时间格式必须为 HH:MM")
            if int(self._minutes(end) or 0) <= int(self._minutes(start) or 0):
                raise ValueError("课程结束时间必须晚于开始时间")
            item = {
                **session,
                "weekday": weekday,
                "start_time": start,
                "end_time": end,
                "location": str(session.get("location") or "").strip()[:80],
            }
            key = (weekday, start, end, item["location"])
            if key not in seen:
                seen.add(key)
                normalised.append(item)
        ordered = sorted(
            normalised,
            key=lambda item: (
                int(item["weekday"]),
                str(item["start_time"]),
                str(item["end_time"]),
            ),
        )
        merged: list[dict[str, Any]] = []
        for item in ordered:
            if merged:
                previous = merged[-1]
                previous_end = self._minutes(str(previous.get("end_time") or ""))
                current_start = self._minutes(str(item.get("start_time") or ""))
                if (
                    int(previous.get("weekday") or 1) == int(item.get("weekday") or 1)
                    and str(previous.get("location") or "")
                    == str(item.get("location") or "")
                    and previous_end is not None
                    and current_start is not None
                    and 0 <= current_start - previous_end <= 20
                ):
                    previous["end_time"] = item.get("end_time")
                    previous["period_end"] = (
                        item.get("period_end")
                        or previous.get("period_end")
                    )
                    continue
            merged.append(item)
        return merged

    def _assert_no_conflict(
        self,
        owner_id: str,
        candidate: dict[str, Any],
        *,
        exclude_id: str = "",
        courses: list[dict[str, Any]] | None = None,
    ) -> None:
        candidate_weeks = self._course_weeks(candidate)
        candidate_sessions = self._sessions_for(candidate)
        for existing in courses if courses is not None else self.store.list_courses(owner_id):
            if exclude_id and existing["id"] == exclude_id:
                continue
            overlap_weeks = candidate_weeks & self._course_weeks(existing)
            if not overlap_weeks:
                continue
            for left in candidate_sessions:
                left_start = self._minutes(str(left.get("start_time") or ""))
                left_end = self._minutes(str(left.get("end_time") or ""))
                if left_start is None or left_end is None:
                    continue
                for right in self._sessions_for(existing):
                    if int(left.get("weekday") or 1) != int(right.get("weekday") or 1):
                        continue
                    right_start = self._minutes(str(right.get("start_time") or ""))
                    right_end = self._minutes(str(right.get("end_time") or ""))
                    if right_start is None or right_end is None:
                        continue
                    if max(left_start, right_start) < min(left_end, right_end):
                        raise CourseConflictError(
                            {
                                "course_id": existing["id"],
                                "course_name": existing["name"],
                                "weekday": int(left.get("weekday") or 1),
                                "start_time": right.get("start_time"),
                                "end_time": right.get("end_time"),
                                "overlap_weeks": sorted(overlap_weeks),
                            }
                        )

    def save_course(
        self,
        owner_id: str,
        data: dict[str, Any],
        *,
        course_id: str = "",
    ) -> dict[str, Any]:
        current = self.store.get_course(course_id, owner_id) if course_id else None
        if course_id and current is None:
            raise LookupError("课程不存在")
        payload = {**dict(current or {}), **data}
        payload["sessions"] = self._normalise_sessions(payload)
        if not payload.get("name"):
            raise ValueError("课程名不能为空")
        payload["week_numbers"] = sorted(self._course_weeks(payload))
        if not course_id:
            identity = self._course_identity(payload)
            merged_existing = False
            for existing in self.store.list_courses(owner_id):
                if self._course_identity(existing) != identity:
                    continue
                merged = {**existing, **payload}
                session_map = {
                    (
                        int(item.get("weekday") or 1),
                        str(item.get("start_time") or ""),
                        str(item.get("end_time") or ""),
                        str(item.get("location") or ""),
                    ): item
                    for item in [*self._sessions_for(existing), *payload["sessions"]]
                }
                merged["sessions"] = list(session_map.values())
                merged["week_numbers"] = sorted(
                    self._course_weeks(existing) | self._course_weeks(payload)
                )
                self._assert_no_conflict(owner_id, merged, exclude_id=existing["id"])
                updated = self.store.update_course(existing["id"], owner_id, merged)
                merged_existing = True
                return self.public_course(updated or merged)
            if not merged_existing:
                self._assert_no_conflict(owner_id, payload)
        else:
            payload["id"] = course_id
            self._assert_no_conflict(owner_id, payload, exclude_id=course_id)
        saved = (
            self.store.update_course(course_id, owner_id, payload)
            if course_id
            else self.store.create_course(owner_id, payload)
        )
        return self.public_course(saved or payload)

    def import_courses(self, owner_id: str, text: str) -> list[dict[str, Any]]:
        parsed = self.parse_courses(text)
        if not parsed:
            return []
        virtual = [self.public_course(course) for course in self.store.list_courses(owner_id)]
        touched: set[str] = set()
        for index, course in enumerate(parsed):
            payload = {
                **course,
                "sessions": self._normalise_sessions(course),
            }
            payload["week_numbers"] = sorted(self._course_weeks(payload))
            identity = self._course_identity(payload)
            match_index = next(
                (
                    item_index
                    for item_index, item in enumerate(virtual)
                    if self._course_identity(item) == identity
                ),
                None,
            )
            if match_index is None:
                self._assert_no_conflict(
                    owner_id,
                    payload,
                    courses=virtual,
                )
                temp_id = f"__new-{index}"
                payload["id"] = temp_id
                virtual.append(payload)
                touched.add(temp_id)
                continue
            existing = virtual[match_index]
            session_map = {
                (
                    int(item.get("weekday") or 1),
                    str(item.get("start_time") or ""),
                    str(item.get("end_time") or ""),
                    str(item.get("location") or ""),
                ): item
                for item in [*self._sessions_for(existing), *payload["sessions"]]
            }
            merged = {
                **existing,
                **payload,
                "sessions": list(session_map.values()),
                "week_numbers": sorted(
                    self._course_weeks(existing) | self._course_weeks(payload)
                ),
            }
            self._assert_no_conflict(
                owner_id,
                merged,
                exclude_id=str(existing["id"]),
                courses=virtual,
            )
            virtual[match_index] = merged
            touched.add(str(existing["id"]))

        saved: list[dict[str, Any]] = []
        for record in virtual:
            course_id = str(record.get("id") or "")
            if course_id not in touched:
                continue
            saved.append(
                self.save_course(
                    owner_id,
                    record,
                    course_id="" if course_id.startswith("__new-") else course_id,
                )
            )
        unique: dict[str, dict[str, Any]] = {}
        for course in saved:
            unique[course["id"]] = course
        return list(unique.values())

    def extract_courses(
        self,
        owner_id: str,
        *,
        text: str = "",
        image_base64: str = "",
        use_model: bool = True,
    ) -> dict[str, Any]:
        """从截图或自然语言提取可编辑课程草稿，失败时回退到本地规则。"""
        cleaned = clean_plan_transcript(text)[:12000]
        if not cleaned and not image_base64:
            raise ValueError("请上传课表截图，或粘贴一段课表描述")
        credentials = self.credentials(owner_id)
        if use_model and credentials:
            prompt = (
                "你是大学课表提取器。把截图或口述课表整理成严格 JSON，不要 Markdown。"
                "字段必须为：name, course_code(可空), teaching_class(可空), weekday(1-7), period_start(第几节开始，1-12), "
                "period_end(第几节结束，1-12), start_time(HH:MM), end_time(HH:MM), "
                "location, teacher, weeks, week_parity(all|odd|even), assignment, note, confidence(0-1)。"
                "优先识别“第几节到第几节”；无法确定节次时 period_start/period_end 设为 null。"
                "把点名、是否可选、老师风格、需带电脑、课堂小测等口语信息放进 note；"
                "不要把它们误当成课程名。同一段只说“同一个楼换到205”时，要继承上一门课的教学楼。"
                "返回格式：{\"courses\":[...]}。若无法确定时间，按常见节次推断，并降低 confidence。"
                f"\n今天是 {date.today().isoformat()}。用户文字：{cleaned}"
            )
            content: str | list[dict[str, Any]]
            if image_base64:
                data_url = image_base64
                if not data_url.startswith("data:"):
                    data_url = "data:image/png;base64," + data_url
                content = [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ]
            else:
                content = prompt
            try:
                raw = self._chat(
                    credentials,
                    messages=[{"role": "user", "content": content}],
                    max_tokens=16000 if image_base64 else 5000,
                    timeout_seconds=120,
                ).strip()
                if raw.startswith("```"):
                    raw = raw.split("```", 2)[1]
                    if raw.lstrip().startswith("json"):
                        raw = raw.lstrip()[4:]
                payload = json.loads(raw)
                rows = payload.get("courses") if isinstance(payload, dict) else payload
                items = self._normalise_courses(rows)
                if items:
                    return {"items": items, "mode": "model", "warning": ""}
            except Exception as exc:  # noqa: BLE001
                if image_base64 or not cleaned:
                    raise ValueError(
                        "截图课表识别失败：当前模型可能不支持图片输入，或推理 token 已用尽。"
                        "请在模型设置切换到支持视觉的模型后重试，或把课表文字粘贴到左侧。"
                        f"（{exc}）"
                    ) from exc
                warning = f"模型提取失败，已改用本地规则：{exc}"
        else:
            warning = (
                "截图识别需要先在模型设置中配置支持图片的模型"
                if image_base64
                else "未使用模型，本次按本地规则提取"
            )
        if not cleaned:
            raise ValueError("截图识别需要先配置支持图片的视觉模型")
        items = self._parse_course_prose(cleaned)
        if not items:
            raise ValueError("没有识别出课程，请补充星期、时间或课程名后再试")
        return {"items": items, "mode": "rule", "warning": warning}

    def extract_exams(
        self,
        owner_id: str,
        *,
        text: str = "",
        image_base64: str = "",
        use_model: bool = True,
    ) -> dict[str, Any]:
        cleaned = re.sub(r"[ \t]+", " ", text).strip()[:12000]
        if not cleaned and not image_base64:
            raise ValueError("请上传考试通知图片，或输入考试安排")
        credentials = self.credentials(owner_id)
        warning = ""
        if use_model and credentials:
            prompt = (
                "你是大学考试安排提取器。严格返回 JSON："
                '{"exams":[{"course_name":"课程","exam_date":"YYYY-MM-DD",'
                '"start_time":"HH:MM或空","end_time":"HH:MM或空",'
                '"location":"地点","seat_number":"座位号或空",'
                '"note":"考场要求","confidence":0.9}]}。'
                "不要编造图中不存在的日期。把“考试周、开卷、闭卷、可带计算器、考场变更”等放进 note。"
                f"\n今天：{date.today().isoformat()}。用户文字：{cleaned}"
            )
            content: str | list[dict[str, Any]]
            if image_base64:
                image = image_base64
                if not image.startswith("data:"):
                    image = "data:image/png;base64," + image
                content = [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image}},
                ]
            else:
                content = prompt
            try:
                raw = self._chat(
                    credentials,
                    messages=[{"role": "user", "content": content}],
                    max_tokens=2200,
                    timeout_seconds=120,
                ).strip()
                if raw.startswith("```"):
                    raw = raw.split("```", 2)[1]
                    if raw.lstrip().startswith("json"):
                        raw = raw.lstrip()[4:]
                payload = json.loads(raw)
                rows = payload.get("exams") if isinstance(payload, dict) else payload
                items = self._normalise_exams(rows)
                if items:
                    return {"items": items, "mode": "model", "warning": ""}
            except Exception as exc:  # noqa: BLE001
                if image_base64 or not cleaned:
                    raise ValueError(f"考试通知识别失败：{exc}") from exc
                warning = f"模型提取失败，已改用本地规则：{exc}"
        elif image_base64:
            warning = "考试图片识别需要先配置支持图片的视觉模型"
        if not cleaned:
            raise ValueError("考试图片识别需要先配置支持图片的视觉模型")
        items = []
        for line in re.split(r"[\n；;。]+", cleaned):
            if not line.strip():
                continue
            try:
                exam_date = _parse_date(line).isoformat()
            except ValueError:
                continue
            time_matches = re.findall(r"(\d{1,2}:\d{2})", line)
            start_time = ""
            end_time = ""
            if time_matches:
                hour, minute = time_matches[0].split(":", 1)
                start_time = f"{int(hour):02d}:{minute}"
            if len(time_matches) > 1:
                hour, minute = time_matches[1].split(":", 1)
                end_time = f"{int(hour):02d}:{minute}"
            location_match = re.search(r"(?:地点|考场)[:：]?\s*([^，。；;\s]+)", line) or re.search(
                r"([\u4e00-\u9fffA-Za-z]{1,20}(?:楼|馆|室|中心|校区)[A-Za-z0-9-]*)",
                line,
            )
            seat_match = re.search(r"(?:座位号|座号|座位)[:：]?\s*([^，。；;\s]+)", line)
            name_source = re.split(r"[，,]", line, maxsplit=1)[0]
            name = re.sub(
                r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|\d{1,2}:\d{2}|期末考试|期中考试|考试|期末|期中|地点|考场",
                " ",
                name_source,
            )
            name = re.sub(r"\s+", " ", name).strip(" ，,：:")[:60] or "课程考试"
            items.append(
                {
                    "course_name": name,
                    "exam_date": exam_date,
                    "start_time": start_time,
                    "end_time": end_time,
                    "location": location_match.group(1) if location_match else "",
                    "seat_number": seat_match.group(1) if seat_match else "",
                    "note": line.strip()[:300],
                    "confidence": 0.65,
                }
            )
        if not items:
            raise ValueError("没有识别出考试日期，请补充月份和日期")
        return {"items": items, "mode": "rule", "warning": warning}

    def _normalise_exams(self, rows: Any) -> list[dict[str, Any]]:
        items = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            name = str(row.get("course_name") or row.get("name") or "").strip()[:60]
            exam_date = str(row.get("exam_date") or "").strip()
            if not name or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", exam_date):
                continue
            try:
                confidence = max(0.0, min(1.0, float(row.get("confidence") or 0.82)))
            except (TypeError, ValueError):
                confidence = 0.82
            start_time = str(row.get("start_time") or "").strip()
            match = re.fullmatch(r"(\d{1,2}):(\d{2})", start_time)
            if match:
                start_time = f"{int(match.group(1)):02d}:{match.group(2)}"
            end_time = str(row.get("end_time") or "").strip()
            match = re.fullmatch(r"(\d{1,2}):(\d{2})", end_time)
            if match:
                end_time = f"{int(match.group(1)):02d}:{match.group(2)}"
            items.append(
                {
                    "course_name": name,
                    "exam_date": exam_date,
                    "start_time": start_time[:5],
                    "end_time": end_time[:5],
                    "location": str(row.get("location") or "").strip()[:80],
                    "seat_number": str(row.get("seat_number") or "").strip()[:40],
                    "note": str(row.get("note") or "").strip()[:300],
                    "confidence": confidence,
                }
            )
        return items

    def _normalise_courses(self, rows: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for index, row in enumerate(rows if isinstance(rows, list) else []):
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or row.get("course_name") or "").strip()[:60]
            if not name:
                continue
            try:
                weekday = max(1, min(7, int(row.get("weekday") or 1)))
            except (TypeError, ValueError):
                weekday = 1
            start = str(row.get("start_time") or "08:00")[:5]
            end = str(row.get("end_time") or "09:40")[:5]
            if not re.fullmatch(r"\d{2}:\d{2}", start):
                start = "08:00"
            if not re.fullmatch(r"\d{2}:\d{2}", end):
                end = "09:40"
            try:
                period_start = int(row.get("period_start")) if row.get("period_start") else None
            except (TypeError, ValueError):
                period_start = None
            try:
                period_end = int(row.get("period_end")) if row.get("period_end") else None
            except (TypeError, ValueError):
                period_end = None
            if period_start is not None:
                period_start = max(1, min(12, period_start))
            if period_end is not None:
                period_end = max(period_start or 1, min(12, period_end))
            parity = str(row.get("week_parity") or "all")
            if parity not in {"all", "odd", "even"}:
                parity = "all"
            try:
                confidence = max(0.0, min(1.0, float(row.get("confidence") or 0.82)))
            except (TypeError, ValueError):
                confidence = 0.82
            items.append(
                {
                    "name": name,
                    "course_code": str(row.get("course_code") or "").strip()[:40],
                    "teaching_class": str(row.get("teaching_class") or "").strip()[:40],
                    "weekday": weekday,
                    "start_time": start,
                    "end_time": end,
                    "period_start": period_start,
                    "period_end": period_end,
                    "location": str(row.get("location") or "").strip()[:80],
                    "teacher": str(row.get("teacher") or "").strip()[:40],
                    "weeks": str(row.get("weeks") or "").strip()[:40],
                    "week_parity": parity,
                    "assignment": str(row.get("assignment") or "").strip()[:200],
                    "note": str(row.get("note") or "").strip()[:400],
                    "confidence": confidence,
                }
            )
        return items

    def _parse_course_prose(self, text: str) -> list[dict[str, Any]]:
        """解析带口语备注的课表；模型不可用时仍能覆盖常见表达。"""
        day_matches = list(re.finditer(r"(?:周|星期)([一二三四五六日天])", text))
        items: list[dict[str, Any]] = []
        previous_location = ""
        for day_index, day_match in enumerate(day_matches):
            previous_location = ""
            weekday = WEEKDAY_MAP[day_match.group(1)] + 1
            day_end = (
                day_matches[day_index + 1].start()
                if day_index + 1 < len(day_matches)
                else len(text)
            )
            segment = text[day_match.end():day_end]
            titles = list(re.finditer(r"《([^》]{1,60})》", segment))
            previous_period = 0
            for title_index, title in enumerate(titles):
                before = segment[:title.start()] if title_index == 0 else segment[titles[title_index - 1].end():title.start()]
                after_end = titles[title_index + 1].start() if title_index + 1 < len(titles) else len(segment)
                after = segment[title.end():after_end]
                cue = before[-120:]
                period = self._course_period_from_cue(cue, previous_period)
                previous_period = period
                location, inherited = self._course_location(after, previous_location)
                if location:
                    previous_location = location
                elif inherited:
                    location = previous_location
                note_source = after.strip(" ，,。；;\n")
                note = re.sub(r"^(?:在|地点[:：]?)?[^，,。；;]{1,40}[，,]", "", note_source).strip()
                note = re.sub(r"同一个楼换到\d{2,5}[，,]?", "", note).strip()
                note = re.split(
                    r"第[一二三四五六七八九十\d]+节|接着|随后|下午|晚上|上午|周[一二三四五六日天]|星期",
                    note,
                    maxsplit=1,
                )[0].strip(" ，,。；;")
                note = note[:400]
                start, end = COURSE_PERIODS[period - 1]
                period_end = period
                if "两节" in cue and period + 1 <= len(COURSE_PERIODS):
                    end = COURSE_PERIODS[period][1]
                    period_end = period + 1
                items.append(
                    {
                        "name": title.group(1).strip(),
                        "weekday": weekday,
                        "start_time": start,
                        "end_time": end,
                        "period_start": period,
                        "period_end": period_end,
                        "location": location,
                        "teacher": "",
                        "weeks": "",
                        "week_parity": "all",
                        "assignment": "",
                        "note": note,
                        "confidence": 0.68,
                    }
                )
        return items

    @staticmethod
    def _course_period_from_cue(cue: str, previous: int) -> int:
        chinese_numbers = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8}
        match = re.search(r"第([一二三四五六七八九十\d]+)节", cue)
        if match:
            value = match.group(1)
            return int(value) if value.isdigit() else chinese_numbers.get(value, previous + 1)
        if "一早" in cue or "早上" in cue or "八点" in cue:
            return 1
        if "接着" in cue or "随后" in cue or "然后" in cue:
            return min(10, previous + 1)
        if "下午" in cue:
            return 5
        if "晚上" in cue:
            return 9
        if "上午" in cue:
            return 1
        return min(10, previous + 1) if previous else 1

    @staticmethod
    def _course_location(context: str, previous_location: str) -> tuple[str, bool]:
        same_match = re.search(r"同一个楼换到\s*([A-Za-z]?\d{2,5})", context)
        if same_match and previous_location:
            building = re.sub(r"[A-Za-z]?\d{2,5}.*$", "", previous_location).strip()
            return f"{building}{same_match.group(1)}", True
        match = re.search(
            r"(?:在|地点[:：]?)\s*([^，。；;\n]{1,50}?)(?=[，。；;\n]|老师|$)",
            context,
        )
        if match:
            return match.group(1).strip(), False
        match = re.search(
            r"[，,]\s*((?:机房|操场|体育馆|报告厅|实验室|公共教学楼)[A-Za-z]?\d{0,5})",
            context,
        )
        if match:
            return match.group(1).strip(), False
        match = re.search(
            r"[，,]\s*([^，。；;\n]{1,18}(?:楼|馆|厅|室)[A-Za-z]?\d{1,5})",
            context,
        )
        if match:
            return match.group(1).strip(), False
        return "", False

    def extract_academic_calendar(
        self,
        owner_id: str,
        *,
        text: str = "",
        image_base64: str = "",
        use_model: bool = True,
    ) -> dict[str, Any]:
        """从校历截图或口述描述提取可编辑日期事件。"""
        cleaned = re.sub(r"[ \t]+", " ", text).strip()[:12000]
        if not cleaned and not image_base64:
            raise ValueError("请上传校历图片，或粘贴一段校历描述")
        credentials = self.credentials(owner_id)
        warning = ""
        if use_model and credentials:
            prompt = (
                "你是大学校历提取器。把截图或文字整理成严格 JSON，不要 Markdown。"
                "返回 {\"events\":[...]}，每项字段为 title,start_date,end_date,kind,note,confidence。"
                "日期必须是 YYYY-MM-DD；单日事件 end_date 等于 start_date。"
                "kind 只能使用 semester_start、semester_end、holiday、exam、makeup、event。"
                "保留国庆、调休、补课、考试周、假期、报到、运动会等重要信息。"
                "不要编造图中没有的日期。"
                f"\n今天：{date.today().isoformat()}。用户文字：{cleaned}"
            )
            content: str | list[dict[str, Any]]
            if image_base64:
                image = image_base64
                if not image.startswith("data:"):
                    image = "data:image/png;base64," + image
                content = [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image}},
                ]
            else:
                content = prompt
            try:
                raw = self._chat(
                    credentials,
                    messages=[{"role": "user", "content": content}],
                    max_tokens=3200,
                    timeout_seconds=120,
                ).strip()
                if raw.startswith("```"):
                    raw = raw.split("```", 2)[1]
                    if raw.lstrip().startswith("json"):
                        raw = raw.lstrip()[4:]
                payload = json.loads(raw)
                rows = payload.get("events") if isinstance(payload, dict) else payload
                items = self._normalise_academic_events(rows)
                if items:
                    return {"items": items, "mode": "model", "warning": ""}
            except Exception as exc:  # noqa: BLE001
                if image_base64 or not cleaned:
                    raise ValueError(f"校历识别失败：{exc}") from exc
                warning = f"模型提取失败，已改用本地规则：{exc}"
        elif image_base64:
            warning = "校历图片识别需要先配置支持图片的视觉模型"
        if not cleaned:
            raise ValueError("校历图片识别需要先配置支持图片的视觉模型")
        items = self._parse_academic_calendar_text(cleaned)
        if not items:
            raise ValueError("没有识别出日期事件，请补充月份、日期和事项")
        return {"items": items, "mode": "rule", "warning": warning}

    def _normalise_academic_events(self, rows: Any) -> list[dict[str, Any]]:
        items = []
        allowed = {"semester_start", "semester_end", "holiday", "exam", "makeup", "event"}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "").strip()[:120]
            start = str(row.get("start_date") or "").strip()
            if not title or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start):
                continue
            end = str(row.get("end_date") or start).strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end) or end < start:
                end = start
            kind = str(row.get("kind") or "event")
            if kind not in allowed:
                kind = "event"
            try:
                confidence = max(0.0, min(1.0, float(row.get("confidence") or 0.82)))
            except (TypeError, ValueError):
                confidence = 0.82
            items.append(
                {
                    "title": title,
                    "start_date": start,
                    "end_date": end,
                    "kind": kind,
                    "note": str(row.get("note") or "").strip()[:500],
                    "confidence": confidence,
                    "source": "ai",
                }
            )
        return items

    def _parse_academic_calendar_text(self, text: str) -> list[dict[str, Any]]:
        items = []
        year = date.today().year
        for raw_line in re.split(r"[\n；;。]+", text):
            line = raw_line.strip()
            if not line:
                continue
            dates = []
            full_dates = re.findall(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?", line)
            for y, month, day in full_dates:
                dates.append(f"{int(y):04d}-{int(month):02d}-{int(day):02d}")
            if not dates:
                short_dates = re.findall(r"(?<!\d)(\d{1,2})月(\d{1,2})日?", line)
                dates = [f"{year:04d}-{int(month):02d}-{int(day):02d}" for month, day in short_dates]
                same_month_end = re.search(r"(?:至|到|[-~—])\s*(\d{1,2})日", line)
                if len(short_dates) == 1 and same_month_end:
                    month = int(short_dates[0][0])
                    dates.append(f"{year:04d}-{month:02d}-{int(same_month_end.group(1)):02d}")
            elif len(full_dates) == 1:
                same_month_end = re.search(r"(?:至|到|[-~—])\s*(\d{1,2})日", line)
                if same_month_end:
                    y, month, _day = full_dates[0]
                    dates.append(f"{int(y):04d}-{int(month):02d}-{int(same_month_end.group(1)):02d}")
            if not dates:
                continue
            title = re.sub(
                r"(20\d{2}[-/.年])?\d{1,2}[-/.月]\d{1,2}日?|至|到|[-~—]",
                " ",
                line,
            )
            title = re.sub(r"\s*\d{1,2}日\s*$", "", title)
            title = re.sub(r"\s+", " ", title).strip(" ，,：:")[:120] or "校历事项"
            kind = (
                "holiday" if any(word in line for word in ("假", "国庆", "春节", "清明", "端午", "中秋"))
                else "exam" if any(word in line for word in ("考试", "期末", "期中"))
                else "makeup" if any(word in line for word in ("补课", "调休", "上课"))
                else "semester_start" if any(word in line for word in ("开学", "报到", "第一周"))
                else "semester_end" if any(word in line for word in ("放假", "学期结束"))
                else "event"
            )
            items.append(
                {
                    "title": title,
                    "start_date": dates[0],
                    "end_date": dates[1] if len(dates) > 1 else dates[0],
                    "kind": kind,
                    "note": line[:500],
                    "confidence": 0.65,
                    "source": "rule",
                }
            )
        return items

    def teachback(
        self,
        question: dict[str, Any],
        explanation: str,
        owner_id: str,
    ) -> dict[str, Any]:
        """让学生用自己的话复述，检查概念而不是只对答案。"""
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先在「模型设置」中配置并测试模型")
        if not explanation.strip():
            raise ValueError("先写下你的复述")
        prompt = (
            "你是校园学习教练。学生正在用自己的话复述一道错题的概念/解法。"
            "不要只对最终答案，重点检查概念是否讲对、步骤是否完整。"
            "严格返回 JSON："
            '{"score":0到1,"verdict":"understood|partial|not_yet",'
            '"feedback":"总体评价","good":["讲对的点"],'
            '"missing":["漏掉的点"],"misconceptions":["讲错的概念"]}。'
            "只返回 JSON。\n\n"
            f"题目：{question.get('question_text')}\n"
            f"参考解析：{question.get('analysis')}\n"
            f"学生复述：{explanation}"
        )
        content = self._chat(
            credentials,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=900,
        )
        value = content.strip()
        if value.startswith("```"):
            value = value.split("```", 2)[1]
            if value.startswith("json"):
                value = value[4:]
        data = json.loads(value.strip())
        return {
            "score": max(0.0, min(1.0, float(data.get("score") or 0))),
            "verdict": str(data.get("verdict") or "partial"),
            "feedback": str(data.get("feedback") or ""),
            "good": list(data.get("good") or []),
            "missing": list(data.get("missing") or []),
            "misconceptions": list(data.get("misconceptions") or []),
        }

    # ------------------------------------------------------------------
    # 作业提取
    # ------------------------------------------------------------------
    def extract_assignments(
        self,
        owner_id: str,
        *,
        text: str | None = None,
        image_base64: str | None = None,
    ) -> list[dict[str, Any]]:
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先在「模型设置」中配置并测试模型")
        if not text and not image_base64:
            raise ValueError("请粘贴作业文字或上传作业图片")
        prompt = (
            "从下面的作业通知中提取每一项作业，严格返回 JSON 数组："
            '[{"title":"作业标题","course":"课程","due_date":"YYYY-MM-DD",'
            '"detail":"要求/页码/提交方式"}]。'
            "没有明确日期时 due_date 用空字符串。只返回 JSON，不要 Markdown。"
        )
        if image_base64:
            _path, image_data = self.preprocess_image(image_base64, owner_id)
            encoded = base64.b64encode(image_data).decode("ascii")
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        },
                    ],
                }
            ]
        else:
            messages = [
                {
                    "role": "user",
                    "content": f"{prompt}\n\n作业通知：\n{text}",
                }
            ]
        content = self._chat(credentials, messages=messages, max_tokens=1200)
        value = content.strip()
        if value.startswith("```"):
            value = value.split("```", 2)[1]
            if value.startswith("json"):
                value = value[4:]
        data = json.loads(value.strip())
        if isinstance(data, dict):
            data = data.get("items") or data.get("assignments") or []
        results: list[dict[str, Any]] = []
        default_due = (date.today() + timedelta(days=7)).isoformat()
        for item in data if isinstance(data, list) else []:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "作业").strip()[:80]
            due = str(item.get("due_date") or "").strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
                due = default_due
            results.append(
                {
                    "title": title,
                    "course": str(item.get("course") or "").strip()[:60],
                    "due_date": due,
                    "detail": str(item.get("detail") or "").strip()[:500],
                }
            )
        if not results:
            raise ValueError("没有从内容中提取到作业")
        return results

    # ------------------------------------------------------------------
    # 间隔重复
    # ------------------------------------------------------------------
    def review_due(self, owner_id: str) -> dict[str, Any]:
        today = date.today().isoformat()
        questions = self.store.list_due_questions(owner_id, today)
        return {
            "items": [self.public_question(question) for question in questions],
            "summary": self.store.review_summary(owner_id, today),
        }

    def schedule_review(
        self,
        owner_id: str,
        question: dict[str, Any],
        correctness: str,
    ) -> dict[str, Any]:
        streak = int(question.get("review_streak") or 0)
        if correctness == "correct":
            streak += 1
            interval = {1: 3, 2: 7, 3: 14}.get(streak, 30)
        elif correctness == "partial":
            streak = max(0, streak)
            interval = 1
        else:
            streak = 0
            interval = 1
        due = (date.today() + timedelta(days=interval)).isoformat()
        self.store.update_question_review(
            question["id"],
            owner_id,
            due=due,
            streak=streak,
            reviewed_at=date.today().isoformat(),
        )
        return {"due": due, "streak": streak, "interval_days": interval}

    # ------------------------------------------------------------------
    # 课程资料
    # ------------------------------------------------------------------
    def list_materials(self, owner_id: str, course_id: str) -> list[dict[str, Any]]:
        if self.store.get_course(course_id, owner_id) is None:
            raise LookupError("课程不存在")
        return [
            {
                "id": item["id"],
                "title": item["title"],
                "content": item["content"],
                "created_at": item["created_at"],
            }
            for item in self.store.list_course_materials(owner_id, course_id)
        ]

    def add_material(
        self,
        owner_id: str,
        course_id: str,
        *,
        title: str,
        content: str,
    ) -> dict[str, Any]:
        if self.store.get_course(course_id, owner_id) is None:
            raise LookupError("课程不存在")
        if not content.strip():
            raise ValueError("资料内容不能为空")
        item = self.store.add_course_material(owner_id, course_id, title, content)
        return {"id": item["id"], "title": item["title"], "created_at": item["created_at"]}

    def add_material_file(
        self,
        owner_id: str,
        course_id: str,
        *,
        filename: str,
        data: bytes,
    ) -> dict[str, Any]:
        if self.store.get_course(course_id, owner_id) is None:
            raise LookupError("课程不存在")
        if len(data) > 10 * 1024 * 1024:
            raise ValueError("文件不能超过 10MB")
        suffix = Path(filename).suffix.lower()
        if suffix == ".docx":
            from docx import Document  # type: ignore[import-not-found]
            from io import BytesIO

            document = Document(BytesIO(data))
            content = "\n".join(
                paragraph.text.strip()
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            )
        elif suffix == ".pdf":
            from io import BytesIO

            from pypdf import PdfReader  # type: ignore[import-not-found]

            reader = PdfReader(BytesIO(data))
            content = "\n".join((page.extract_text() or "") for page in reader.pages)
        elif suffix in {".txt", ".md"}:
            content = data.decode("utf-8", errors="replace")
        else:
            raise ValueError("只支持 .docx / .pdf / .txt / .md")
        content = content.strip()
        if not content:
            raise ValueError("没有从文件中提取到文本")
        if len(content) > 50000:
            content = content[:50000]
        return self.add_material(
            owner_id,
            course_id,
            title=Path(filename).stem[:120] or "课程资料",
            content=content,
        )

    def search_materials(
        self,
        owner_id: str,
        course_id: str,
        query: str,
    ) -> list[dict[str, Any]]:
        materials = self.store.list_course_materials(owner_id, course_id)
        if not materials:
            return []
        chunks = [
            KnowledgeChunk(
                chunk_id=item["id"],
                doc_id=item["id"],
                doc_title=item["title"],
                chapter="课程资料",
                category="课程资料",
                chunk_index=0,
                content=item["content"],
            )
            for item in materials
        ]
        index = TfidfVectorIndex(chunks)
        hits = index.search(query, top_k=5) if query.strip() else []
        by_id = {item["id"]: item for item in materials}
        results = []
        for hit in hits:
            item = by_id[hit.doc_id]
            results.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "snippet": item["content"][:240],
                    "score": hit.score,
                }
            )
        return results

    # ------------------------------------------------------------------
    # 学习报告
    # ------------------------------------------------------------------
    def learning_report(self, owner_id: str, days: int = 7) -> dict[str, Any]:
        days = max(1, min(30, int(days)))
        today = date.today()
        start = today - timedelta(days=days - 1)
        sessions = self.store.focus_between(owner_id, start.isoformat(), today.isoformat())
        focus_minutes = sum(int(item.get("actual_min") or 0) for item in sessions)
        focus_days = len({str(item.get("started_at", ""))[:10] for item in sessions})
        tasks = self.store.task_summary(owner_id)
        review = self.store.review_summary(owner_id, today.isoformat())
        questions = self.store.list_all_questions(owner_id)
        points: dict[str, int] = {}
        for question in questions:
            for point in (question.get("knowledge_points") or "").replace("、", ",").split(","):
                point = point.strip()
                if point:
                    points[point] = points.get(point, 0) + 1
        top_points = [
            {"name": name, "count": count}
            for name, count in sorted(points.items(), key=lambda item: item[1], reverse=True)[:8]
        ]
        return {
            "days": days,
            "start": start.isoformat(),
            "end": today.isoformat(),
            "focus_minutes": focus_minutes,
            "focus_sessions": len(sessions),
            "focus_days": focus_days,
            "tasks": tasks,
            "review": review,
            "question_count": len(questions),
            "top_knowledge_points": top_points,
        }

    # ------------------------------------------------------------------
    # 考试周作战室
    # ------------------------------------------------------------------
    def public_exam(self, exam: dict[str, Any]) -> dict[str, Any]:
        try:
            exam_day = date.fromisoformat(exam["exam_date"])
        except (KeyError, ValueError):
            exam_day = date.today()
        days_left = (exam_day - date.today()).days
        urgency = "critical" if days_left <= 2 else "soon" if days_left <= 7 else "normal"
        return {
            "id": exam["id"],
            "course_name": exam["course_name"],
            "exam_date": exam["exam_date"],
            "start_time": exam["start_time"],
            "end_time": exam.get("end_time", ""),
            "location": exam["location"],
            "seat_number": exam.get("seat_number", ""),
            "note": exam["note"],
            "days_left": days_left,
            "urgency": urgency,
        }

    def create_exam(self, owner_id: str, data: dict[str, Any]) -> dict[str, Any]:
        return self.public_exam(self.store.create_exam(owner_id, data))

    def exam_room(self, owner_id: str) -> dict[str, Any]:
        exams = [self.public_exam(exam) for exam in self.store.list_exams(owner_id)]
        questions = self.store.list_all_questions(owner_id)
        tasks = [
            self.public_task(task)
            for task in self.store.list_tasks(owner_id)
            if task.get("source_exam_id")
        ]
        upcoming = [exam for exam in exams if exam["days_left"] >= 0]
        points = sorted(
            {
                point.strip()
                for question in questions
                for point in (question.get("knowledge_points") or "").replace("、", ",").split(",")
                if point.strip()
            }
        )[:20]
        return {
            "exams": exams,
            "next_exam": min(upcoming, key=lambda item: item["exam_date"]) if upcoming else None,
            "tasks": tasks,
            "today_tasks": [
                task for task in tasks if task["due_date"] == date.today().isoformat()
            ],
            "wrong_question_count": len(questions),
            "knowledge_points": points,
        }

    def generate_exam_plan(self, owner_id: str, exam_id: str) -> dict[str, Any]:
        exam = self.store.get_exam(exam_id, owner_id)
        if exam is None:
            raise LookupError("考试不存在")
        public = self.public_exam(exam)
        if public["days_left"] < 0:
            raise ValueError("这场考试已经结束，不能生成计划")
        self.store.delete_pending_exam_tasks(owner_id, exam_id)
        questions = self.store.list_all_questions(owner_id)
        points = [
            point.strip()
            for question in questions
            for point in (question.get("knowledge_points") or "").replace("、", ",").split(",")
            if point.strip()
        ]
        start = date.today()
        exam_day = date.fromisoformat(exam["exam_date"])
        end = exam_day - timedelta(days=1)
        if end < start:
            end = start
        total_days = max(1, (end - start).days + 1)
        plan_days = min(total_days, 14)
        tasks: list[dict[str, Any]] = []
        for index in range(plan_days):
            day = start + timedelta(days=index)
            left = (exam_day - day).days
            per_day = max(1, (len(questions) + plan_days - 1) // plan_days) if questions else 1
            title = (
                f"复习 {exam['course_name']}：错题重做 {per_day} 道"
                if questions
                else f"复习 {exam['course_name']}：重点与公式"
            )
            detail = "；".join(points[:5]) if points else "过一遍课程重点，整理仍然模糊的公式/概念"
            tasks.append(
                {
                    "title": title,
                    "detail": detail,
                    "duration_min": 45 if questions else 60,
                    "priority": "high" if left <= 2 else "medium" if left <= 7 else "low",
                    "start_date": day.isoformat(),
                    "due_date": day.isoformat(),
                    "source_exam_id": exam_id,
                }
            )
        created = self.store.create_tasks(owner_id, tasks)
        return {
            "exam": public,
            "items": [self.public_task(task) for task in created],
            "generated_days": plan_days,
            "wrong_question_count": len(questions),
        }

    # ------------------------------------------------------------------
    # 日历
    # ------------------------------------------------------------------
    def calendar_week(self, owner_id: str, start: date) -> dict[str, Any]:
        """返回从 start 起 7 天的课程/任务，供周视图使用。"""
        tasks = self.store.list_tasks(owner_id)
        by_date: dict[str, list[dict[str, Any]]] = {}
        for task in tasks:
            by_date.setdefault(task["due_date"], []).append(self.public_task(task))
        days_data = []
        for offset in range(7):
            current = start + timedelta(days=offset)
            key = current.isoformat()
            days_data.append(
                {
                    "date": key,
                    "day": current.day,
                    "month": current.month,
                    "weekday": current.weekday() + 1,
                    "is_weekend": current.weekday() >= 5,
                    "holiday": HOLIDAYS_2026.get(key),
                    "tasks": by_date.get(key, []),
                }
            )
        return {
            "start": start.isoformat(),
            "end": (start + timedelta(days=6)).isoformat(),
            "days": days_data,
            "courses": self.store.list_courses(owner_id),
            "semester_start": self.store.semester_start(owner_id),
        }

    def calendar_month(self, owner_id: str, year: int, month: int) -> dict[str, Any]:
        first_weekday, days = calendar.monthrange(year, month)
        tasks = self.store.list_tasks(owner_id)
        by_date: dict[str, list[dict[str, Any]]] = {}
        for task in tasks:
            key = task["due_date"]
            by_date.setdefault(key, []).append(self.public_task(task))
        days_data = []
        for day in range(1, days + 1):
            current = date(year, month, day)
            key = current.isoformat()
            days_data.append(
                {
                    "date": key,
                    "day": day,
                    "weekday": current.weekday() + 1,
                    "is_weekend": current.weekday() >= 5,
                    "holiday": HOLIDAYS_2026.get(key),
                    "tasks": by_date.get(key, []),
                }
            )
        return {
            "year": year,
            "month": month,
            "first_weekday": first_weekday,
            "days": days_data,
            "courses": self.store.list_courses(owner_id),
            "semester_start": self.store.semester_start(owner_id),
            "holiday_note": "节假日为 2026 示例数据，正式版接校历。",
        }
