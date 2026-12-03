from __future__ import annotations

import io
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

from app.internships.sources.base import (
    FetchBatch,
    RawPosting,
    RegisteredConnector,
    SourceFetchError,
)


_CHALLENGE_MARKERS = (
    "\u4eba\u673a\u9a8c\u8bc1",
    "\u9a8c\u8bc1\u7801",
    "\u5b89\u5168\u9a8c\u8bc1",
    "\u8bbf\u95ee\u8fc7\u4e8e\u9891\u7e41",
    "\u6ed1\u52a8\u9a8c\u8bc1",
)


def apply_font_mapping(text: str, mapping: dict[str, str]) -> str:
    if not text:
        return ""
    decoded = "".join(mapping.get(char, char) for char in text)
    return re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]",
        "",
        decoded,
    ).strip()


def decode_font_mapping(font_bytes: bytes | None) -> dict[str, str]:
    if not font_bytes:
        return {}
    try:
        from fontTools.ttLib import TTFont

        font = TTFont(io.BytesIO(font_bytes))
        cmap = font.getBestCmap()
    except Exception:
        return {}
    mapping: dict[str, str] = {}
    for codepoint, glyph_name in cmap.items():
        if not 0xE000 <= codepoint <= 0xF8FF:
            continue
        if not glyph_name.startswith("uni"):
            continue
        try:
            mapping[chr(codepoint)] = chr(int(glyph_name[3:], 16))
        except (ValueError, OverflowError):
            continue
    return mapping


def ensure_public_page(status: int | None, html: str) -> None:
    if status in {401, 403, 429}:
        raise SourceFetchError(
            "anti_bot_challenge",
            f"\u5b9e\u4e60\u50e7\u516c\u5f00\u9875\u9762\u8fd4\u56de HTTP {status}",
            retryable=True,
        )
    if any(marker in html for marker in _CHALLENGE_MARKERS):
        raise SourceFetchError(
            "anti_bot_challenge",
            "\u5b9e\u4e60\u50e7\u516c\u5f00\u9875\u9762\u8981\u6c42\u9a8c\u8bc1",
            retryable=True,
        )


def _text(element, mapping: dict[str, str]) -> str:
    if element is None:
        return ""
    return apply_font_mapping(element.text_content() or "", mapping)


def parse_card(
    card,
    mapping: dict[str, str],
    *,
    keyword: str,
) -> RawPosting | None:
    link = card.query_selector('a[href*="/intern/"]')
    if link is None:
        return None
    href = str(link.get_attribute("href") or "").strip()
    if not href:
        return None
    source_url = urljoin("https://www.shixiseng.com", href).split("?")[0]
    parsed = urlparse(source_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "www.shixiseng.com"
        or not parsed.path.startswith("/intern/")
    ):
        return None
    source_job_id = parsed.path.rstrip("/").split("/")[-1]
    if not source_job_id:
        return None
    title = _text(
        card.query_selector(".intern-detail__job a.title"),
        mapping,
    )
    if not title or re.search(r"[\ue000-\uf8ff]", title):
        return None
    company = _text(
        card.query_selector(".intern-detail__company a.title"),
        mapping,
    ) or "\u5b9e\u4e60\u50e7\u4f01\u4e1a"
    if re.search(r"[\ue000-\uf8ff]", company):
        return None
    location = _text(card.query_selector(".city"), mapping) or None
    salary = _text(
        card.query_selector(".salary, .pay, [class*='money']"),
        mapping,
    ) or None
    return RawPosting(
        source_id="shixiseng",
        source_job_id=source_job_id,
        company=company,
        title=title,
        source_url=source_url,
        apply_url=source_url,
        location_raw=location,
        salary_raw=salary,
        employment_type="Internship",
        raw={"keyword": keyword, "page_kind": "public_listing"},
    )


def _enrich_posting(
    page,
    posting: RawPosting,
    mapping: dict[str, str],
) -> RawPosting:
    salary = _text(
        page.query_selector(".job_money, [class*='money']"),
        mapping,
    )
    requirements = ""
    for selector in (
        ".job_detail",
        ".job-content",
        "[class*='detail']",
        "[class*='desc']",
    ):
        element = page.query_selector(selector)
        text = _text(element, mapping)
        if len(text) > 50:
            requirements = text[:12000]
            break
    return posting.model_copy(
        update={
            "salary_raw": salary or posting.salary_raw,
            "requirements_text": requirements or posting.requirements_text,
            "description_excerpt": requirements[:2000] or posting.description_excerpt,
        }
    )


@contextmanager
def _default_page():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise SourceFetchError(
            "browser_unavailable",
            "\u672a\u5b89\u88c5 Playwright",
            retryable=False,
        ) from exc
    with sync_playwright() as playwright:
        launch_options = {"headless": True}
        configured = os.environ.get("STUDYFORGE_EDGE_PATH", "").strip()
        edge_path = Path(
            configured
            or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        )
        if edge_path.exists():
            launch_options["executable_path"] = str(edge_path)
        browser = playwright.chromium.launch(**launch_options)
        context = browser.new_context(
            locale="zh-CN",
            viewport={"width": 1440, "height": 960},
        )
        page = context.new_page()
        try:
            yield page
        finally:
            context.close()
            browser.close()


@RegisteredConnector.register("shixiseng")
class ShixisengConnector:
    source_id = "shixiseng"

    def __init__(self, source, *, client, page_factory=None) -> None:
        del client
        self.source = source
        self.page_factory = page_factory or _default_page

    def _intercept_font(self, page, storage: dict[str, bytes | None]):
        def handler(route):
            try:
                response = route.fetch()
                storage["font"] = response.body()
                route.fulfill(response=response)
            except Exception:
                route.continue_()

        page.route("**/iconfonts/file**", handler)
        return handler

    def fetch(self) -> FetchBatch:
        keywords = self.source.boards or ["Python", "\u7b97\u6cd5", "\u5f00\u53d1"]
        max_pages = max(1, int(self.source.config.get("max_pages", "1")))
        max_details = max(0, int(self.source.config.get("max_details", "5")))
        delay = max(0.0, float(self.source.config.get("delay_seconds", "0.8")))
        postings: list[RawPosting] = []
        truncated = False
        truncated_reason: str | None = None
        with self.page_factory() as page:
            for keyword in keywords:
                for page_number in range(1, max_pages + 1):
                    font_storage: dict[str, bytes | None] = {"font": None}
                    route_handler = self._intercept_font(page, font_storage)
                    url = (
                        "https://www.shixiseng.com/interns"
                        f"?keyword={quote(keyword)}&type=intern&page={page_number}"
                    )
                    try:
                        response = page.goto(
                            url,
                            wait_until="domcontentloaded",
                            timeout=45_000,
                        )
                    except Exception as exc:
                        raise SourceFetchError(
                            "network_error",
                            f"\u5b9e\u4e60\u50e7\u9875\u9762\u6253\u5f00\u5931\u8d25\uff1a{exc.__class__.__name__}",
                            retryable=True,
                        ) from exc
                    try:
                        page.wait_for_load_state("networkidle", timeout=8_000)
                    except Exception:
                        pass
                    page.wait_for_timeout(500)
                    cards = page.query_selector_all(".intern-item")
                    if not cards:
                        visible_text = page.locator("body").inner_text()
                        ensure_public_page(
                            response.status if response is not None else None,
                            visible_text,
                        )
                    try:
                        page.wait_for_selector(".intern-item", timeout=12_000)
                    except Exception:
                        page.unroute("**/iconfonts/file**", route_handler)
                        truncated = True
                        truncated_reason = truncated_reason or "empty_listing"
                        break
                    mapping = decode_font_mapping(font_storage["font"])
                    cards = page.query_selector_all(".intern-item")
                    for card in cards:
                        posting = parse_card(card, mapping, keyword=keyword)
                        if posting is not None:
                            postings.append(posting)
                    page.unroute("**/iconfonts/file**", route_handler)
                    if delay:
                        time.sleep(delay)
                    if len(cards) == 0:
                        break
                    if page_number == max_pages:
                        truncated = True
                        truncated_reason = truncated_reason or "page_limit"

            if max_details and postings:
                enriched = []
                for posting in postings[:max_details]:
                    font_storage: dict[str, bytes | None] = {"font": None}
                    route_handler = self._intercept_font(page, font_storage)
                    try:
                        response = page.goto(
                            posting.source_url,
                            wait_until="domcontentloaded",
                            timeout=45_000,
                        )
                        try:
                            page.wait_for_load_state("networkidle", timeout=8_000)
                        except Exception:
                            pass
                        page.wait_for_timeout(300)
                        visible_text = page.locator("body").inner_text()
                        ensure_public_page(
                            response.status if response is not None else None,
                            visible_text,
                        )
                        enriched.append(
                            _enrich_posting(
                                page,
                                posting,
                                decode_font_mapping(font_storage["font"]),
                            )
                        )
                    except Exception:
                        enriched.append(posting)
                    finally:
                        page.unroute("**/iconfonts/file**", route_handler)
                    if delay:
                        time.sleep(delay)
                postings = enriched + postings[max_details:]
        return FetchBatch(
            postings=postings,
            complete=not truncated,
            truncated_reason=truncated_reason if truncated else None,
        )
