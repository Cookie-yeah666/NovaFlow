from __future__ import annotations

from urllib.parse import quote

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
    text_from_html,
)


@RegisteredConnector.register("lever")
class LeverConnector:
    source_id = "lever"

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        failures: list[SourceFetchError] = []
        for board in self.source.boards:
            url = f"https://api.lever.co/v0/postings/{quote(board, safe='')}?mode=json"
            try:
                payload = self.client.get_json(url)
            except SourceFetchError as exc:
                failures.append(exc)
                continue
            if not isinstance(payload, list):
                failures.append(
                    SourceFetchError(
                        "invalid_response",
                        "Lever 返回结构异常",
                        retryable=True,
                    )
                )
                continue
            for item in payload:
                if not isinstance(item, dict):
                    continue
                job_id = str(item.get("id") or "").strip()
                title = str(item.get("text") or "").strip()
                source_url = str(item.get("hostedUrl") or "").strip()
                if not job_id or not title or not source_url:
                    continue
                categories = item.get("categories") or {}
                description = text_from_html(
                    item.get("descriptionPlain") or item.get("description")
                )
                postings.append(
                    RawPosting(
                        source_id=self.source.source_id,
                        source_job_id=job_id,
                        company=str(item.get("company") or board),
                        title=title,
                        source_url=source_url,
                        apply_url=str(item.get("applyUrl") or source_url),
                        location_raw=categories.get("location"),
                        requirements_text=description,
                        description_excerpt=description,
                        employment_type=categories.get("commitment"),
                        posted_at_raw=(
                            str(item["createdAt"]) if item.get("createdAt") is not None else None
                        ),
                        raw={"board": board, "categories": categories},
                    )
                )
        if failures and not postings:
            raise failures[0]
        return FetchBatch(
            postings=postings,
            complete=not failures,
            truncated_reason="partial_board_failure" if failures else None,
        )
