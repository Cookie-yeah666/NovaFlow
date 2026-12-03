from __future__ import annotations

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
    text_from_html,
)


@RegisteredConnector.register("bytedance")
class ByteDanceConnector:
    """ByteDance campus feed exposed by the official jobs site."""

    source_id = "bytedance"
    page_size = 50
    max_pages = 20

    def __init__(self, source, *, client) -> None:
        self.source = source
        self.client = client

    @staticmethod
    def _name(value: object) -> str | None:
        if isinstance(value, dict):
            name = value.get("name") or value.get("label")
            return str(name).strip() if name else None
        return str(value).strip() if value else None

    def fetch(self) -> FetchBatch:
        postings: list[RawPosting] = []
        headers = {
            "Referer": "https://jobs.bytedance.com/campus/position",
            "portal-channel": "campus",
            "portal-platform": "pc",
            "website-path": "campus",
        }
        offset = 0
        total = 1
        while offset < total and offset < self.page_size * self.max_pages:
            payload = {
                "keyword": "",
                "limit": self.page_size,
                "offset": offset,
                "portal_type": 3,
                "portal_entrance": 1,
                "language": "zh",
            }
            try:
                response = self.client.post_json(
                    "https://jobs.bytedance.com/api/v1/search/job/posts",
                    payload,
                    headers=headers,
                )
            except SourceFetchError:
                raise
            data = response.get("data") if isinstance(response, dict) else None
            if not isinstance(data, dict):
                raise SourceFetchError(
                    "invalid_response",
                    "字节跳动招聘接口返回结构异常",
                    retryable=True,
                )
            items = data.get("job_post_list") or []
            if not isinstance(items, list):
                raise SourceFetchError(
                    "invalid_response",
                    "字节跳动招聘接口岗位列表格式异常",
                    retryable=True,
                )
            total = int(data.get("count") or data.get("total") or len(items))
            for item in items:
                if not isinstance(item, dict):
                    continue
                job_id = str(
                    item.get("id")
                    or item.get("job_post_id")
                    or item.get("position_id")
                    or ""
                ).strip()
                title = str(item.get("title") or item.get("name") or "").strip()
                if not job_id or not title:
                    continue
                city = self._name(item.get("city_info")) or self._name(
                    item.get("city_list")
                )
                description = text_from_html(
                    item.get("description")
                    or item.get("job_description")
                    or item.get("summary")
                )
                requirements = text_from_html(
                    item.get("requirement")
                    or item.get("qualification")
                    or item.get("job_requirement")
                )
                requirement_text = "\n".join(
                    part
                    for part in (
                        f"岗位职责：{description}" if description else "",
                        f"任职要求：{requirements}" if requirements else "",
                    )
                    if part
                )
                recruit_type = item.get("recruit_type") or {}
                employment = None
                if isinstance(recruit_type, dict):
                    parent = recruit_type.get("parent")
                    employment = self._name(recruit_type) or self._name(parent)
                detail_url = (
                    "https://jobs.bytedance.com/campus/position/"
                    f"{job_id}/detail"
                )
                postings.append(
                    RawPosting(
                        source_id=self.source.source_id,
                        source_job_id=job_id,
                        company="字节跳动",
                        title=title,
                        source_url=detail_url,
                        apply_url=detail_url,
                        location_raw=city,
                        requirements_text=requirement_text or None,
                        description_excerpt=description or None,
                        employment_type=employment,
                        posted_at_raw=(
                            str(item.get("publish_time"))
                            if item.get("publish_time") is not None
                            else None
                        ),
                        raw={"offset": offset, "recruit_type": recruit_type},
                    )
                )
            if not items:
                break
            offset += len(items)
        return FetchBatch(postings=postings, complete=True)
