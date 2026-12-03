"""Build the static preview of the StudyForge website for Qoder Sites.

Produce dist/ with the landing page at the root, the interface preview page
(tour.html) and its screenshots. Absolute /static/ references are rewritten to
site-root paths, and portal routes are mapped to real files so the preview
works without a server.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
STATIC = PROJECT / "static"
DIST = PROJECT / "dist"

TEXT_SUFFIXES = {".html", ".js", ".css", ".svg", ".json", ".webmanifest"}

ROUTES = {
    "/docs": "/portal/docs.html",
    "/guide": "/portal/guide.html",
    "/download": "/portal/download.html",
    "/login": "/portal/login.html",
    "/register": "/portal/register.html",
    "/privacy": "/portal/privacy.html",
    "/terms": "/portal/terms.html",
    "/support": "/portal/support.html",
    "/changelog": "/portal/changelog.html",
    "/tour": "/portal/tour.html",
    "/demo": "/portal/demo.html",
    "/app": "/portal/demo.html",
}
def rewrite_links(html: str) -> str:
    html = html.replace('href="/docs/user-guide.md"', 'href="/portal/guide.html"')
    pattern = re.compile(
        r'(href|src|action)="(' + "|".join(re.escape(k) for k in ROUTES) + r')(?=[#?"])'
    )
    return pattern.sub(lambda m: f'{m.group(1)}="{ROUTES[m.group(2)]}', html)


def build() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(STATIC, DIST)

    shutil.copy2(DIST / "portal" / "index.html", DIST / "index.html")

    for path in DIST.rglob("*"):
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8")
        original = text
        text = text.replace("/static/", "/")
        if path.suffix.lower() in {".html", ".css", ".js", ".svg", ".json"}:
            text = rewrite_links(text)
        if text != original:
            path.write_text(text, encoding="utf-8")

    leftovers = [
        str(p.relative_to(DIST))
        for p in DIST.rglob("*")
        if p.suffix.lower() in TEXT_SUFFIXES
        and "/static/" in p.read_text(encoding="utf-8")
    ]
    if leftovers:
        raise SystemExit(f"/static/ references remain in: {leftovers}")

    print(f"dist ready: {DIST}")


if __name__ == "__main__":
    build()
