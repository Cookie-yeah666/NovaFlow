from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Callable, Literal

from pydantic import BaseModel, Field

from app.internships.models import JobFilters
from app.internships.scoring import JobPreferences, score_job
from app.internships.store import InternshipStore


class InternshipIntent(BaseModel):
    major_family_id: str = "computer"
    major_detail: str = ""
    study_year: str = ""
    roles: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    remote: bool | None = None
    remote_preference: Literal["any", "accepted", "required"] = "any"
    salary_min: float | None = None
    salary_period: Literal["HOUR", "DAY", "WEEK", "MONTH", "YEAR"] = "DAY"
    duration_months_min: int | None = None
    days_per_week_max: int | None = None
    skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    excluded_roles: list[str] = Field(default_factory=list)
    freshness_days: int | None = None
    sort: Literal["match", "newest", "salary"] = "match"


@dataclass
class IntentResult:
    intent: InternshipIntent
    mode: Literal["ai", "rules"]
    warning: str | None = None


@dataclass
class AISearchResult:
    intent: InternshipIntent
    jobs: list[dict] = field(default_factory=list)
    mode: Literal["ai", "rules"] = "rules"
    warning: str | None = None


_CITIES = ("上海", "北京", "深圳", "杭州", "广州", "成都", "南京", "武汉")
_ROLES = ("AI 应用", "大模型", "算法", "后端", "前端", "数据", "测试", "安全")
_SKILLS = (
    "Python",
    "FastAPI",
    "RAG",
    "PyTorch",
    "TensorFlow",
    "SQL",
    "JavaScript",
    "TypeScript",
    "Docker",
    "Kubernetes",
    "Java",
    "C++",
    "Go",
    "Linux",
    "Spark",
)

_MAJOR_TERMS = {
    "computer": (
        "\u8ba1\u7b97\u673a",
        "\u8ba1\u79d1",
        "\u8f6f\u4ef6",
        "\u4eba\u5de5\u667a\u80fd",
    ),
    "finance": (
        "\u91d1\u878d",
        "\u8d22\u52a1",
        "\u4f1a\u8ba1",
    ),
    "design": (
        "\u8bbe\u8ba1",
        "\u4f20\u5a92",
        "\u89c6\u89c9",
    ),
    "electronics": (
        "\u7535\u5b50",
        "\u901a\u4fe1",
    ),
    "mechanical": (
        "\u673a\u68b0",
        "\u5236\u9020",
    ),
}


class InternshipAIService:
    def __init__(
        self,
        store: InternshipStore,
        *,
        complete: Callable[..., str] | None,
    ) -> None:
        self.store = store
        self.complete = complete

    def parse_intent(self, owner_id: str, query: str) -> IntentResult:
        if self.complete is not None:
            try:
                answer = self.complete(
                    owner_id,
                    [
                        {
                            "role": "system",
                            "content": (
                                "Fields: major_family_id,major_detail,study_year,"
                                "remote_preference,"
                                "把用户找实习的需求转换为 JSON。只输出 JSON。"
                                "字段：roles,cities,remote,salary_min,salary_period,"
                                "duration_months_min,days_per_week_max,skills,"
                                "preferred_skills,excluded_roles,freshness_days,sort。"
                                "不要补充用户未说的条件。"
                            ),
                        },
                        {"role": "user", "content": query[:2000]},
                    ],
                    max_tokens=800,
                    timeout_seconds=45.0,
                )
                payload = re.sub(
                    r"^```(?:json)?\s*|\s*```$", "", answer.strip(), flags=re.I
                )
                return IntentResult(
                    intent=InternshipIntent.model_validate_json(payload),
                    mode="ai",
                )
            except Exception:
                return IntentResult(
                    intent=self._rule_intent(query),
                    mode="rules",
                    warning="AI 解析失败，已使用规则解析",
                )
        return IntentResult(
            intent=self._rule_intent(query),
            mode="rules",
            warning="AI 暂不可用，已使用规则筛选",
        )

    @staticmethod
    def _rule_intent(query: str) -> InternshipIntent:
        major_family_id = "computer"
        major_detail = ""
        for category_id, terms in _MAJOR_TERMS.items():
            matched = next((term for term in terms if term in query), None)
            if matched:
                major_family_id = category_id
                major_detail = matched
                break
        study_match = re.search(
            r"(\u5927[\u4e00\u4e8c\u4e09\u56db\u4e94]|\u7814[\u4e00\u4e8c\u4e09]|\u535a\u58eb)",
            query,
        )
        cities = [city for city in _CITIES if city in query]
        roles = [role for role in _ROLES if role.casefold() in query.casefold()]
        skills = [
            skill
            for skill in _SKILLS
            if re.search(
                rf"(?<![A-Za-z0-9+#]){re.escape(skill)}(?![A-Za-z0-9+#])",
                query,
                re.I,
            )
        ]
        salary_match = re.search(
            r"(\d{2,5})\s*(?:元)?\s*/\s*(天|日|月|年|小时|时)", query
        )
        salary_label_match = re.search(
            r"(日薪|月薪|年薪|时薪)\s*(?:至少|最低|高于)?\s*(\d{2,5})",
            query,
        )
        duration_match = re.search(r"(\d+)\s*个?月", query)
        days_match = re.search(r"(?:最多|每周)\s*(\d+)\s*天", query)
        period = {
            "天": "DAY",
            "日": "DAY",
            "月": "MONTH",
            "年": "YEAR",
            "小时": "HOUR",
            "时": "HOUR",
        }
        return InternshipIntent(
            major_family_id=major_family_id,
            major_detail=major_detail,
            study_year=study_match.group(1) if study_match else "",
            roles=roles,
            cities=cities,
            remote=True if "远程" in query else None,
            remote_preference=(
                "accepted" if "远程" in query else "any"
            ),
            salary_min=(
                float(salary_match.group(1))
                if salary_match
                else float(salary_label_match.group(2))
                if salary_label_match
                else None
            ),
            salary_period=(
                period[salary_match.group(2)]
                if salary_match
                else {
                    "日薪": "DAY",
                    "月薪": "MONTH",
                    "年薪": "YEAR",
                    "时薪": "HOUR",
                }[salary_label_match.group(1)]
                if salary_label_match
                else "DAY"
            ),
            duration_months_min=int(duration_match.group(1)) if duration_match else None,
            days_per_week_max=int(days_match.group(1)) if days_match else None,
            skills=skills,
            excluded_roles=(
                ["测试"] if re.search(r"(?:不要|排除).{0,4}测试", query) else []
            ),
        )

    def tags(self, intent: InternshipIntent) -> list[dict]:
        labels = {
            "computer": "\u8ba1\u7b97\u673a",
            "finance": "\u91d1\u878d\u4e0e\u8d22\u4f1a",
            "design": "\u8bbe\u8ba1\u4e0e\u4f20\u5a92",
            "electronics": "\u7535\u5b50\u4fe1\u606f\u4e0e\u901a\u4fe1",
            "mechanical": "\u673a\u68b0\u4e0e\u5236\u9020",
        }
        result = [
            {
                "type": "major",
                "value": intent.major_family_id,
                "label": labels.get(
                    intent.major_family_id,
                    intent.major_family_id,
                ),
                "removable": False,
            }
        ]
        if intent.major_detail:
            result.append(
                {
                    "type": "major_detail",
                    "value": intent.major_detail,
                    "label": intent.major_detail,
                    "removable": True,
                }
            )
        if intent.study_year:
            result.append(
                {
                    "type": "study_year",
                    "value": intent.study_year,
                    "label": intent.study_year,
                    "removable": True,
                }
            )
        for tag_type, values in (
            ("role", intent.roles),
            ("city", intent.cities),
            ("skill", intent.skills),
            ("preferred_skill", intent.preferred_skills),
            ("excluded_role", intent.excluded_roles),
        ):
            result.extend(
                {
                    "type": tag_type,
                    "value": value,
                    "label": value,
                    "removable": True,
                }
                for value in values
            )
        if intent.remote:
            result.append(
                {
                    "type": "remote",
                    "value": intent.remote_preference,
                    "label": "\u63a5\u53d7\u8fdc\u7a0b",
                    "removable": True,
                }
            )
        if intent.salary_min is not None:
            salary_unit = {
                "HOUR": "\u5143/\u5c0f\u65f6",
                "DAY": "\u5143/\u5929",
                "WEEK": "\u5143/\u5468",
                "MONTH": "\u5143/\u6708",
                "YEAR": "\u5143/\u5e74",
            }[intent.salary_period]
            result.append(
                {
                    "type": "salary",
                    "value": intent.salary_min,
                    "label": (
                        f"\u2265 {intent.salary_min:g} "
                        f"{salary_unit}"
                    ),
                    "removable": True,
                }
            )
        if intent.duration_months_min is not None:
            result.append(
                {
                    "type": "duration",
                    "value": intent.duration_months_min,
                    "label": f"\u2265 {intent.duration_months_min} \u4e2a\u6708",
                    "removable": True,
                }
            )
        if intent.days_per_week_max is not None:
            result.append(
                {
                    "type": "days_per_week",
                    "value": intent.days_per_week_max,
                    "label": f"\u6bcf\u5468 \u2264 {intent.days_per_week_max} \u5929",
                    "removable": True,
                }
            )
        return result

    def search(self, owner_id: str, query: str) -> AISearchResult:
        parsed = self.parse_intent(owner_id, query)
        return self.search_intent(
            owner_id,
            parsed.intent,
            mode=parsed.mode,
            warning=parsed.warning,
        )

    def search_intent(
        self,
        owner_id: str,
        intent: InternshipIntent,
        *,
        mode: Literal["ai", "rules"] = "rules",
        warning: str | None = None,
    ) -> AISearchResult:
        city_filter = None
        remote_filter = False
        if intent.cities and intent.remote:
            # "上海或远程" must be an OR, not city AND remote.
            city_filter = None
            remote_filter = False
        elif intent.cities:
            city_filter = None
        elif intent.remote:
            remote_filter = True
        page = self.store.search(
            JobFilters(
                category_id=intent.major_family_id,
                city=city_filter,
                cities=intent.cities if not intent.remote else [],
                remote_only=remote_filter,
                salary_min=intent.salary_min,
                salary_period=intent.salary_period,
                duration_months_min=intent.duration_months_min,
                days_per_week_max=intent.days_per_week_max,
                sort="newest",
            ),
            limit=100,
            offset=0,
        )
        preferences = JobPreferences(
            roles=intent.roles,
            cities=intent.cities,
            remote_ok=bool(intent.remote),
            salary_min=intent.salary_min,
            salary_period=intent.salary_period,
            skills=intent.skills,
            preferred_skills=intent.preferred_skills,
            duration_months_min=intent.duration_months_min,
            days_per_week_max=intent.days_per_week_max,
            excluded_roles=intent.excluded_roles,
        )
        ranked: list[tuple[dict, int]] = []
        candidates = page.items
        if intent.cities and intent.remote:
            candidates = [
                job
                for job in candidates
                if any(
                    location.get("city") in intent.cities
                    for location in job.get("locations", [])
                )
                or job.get("remote_mode") in {"remote", "onsite_or_remote"}
            ]
        for job in candidates:
            score = score_job(job, preferences)
            if score.label == "incompatible":
                continue
            ranked.append(
                (
                    {
                        **job,
                        "match": {
                            "score": score.score,
                            "coverage": score.coverage,
                            "label": score.label,
                            "reasons": [reason.__dict__ for reason in score.reasons],
                            "conflicts": score.conflicts,
                        },
                    },
                    score.score,
                )
            )
        ranked.sort(key=lambda item: (-item[1], item[0].get("published_at") or ""))
        jobs = [item[0] for item in ranked[:30]]
        if self.complete is not None and jobs:
            try:
                answer = self.complete(
                    owner_id,
                    [
                        {
                            "role": "system",
                            "content": (
                                '只返回 JSON：{"job_ids": [...]}。'
                                "只能从候选岗位 ID 中选择，不得创造新 ID。"
                            ),
                        },
                        {
                            "role": "user",
                            "content": json.dumps(
                                [
                                    {
                                        "job_id": item["job_id"],
                                        "title": item["title"],
                                        "company": item["company"],
                                    }
                                    for item in jobs
                                ],
                                ensure_ascii=False,
                            )[:12000],
                        },
                    ],
                    max_tokens=400,
                    timeout_seconds=35.0,
                )
                payload = json.loads(
                    re.sub(
                        r"^```(?:json)?\s*|\s*```$",
                        "",
                        answer.strip(),
                        flags=re.I,
                    )
                )
                valid = {item["job_id"] for item in jobs}
                ids = [
                    value
                    for value in payload.get("job_ids", [])
                    if value in valid
                ]
                if ids:
                    by_id = {item["job_id"]: item for item in jobs}
                    jobs = [by_id[value] for value in ids] + [
                        item for item in jobs if item["job_id"] not in ids
                    ]
            except Exception:
                warning = warning or "AI 重排失败，已使用规则排序"
        return AISearchResult(
            intent=intent,
            jobs=jobs,
            mode=mode,
            warning=warning,
        )
