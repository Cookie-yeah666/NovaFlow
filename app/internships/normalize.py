from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from app.internships.catalog import SourceDefinition
from app.internships.models import (
    InternshipJob,
    JobLocation,
    JobSourceLink,
    SalaryPeriod,
)
from app.internships.sources.base import RawPosting


@dataclass(frozen=True)
class SalaryRange:
    raw: str | None
    min: Decimal | None = None
    max: Decimal | None = None
    currency: str | None = None
    period: SalaryPeriod | None = None
    monthly_min: Decimal | None = None
    monthly_max: Decimal | None = None


@dataclass(frozen=True)
class NormalizedPosting:
    job: InternshipJob
    source_link: JobSourceLink
    content_hash: str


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


def _decimal(value: str) -> Decimal:
    try:
        return Decimal(value.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"invalid salary number: {value}") from exc


def parse_salary(text: str | None) -> SalaryRange:
    raw = text.strip() if text and text.strip() else None
    if not raw:
        return SalaryRange(raw=None)
    compact = raw.replace("～", "-").replace("—", "-").replace("–", "-")
    match = re.search(
        r"(\d[\d,]*(?:\.\d+)?)\s*(?:-\s*(\d[\d,]*(?:\.\d+)?))?\s*元?\s*/\s*"
        r"(天|日|小时|时|周|月|年)",
        compact,
    )
    if not match:
        return SalaryRange(raw=raw)
    minimum = _decimal(match.group(1))
    maximum = _decimal(match.group(2)) if match.group(2) else minimum
    unit = match.group(3)
    period: SalaryPeriod = {
        "天": "DAY",
        "日": "DAY",
        "小时": "HOUR",
        "时": "HOUR",
        "周": "WEEK",
        "月": "MONTH",
        "年": "YEAR",
    }[unit]
    multiplier = {
        "DAY": Decimal("21.75"),
        "HOUR": Decimal("174"),
        "WEEK": Decimal("4.33"),
        "MONTH": Decimal("1"),
        "YEAR": Decimal("1") / Decimal("12"),
    }[period]
    return SalaryRange(
        raw=raw,
        min=minimum,
        max=maximum,
        currency="CNY",
        period=period,
        monthly_min=(minimum * multiplier).quantize(Decimal("0.01")),
        monthly_max=(maximum * multiplier).quantize(Decimal("0.01")),
    )


def extract_skills(requirements: str | None) -> tuple[list[str], list[str]]:
    if not requirements:
        return [], []
    segments = [
        segment.strip()
        for segment in re.split(r"[；;。\n]+", requirements)
        if segment.strip()
    ]
    preferred_segments = [
        segment
        for segment in segments
        if re.search(r"(?:优先|加分|优先考虑)", segment)
    ]
    required_segments = [segment for segment in segments if segment not in preferred_segments]

    def matches(texts: list[str]) -> list[str]:
        text = "\n".join(texts)
        return [
            skill
            for skill in _SKILLS
            if re.search(rf"(?<![A-Za-z0-9+#]){re.escape(skill)}(?![A-Za-z0-9+#])", text, re.I)
        ]

    required = matches(required_segments)
    preferred = [skill for skill in matches(preferred_segments) if skill not in required]
    return required, preferred


def _location(raw: str | None) -> tuple[str | None, str | None, str | None, str]:
    if not raw or not raw.strip():
        return None, None, None, "unknown"
    text = re.sub(r"\s+", " ", raw).strip()
    remote = "onsite_or_remote" if "远程" in text else "unknown"
    pieces = [
        re.sub(r"(远程|线上)", "", piece).strip(" /,，")
        for piece in re.split(r"[/、,，|]", text)
    ]
    cities = [
        piece
        for piece in pieces
        if piece and piece not in {"中国", "China"}
    ]
    city = cities[0].split("·")[0].strip() if cities else None
    return city, None, "CN" if city else None, remote


def _strip_admin_suffix(value: str) -> str:
    value = value.strip()
    municipalities = {
        "\u5317\u4eac\u5e02",
        "\u4e0a\u6d77\u5e02",
        "\u5929\u6d25\u5e02",
        "\u91cd\u5e86\u5e02",
    }
    if value in municipalities:
        return value[:-1]
    return re.sub(
        r"(?:\u7701|\u5e02|\u81ea\u6cbb\u533a|\u7279\u522b\u884c\u653f\u533a)$",
        "",
        value,
    )


def parse_locations(raw: str | None) -> list[JobLocation]:
    if not raw or not raw.strip():
        return []
    text = re.sub(r"\s+", " ", raw).strip()
    remote_mode = (
        "onsite_or_remote"
        if re.search(
            r"\u8fdc\u7a0b|\u7ebf\u4e0a|remote",
            text,
            re.I,
        )
        else "unknown"
    )
    locations: list[JobLocation] = []
    seen: set[str] = set()
    for piece in re.split(r"[/;\uff1b\u3001|]", text):
        piece = re.sub(
            r"\u8fdc\u7a0b|\u7ebf\u4e0a|remote",
            "",
            piece,
            flags=re.I,
        ).strip(" ,\uff0c\u3000")
        if not piece or piece.casefold() in {
            "\u4e2d\u56fd",
            "china",
            "\u5168\u56fd",
        }:
            continue
        province = None
        country = None
        if "-" in piece:
            parts = [part.strip() for part in piece.split("-") if part.strip()]
            province_raw = parts[0]
            city_raw = parts[1] if len(parts) >= 2 else parts[0]
            province = _strip_admin_suffix(province_raw) or None
            city_source = (
                province_raw
                if len(parts) == 2
                and re.search(
                    r"(?:\u533a|\u53bf|\u9547)$",
                    city_raw,
                )
                else city_raw
            )
            city = _strip_admin_suffix(city_source) or None
        elif "," in piece:
            parts = [part.strip() for part in piece.split(",") if part.strip()]
            city = _strip_admin_suffix(parts[0]) if parts else None
            if len(parts) >= 2:
                province = parts[-2] or None
                country = parts[-1] if len(parts) >= 3 else None
        else:
            city = _strip_admin_suffix(piece) or None
        if not city:
            continue
        if not country and re.search(r"[\u3400-\u9fff]", city):
            country = "CN"
        key = f"{city}|{province}|{country}"
        if key in seen:
            continue
        seen.add(key)
        locations.append(
            JobLocation(
                raw=piece,
                city=city,
                province=province,
                country=country,
                remote_mode=remote_mode,
            )
        )
    return locations


def _duration_months(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"(\d+)\s*个?月", text)
    return int(match.group(1)) if match else None


def _days_per_week(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"每周\s*(\d+)\s*天", text)
    return int(match.group(1)) if match else None


def normalize_posting(raw: RawPosting, source: SourceDefinition) -> NormalizedPosting:
    salary = parse_salary(raw.salary_raw)
    requirements = raw.requirements_text or raw.description_excerpt
    required_skills, preferred_skills = extract_skills(requirements)
    locations = parse_locations(raw.location_raw)
    primary_location = locations[0] if locations else None
    city = primary_location.city if primary_location else None
    province = primary_location.province if primary_location else None
    country = primary_location.country if primary_location else None
    remote_mode = primary_location.remote_mode if primary_location else "unknown"
    text_for_terms = "\n".join(
        value for value in (raw.description_excerpt, raw.requirements_text) if value
    )
    duration = _duration_months(text_for_terms)
    days = _days_per_week(text_for_terms)
    job_id = hashlib.sha256(
        f"{source.source_id}:{raw.source_job_id}".encode("utf-8")
    ).hexdigest()[:24]
    content_hash = hashlib.sha256(
        "\n".join(
            value or ""
            for value in (
                raw.title,
                raw.company,
                raw.location_raw,
                raw.salary_raw,
                raw.requirements_text,
                raw.description_excerpt,
            )
        ).encode("utf-8")
    ).hexdigest()
    now = datetime.now(UTC).isoformat(timespec="seconds")
    job = InternshipJob(
        job_id=job_id,
        category_id=raw.category_id,
        company=raw.company,
        title=raw.title,
        location_raw=raw.location_raw,
        city=city,
        province=province,
        country=country,
        remote_mode=remote_mode,
        locations=locations,
        salary_raw=salary.raw,
        salary_min=float(salary.min) if salary.min is not None else None,
        salary_max=float(salary.max) if salary.max is not None else None,
        salary_currency=salary.currency,
        salary_period=salary.period,
        monthly_min=float(salary.monthly_min) if salary.monthly_min is not None else None,
        monthly_max=float(salary.monthly_max) if salary.monthly_max is not None else None,
        duration_raw=text_for_terms if duration or days else None,
        duration_months=duration,
        days_per_week=days,
        requirements_text=raw.requirements_text,
        required_skills=required_skills,
        preferred_skills=preferred_skills,
        description_excerpt=raw.description_excerpt,
        published_at=raw.posted_at_raw,
        first_seen_at=now,
        last_seen_at=now,
    )
    link = JobSourceLink(
        source_id=source.source_id,
        source_job_id=raw.source_job_id,
        source_kind=source.source_kind,
        source_url=raw.source_url,
        apply_url=raw.apply_url,
        salary_raw=raw.salary_raw,
        requirements_text=raw.requirements_text,
        description_excerpt=raw.description_excerpt,
        posted_at=raw.posted_at_raw,
        first_seen_at=now,
        last_seen_at=now,
        content_hash=content_hash,
        raw=raw.raw,
    )
    return NormalizedPosting(job=job, source_link=link, content_hash=content_hash)
