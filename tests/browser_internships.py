from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_server(url: str) -> None:
    for _ in range(80):
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"server did not start: {url}")


JOB = {
    "job_id": "job-1",
    "company": "星河智算",
    "title": "AI 应用开发实习生",
    "location_raw": "上海 / 远程",
    "city": "上海",
    "remote_mode": "onsite_or_remote",
    "salary_raw": "260-350元/天",
    "salary_min": 260,
    "salary_max": 350,
    "duration_raw": "3-6 个月",
    "duration_months": 3,
    "days_per_week": 4,
    "education": "本科及以上",
    "requirements_text": "熟悉 Python；RAG 项目经验优先。",
    "required_skills": ["Python", "RAG"],
    "preferred_skills": ["Agent"],
    "description_excerpt": "参与企业知识库问答产品。",
    "published_at": "2026-12-01T08:00:00+00:00",
    "status": "live",
    "source_links": [
        {
            "source_id": "greenhouse",
            "source_job_id": "123",
            "source_url": "https://example.com/jobs/123",
            "apply_url": "https://example.com/jobs/123",
            "last_seen_at": "2026-12-02T00:00:00+00:00",
            "verification_status": "live",
        }
    ],
}


def run() -> None:
    port = free_port()
    data_dir = Path(tempfile.mkdtemp(prefix="studyforge-internships-browser-"))
    env = os.environ.copy()
    env.update(
        {
            "STUDYFORGE_DATA_DIR": str(data_dir),
            "STUDYFORGE_INTERNSHIP_HUB_ENABLED": "true",
            "STUDYFORGE_JUDGE_DEMO_SEED_ENABLED": "false",
            "STUDYFORGE_AUTH_ENABLED": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    stored_preferences: dict = {}
    try:
        wait_for_server(f"http://127.0.0.1:{port}/api/v1/health")
        page_url = f"http://127.0.0.1:{port}/app#/internships"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                executable_path=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            )
            page = browser.new_page(viewport={"width": 1440, "height": 960})

            def route_api(route):
                url = route.request.url
                if "/api/v1/health" in url:
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "status": "ok",
                                "features": [
                                    "library.delete",
                                    "library.qa",
                                    "internships.hub",
                                ],
                            }
                        ),
                    )
                    return
                if url.endswith("/api/v1/internships/categories"):
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "items": [
                                    {
                                        "id": "computer",
                                        "label": "计算机",
                                        "enabled": True,
                                        "live_jobs": 1,
                                        "sources": 1,
                                        "companies": 1,
                                        "requirements_completeness": 1.0,
                                        "official_link_completeness": 1.0,
                                        "minimum_coverage_reached": False,
                                    },
                                    {
                                        "id": "finance",
                                        "label": "金融与财会",
                                        "enabled": False,
                                        "live_jobs": 23,
                                        "sources": 2,
                                        "companies": 1,
                                        "requirements_completeness": 1.0,
                                        "official_link_completeness": 1.0,
                                        "minimum_coverage_reached": False,
                                    },
                                ]
                            }
                        ),
                    )
                    return
                if url.endswith("/api/v1/internships/preferences"):
                    if route.request.method == "PUT":
                        stored_preferences.clear()
                        stored_preferences.update(
                            json.loads(route.request.post_data or "{}")
                        )
                        stored_preferences["updated_at"] = (
                            "2026-12-03T00:00:00+00:00"
                        )
                        route.fulfill(
                            status=200,
                            content_type="application/json",
                            body=json.dumps(stored_preferences),
                        )
                    else:
                        route.fulfill(
                            status=200,
                            content_type="application/json",
                            body=json.dumps(
                                stored_preferences
                                or {
                                    "category_id": "computer",
                                    "major_detail": "",
                                    "study_year": "",
                                    "skills": [],
                                    "roles": [],
                                    "cities": [],
                                    "remote_preference": "any",
                                    "salary_min": None,
                                    "salary_period": "DAY",
                                    "duration_months_min": None,
                                    "days_per_week_max": None,
                                    "additional_notes": "",
                                    "last_query": "",
                                }
                            ),
                        )
                    return
                if "/api/v1/internships/jobs/job-1/save" in url:
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"saved": True, "job_id": "job-1"}),
                    )
                    return
                if "/api/v1/internships/jobs/job-1" in url:
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(JOB),
                    )
                    return
                if "/api/v1/internships/jobs" in url:
                    offset = int(
                        parse_qs(urlparse(url).query).get("offset", ["0"])[0]
                    )
                    items = [JOB]
                    if offset >= 20:
                        items = [
                            {
                                **JOB,
                                "job_id": "job-2",
                                "title": "数据分析实习生",
                            }
                        ]
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "items": items,
                                "total": 21,
                                "limit": 20,
                                "offset": offset,
                                "last_refreshed_at": "2026-12-02T00:00:00+00:00",
                                "cache_state": "fresh",
                                "source_summary": {"greenhouse": "healthy"},
                            }
                        ),
                    )
                    return
                if url.endswith("/api/v1/internships/ai/search"):
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "intent": {
                                    "roles": ["AI 应用"],
                                    "cities": ["上海"],
                                    "remote": True,
                                    "salary_min": 200,
                                    "skills": ["Python", "RAG"],
                                },
                                "jobs": [JOB],
                                "mode": "ai",
                                "warning": None,
                            }
                        ),
                    )
                    return
                if url.endswith("/api/v1/internships/intent/parse"):
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "intent": {
                                    "major_family_id": "computer",
                                    "major_detail": "计算机科学与技术",
                                    "study_year": "大二",
                                    "roles": ["AI 应用"],
                                    "cities": ["上海"],
                                    "remote": True,
                                    "remote_preference": "accepted",
                                    "salary_min": 200,
                                    "salary_period": "DAY",
                                    "skills": ["Python", "RAG"],
                                },
                                "tags": [
                                    {
                                        "type": "major",
                                        "value": "computer",
                                        "label": "计算机",
                                        "removable": False,
                                    },
                                    {
                                        "type": "city",
                                        "value": "上海",
                                        "label": "上海",
                                        "removable": True,
                                    },
                                    {
                                        "type": "skill",
                                        "value": "Python",
                                        "label": "Python",
                                        "removable": True,
                                    },
                                ],
                                "mode": "rules",
                                "warning": None,
                            }
                        ),
                    )
                    return
                if url.endswith("/api/v1/internships/ai/jobs"):
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "intent": json.loads(route.request.post_data or "{}"),
                                "tags": [],
                                "jobs": [JOB],
                                "mode": "rules",
                                "warning": None,
                            }
                        ),
                    )
                    return
                route.continue_()

            page.route("**/api/v1/**", route_api)
            page.goto(page_url, wait_until="networkidle")
            page.evaluate(
                """
                () => {
                  const overlay = document.querySelector('#page-overlay');
                  if (overlay) {
                    overlay.classList.remove('is-open');
                    overlay.setAttribute('hidden', '');
                    overlay.style.display = 'none';
                  }
                }
                """
            )

            expect(page.locator('.nav-item[data-view="internships"]')).to_be_visible()
            expect(page.locator('[data-internship-tab="discover"]')).to_be_visible()
            expect(page.locator('[data-internship-tab="saved"]')).to_be_visible()
            expect(page.locator("[data-first-run-guide]")).to_be_visible()
            expect(page.locator("[data-preferences-form]")).to_be_visible()
            expect(
                page.locator('#internship-opportunity-category option[value="finance"]')
            ).to_contain_text("金融与财会 · 23")
            expect(
                page.locator('#internship-opportunity-category option[value="finance"]')
            ).to_be_disabled()
            expect(page.locator("text=投递")).to_have_count(0)
            expect(page.locator(".internship-job-row[data-job-id='job-1']")).to_be_visible()
            expect(page.locator(".internship-job-row")).to_contain_text("260-350元/天")
            expect(page.locator(".internship-job-row")).to_contain_text("Python")
            expect(page.locator("[data-load-more]")).to_be_visible()
            page.locator("[data-load-more]").click()
            expect(page.locator(".internship-job-row[data-job-id='job-2']")).to_be_visible()

            page.locator("[data-filter-city]").select_option("上海")
            page.locator("[data-internship-search]").fill("RAG")
            page.locator("[data-internship-search]").press("Enter")
            expect(page.locator(".internship-filter-chip").first).to_contain_text("上海")
            assert page.evaluate(
                "() => new URLSearchParams(location.hash.split('?')[1] || '').get('city')"
            ) == "上海"
            assert page.evaluate(
                "() => new URLSearchParams(location.hash.split('?')[1] || '').get('q')"
            ) == "RAG"
            page.reload(wait_until="networkidle")
            page.evaluate(
                """
                () => {
                  const overlay = document.querySelector('#page-overlay');
                  if (overlay) {
                    overlay.classList.remove('is-open');
                    overlay.setAttribute('hidden', '');
                    overlay.style.display = 'none';
                  }
                }
                """
            )
            expect(page.locator("[data-filter-city]")).to_have_value("上海")
            expect(page.locator("[data-internship-search]")).to_have_value("RAG")

            page.locator("[data-internship-ai-toggle]").click()
            page.locator("[data-internship-ai-input]").fill(
                "我在上海或远程，做 AI 应用，会 Python 和 RAG，日薪至少 200"
            )
            page.locator("[data-internship-ai-submit]").click()
            expect(
                page.locator(".internship-intent .internship-intent-chip").first
            ).to_contain_text("计算机")
            expect(page.locator(".internship-job-row")).to_have_count(1)
            assert page.evaluate(
                "() => new URLSearchParams(location.hash.split('?')[1] || '').get('salary_min')"
            ) == "200"
            page.locator('[data-clear-intent="city:上海"]').click()
            expect(page.locator('[data-clear-intent="city:上海"]')).to_have_count(0)
            expect(page.locator("[data-filter-city]")).to_have_value("全部城市")

            page.locator("[data-save-preferences]").click()
            expect(page.locator(".toast")).to_contain_text("已保存")
            page.reload(wait_until="networkidle")
            page.evaluate(
                """
                () => {
                  const overlay = document.querySelector('#page-overlay');
                  if (overlay) {
                    overlay.classList.remove('is-open');
                    overlay.setAttribute('hidden', '');
                    overlay.style.display = 'none';
                  }
                }
                """
            )
            expect(page.locator("[data-filter-city]")).to_have_value("全部城市")
            expect(page.locator("[data-profile-salary]")).to_have_value("200")
            expect(page.locator("[data-first-run-guide]")).to_have_count(0)

            page.locator(".internship-job-row [data-open-job='job-1']").click()
            expect(page.locator(".internship-detail")).to_be_visible()
            expect(page.locator(".internship-detail")).to_contain_text("对我们的要求")
            page.locator(".internship-detail [data-close-detail]").click()

            page.locator("[data-save-job='job-1']").click()
            expect(page.locator("[data-save-job='job-1']")).to_contain_text("已收藏")

            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(150)
            expect(page.locator("[data-filter-toggle]")).to_be_visible()
            page.locator("[data-filter-toggle]").click()
            assert page.locator(".internship-filters").evaluate(
                "element => element.classList.contains('is-open')"
            )
            page.locator(".internship-filters-close").click()
            assert not page.locator(".internship-filters").evaluate(
                "element => element.classList.contains('is-open')"
            )
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth > window.innerWidth"
            )
            assert overflow is False
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    run()
