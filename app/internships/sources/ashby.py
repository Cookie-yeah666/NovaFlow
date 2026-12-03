from __future__ import annotations

from urllib.parse import quote

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
    text_from_html,
)


@RegisteredConnector.register("ashby")
class AshbyConnector:
    source_id = "ashby"

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        failures: list[SourceFetchError] = []
        for board in self.source.boards:
            url = f"https://api.ashbyhq.com/posting-api/job-board/{quote(board, safe='')}"
            try:
                payload = self.client.get_json(url)
            except SourceFetchError as exc:
                failures.append(exc)
                continue
            if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                failures.append(
                    SourceFetchError(
                        "invalid_response",
                        "Ashby 返回结构异常",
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
                source_url = str(item.get("jobUrl") or item.get("applyUrl") or "").strip()
                if not job_id or not title or not source_url:
                    continue
                description = text_from_html(
                    item.get("descriptionHtml") or item.get("description")
                )
                postings.append(
                    RawPosting(
                        source_id=self.source.source_id,
                        source_job_id=job_id,
                        company=str(item.get("companyName") or board),
                        title=title,
                        source_url=source_url,
                        apply_url=str(item.get("applyUrl") or source_url),
                        location_raw=item.get("location"),
                        requirements_text=description,
                        description_excerpt=description,
                        employment_type=item.get("employmentType"),
                        posted_at_raw=item.get("publishedAt"),
                        raw={
                            "board": board,
                            "isRemote": item.get("isRemote"),
                            "workplaceType": item.get("workplaceType"),
                        },
                    )
                )
        if failures and not postings:
            raise failures[0]
        return FetchBatch(
            postings=postings,
            complete=not failures,
            truncated_reason="partial_board_failure" if failures else None,
        )
