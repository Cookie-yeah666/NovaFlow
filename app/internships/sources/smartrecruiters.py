from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from app.internships.filters import is_internship_opportunity
from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
    text_from_html,
)


@RegisteredConnector.register("smartrecruiters")
class SmartRecruitersConnector:
    source_id = "smartrecruiters"
    detail_workers = 6

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    def _enrich_detail(self, board: str, posting: RawPosting) -> RawPosting:
        detail_url = (
            "https://api.smartrecruiters.com/v1/companies/"
            f"{quote(board, safe='')}/postings/"
            f"{quote(posting.source_job_id, safe='')}"
        )
        try:
            payload = self.client.get_json(detail_url)
        except SourceFetchError:
            return posting
        if not isinstance(payload, dict):
            return posting
        sections = ((payload.get("jobAd") or {}).get("sections") or {})
        description = text_from_html(
            (sections.get("jobDescription") or {}).get("text")
        )
        qualifications = text_from_html(
            (sections.get("qualifications") or {}).get("text")
        )
        additional = text_from_html(
            (sections.get("additionalInformation") or {}).get("text")
        )
        requirements = "\n".join(
            part
            for part in (
                f"任职要求：{qualifications}" if qualifications else "",
                f"补充信息：{additional}" if additional else "",
            )
            if part
        )
        location = payload.get("location") or {}
        location_text = str(
            location.get("fullLocation")
            or posting.location_raw
            or ""
        ).strip()
        if location.get("remote"):
            location_text = f"{location_text} / 远程".strip(" /")
        return posting.model_copy(
            update={
                "source_url": str(payload.get("postingUrl") or posting.source_url),
                "apply_url": str(payload.get("applyUrl") or posting.apply_url),
                "location_raw": location_text or posting.location_raw,
                "requirements_text": requirements or posting.requirements_text,
                "description_excerpt": description or posting.description_excerpt,
            }
        )

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        failures: list[SourceFetchError] = []
        for board in self.source.boards:
            offset = 0
            while True:
                url = (
                    "https://api.smartrecruiters.com/v1/companies/"
                    f"{quote(board, safe='')}/postings?limit=100&offset={offset}"
                )
                try:
                    payload = self.client.get_json(url)
                except SourceFetchError as exc:
                    failures.append(exc)
                    break
                if (
                    not isinstance(payload, dict)
                    or not isinstance(payload.get("content"), list)
                ):
                    failures.append(
                        SourceFetchError(
                            "invalid_response",
                            "SmartRecruiters 返回结构异常",
                            retryable=True,
                        )
                    )
                    break
                content = payload["content"]
                total = int(payload.get("totalFound", len(content)))
                for item in content:
                    if not isinstance(item, dict):
                        continue
                    job_id = str(item.get("id") or "").strip()
                    title = str(item.get("name") or "").strip()
                    if not job_id or not title:
                        continue
                    source_url = (
                        "https://jobs.smartrecruiters.com/"
                        f"{quote(board, safe='')}/{quote(job_id, safe='')}"
                    )
                    location = item.get("location") or {}
                    parts = [
                        str(location.get("city") or "").strip(),
                        str(location.get("region") or "").strip(),
                        str(location.get("country") or "").strip(),
                    ]
                    company = board
                    if isinstance(item.get("company"), dict):
                        company = str(item["company"].get("name") or board)
                    employment = item.get("typeOfEmployment")
                    experience = item.get("experienceLevel")
                    postings.append(
                        RawPosting(
                            source_id=self.source.source_id,
                            source_job_id=job_id,
                            company=company,
                            title=title,
                            source_url=source_url,
                            apply_url=f"{source_url}?oga=true",
                            location_raw=", ".join(part for part in parts if part),
                            employment_type=(
                                experience.get("label")
                                if isinstance(experience, dict)
                                else (
                                    employment.get("label")
                                    if isinstance(employment, dict)
                                    else None
                                )
                            ),
                            posted_at_raw=item.get("releasedDate"),
                            raw={"board": board, "department": item.get("department")},
                        )
                    )
                offset += len(content)
                if not content or offset >= total:
                    break
        candidates = [
            (posting.raw["board"], posting)
            for posting in postings
            if is_internship_opportunity(
                posting.title,
                posting.employment_type,
            )
        ]
        if candidates:
            with ThreadPoolExecutor(max_workers=self.detail_workers) as executor:
                enriched = list(
                    executor.map(
                        lambda pair: self._enrich_detail(pair[0], pair[1]),
                        candidates,
                    )
                )
            by_id = {posting.source_job_id: posting for posting in enriched}
            postings = [
                by_id.get(posting.source_job_id, posting)
                for posting in postings
            ]
        if failures and not postings:
            if any(item.code == "invalid_response" for item in failures):
                return FetchBatch(
                    postings=[],
                    complete=False,
                    truncated_reason="invalid_response",
                )
            raise failures[0]
        return FetchBatch(
            postings=postings,
            complete=not failures,
            truncated_reason="partial_board_failure" if failures else None,
        )
