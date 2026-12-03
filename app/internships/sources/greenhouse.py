from __future__ import annotations

from urllib.parse import quote

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
    text_from_html,
)


@RegisteredConnector.register("greenhouse")
class GreenhouseConnector:
    source_id = "greenhouse"

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        failures: list[SourceFetchError] = []
        for board in self.source.boards:
            url = (
                f"https://boards-api.greenhouse.io/v1/boards/{quote(board, safe='')}"
                "/jobs?content=true"
            )
            try:
                payload = self.client.get_json(url)
            except SourceFetchError as exc:
                failures.append(exc)
                continue
            if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                failures.append(
                    SourceFetchError(
                        "invalid_response",
                        "Greenhouse 返回结构异常",
                        retryable=True,
                    )
                )
                continue
            items = payload["jobs"]
            for item in items:
                if not isinstance(item, dict):
                    continue
                job_id = str(item.get("id") or "").strip()
                title = str(item.get("title") or "").strip()
                source_url = str(item.get("absolute_url") or "").strip()
                if not job_id or not title or not source_url:
                    continue
                description = text_from_html(item.get("content"))
                departments = item.get("departments") or []
                department = next(
                    (
                        str(value.get("name"))
                        for value in departments
                        if isinstance(value, dict) and value.get("name")
                    ),
                    None,
                )
                postings.append(
                    RawPosting(
                        source_id=self.source.source_id,
                        source_job_id=job_id,
                        company=str(item.get("company_name") or board),
                        title=title,
                        source_url=source_url,
                        apply_url=source_url,
                        location_raw=(item.get("location") or {}).get("name"),
                        requirements_text=description,
                        description_excerpt=description,
                        employment_type=department,
                        posted_at_raw=item.get("first_published") or item.get("updated_at"),
                        raw={"board": board, "department": department},
                    )
                )
        if failures and not postings:
            if failures[0].code == "invalid_response":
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
