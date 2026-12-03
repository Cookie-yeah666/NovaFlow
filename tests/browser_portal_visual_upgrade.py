from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _chromium_executable() -> str:
    explicit = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE", "")
    if explicit:
        return explicit
    candidates = sorted(
        Path.home().glob(
            "AppData/Local/ms-playwright/chromium_headless_shell-*"
            "/chrome-headless-shell-win64/chrome-headless-shell.exe"
        )
    )
    return str(candidates[-1]) if candidates else ""


def _wait_for_port(port: int, timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"portal test server did not start on {port}")


def _scroll_through(page) -> None:
    page.evaluate(
        """
        async () => {
          document.documentElement.style.scrollBehavior = 'auto';
          const step = Math.max(360, window.innerHeight * .7);
          for (let y = 0; y <= document.documentElement.scrollHeight; y += step) {
            window.scrollTo(0, y);
            await new Promise((resolve) => setTimeout(resolve, 60));
          }
          window.scrollTo(0, 0);
          await new Promise((resolve) => setTimeout(resolve, 250));
        }
        """
    )


def main() -> None:
    evidence = Path(os.environ["PORTAL_VISUAL_ROOT"])
    evidence.mkdir(parents=True, exist_ok=True)
    from app.main import create_app

    port = 8132
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    _wait_for_port(port)
    report: dict[str, object] = {"viewports": {}, "console_errors": [], "page_errors": []}

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                executable_path=_chromium_executable() or None,
            )
            desktop = browser.new_context(viewport={"width": 1440, "height": 900})
            page = desktop.new_page()
            page.on(
                "console",
                lambda message: report["console_errors"].append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: report["page_errors"].append(str(error)))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_timeout(900)
            page.evaluate(
                "() => document.querySelectorAll('img[loading=\"lazy\"]').forEach((img) => { img.loading = 'eager'; })"
            )
            page.wait_for_timeout(700)
            initial_nav = page.evaluate(
                """
                () => ({
                  links: Number(getComputedStyle(document.querySelector('.desktop-nav')).opacity),
                  surface: Number(getComputedStyle(document.querySelector('#site-nav'), '::before').opacity),
                  stageImageRatio: (() => {
                    const image = document.querySelector('.hero-product-shot img');
                    return image.naturalWidth / image.naturalHeight;
                  })()
                })
                """
            )
            assert initial_nav["links"] == 0, initial_nav
            assert initial_nav["surface"] == 0, initial_nav
            assert abs(initial_nav["stageImageRatio"] - (3 / 2)) < .01
            nav_alignment = page.evaluate(
                """
                () => {
                  const brand = document.querySelector('.portal-brand').getBoundingClientRect();
                  const links = document.querySelector('.desktop-nav').getBoundingClientRect();
                  const actions = document.querySelector('.nav-auth').getBoundingClientRect();
                  const stage = document.querySelector('.hero-product-shot').getBoundingClientRect();
                  return {
                    leftGap: links.left - brand.right,
                    rightGap: actions.left - links.right,
                    actionsRight: actions.right,
                    stageRight: stage.right,
                  };
                }
                """
            )
            assert abs(nav_alignment["leftGap"] - nav_alignment["rightGap"]) <= 2
            assert abs(nav_alignment["actionsRight"] - nav_alignment["stageRight"]) <= 2, nav_alignment
            assert "NovaFlow" in page.locator(".hero-brand-title").inner_text()
            assert "创新集成学习空间" in page.locator(".hero-space-title").inner_text()
            assert "立即体验 Web" in page.locator(".hero-release .hero-actions").inner_text()
            assert "下载 Windows 版" in page.locator(".hero-release .hero-actions").inner_text()
            page.locator("[data-download-toggle]").click()
            assert page.locator("[data-download-menu]").is_visible()
            assert "敬请期待" in page.locator("[data-download-menu]").inner_text()
            page.screenshot(path=str(evidence / "desktop-hero-download-menu.png"), full_page=False)
            page.keyboard.press("Escape")
            assert page.locator("[data-download-menu]").is_hidden()
            page.locator("[data-download-toggle]").click()
            page.locator(".hero-brand-title").click()
            assert page.locator("[data-download-menu]").is_hidden()
            page.screenshot(path=str(evidence / "desktop-hero-1440.png"), full_page=False)

            broken_images = page.locator("img:not([loading='lazy'])").evaluate_all(
                "(images) => images.filter((img) => !img.complete || img.naturalWidth === 0).map((img) => img.src)"
            )
            assert broken_images == [], broken_images
            internal_links = sorted(
                {
                    href
                    for href in page.locator("a").evaluate_all(
                        "(links) => links.map((link) => link.getAttribute('href')).filter(Boolean)"
                    )
                    if href.startswith("/") and not href.startswith("//")
                }
            )
            for href in internal_links:
                response = page.request.get(f"http://127.0.0.1:{port}{href}")
                assert response.ok, (href, response.status)

            page.evaluate("window.scrollTo(0, 180)")
            page.wait_for_timeout(520)
            scrolled_nav = page.evaluate(
                """
                () => ({
                  links: Number(getComputedStyle(document.querySelector('.desktop-nav')).opacity),
                  surface: Number(getComputedStyle(document.querySelector('#site-nav'), '::before').opacity)
                })
                """
            )
            assert scrolled_nav["links"] > .9, scrolled_nav
            assert scrolled_nav["surface"] > .9, scrolled_nav
            page.locator('[data-nav-section="workflow"]').click()
            page.wait_for_timeout(650)
            assert page.locator('[data-nav-section="workflow"]').evaluate(
                "(element) => element.classList.contains('is-current')"
            )
            assert page.locator("[data-entry-card]").count() == 8
            assert page.locator("a[data-entry-card]").count() == 7
            assert page.locator(".entry-grid").is_visible()
            page.locator(".entry-card img").evaluate_all(
                "(images) => images.forEach((image) => { image.loading = 'eager'; })"
            )
            page.wait_for_timeout(450)
            cropped_entry_images = page.locator(
                ".entry-card:not(.entry-card-wide):not(.entry-07) img"
            ).evaluate_all(
                """
                (images) => images.filter((image) => {
                  const rect = image.getBoundingClientRect();
                  if (!image.naturalWidth || !image.naturalHeight || !rect.height) return true;
                  return Math.abs((rect.width / rect.height) - (image.naturalWidth / image.naturalHeight)) > .015;
                }).map((image) => image.alt)
                """
            )
            assert cropped_entry_images == [], cropped_entry_images
            page.screenshot(path=str(evidence / "desktop-entry-grid.png"), full_page=False)

            page.locator('[data-nav-section="web-desktop"]').click()
            page.wait_for_timeout(1000)
            assert page.locator('[data-platform-panel="web"]').is_visible()
            assert page.locator('[data-platform-panel="desktop"]').is_hidden()
            page.locator('[data-platform-gallery-target="web-reader"]').click()
            assert page.locator('[data-platform-slide="web-reader"]').evaluate(
                "(el) => el.classList.contains('is-active')"
            )
            page.locator('[data-platform-target="desktop"]').click()
            page.wait_for_timeout(300)
            assert page.locator('[data-platform-panel="desktop"]').is_visible()
            assert page.locator('[data-platform-panel="web"]').is_hidden()
            page.locator('[data-platform-gallery-target="desktop-execution"]').click()
            assert page.locator('[data-platform-slide="desktop-execution"]').evaluate(
                "(el) => el.classList.contains('is-active')"
            )
            page.screenshot(path=str(evidence / "desktop-web-desktop.png"), full_page=False)
            page.locator('[data-platform-target="web"]').click()
            page.wait_for_timeout(250)
            assert page.locator('[data-platform-panel="web"]').is_visible()
            assert page.locator('[data-platform-panel="desktop"]').is_hidden()

            page.evaluate(
                "() => { document.documentElement.style.scrollBehavior = 'auto'; document.querySelector('#capabilities').scrollIntoView(); }"
            )
            page.wait_for_timeout(550)
            page.screenshot(path=str(evidence / "desktop-capabilities.png"), full_page=False)
            float_box = page.locator(".app-shot-float").bounding_box()
            main_box = page.locator(".app-shot-main").bounding_box()
            assert float_box and main_box
            page.mouse.move(
                float_box["x"] + float_box["width"] / 2,
                float_box["y"] + float_box["height"] / 2,
            )
            assert page.locator(".learning-media").get_attribute("data-front") == "float"
            assert page.locator(".app-shot-float").evaluate(
                "(element) => Number(getComputedStyle(element).zIndex)"
            ) >= 4
            page.mouse.move(
                main_box["x"] + main_box["width"] * .3,
                main_box["y"] + main_box["height"] * .35,
            )
            assert page.locator(".learning-media").get_attribute("data-front") == "main"
            assert page.locator(".app-shot-main").evaluate(
                "(element) => Number(getComputedStyle(element).zIndex)"
            ) >= 4

            page.evaluate(
                "() => { document.documentElement.style.scrollBehavior = 'auto'; document.querySelector('#proof').scrollIntoView(); }"
            )
            page.wait_for_timeout(550)
            page.screenshot(path=str(evidence / "desktop-proof.png"), full_page=False)

            page.locator(".final-cta").scroll_into_view_if_needed()
            page.wait_for_timeout(550)
            page.screenshot(path=str(evidence / "desktop-final-cta.png"), full_page=False)

            page.evaluate("document.documentElement.style.scrollBehavior = 'auto'; document.querySelector('#future').scrollIntoView()")
            page.wait_for_timeout(550)
            assert "继续把常用能力" in page.locator(".future-copy h2").inner_text()
            assert "查看开发者文档" in page.locator(".future-resources a").inner_text()
            page.screenshot(path=str(evidence / "desktop-future.png"), full_page=False)

            page.evaluate("document.querySelector('#team').scrollIntoView()")
            page.wait_for_timeout(550)
            assert "NovaFlow" in page.locator(".team-heading").inner_text()
            assert "项目团队" in page.locator(".team-heading").inner_text()
            assert "苏州大学" in page.locator(".team-list-heading").inner_text()
            assert "计算机科学与技术学院" in page.locator(".team-list-heading").inner_text()
            team_text = page.locator(".team-names").inner_text()
            assert "陈昱麒" in team_text
            assert "嵇杨健" in team_text
            assert "张馨月" in team_text
            page.screenshot(path=str(evidence / "desktop-team.png"), full_page=False)

            _scroll_through(page)
            assert page.locator(".reveal:not(.is-visible)").count() == 0
            cropped_feature_images = page.locator(
                ".app-shot img, .growth-shot img, .platform-gallery .platform-shot.is-active img"
            ).evaluate_all(
                """
                (images) => images.filter((image) => {
                  const rect = image.getBoundingClientRect();
                  if (!rect.width || !rect.height) return false;
                  return Math.abs((rect.width / rect.height) - (image.naturalWidth / image.naturalHeight)) > .015;
                }).map((image) => image.alt)
                """
            )
            assert cropped_feature_images == [], cropped_feature_images
            broken_images = page.locator("img").evaluate_all(
                "(images) => images.filter((img) => !img.complete || img.naturalWidth === 0).map((img) => img.src)"
            )
            assert broken_images == [], broken_images
            page.screenshot(path=str(evidence / "desktop-full-page.png"), full_page=True)
            report["desktop_overflow"] = page.evaluate(
                "document.documentElement.scrollWidth - window.innerWidth"
            )
            assert report["desktop_overflow"] <= 1
            desktop.close()

            viewports = {
                "1920x1080": (1920, 1080),
                "1680x1050": (1680, 1050),
                "1440x900": (1440, 900),
                "1366x768": (1366, 768),
                "1280x800": (1280, 800),
                "1024x768": (1024, 768),
                "768x1024": (768, 1024),
                "390x844": (390, 844),
                "360x800": (360, 800),
            }
            for label, (width, height) in viewports.items():
                context = browser.new_context(viewport={"width": width, "height": height})
                test_page = context.new_page()
                test_page.goto(
                    f"http://127.0.0.1:{port}/",
                    wait_until="networkidle",
                )
                test_page.wait_for_timeout(700)
                overflow = test_page.evaluate(
                    "document.documentElement.scrollWidth - window.innerWidth"
                )
                assert overflow <= 1, (label, overflow)
                assert test_page.locator(".hero-brand-title").is_visible()
                assert test_page.locator(".hero-actions a").first.is_visible()
                screenshot = evidence / f"viewport-{label}.png"
                test_page.screenshot(path=str(screenshot), full_page=False)
                if width <= 390:
                    _scroll_through(test_page)
                    test_page.screenshot(
                        path=str(evidence / f"viewport-{label}-full.png"),
                        full_page=True,
                    )
                    test_page.locator(".nav-toggle").click()
                    test_page.wait_for_timeout(220)
                    assert test_page.locator("#mobile-menu").is_visible()
                report["viewports"][label] = {
                    "overflow": overflow,
                    "screenshot": screenshot.name,
                }
                context.close()

            grid_context = browser.new_context(viewport={"width": 1366, "height": 768})
            grid_page = grid_context.new_page()
            grid_page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            grid_page.evaluate("window.scrollTo(0, 180)")
            grid_page.wait_for_timeout(450)
            grid_page.locator('[data-nav-section="workflow"]').click()
            grid_page.wait_for_timeout(650)
            grid_page.screenshot(path=str(evidence / "desktop-entry-grid-1366x768.png"), full_page=False)
            grid_bounds = grid_page.evaluate(
                """
                () => {
                  const nav = document.querySelector('#site-nav').getBoundingClientRect();
                  const head = document.querySelector('.entry-grid-head').getBoundingClientRect();
                  return {
                    navBottom: nav.bottom,
                    headTop: head.top,
                  };
                }
                """
            )
            assert grid_bounds["headTop"] >= grid_bounds["navBottom"] - 1
            grid_context.close()

            utility_context = browser.new_context(viewport={"width": 1440, "height": 900})
            utility_page = utility_context.new_page()
            utility_page.goto(f"http://127.0.0.1:{port}/download", wait_until="networkidle")
            download_title_box = utility_page.locator(".utility-main h1").bounding_box()
            assert download_title_box and download_title_box["height"] < 70
            utility_page.screenshot(path=str(evidence / "download-page.png"), full_page=False)
            utility_page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            utility_page.wait_for_timeout(250)
            assert abs(utility_page.locator(".utility-nav").bounding_box()["y"]) <= 13
            utility_page.screenshot(path=str(evidence / "download-page-scrolled.png"), full_page=False)

            utility_page.goto(f"http://127.0.0.1:{port}/changelog", wait_until="networkidle")
            assert utility_page.evaluate(
                "document.documentElement.scrollHeight <= window.innerHeight + 1"
            )
            changelog_title_box = utility_page.locator(".changelog-main h1").bounding_box()
            assert changelog_title_box and changelog_title_box["height"] < 60
            assert utility_page.locator("[data-log-scroll]").evaluate(
                "(element) => element.scrollHeight > element.clientHeight"
            )
            utility_page.screenshot(path=str(evidence / "changelog-page.png"), full_page=False)
            utility_page.locator("#changelog-search").fill("邀请码")
            utility_page.wait_for_timeout(180)
            assert utility_page.locator("[data-log-entry]:visible").count() == 1
            assert utility_page.locator("[data-log-scroll]").evaluate(
                "(element) => getComputedStyle(element).overflowY === 'auto'"
            )
            utility_page.screenshot(path=str(evidence / "changelog-filtered.png"), full_page=False)

            utility_page.goto(f"http://127.0.0.1:{port}/support", wait_until="networkidle")
            qr = utility_page.locator(".support-qr-card img")
            assert qr.is_visible()
            assert qr.evaluate(
                "(image) => image.complete && image.naturalWidth > 0 && image.naturalHeight > 0"
            )
            assert qr.evaluate(
                """
                (image) => {
                  const rect = image.getBoundingClientRect();
                  return Math.abs((rect.width / rect.height) - (image.naturalWidth / image.naturalHeight)) < .01;
                }
                """
            )
            utility_page.screenshot(path=str(evidence / "support-page.png"), full_page=False)
            utility_context.close()

            utility_mobile = browser.new_context(viewport={"width": 390, "height": 844})
            mobile_page = utility_mobile.new_page()
            for path, name in (
                ("/download", "mobile-download-page.png"),
                ("/changelog", "mobile-changelog-page.png"),
                ("/support", "mobile-support-page.png"),
            ):
                mobile_page.goto(f"http://127.0.0.1:{port}{path}", wait_until="networkidle")
                assert mobile_page.evaluate(
                    "document.documentElement.scrollWidth - window.innerWidth"
                ) <= 1
                mobile_page.screenshot(path=str(evidence / name), full_page=False)
            utility_mobile.close()

            reduced = browser.new_context(
                viewport={"width": 1280, "height": 800},
                reduced_motion="reduce",
            )
            reduced_page = reduced.new_page()
            reduced_page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            report["reduced_motion"] = reduced_page.evaluate(
                """
                () => ({
                  entryCount: document.querySelectorAll('[data-entry-card]').length,
                  revealsVisible: document.querySelectorAll('.reveal:not(.is-visible)').length === 0
                })
                """
            )
            assert report["reduced_motion"]["revealsVisible"] is True
            assert report["reduced_motion"]["entryCount"] == 8
            reduced.close()
            browser.close()
    finally:
        server.should_exit = True
        server_thread.join(timeout=10)

    report["images"] = sorted(path.name for path in evidence.glob("*.png"))
    (evidence / "visual-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
