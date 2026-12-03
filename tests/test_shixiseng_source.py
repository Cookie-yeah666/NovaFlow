from __future__ import annotations

import pytest
from contextlib import contextmanager

from app.internships.catalog import SourceDefinition
from app.internships.sources.base import SourceFetchError
from app.internships.sources.shixiseng import (
    ShixisengConnector,
    apply_font_mapping,
    ensure_public_page,
    parse_card,
)


class FakeElement:
    def __init__(
        self,
        text: str = "",
        attributes: dict[str, str] | None = None,
    ) -> None:
        self.text = text
        self.attributes = attributes or {}

    def text_content(self) -> str:
        return self.text

    def get_attribute(self, name: str) -> str | None:
        return self.attributes.get(name)


class FakeCard:
    def __init__(self, elements: dict[str, FakeElement]) -> None:
        self.elements = elements

    def query_selector(self, selector: str) -> FakeElement | None:
        return self.elements.get(selector)


def test_apply_font_mapping_decodes_pua_title() -> None:
    assert apply_font_mapping("AB", {"A": "\u7b97", "B": "\u6cd5"}) == "\u7b97\u6cd5"


def test_parse_card_maps_public_fields_and_official_url() -> None:
    card = FakeCard(
        {
            'a[href*="/intern/"]': FakeElement(
                attributes={"href": "/intern/acme-123?from=list"}
            ),
            ".intern-detail__job a.title": FakeElement("AB"),
            ".intern-detail__company a.title": FakeElement("C"),
            ".city": FakeElement("\u5317\u4eac"),
        }
    )

    posting = parse_card(
        card,
        {"A": "\u7b97", "B": "\u6cd5", "C": "\u661f\u6cb3\u79d1\u6280"},
        keyword="\u7b97\u6cd5",
    )

    assert posting is not None
    assert posting.title == "\u7b97\u6cd5"
    assert posting.company == "\u661f\u6cb3\u79d1\u6280"
    assert posting.location_raw == "\u5317\u4eac"
    assert posting.source_job_id == "acme-123"
    assert posting.source_url == "https://www.shixiseng.com/intern/acme-123"
    assert posting.employment_type == "Internship"


def test_parse_card_rejects_external_navigation_targets() -> None:
    card = FakeCard(
        {
            'a[href*="/intern/"]': FakeElement(
                attributes={"href": "https://evil.example/intern/acme-123"}
            ),
            ".intern-detail__job a.title": FakeElement("\u7b97\u6cd5"),
            ".intern-detail__company a.title": FakeElement("\u661f\u6cb3"),
            ".city": FakeElement("\u5317\u4eac"),
        }
    )

    assert parse_card(card, {}, keyword="\u7b97\u6cd5") is None


def test_parse_card_rejects_unreadable_pua_without_font_mapping() -> None:
    card = FakeCard(
        {
            'a[href*="/intern/"]': FakeElement(
                attributes={"href": "/intern/acme-456"}
            ),
            ".intern-detail__job a.title": FakeElement("\ue001\ue002"),
            ".intern-detail__company a.title": FakeElement("\ue003"),
            ".city": FakeElement("\u5317\u4eac"),
        }
    )

    assert parse_card(card, {}, keyword="Python") is None


@pytest.mark.parametrize(
    ("status", "html"),
    [
        (403, "<html>Forbidden</html>"),
        (200, "<html>\u8bf7\u5b8c\u6210\u4eba\u673a\u9a8c\u8bc1</html>"),
        (200, "<html>\u8bbf\u95ee\u8fc7\u4e8e\u9891\u7e41</html>"),
    ],
)
def test_challenge_pages_never_become_empty_complete_scans(
    status: int,
    html: str,
) -> None:
    with pytest.raises(SourceFetchError) as exc:
        ensure_public_page(status, html)

    assert exc.value.code == "anti_bot_challenge"
    assert exc.value.retryable is True


def test_normal_public_listing_is_allowed() -> None:
    ensure_public_page(200, "<html><div class='intern-item'></div></html>")


class FakeResponse:
    status = 200


class FakeLocator:
    def inner_text(self) -> str:
        return ""


class EmptyPage:
    def goto(self, *_args, **_kwargs):
        return FakeResponse()

    def wait_for_load_state(self, *_args, **_kwargs) -> None:
        return None

    def wait_for_timeout(self, *_args, **_kwargs) -> None:
        return None

    def query_selector_all(self, _selector: str):
        return []

    def locator(self, _selector: str):
        return FakeLocator()

    def wait_for_selector(self, *_args, **_kwargs):
        raise RuntimeError("no cards")

    def route(self, *_args, **_kwargs) -> None:
        return None

    def unroute(self, *_args, **_kwargs) -> None:
        return None


def test_empty_public_listing_is_not_a_complete_scan(tmp_path) -> None:
    connector = ShixisengConnector(
        SourceDefinition(
            source_id="shixiseng",
            display_name="Shixiseng",
            source_kind="public_web",
            allowed_hosts={"www.shixiseng.com"},
            boards=["Python"],
            config={"max_pages": "1", "max_details": "0"},
        ),
        client=None,
        page_factory=lambda: _fake_page_context(EmptyPage()),
    )

    batch = connector.fetch()

    assert batch.complete is False
    assert batch.truncated_reason in {"empty_listing", "page_limit"}


@contextmanager
def _fake_page_context(page):
    yield page
