from __future__ import annotations

from datetime import datetime

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
    text_from_html,
)


@RegisteredConnector.register("jd")
class JDConnector:
    """JD campus internship feed exposed by the official campus site."""

    source_id = "jd"
    page_size = 50
    max_pages = 20

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    @staticmethod
    def _published_at(value: object) -> str | None:
        try:
            return datetime.fromtimestamp(int(value) / 1000).isoformat()
        except (TypeError, ValueError, OSError):
            return None

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        headers = {
            "Referer": "https://campus.jd.com/",
            "X-Requested-With": "XMLHttpRequest",
        }
        page_index = 0
        total_pages = 1
        while page_index < min(total_pages, self.max_pages):
            payload = {
                "pageSize": self.page_size,
                "pageIndex": page_index,
                "parameter": {
                    "positionName": "",
                    "planIdList": [],
                    "jobDirectionCodeList": [],
                    "workCityCodeList": [],
                    "positionDeptList": [],
                },
            }
            try:
                response = self.client.post_json(
                    "https://campus.jd.com/api/wx/position/page?type=internship",
                    payload,
                    headers=headers,
                )
            except SourceFetchError:
                raise
            body = response.get("body") if isinstance(response, dict) else None
            if not isinstance(body, dict):
                raise SourceFetchError(
                    "invalid_response",
                    "京东招聘接口返回结构异常",
                    retryable=True,
                )
            items = body.get("items") or []
            if not isinstance(items, list):
                raise SourceFetchError(
                    "invalid_response",
                    "京东招聘接口岗位列表格式异常",
                    retryable=True,
                )
            total = int(body.get("totalNumber") or len(items))
            total_pages = max(1, (total + self.page_size - 1) // self.page_size)
            for item in items:
                if not isinstance(item, dict):
                    continue
                job_id = str(
                    item.get("publishId")
                    or item.get("reqId")
                    or ""
                ).strip()
                title = str(item.get("positionName") or "").strip()
                if not job_id or not title:
                    continue
                duties = text_from_html(item.get("workContent")) or ""
                requirements = text_from_html(item.get("qualification")) or ""
                detail = "\n".join(
                    part
                    for part in (
                        f"岗位职责：{duties}" if duties else "",
                        f"任职要求：{requirements}" if requirements else "",
                    )
                    if part
                )
                cities = []
                for requirement in item.get("requirementVoList") or []:
                    if not isinstance(requirement, dict):
                        continue
                    city = str(requirement.get("workCity") or "").strip()
                    if city and city not in cities:
                        cities.append(city)
                detail_url = (
                    "https://campus.jd.com/#/details"
                    f"?type=internship&id={job_id}"
                )
                postings.append(
                    RawPosting(
                        source_id=self.source.source_id,
                        source_job_id=job_id,
                        company="京东",
                        title=title,
                        source_url=detail_url,
                        apply_url=detail_url,
                        location_raw=" / ".join(cities) or None,
                        requirements_text=detail or None,
                        description_excerpt=duties or None,
                        employment_type="Internship",
                        posted_at_raw=self._published_at(item.get("publishTime")),
                        raw={"page_index": page_index},
                    )
                )
            if not items or (page_index + 1) * self.page_size >= total:
                break
            page_index += 1
        return FetchBatch(postings=postings, complete=True)
