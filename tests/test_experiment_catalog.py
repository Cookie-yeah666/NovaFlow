from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def _pack(slug: str = "young-double-slit") -> dict:
    return {
        "schema_version": 1,
        "slug": slug,
        "title": "杨氏双缝干涉",
        "aliases": ["双缝干涉", "杨氏实验"],
        "category": "光学实验",
        "discipline": "大学物理",
        "summary": "通过干涉条纹间距测量光的波长。",
        "principles_markdown": "双缝干涉条纹间距满足 Δx = λL/d。",
        "formulas": [
            {
                "label": "条纹间距",
                "latex": "\\Delta x = \\lambda L / d",
                "variables": {"Δx": "相邻亮纹间距", "λ": "波长"},
            }
        ],
        "diagrams": [],
        "discussion": [
            {
                "question": "为什么测量多条亮纹的间距？",
                "answer": "多条亮纹的总距离除以间隔数可以降低单点定位误差。",
            }
        ],
        "keywords": ["双缝", "干涉", "波长"],
        "data_requirements": ["条纹位置", "双缝间距", "屏距"],
        "safety_notes": ["避免激光直射眼睛。"],
    }


def test_planck_search_accepts_aliases_category_and_a_typographical_error() -> None:
    with TestClient(create_app()) as client:
        expected_slug = "planck-constant"
        for query in ("普朗克", "普朗克常数", "测量普朗克常量", "普朗咳常数"):
            response = client.get(
                "/api/v1/science/catalog",
                params={"q": query, "limit": 10},
            )
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["items"], query
            assert body["items"][0]["slug"] == expected_slug
            assert body["items"][0]["match_reason"]
            assert body["items"][0]["score"] > 0

        filtered = client.get(
            "/api/v1/science/catalog",
            params={"category": "近代物理实验"},
        ).json()
        assert any(item["slug"] == expected_slug for item in filtered["items"])


def test_planck_detail_contains_layered_principle_diagrams_and_short_answers() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/science/catalog/planck-constant")
        assert response.status_code == 200, response.text
        item = response.json()

    assert item["title"] == "普朗克常数测量"
    assert "光电效应" in item["principles_markdown"]
    assert any("eU_0" in formula["latex"] for formula in item["formulas"])
    diagrams = {diagram["kind"] for diagram in item["diagrams"]}
    assert {"apparatus", "stopping-voltage-plot"}.issubset(diagrams)
    assert all(
        diagram["image_url"].startswith("/static/science-assets/figures/")
        for diagram in item["diagrams"]
    )
    chart = next(
        diagram
        for diagram in item["diagrams"]
        if diagram["kind"] == "stopping-voltage-plot"
    )
    assert chart["data_table"]["rows"]
    assert chart["data_url"].endswith(".csv")
    assert len(item["discussion"]) >= 5
    assert all(20 <= len(answer["answer"]) <= 280 for answer in item["discussion"])
    assert item["data_requirements"]
    assert item["safety_notes"]


def test_private_experiment_pack_is_owner_scoped_and_idempotent() -> None:
    app = create_app()
    with TestClient(app) as owner, TestClient(app, cookies={}) as other:
        first = owner.post("/api/v1/science/catalog/import", json=_pack())
        second = owner.post("/api/v1/science/catalog/import", json=_pack())
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert first.json()["slug"] == second.json()["slug"]
        assert second.json()["version"] == 1

        owner_results = owner.get(
            "/api/v1/science/catalog",
            params={"q": "双缝"},
        ).json()["items"]
        other_results = other.get(
            "/api/v1/science/catalog",
            params={"q": "双缝"},
        ).json()["items"]
        forbidden = other.get("/api/v1/science/catalog/young-double-slit")

    assert any(item["slug"] == "young-double-slit" for item in owner_results)
    assert all(item["slug"] != "young-double-slit" for item in other_results)
    assert forbidden.status_code == 404


def test_experiment_pack_rejects_active_or_oversized_content() -> None:
    with TestClient(create_app()) as client:
        active = _pack("unsafe-pack")
        active["principles_markdown"] = "<script>alert(1)</script>"
        scripted = client.post("/api/v1/science/catalog/import", json=active)

        oversized = _pack("oversized-pack")
        oversized["summary"] = "x" * 5001
        too_large = client.post("/api/v1/science/catalog/import", json=oversized)

    assert scripted.status_code == 400
    assert too_large.status_code == 400
