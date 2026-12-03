from __future__ import annotations

from urllib.parse import quote

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
)


@RegisteredConnector.register("beisen")
class BeisenConnector:
    source_id = "beisen"
    page_size = 100

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        failures: list[SourceFetchError] = []
        for board in self.source.boards:
            host = f"{board}.zhiye.com"
            url = f"https://{host}/api/Jobad/GetJobAdPageList"
            page_index = 0
            complete = True
            while True:
                payload = {
                    "PageIndex": page_index,
                    "PageSize": self.page_size,
                    "Category": ["2"],
                    "KeyWords": "",
                    "SpecialType": 0,
                    "PortalId": "",
                    "DisplayFields": ["Category", "Kind", "LocId", "PostDate"],
                }
                try:
                    data = self.client.post_json(url, payload)
                except SourceFetchError as exc:
                    failures.append(exc)
                    complete = False
                    break
                if not isinstance(data, dict) or data.get("Code") != 200:
                    failures.append(
                        SourceFetchError(
                            "invalid_response",
                            "北森岗位接口返回非 200",
                            retryable=True,
                        )
                    )
                    complete = False
                    break
                rows = data.get("Data") or []
                if not isinstance(rows, list):
                    complete = False
                    failures.append(
                        SourceFetchError(
                            "invalid_response",
                            "北森岗位接口返回格式异常",
                            retryable=False,
                        )
                    )
                    break
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    job_id = str(item.get("Id") or "").strip()
                    title = str(item.get("JobAdName") or "").strip()
                    if not job_id or not title:
                        continue
                    locations = item.get("LocNames") or []
                    location = " / ".join(
                        str(value).strip() for value in locations if str(value).strip()
                    )
                    duty = str(item.get("Duty") or "").strip()
                    requirement = str(item.get("Require") or "").strip()
                    text_parts = [
                        part
                        for part in (
                            duty,
                            f"任职要求：{requirement}" if requirement else "",
                        )
                        if part
                    ]
                    detail_url = (
                        f"https://{host}/campus/detail?jobAdId={quote(job_id, safe='')}"
                    )
                    postings.append(
                        RawPosting(
                            source_id=self.source.source_id,
                            source_job_id=job_id,
                            company=self.source.display_name,
                            title=title,
                            source_url=detail_url,
                            apply_url=detail_url,
                            location_raw=location,
                            requirements_text="\n".join(text_parts) or None,
                            description_excerpt="\n".join(text_parts)[:2000] or None,
                            posted_at_raw=item.get("PostDate"),
                            raw={"board": board, "category": item.get("Category")},
                        )
                    )
                page_index += 1
                reported_total = data.get("Total") or data.get("Count")
                if not rows or len(rows) < self.page_size:
                    break
                if reported_total is not None and len(postings) >= int(reported_total):
                    break
            if not complete:
                break
        if failures and not postings:
            raise failures[0]
        return FetchBatch(
            postings=postings,
            complete=not failures,
            truncated_reason="partial_board_failure" if failures else None,
        )
