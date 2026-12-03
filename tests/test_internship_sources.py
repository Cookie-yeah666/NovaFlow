from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.internships.sources.base import FetchBatch, RawPosting, SourceFetchError
from app.internships.sources.ashby import AshbyConnector
from app.internships.sources.beisen import BeisenConnector
from app.internships.sources.bytedance import ByteDanceConnector
from app.internships.sources.greenhouse import GreenhouseConnector
from app.internships.sources.http import AllowlistedHttpClient
from app.internships.sources.jd import JDConnector
from app.internships.sources.lever import LeverConnector
from app.internships.sources.smartrecruiters import SmartRecruitersConnector
from app.internships.sources.workday import WorkdayConnector


def client_returning(status_code: int, payload: object | None = None) -> AllowlistedHttpClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload, request=request)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, follow_redirects=False)
    return AllowlistedHttpClient(
        {"boards-api.greenhouse.io"},
        client=client,
    )


def test_rejects_url_outside_source_allowlist() -> None:
    client = AllowlistedHttpClient({"boards-api.greenhouse.io"})

    with pytest.raises(SourceFetchError) as exc:
        client.get_json("https://127.0.0.1/private")

    assert exc.value.code == "host_not_allowed"
    assert exc.value.retryable is False


def test_maps_429_to_retryable_error() -> None:
    client = client_returning(429)

    with pytest.raises(SourceFetchError) as exc:
        client.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")

    assert exc.value.code == "rate_limited"
    assert exc.value.retryable is True


def test_maps_timeout_to_retryable_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    allowed = AllowlistedHttpClient({"boards-api.greenhouse.io"}, client=client)

    with pytest.raises(SourceFetchError) as exc:
        allowed.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")

    assert exc.value.code == "timeout"
    assert exc.value.retryable is True


def test_rejects_response_above_size_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"jobs":["' + b"x" * 64 + b'"]}',
            request=request,
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    allowed = AllowlistedHttpClient(
        {"boards-api.greenhouse.io"},
        client=client,
        max_response_bytes=32,
    )

    with pytest.raises(SourceFetchError) as exc:
        allowed.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")

    assert exc.value.code == "response_too_large"
    assert exc.value.retryable is True


def test_retries_one_transient_connection_failure() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("temporary", request=request)
        return httpx.Response(200, json={"jobs": []}, request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    allowed = AllowlistedHttpClient(
        {"boards-api.greenhouse.io"},
        client=client,
        attempts=2,
    )

    payload = allowed.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")

    assert payload == {"jobs": []}
    assert calls == 2


def test_raw_posting_and_fetch_batch_keep_completeness() -> None:
    raw = RawPosting(
        source_id="greenhouse",
        source_job_id="123",
        company="星河智算",
        title="AI 应用开发实习生",
        source_url="https://boards.greenhouse.io/example/jobs/123",
        apply_url="https://boards.greenhouse.io/example/jobs/123",
    )

    batch = FetchBatch(postings=[raw], complete=False, truncated_reason="page_limit")

    assert batch.postings[0].source_job_id == "123"
    assert batch.complete is False
    assert batch.truncated_reason == "page_limit"


def _definition(source_id: str, host: str, board: str):
    from app.internships.catalog import SourceDefinition

    return SourceDefinition(
        source_id=source_id,
        display_name=source_id,
        source_kind="official_api",
        allowed_hosts={host},
        boards=[board],
    )


def _json_client(host: str, payload: object) -> AllowlistedHttpClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload, request=request)

    return AllowlistedHttpClient(
        {host},
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_greenhouse_maps_fields_and_skips_invalid_jobs() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/greenhouse_jobs.json").read_text(encoding="utf-8")
    )
    connector = GreenhouseConnector(
        _definition("greenhouse", "boards-api.greenhouse.io", "example"),
        client=_json_client("boards-api.greenhouse.io", payload),
    )

    batch = connector.fetch()

    assert batch.complete is True
    assert len(batch.postings) == 1
    posting = batch.postings[0]
    assert posting.source_job_id == "123"
    assert posting.location_raw == "Shanghai"
    assert "RAG applications" in (posting.description_excerpt or "")
    assert "<strong>" not in (posting.description_excerpt or "")


def test_greenhouse_unknown_shape_marks_scan_incomplete() -> None:
    connector = GreenhouseConnector(
        _definition("greenhouse", "boards-api.greenhouse.io", "example"),
        client=_json_client(
            "boards-api.greenhouse.io",
            {"unexpected": []},
        ),
    )

    batch = connector.fetch()

    assert batch.complete is False
    assert batch.truncated_reason == "invalid_response"


def test_lever_maps_categories_and_description() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/lever_jobs.json").read_text(encoding="utf-8")
    )
    connector = LeverConnector(
        _definition("lever", "api.lever.co", "example"),
        client=_json_client("api.lever.co", payload),
    )

    batch = connector.fetch()

    assert len(batch.postings) == 1
    assert batch.postings[0].title == "Backend Intern"
    assert batch.postings[0].location_raw == "Beijing"
    assert batch.postings[0].apply_url.endswith("/lever-1")


def test_ashby_maps_public_board() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/ashby_jobs.json").read_text(encoding="utf-8")
    )
    connector = AshbyConnector(
        _definition("ashby", "api.ashbyhq.com", "example"),
        client=_json_client("api.ashbyhq.com", payload),
    )

    batch = connector.fetch()

    assert len(batch.postings) == 1
    assert batch.postings[0].company == "example"
    assert "data pipelines" in (batch.postings[0].description_excerpt or "")


def test_smartrecruiters_accepts_valid_empty_board() -> None:
    connector = SmartRecruitersConnector(
        _definition("smartrecruiters", "api.smartrecruiters.com", "Example"),
        client=_json_client(
            "api.smartrecruiters.com",
            {"offset": 0, "limit": 100, "totalFound": 0, "content": []},
        ),
    )

    batch = connector.fetch()

    assert batch.complete is True
    assert batch.postings == []


def test_smartrecruiters_unknown_shape_marks_scan_incomplete() -> None:
    connector = SmartRecruitersConnector(
        _definition("smartrecruiters", "api.smartrecruiters.com", "Example"),
        client=_json_client(
            "api.smartrecruiters.com",
            {"unexpected": []},
        ),
    )

    batch = connector.fetch()

    assert batch.complete is False
    assert batch.truncated_reason == "invalid_response"


def test_smartrecruiters_maps_released_job() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/smartrecruiters_jobs.json").read_text(
            encoding="utf-8"
        )
    )
    connector = SmartRecruitersConnector(
        _definition("smartrecruiters", "api.smartrecruiters.com", "Example"),
        client=_json_client("api.smartrecruiters.com", payload),
    )

    batch = connector.fetch()

    assert len(batch.postings) == 1
    assert batch.postings[0].title == "Platform Intern"
    assert batch.postings[0].source_job_id == "sr-1"
    assert batch.postings[0].source_url.startswith(
        "https://jobs.smartrecruiters.com/Example/"
    )


def test_jd_maps_official_internship_api() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/jd_jobs.json").read_text(encoding="utf-8")
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload, request=request)

    connector = JDConnector(
        _definition("jd", "campus.jd.com", "internship"),
        client=AllowlistedHttpClient(
            {"campus.jd.com"},
            client=httpx.Client(transport=httpx.MockTransport(handler)),
        ),
    )

    batch = connector.fetch()

    assert b'"pageIndex":0' in requests[0].content
    assert requests[0].headers["referer"] == "https://campus.jd.com/"
    assert len(batch.postings) == 1
    posting = batch.postings[0]
    assert posting.title == "算法实习生"
    assert posting.employment_type == "Internship"
    assert posting.location_raw == "北京 / 上海"
    assert "熟悉 Python" in (posting.requirements_text or "")
    assert posting.source_url.startswith("https://campus.jd.com/#/details")


def test_bytedance_maps_official_campus_api() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/bytedance_jobs.json").read_text(
            encoding="utf-8"
        )
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload, request=request)

    connector = ByteDanceConnector(
        _definition("bytedance", "jobs.bytedance.com", "campus"),
        client=AllowlistedHttpClient(
            {"jobs.bytedance.com"},
            client=httpx.Client(transport=httpx.MockTransport(handler)),
        ),
    )

    batch = connector.fetch()

    assert requests[0].headers["portal-channel"] == "campus"
    assert b'"portal_type":3' in requests[0].content
    assert len(batch.postings) == 1
    posting = batch.postings[0]
    assert posting.title == "后端开发实习生"
    assert posting.location_raw == "北京"
    assert posting.employment_type == "实习"
    assert "熟悉 Go" in (posting.requirements_text or "")
    assert posting.source_url.endswith("/bd-intern-1/detail")


def test_workday_posts_pages_and_marks_complete() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/workday_jobs.json").read_text(encoding="utf-8")
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload, request=request)

    client = AllowlistedHttpClient(
        {"nvidia.wd5.myworkdayjobs.com"},
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    source = _definition("workday", "nvidia.wd5.myworkdayjobs.com", "")
    source.config = {
        "tenant": "nvidia",
        "host": "nvidia.wd5.myworkdayjobs.com",
        "site": "NVIDIAExternalCareerSite",
    }
    connector = WorkdayConnector(source, client=client, page_delay_seconds=0)

    batch = connector.fetch()

    assert len(batch.postings) == 1
    assert batch.complete is True
    assert requests[0].method == "POST"
    assert b'"limit":20' in requests[0].content


def test_workday_failed_page_is_not_treated_as_complete() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                200,
                json={
                    "total": 40,
                    "jobPostings": [
                        {
                            "title": "First",
                            "externalPath": "/job/first",
                            "locationsText": "Shanghai",
                        }
                    ],
                },
                request=request,
            )
        return httpx.Response(503, request=request)

    source = _definition("workday", "nvidia.wd5.myworkdayjobs.com", "")
    source.config = {
        "tenant": "nvidia",
        "host": "nvidia.wd5.myworkdayjobs.com",
        "site": "NVIDIAExternalCareerSite",
    }
    connector = WorkdayConnector(
        source,
        client=AllowlistedHttpClient(
            {"nvidia.wd5.myworkdayjobs.com"},
            client=httpx.Client(transport=httpx.MockTransport(handler)),
        ),
        page_delay_seconds=0,
    )

    batch = connector.fetch()

    assert len(batch.postings) == 1
    assert batch.complete is False
    assert batch.truncated_reason == "page_failure"


def test_beisen_posts_public_page_query_and_maps_requirements() -> None:
    payload = __import__("json").loads(
        Path("tests/fixtures/internships/beisen_jobs.json").read_text(encoding="utf-8")
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload, request=request)

    source = _definition("beisen", "ubtrobot.zhiye.com", "ubtrobot")
    connector = BeisenConnector(
        source,
        client=AllowlistedHttpClient(
            {"ubtrobot.zhiye.com"},
            client=httpx.Client(transport=httpx.MockTransport(handler)),
        ),
    )

    batch = connector.fetch()

    assert requests[0].method == "POST"
    assert b'"PageIndex":0' in requests[0].content
    assert len(batch.postings) == 1
    assert batch.postings[0].title == "算法实习生"
    assert "视觉算法" in (batch.postings[0].requirements_text or "")
