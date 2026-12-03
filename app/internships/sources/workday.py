from __future__ import annotations

import time
from urllib.parse import quote

from app.internships.sources.base import FetchBatch, RawPosting, RegisteredConnector


@RegisteredConnector.register("workday")
class WorkdayConnector:
    source_id = "workday"

    def __init__(self, source, *, client, page_delay_seconds: float = 0.4) -> None:
        self.source = source
        self.client = client
        self.page_delay_seconds = page_delay_seconds

    def fetch(self) -> FetchBatch:
        tenant = self.source.config.get("tenant", "")
        host = self.source.config.get("host", "")
        site = self.source.config.get("site", "")
        if not tenant or not host or not site:
            raise ValueError("Workday source requires tenant, host and site")
        url = (
            f"https://{host}/wday/cxs/{quote(tenant, safe='')}/"
            f"{quote(site, safe='')}/jobs"
        )
        postings: list[RawPosting] = []
        total: int | None = None
        offset = 0
        while True:
            payload = {
                "appliedFacets": {},
                "limit": 20,
                "offset": offset,
                "searchText": "",
            }
            try:
                data = self.client.post_json(url, payload)
            except Exception:
                return FetchBatch(
                    postings=postings,
                    complete=False,
                    truncated_reason="page_failure",
                )
            if not isinstance(data, dict):
                return FetchBatch(
                    postings=postings,
                    complete=False,
                    truncated_reason="invalid_page",
                )
            total = int(data.get("total") or total or 0)
            items = data.get("jobPostings") or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                path = str(item.get("externalPath") or "").strip()
                title = str(item.get("title") or "").strip()
                if not path or not title:
                    continue
                source_url = f"https://{host}{path}"
                bullets = item.get("bulletFields") or []
                requisition = str(bullets[0]) if bullets else path
                postings.append(
                    RawPosting(
                        source_id=self.source.source_id,
                        source_job_id=requisition,
                        company=self.source.display_name,
                        title=title,
                        source_url=source_url,
                        apply_url=source_url,
                        location_raw=item.get("locationsText"),
                        posted_at_raw=item.get("postedOn"),
                        raw={"tenant": tenant, "site": site, "bulletFields": bullets},
                    )
                )
            offset += len(items)
            if not items or offset >= total:
                break
            if self.page_delay_seconds:
                time.sleep(self.page_delay_seconds)
        return FetchBatch(postings=postings, complete=True)
