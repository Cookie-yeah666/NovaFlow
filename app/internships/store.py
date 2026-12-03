from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from dataclasses import dataclass

from app.internships.normalize import NormalizedPosting
from app.internships.models import (
    InternshipJob,
    InternshipPreferences,
    JobFilters,
    JobPage,
    JobSourceLink,
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


class InternshipStore:
    """SQLite persistence for shared jobs and owner-scoped user state."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            self._initialize(db)
            self._recover_interrupted_syncs(db)

    @staticmethod
    def _recover_interrupted_syncs(db: sqlite3.Connection) -> None:
        cutoff = (
            datetime.now(UTC) - timedelta(minutes=15)
        ).isoformat(timespec="seconds")
        db.execute(
            """
            UPDATE internship_sync_runs
            SET status='failed', finished_at=?,
                error='sync_interrupted'
            WHERE status='running' AND started_at < ?
            """,
            (_now(), cutoff),
        )
        db.execute(
            """
            UPDATE internship_source_health
            SET state=CASE
                    WHEN last_success_at IS NOT NULL THEN 'healthy'
                    ELSE 'unknown'
                END,
                last_error=CASE
                    WHEN last_success_at IS NOT NULL THEN NULL
                    ELSE 'sync_interrupted'
                END,
                updated_at=?
            WHERE state='syncing' AND updated_at < ?
            """,
            (_now(), cutoff),
        )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _initialize(db: sqlite3.Connection) -> None:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS internship_sources (
                source_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS internship_jobs (
                job_id TEXT PRIMARY KEY,
                category_id TEXT NOT NULL DEFAULT 'computer',
                company TEXT NOT NULL,
                title TEXT NOT NULL,
                location_raw TEXT,
                remote_mode TEXT NOT NULL DEFAULT 'unknown',
                salary_raw TEXT,
                salary_min REAL,
                salary_max REAL,
                salary_currency TEXT,
                salary_period TEXT,
                monthly_min REAL,
                monthly_max REAL,
                duration_raw TEXT,
                duration_months INTEGER,
                days_per_week INTEGER,
                start_date_raw TEXT,
                deadline TEXT,
                education TEXT,
                graduation_years_json TEXT NOT NULL DEFAULT '[]',
                requirements_text TEXT,
                description_excerpt TEXT,
                published_at TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'live',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS internship_job_source_links (
                source_id TEXT NOT NULL,
                source_job_id TEXT NOT NULL,
                job_id TEXT NOT NULL REFERENCES internship_jobs(job_id),
                source_kind TEXT NOT NULL,
                source_url TEXT NOT NULL,
                apply_url TEXT NOT NULL,
                salary_raw TEXT,
                requirements_text TEXT,
                description_excerpt TEXT,
                posted_at TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                verification_status TEXT NOT NULL,
                consecutive_misses INTEGER NOT NULL DEFAULT 0,
                content_hash TEXT NOT NULL,
                raw_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY (source_id, source_job_id)
            );
            CREATE INDEX IF NOT EXISTS idx_internship_links_job
                ON internship_job_source_links(job_id);
            CREATE TABLE IF NOT EXISTS internship_job_locations (
                job_id TEXT NOT NULL REFERENCES internship_jobs(job_id),
                raw TEXT NOT NULL,
                city TEXT,
                province TEXT,
                country TEXT,
                remote_mode TEXT NOT NULL DEFAULT 'unknown',
                PRIMARY KEY (job_id, raw)
            );
            CREATE TABLE IF NOT EXISTS internship_job_skills (
                job_id TEXT NOT NULL REFERENCES internship_jobs(job_id),
                name TEXT NOT NULL,
                requirement TEXT NOT NULL,
                evidence TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (job_id, name, requirement)
            );
            CREATE TABLE IF NOT EXISTS internship_saved_jobs (
                owner_id TEXT NOT NULL,
                job_id TEXT NOT NULL REFERENCES internship_jobs(job_id),
                note TEXT NOT NULL DEFAULT '',
                saved_at TEXT NOT NULL,
                PRIMARY KEY (owner_id, job_id)
            );
            CREATE TABLE IF NOT EXISTS internship_preferences (
                owner_id TEXT PRIMARY KEY,
                category_id TEXT NOT NULL DEFAULT 'computer',
                major_detail TEXT NOT NULL DEFAULT '',
                study_year TEXT NOT NULL DEFAULT '',
                skills_json TEXT NOT NULL DEFAULT '[]',
                roles_json TEXT NOT NULL DEFAULT '[]',
                cities_json TEXT NOT NULL DEFAULT '[]',
                remote_preference TEXT NOT NULL DEFAULT 'any',
                salary_min REAL,
                salary_period TEXT NOT NULL DEFAULT 'DAY',
                duration_months_min INTEGER,
                days_per_week_max INTEGER,
                additional_notes TEXT NOT NULL DEFAULT '',
                last_query TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS internship_sync_runs (
                run_id TEXT PRIMARY KEY,
                source_id TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                complete INTEGER NOT NULL DEFAULT 0,
                discovered INTEGER NOT NULL DEFAULT 0,
                inserted INTEGER NOT NULL DEFAULT 0,
                updated INTEGER NOT NULL DEFAULT 0,
                stale INTEGER NOT NULL DEFAULT 0,
                closed INTEGER NOT NULL DEFAULT 0,
                error TEXT
            );
            CREATE TABLE IF NOT EXISTS internship_sync_queue (
                source_id TEXT PRIMARY KEY,
                requested_at TEXT NOT NULL,
                requested_by TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS internship_source_health (
                source_id TEXT PRIMARY KEY,
                state TEXT NOT NULL DEFAULT 'unknown',
                last_started_at TEXT,
                last_success_at TEXT,
                last_error TEXT,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                success_streak INTEGER NOT NULL DEFAULT 0,
                lease_owner TEXT,
                lease_until TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS internship_jobs_fts USING fts5(
                job_id UNINDEXED,
                title,
                company,
                requirements_text,
                description_excerpt
            );
            """
        )
        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(internship_job_source_links)")
        }
        if "consecutive_misses" not in columns:
            db.execute(
                "ALTER TABLE internship_job_source_links "
                "ADD COLUMN consecutive_misses INTEGER NOT NULL DEFAULT 0"
            )
        health_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(internship_source_health)")
        }
        if "success_streak" not in health_columns:
            db.execute(
                "ALTER TABLE internship_source_health "
                "ADD COLUMN success_streak INTEGER NOT NULL DEFAULT 0"
            )

    def upsert_source(
        self,
        source_id: str,
        display_name: str,
        source_kind: str,
        *,
        enabled: bool = True,
    ) -> None:
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO internship_sources
                    (source_id, display_name, source_kind, enabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    source_kind=excluded.source_kind,
                    enabled=excluded.enabled,
                    updated_at=excluded.updated_at
                """,
                (source_id, display_name, source_kind, int(enabled), now, now),
            )
            db.execute(
                """
                INSERT INTO internship_source_health
                    (source_id, state, updated_at)
                VALUES (?, 'unknown', ?)
                ON CONFLICT(source_id) DO NOTHING
                """,
                (source_id, now),
            )

    def upsert_job(self, job: dict[str, Any], source_link: dict[str, Any]) -> str:
        job_id = str(job["job_id"])
        source_id = str(source_link["source_id"])
        source_job_id = str(source_link["source_job_id"])
        now = _now()
        existing = self.get_job(job_id)
        first_seen = existing["first_seen_at"] if existing else job.get("first_seen_at", now)
        last_seen = source_link.get("last_seen_at", now)
        with self._connect() as db:
            db.execute(
                """
                INSERT OR IGNORE INTO internship_sources
                    (source_id, display_name, source_kind, enabled, created_at, updated_at)
                VALUES (?, ?, ?, 1, ?, ?)
                """,
                (source_id, source_id, source_link.get("source_kind", "official_api"), now, now),
            )
            db.execute(
                """
                INSERT OR IGNORE INTO internship_source_health
                    (source_id, state, updated_at) VALUES (?, 'unknown', ?)
                """,
                (source_id, now),
            )
            values = {
                "job_id": job_id,
                "category_id": job.get("category_id", "computer"),
                "company": str(job.get("company") or "公司未说明"),
                "title": str(job.get("title") or "岗位未说明"),
                "location_raw": job.get("location_raw"),
                "remote_mode": job.get("remote_mode", "unknown"),
                "salary_raw": job.get("salary_raw"),
                "salary_min": job.get("salary_min"),
                "salary_max": job.get("salary_max"),
                "salary_currency": job.get("salary_currency"),
                "salary_period": job.get("salary_period"),
                "monthly_min": job.get("monthly_min"),
                "monthly_max": job.get("monthly_max"),
                "duration_raw": job.get("duration_raw"),
                "duration_months": job.get("duration_months"),
                "days_per_week": job.get("days_per_week"),
                "start_date_raw": job.get("start_date_raw"),
                "deadline": job.get("deadline"),
                "education": job.get("education"),
                "graduation_years_json": _json(job.get("graduation_years", [])),
                "requirements_text": job.get("requirements_text"),
                "description_excerpt": job.get("description_excerpt"),
                "published_at": job.get("published_at"),
                "first_seen_at": first_seen,
                "last_seen_at": last_seen,
                "status": job.get("status", "live"),
                "created_at": existing["created_at"] if existing else now,
                "updated_at": now,
            }
            columns = ", ".join(values)
            placeholders = ", ".join(f":{key}" for key in values)
            updates = ", ".join(
                f"{key}=excluded.{key}"
                for key in values
                if key not in {"job_id", "created_at", "first_seen_at"}
            )
            db.execute(
                f"""
                INSERT INTO internship_jobs ({columns})
                VALUES ({placeholders})
                ON CONFLICT(job_id) DO UPDATE SET {updates}
                """,
                values,
            )
            db.execute(
                """
                INSERT INTO internship_job_source_links (
                    source_id, source_job_id, job_id, source_kind, source_url,
                    apply_url, salary_raw, requirements_text, description_excerpt,
                    posted_at, first_seen_at, last_seen_at, verification_status,
                    consecutive_misses, content_hash, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(source_id, source_job_id) DO UPDATE SET
                    job_id=excluded.job_id,
                    source_kind=excluded.source_kind,
                    source_url=excluded.source_url,
                    apply_url=excluded.apply_url,
                    salary_raw=excluded.salary_raw,
                    requirements_text=excluded.requirements_text,
                    description_excerpt=excluded.description_excerpt,
                    posted_at=excluded.posted_at,
                    last_seen_at=excluded.last_seen_at,
                    verification_status=excluded.verification_status,
                    consecutive_misses=0,
                    content_hash=excluded.content_hash,
                    raw_json=excluded.raw_json
                """,
                (
                    source_id,
                    source_job_id,
                    job_id,
                    source_link.get("source_kind", "official_api"),
                    source_link["source_url"],
                    source_link.get("apply_url") or source_link["source_url"],
                    source_link.get("salary_raw"),
                    source_link.get("requirements_text"),
                    source_link.get("description_excerpt"),
                    source_link.get("posted_at"),
                    source_link.get("first_seen_at", now),
                    last_seen,
                    source_link.get("verification_status", "live"),
                    source_link.get("content_hash", ""),
                    _json(source_link.get("raw", {})),
                ),
            )
            db.execute("DELETE FROM internship_job_locations WHERE job_id = ?", (job_id,))
            db.execute("DELETE FROM internship_job_skills WHERE job_id = ?", (job_id,))
            locations = job.get("locations") or []
            if locations:
                for location in locations:
                    db.execute(
                        """
                        INSERT INTO internship_job_locations
                            (job_id, raw, city, province, country, remote_mode)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            job_id,
                            location.get("raw") or job.get("location_raw") or "",
                            location.get("city"),
                            location.get("province"),
                            location.get("country"),
                            location.get("remote_mode") or "unknown",
                        ),
                    )
            elif job.get("location_raw"):
                city = job.get("city")
                if not city:
                    first_location = str(job["location_raw"]).split("/")[0].strip()
                    city = first_location if first_location and first_location != "远程" else None
                db.execute(
                    """
                    INSERT INTO internship_job_locations
                        (job_id, raw, city, province, country, remote_mode)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        job["location_raw"],
                        city,
                        job.get("province"),
                        job.get("country"),
                        job.get("remote_mode", "unknown"),
                    ),
                )
            for requirement, key in (
                ("required", "required_skills"),
                ("preferred", "preferred_skills"),
            ):
                for skill in job.get(key, []):
                    db.execute(
                        """
                        INSERT OR IGNORE INTO internship_job_skills
                            (job_id, name, requirement, evidence)
                        VALUES (?, ?, ?, ?)
                        """,
                        (job_id, str(skill), requirement, str(job.get("requirements_text") or "")),
                    )
            db.execute("DELETE FROM internship_jobs_fts WHERE job_id = ?", (job_id,))
            db.execute(
                """
                INSERT INTO internship_jobs_fts
                    (job_id, title, company, requirements_text, description_excerpt)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    job.get("title", ""),
                    job.get("company", ""),
                    job.get("requirements_text", ""),
                    job.get("description_excerpt", ""),
                ),
            )
        return job_id

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM internship_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return self._job_from_row(db, row) if row else None

    def find_job_by_apply_url(self, apply_url: str) -> str | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT job_id FROM internship_job_source_links "
                "WHERE apply_url = ? ORDER BY first_seen_at LIMIT 1",
                (apply_url,),
            ).fetchone()
            return str(row["job_id"]) if row else None

    def list_dedupe_candidates(
        self,
        company: str,
        title: str,
        city: str | None,
        apply_url: str,
    ) -> list[NormalizedPosting]:
        clauses = ["l.apply_url = ?"]
        params: list[Any] = [apply_url]
        if city:
            clauses.append(
                "EXISTS ("
                "SELECT 1 FROM internship_job_locations lc "
                "WHERE lc.job_id=j.job_id AND lc.city=? AND "
                "LOWER(j.company)=LOWER(?) AND LOWER(j.title)=LOWER(?)"
                ")"
            )
            params.extend([city, company, title])
        with self._connect() as db:
            rows = db.execute(
                "SELECT DISTINCT j.* FROM internship_jobs j "
                "JOIN internship_job_source_links l ON l.job_id=j.job_id "
                f"WHERE {' OR '.join(clauses)} "
                "ORDER BY j.first_seen_at",
                params,
            ).fetchall()
            result: list[NormalizedPosting] = []
            for row in rows:
                job_data = self._job_from_row(db, row)
                links = job_data["source_links"]
                if not links:
                    continue
                link = links[0]
                result.append(
                    NormalizedPosting(
                        job=InternshipJob.model_validate(job_data),
                        source_link=JobSourceLink.model_validate(link),
                        content_hash=str(link.get("content_hash") or ""),
                    )
                )
            return result

    def search(self, filters: JobFilters, *, limit: int, offset: int) -> JobPage:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        clauses = ["j.category_id = ?"]
        params: list[Any] = [filters.category_id]
        if not filters.include_closed:
            clauses.append("j.status != 'closed'")
        if not filters.include_stale:
            clauses.append("j.status != 'stale'")
        city_values = filters.cities or ([filters.city] if filters.city else [])
        if city_values:
            placeholders = ",".join("?" for _ in city_values)
            clauses.append(
                "EXISTS (SELECT 1 FROM internship_job_locations l "
                f"WHERE l.job_id=j.job_id AND l.city IN ({placeholders}))"
            )
            params.extend(city_values)
        if filters.remote_only:
            clauses.append("j.remote_mode IN ('remote','onsite_or_remote')")
        if filters.salary_min is not None:
            multiplier = {
                "HOUR": 174.0,
                "DAY": 21.75,
                "WEEK": 4.33,
                "MONTH": 1.0,
                "YEAR": 1 / 12,
            }[filters.salary_period]
            clauses.append(
                "COALESCE("
                "j.monthly_min, "
                "CASE j.salary_period "
                "WHEN 'HOUR' THEN j.salary_min * 174.0 "
                "WHEN 'DAY' THEN j.salary_min * 21.75 "
                "WHEN 'WEEK' THEN j.salary_min * 4.33 "
                "WHEN 'MONTH' THEN j.salary_min "
                "WHEN 'YEAR' THEN j.salary_min / 12.0 END"
                ") >= ?"
            )
            params.append(float(filters.salary_min) * multiplier)
        if filters.duration_months_min is not None:
            clauses.append("j.duration_months >= ?")
            params.append(filters.duration_months_min)
        if filters.days_per_week_max is not None:
            clauses.append("(j.days_per_week IS NULL OR j.days_per_week <= ?)")
            params.append(filters.days_per_week_max)
        for skill in filters.required_skills:
            clauses.append(
                "EXISTS (SELECT 1 FROM internship_job_skills s "
                "WHERE s.job_id=j.job_id AND s.name=? AND s.requirement='required')"
            )
            params.append(skill)
        if filters.query.strip():
            tokens = re.findall(r"[A-Za-z0-9_]+", filters.query)
            tokens = [
                token
                for token in tokens
                if token.upper() not in {"AND", "OR", "NOT", "NEAR"}
            ]
            if tokens:
                clauses.append(
                    "j.job_id IN (SELECT job_id FROM internship_jobs_fts "
                    "WHERE internship_jobs_fts MATCH ?)"
                )
                params.append(" AND ".join(tokens))
            if re.search(r"[\u3400-\u9fff]", filters.query):
                clauses.append(
                    "("
                    "j.title LIKE ? OR j.company LIKE ? "
                    "OR COALESCE(j.requirements_text,'') LIKE ? "
                    "OR COALESCE(j.description_excerpt,'') LIKE ?"
                    ")"
                )
                like_query = f"%{filters.query.strip()}%"
                params.extend([like_query] * 4)
            if not tokens and not re.search(r"[\u3400-\u9fff]", filters.query):
                clauses.append("0")
        where = " AND ".join(clauses)
        order = {
            "salary": "j.monthly_max IS NULL, j.monthly_max DESC, j.published_at DESC",
            "newest": "j.published_at IS NULL, j.published_at DESC, j.updated_at DESC",
            "match": "j.published_at IS NULL, j.published_at DESC",
        }[filters.sort]
        with self._connect() as db:
            total = int(
                db.execute(
                    f"SELECT COUNT(*) FROM internship_jobs j WHERE {where}", params
                ).fetchone()[0]
            )
            rows = db.execute(
                f"SELECT j.* FROM internship_jobs j WHERE {where} "
                f"ORDER BY {order} LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
            last_refreshed = db.execute(
                "SELECT MAX(last_success_at) FROM internship_source_health"
            ).fetchone()[0]
            source_summary = {
                row["source_id"]: row["state"]
                for row in db.execute(
                    "SELECT source_id, state FROM internship_source_health"
                ).fetchall()
            }
            items = [self._job_from_row(db, row) for row in rows]
        return JobPage(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            last_refreshed_at=last_refreshed,
            cache_state="fresh" if last_refreshed else "empty",
            source_summary=source_summary,
        )

    @staticmethod
    def _job_from_row(db: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        job = dict(row)
        job["graduation_years"] = _loads(job.pop("graduation_years_json"), [])
        locations = db.execute(
            "SELECT raw, city, province, country, remote_mode "
            "FROM internship_job_locations WHERE job_id=? ORDER BY raw",
            (job["job_id"],),
        ).fetchall()
        job["locations"] = [dict(item) for item in locations]
        if not job.get("city") and locations:
            job["city"] = locations[0]["city"]
        skills = db.execute(
            "SELECT name, requirement, evidence FROM internship_job_skills "
            "WHERE job_id=? ORDER BY requirement, name",
            (job["job_id"],),
        ).fetchall()
        job["required_skills"] = [
            item["name"] for item in skills if item["requirement"] == "required"
        ]
        job["preferred_skills"] = [
            item["name"] for item in skills if item["requirement"] == "preferred"
        ]
        job["skill_evidence"] = [dict(item) for item in skills]
        links = db.execute(
            "SELECT * FROM internship_job_source_links "
            "WHERE job_id=? ORDER BY last_seen_at DESC",
            (job["job_id"],),
        ).fetchall()
        job["source_links"] = []
        for link_row in links:
            link = dict(link_row)
            link["raw"] = _loads(link.pop("raw_json"), {})
            job["source_links"].append(link)
        return job

    def get_preferences(
        self,
        owner_id: str,
    ) -> InternshipPreferences | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM internship_preferences WHERE owner_id=?",
                (owner_id,),
            ).fetchone()
        if row is None:
            return None
        return InternshipPreferences(
            category_id=row["category_id"],
            major_detail=row["major_detail"],
            study_year=row["study_year"],
            skills=_loads(row["skills_json"], []),
            roles=_loads(row["roles_json"], []),
            cities=_loads(row["cities_json"], []),
            remote_preference=row["remote_preference"],
            salary_min=row["salary_min"],
            salary_period=row["salary_period"],
            duration_months_min=row["duration_months_min"],
            days_per_week_max=row["days_per_week_max"],
            additional_notes=row["additional_notes"],
            last_query=row["last_query"],
            updated_at=row["updated_at"],
        )

    def save_preferences(
        self,
        owner_id: str,
        preferences: InternshipPreferences,
    ) -> InternshipPreferences:
        now = _now()
        saved = preferences.model_copy(update={"updated_at": now})
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO internship_preferences (
                    owner_id, category_id, major_detail, study_year,
                    skills_json, roles_json, cities_json, remote_preference,
                    salary_min, salary_period, duration_months_min,
                    days_per_week_max, additional_notes, last_query, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id) DO UPDATE SET
                    category_id=excluded.category_id,
                    major_detail=excluded.major_detail,
                    study_year=excluded.study_year,
                    skills_json=excluded.skills_json,
                    roles_json=excluded.roles_json,
                    cities_json=excluded.cities_json,
                    remote_preference=excluded.remote_preference,
                    salary_min=excluded.salary_min,
                    salary_period=excluded.salary_period,
                    duration_months_min=excluded.duration_months_min,
                    days_per_week_max=excluded.days_per_week_max,
                    additional_notes=excluded.additional_notes,
                    last_query=excluded.last_query,
                    updated_at=excluded.updated_at
                """,
                (
                    owner_id,
                    saved.category_id,
                    saved.major_detail,
                    saved.study_year,
                    _json(saved.skills),
                    _json(saved.roles),
                    _json(saved.cities),
                    saved.remote_preference,
                    saved.salary_min,
                    saved.salary_period,
                    saved.duration_months_min,
                    saved.days_per_week_max,
                    saved.additional_notes,
                    saved.last_query,
                    now,
                ),
            )
        return saved

    def save_job(self, owner_id: str, job_id: str, note: str = "") -> dict[str, Any]:
        if self.get_job(job_id) is None:
            raise KeyError("岗位不存在")
        saved_at = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO internship_saved_jobs (owner_id, job_id, note, saved_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(owner_id, job_id) DO NOTHING
                """,
                (owner_id, job_id, note, saved_at),
            )
        return {"saved": True, "job_id": job_id, "saved_at": saved_at}

    def remove_saved_job(self, owner_id: str, job_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM internship_saved_jobs WHERE owner_id=? AND job_id=?",
                (owner_id, job_id),
            )
        return cursor.rowcount > 0

    def list_saved_jobs(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT j.*, s.saved_at, s.note
                FROM internship_saved_jobs s
                JOIN internship_jobs j ON j.job_id=s.job_id
                WHERE s.owner_id=? ORDER BY s.saved_at DESC
                """,
                (owner_id,),
            ).fetchall()
            result = []
            for row in rows:
                item = self._job_from_row(db, row)
                item["saved"] = True
                result.append(item)
            return result

    def set_job_status(self, job_id: str, status: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE internship_jobs SET status=?, updated_at=? WHERE job_id=?",
                (status, _now(), job_id),
            )

    def recategorize_jobs(self, classifier) -> dict[str, int]:
        counts: dict[str, int] = {}
        with self._connect() as db:
            rows = db.execute(
                "SELECT job_id, title FROM internship_jobs"
            ).fetchall()
            for row in rows:
                category_id = str(classifier(row["title"]))
                db.execute(
                    """
                    UPDATE internship_jobs
                    SET category_id=?, updated_at=?
                    WHERE job_id=?
                    """,
                    (category_id, _now(), row["job_id"]),
                )
                counts[category_id] = counts.get(category_id, 0) + 1
        return counts

    def finish_source_scan(
        self,
        source_id: str,
        seen_source_job_ids: set[str],
        *,
        complete: bool,
    ) -> "LifecycleResult":
        result = LifecycleResult()
        if not complete:
            return result
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT source_job_id, job_id, verification_status, consecutive_misses
                FROM internship_job_source_links WHERE source_id=?
                """,
                (source_id,),
            ).fetchall()
            affected: set[str] = set()
            for row in rows:
                result.changed += 1
                affected.add(row["job_id"])
                if row["source_job_id"] in seen_source_job_ids:
                    db.execute(
                        """
                        UPDATE internship_job_source_links
                        SET verification_status='live', consecutive_misses=0
                        WHERE source_id=? AND source_job_id=?
                        """,
                        (source_id, row["source_job_id"]),
                    )
                    continue
                misses = int(row["consecutive_misses"] or 0) + 1
                status = "closed" if misses >= 3 else "stale" if misses >= 2 else "live"
                db.execute(
                    """
                    UPDATE internship_job_source_links
                    SET verification_status=?, consecutive_misses=?
                    WHERE source_id=? AND source_job_id=?
                    """,
                    (status, misses, source_id, row["source_job_id"]),
                )
                if row["verification_status"] != status:
                    if status == "stale":
                        result.stale += 1
                    elif status == "closed":
                        result.closed += 1
            for job_id in affected:
                link_states = [
                    item[0]
                    for item in db.execute(
                        "SELECT verification_status FROM internship_job_source_links "
                        "WHERE job_id=?",
                        (job_id,),
                    ).fetchall()
                ]
                if any(state == "live" for state in link_states):
                    job_status = "live"
                elif any(state == "stale" for state in link_states):
                    job_status = "stale"
                else:
                    job_status = "closed"
                db.execute(
                    "UPDATE internship_jobs SET status=?, updated_at=? WHERE job_id=?",
                    (job_status, _now(), job_id),
                )
        return result

    def start_sync_run(self, source_id: str, run_id: str) -> None:
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO internship_sync_runs
                    (run_id, source_id, started_at, status, complete)
                VALUES (?, ?, ?, 'running', 0)
                """,
                (run_id, source_id, now),
            )
            db.execute(
                """
                INSERT INTO internship_source_health
                    (source_id, state, last_started_at, updated_at)
                VALUES (?, 'syncing', ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    state='syncing',
                    last_started_at=excluded.last_started_at,
                    updated_at=excluded.updated_at
                """,
                (source_id, now, now),
            )

    def claim_source_lease(
        self,
        source_id: str,
        owner: str,
        *,
        lease_seconds: int = 300,
    ) -> bool:
        now = datetime.now(UTC)
        lease_until = (now + timedelta(seconds=lease_seconds)).isoformat(
            timespec="seconds"
        )
        with self._connect() as db:
            cursor = db.execute(
                """
                UPDATE internship_source_health
                SET lease_owner=?, lease_until=?, updated_at=?
                WHERE source_id=?
                  AND (
                    lease_owner IS NULL
                    OR lease_owner=?
                    OR lease_until IS NULL
                    OR lease_until < ?
                  )
                """,
                (
                    owner,
                    lease_until,
                    now.isoformat(timespec="seconds"),
                    source_id,
                    owner,
                    now.isoformat(timespec="seconds"),
                ),
            )
        return cursor.rowcount == 1

    def renew_source_lease(
        self,
        source_id: str,
        owner: str,
        *,
        lease_seconds: int = 300,
    ) -> bool:
        now = datetime.now(UTC)
        lease_until = (now + timedelta(seconds=lease_seconds)).isoformat(
            timespec="seconds"
        )
        with self._connect() as db:
            cursor = db.execute(
                """
                UPDATE internship_source_health
                SET lease_until=?, updated_at=?
                WHERE source_id=? AND lease_owner=?
                  AND lease_until >= ?
                """,
                (
                    lease_until,
                    now.isoformat(timespec="seconds"),
                    source_id,
                    owner,
                    now.isoformat(timespec="seconds"),
                ),
            )
        return cursor.rowcount == 1

    def release_source_lease(self, source_id: str, owner: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                """
                UPDATE internship_source_health
                SET lease_owner=NULL, lease_until=NULL, updated_at=?
                WHERE source_id=? AND lease_owner=?
                """,
                (_now(), source_id, owner),
            )
        return cursor.rowcount == 1

    def enqueue_sync_sources(
        self,
        source_ids: set[str] | list[str],
        *,
        requested_by: str,
    ) -> list[str]:
        queued = sorted(set(source_ids))
        with self._connect() as db:
            now = _now()
            for source_id in queued:
                db.execute(
                    """
                    INSERT INTO internship_sync_queue
                        (source_id, requested_at, requested_by)
                    VALUES (?, ?, ?)
                    ON CONFLICT(source_id) DO UPDATE SET
                        requested_at=excluded.requested_at,
                        requested_by=excluded.requested_by
                    """,
                    (source_id, now, requested_by),
                )
        return queued

    def claim_queued_sources(self) -> list[str]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT source_id FROM internship_sync_queue ORDER BY requested_at"
            ).fetchall()
            source_ids = [str(row["source_id"]) for row in rows]
            if source_ids:
                db.executemany(
                    "DELETE FROM internship_sync_queue WHERE source_id=?",
                    [(source_id,) for source_id in source_ids],
                )
        return source_ids

    def finish_sync_run(
        self,
        run_id: str,
        source_id: str,
        *,
        status: str,
        discovered: int,
        inserted: int,
        updated: int,
        stale: int,
        closed: int,
        complete: bool,
        error: str | None = None,
    ) -> None:
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                UPDATE internship_sync_runs SET
                    finished_at=?, status=?, complete=?, discovered=?,
                    inserted=?, updated=?, stale=?, closed=?, error=?
                WHERE run_id=?
                """,
                (
                    now,
                    status,
                    int(complete),
                    discovered,
                    inserted,
                    updated,
                    stale,
                    closed,
                    error,
                    run_id,
                ),
            )
            if status == "ok" and complete:
                db.execute(
                    """
                    UPDATE internship_source_health SET
                        state='healthy',
                        last_success_at=?,
                        last_error=NULL,
                        consecutive_failures=0,
                        success_streak=success_streak + 1,
                        updated_at=?
                    WHERE source_id=?
                    """,
                    (now, now, source_id),
                )
            else:
                db.execute(
                    """
                    UPDATE internship_source_health SET
                        state=CASE WHEN consecutive_failures + 1 >= 3
                                   THEN 'unhealthy' ELSE 'degraded' END,
                        last_error=?,
                        consecutive_failures=consecutive_failures + 1,
                        success_streak=0,
                        updated_at=?
                    WHERE source_id=?
                    """,
                    (error or "partial_scan", now, source_id),
                )

    def source_health(self) -> dict[str, dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM internship_source_health ORDER BY source_id"
            ).fetchall()
            return {row["source_id"]: dict(row) for row in rows}

    def catalog_metrics(self) -> dict[str, Any]:
        now = _now()
        with self._connect() as db:
            total = int(db.execute("SELECT COUNT(*) FROM internship_jobs").fetchone()[0])
            active = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_jobs WHERE status='live'"
                ).fetchone()[0]
            )
            new_24h = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_jobs WHERE first_seen_at >= ?",
                    (now[:10],),
                ).fetchone()[0]
            )
            salary = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_jobs WHERE salary_raw IS NOT NULL "
                    "AND salary_raw != ''"
                ).fetchone()[0]
            )
            requirements = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_jobs "
                    "WHERE requirements_text IS NOT NULL AND requirements_text != ''"
                ).fetchone()[0]
            )
            links = int(
                db.execute("SELECT COUNT(*) FROM internship_job_source_links").fetchone()[0]
            )
            official_links = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_job_source_links "
                    "WHERE apply_url LIKE 'https://%'"
                ).fetchone()[0]
            )
            duplicate_groups = int(
                db.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT company, title, COUNT(*) AS n
                        FROM internship_jobs GROUP BY company, title HAVING n > 1
                    )
                    """
                ).fetchone()[0]
            )
            stale = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_jobs WHERE status='stale'"
                ).fetchone()[0]
            )
            closed = int(
                db.execute(
                    "SELECT COUNT(*) FROM internship_jobs WHERE status='closed'"
                ).fetchone()[0]
            )
        return {
            "total_jobs": total,
            "active_jobs": active,
            "new_24h": new_24h,
            "salary_completeness": salary / total if total else 0.0,
            "requirements_completeness": requirements / total if total else 0.0,
            "official_link_completeness": official_links / links if links else 0.0,
            "duplicate_rate": duplicate_groups / total if total else 0.0,
            "stale_ratio": stale / total if total else 0.0,
            "closed_ratio": closed / total if total else 0.0,
        }

    def category_metrics(self, category_id: str) -> dict[str, Any]:
        with self._connect() as db:
            live_jobs = int(
                db.execute(
                    """
                    SELECT COUNT(*) FROM internship_jobs
                    WHERE category_id=? AND status='live'
                    """,
                    (category_id,),
                ).fetchone()[0]
            )
            companies = int(
                db.execute(
                    """
                    SELECT COUNT(DISTINCT company) FROM internship_jobs
                    WHERE category_id=? AND status='live'
                    """,
                    (category_id,),
                ).fetchone()[0]
            )
            sources = int(
                db.execute(
                    """
                    SELECT COUNT(DISTINCT l.source_id)
                    FROM internship_job_source_links l
                    JOIN internship_jobs j ON j.job_id=l.job_id
                    WHERE j.category_id=? AND j.status='live'
                    """,
                    (category_id,),
                ).fetchone()[0]
            )
            requirements = int(
                db.execute(
                    """
                    SELECT COUNT(*) FROM internship_jobs
                    WHERE category_id=? AND status='live'
                      AND requirements_text IS NOT NULL
                      AND requirements_text != ''
                    """,
                    (category_id,),
                ).fetchone()[0]
            )
            with_official_link = int(
                db.execute(
                    """
                    SELECT COUNT(*) FROM internship_jobs j
                    WHERE j.category_id=? AND j.status='live'
                      AND EXISTS (
                        SELECT 1 FROM internship_job_source_links l
                        WHERE l.job_id=j.job_id
                          AND l.apply_url LIKE 'https://%'
                      )
                    """,
                    (category_id,),
                ).fetchone()[0]
            )
        return {
            "live_jobs": live_jobs,
            "sources": sources,
            "companies": companies,
            "requirements_completeness": (
                requirements / live_jobs if live_jobs else 0.0
            ),
            "official_link_completeness": (
                with_official_link / live_jobs if live_jobs else 0.0
            ),
        }


@dataclass
class LifecycleResult:
    changed: int = 0
    stale: int = 0
    closed: int = 0
