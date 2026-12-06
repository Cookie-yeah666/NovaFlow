import re

from fastapi.testclient import TestClient

from app.main import create_app


def test_shell_exposes_study_workspace_scenes() -> None:
    with TestClient(create_app()) as client:
        body = client.get("/app").text

    for label in [
        "今天",
        "AI 对话",
        "计划日历",
        "资料知识库",
        "练习与错题",
        "文献研究",
        "实验数据",
        "成长档案",
    ]:
        assert label in body
    assert "NovaFlow" in body
    assert "校园事务" in body
    assert 'data-workspace-mode="office"' in body
    assert 'data-workspace-mode="life"' in body
    assert "生活工作台" in body
    assert "习惯" in body
    assert 'data-life-group="record"' in body
    assert 'data-life-group="review"' in body
    assert 'data-life-group="discover"' in body
    assert "日记与心情" in body
    assert "运动" in body
    assert "记账" in body
    assert "追剧" in body
    assert ">办公<" not in body
    assert "知行" not in body
    assert "账号与设置" in body
    assert "研究材料整理" not in body
    assert "3 分钟看完整闭环" not in body
    assert "公开 Demo" not in body
    assert "从这里开始" not in body
    assert "重置体验数据" not in body
    assert 'id="account-settings-button"' in body
    assert "实习信息" not in body
    assert "exambank.js" in body
    assert "exambank.css" in body
    assert "features/study/practice.js" in body
    assert "growth.js" in body
    assert "growth.css" in body


def test_frontend_assets_are_served() -> None:
    with TestClient(create_app()) as client:
        css = client.get("/static/styles.css")
        script = client.get("/static/app.js")
        growth_script = client.get("/static/growth.js")
        growth_style = client.get("/static/growth.css")
        life_script = client.get("/static/life.js")
        life_style = client.get("/static/life.css")

    assert css.status_code == 200
    assert script.status_code == 200
    assert "/api/v1/demo/copilot" in script.text
    assert "/api/v1/demo/literature/review" in script.text
    assert "/api/v1/learning/experiments/process" in script.text
    assert "/api/v1/demo/focus/start" in script.text
    assert "/api/v1/demo/career/project" in script.text
    assert "/api/v1/demo/study-packs" in script.text
    assert "/api/v1/demo/project/report" in script.text
    assert "/api/v1/library/documents" in script.text
    assert "/api/v1/learning/model-profiles" in script.text
    assert "key_masked" in script.text
    assert "#task-parse-form" in script.text
    assert "data-import-parsed-tasks" in script.text
    assert "studyforge_sid" not in script.text
    assert growth_script.status_code == 200
    assert growth_style.status_code == 200
    assert "/growth/dashboard" in growth_script.text
    assert "growth-heatmap" in growth_style.text
    assert life_script.status_code == 200
    assert life_style.status_code == 200
    assert "/api/v1/life" in life_script.text
    assert "data-life-form" in life_script.text
    assert "life-month-grid" in life_style.text
    assert "life-news-grid" in life_style.text


def test_mobile_scrim_is_hidden_on_desktop() -> None:
    with TestClient(create_app()) as client:
        css = client.get("/static/styles.css").text

    assert re.search(r"\.mobile-scrim \{\s*display: none;", css)


def test_shell_includes_desktop_gate_and_download_center_assets() -> None:
    with TestClient(create_app()) as client:
        body = client.get("/app").text
        desktop_js = client.get("/static/desktop.js")
        desktop_css = client.get("/static/desktop.css")

    assert desktop_js.status_code == 200
    assert desktop_css.status_code == 200
    assert "需要 NovaFlow Desktop" in desktop_js.text
    assert "演示数据" in desktop_js.text
    assert "/api/v1/desktop/releases" in desktop_js.text
    assert "X-StudyForge-Runtime-Token" in desktop_js.text
    assert body.index("/static/auth-client.js") < body.index("/static/desktop.js")
    assert body.index("/static/desktop.js") < body.index("/static/app.js")
    assert 'id="desktop-download-button"' in body
    assert 'id="desktop-portal"' in body
