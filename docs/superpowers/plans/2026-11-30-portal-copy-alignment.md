# Portal Copy Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tighten portal typography and correct product claims without changing the established visual theme.

**Architecture:** Keep the existing static HTML/CSS/JS portal. Update copy and semantic structure in `index.html`, add focused layout overrides at the end of `portal.css`, and align the tab labels/addresses in `portal.js`.

**Tech Stack:** HTML, CSS, native JavaScript, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-portal-copy-alignment-design.md`

## Global Constraints

- Do not modify business APIs, databases, authentication or user data.
- Keep the existing dark release-stage style, real screenshots and brand icon.
- Do not claim an automatic cross-module workflow or unverified sync.
- Do not add dependencies or fabricated content.

## Review Focus

- Long Chinese titles must not wrap into single-character lines.
- The final CTA and hero share `.hero-actions`; centering must remain context-specific.
- The scroll narrative must still select one slide per step after reordering screens.
- All links must remain real.
- Both reduced-motion and mobile layouts must retain readable text.

---

### Task 1: Copy And Static Contract

**Files:**
- Modify: `tests/test_auth_web_and_portal.py`
- Modify: `static/portal/index.html`

**Interfaces:**
- Consumes: existing home route.
- Produces: new hero phrase `在一个空间里完成` and removal of fixed-process claims.

- [x] **Step 1: Add failing copy assertions**

Require the new hero and CTA copy; reject `同一条工作路径`, `下一步自然发生`, and `不是四个孤立功能`.

- [x] **Step 2: Run the static test and verify RED**

Run: `python -m pytest -q tests/test_auth_web_and_portal.py -k public_portal_and_auth_pages`
Expected: FAIL on the old hero title.

- [x] **Step 3: Replace hero, value, capability, scenario and footer copy**

Keep real links and screenshots. Describe modules as independent entries sharing an account/workspace.

- [x] **Step 4: Run the static test**

Run: `python -m pytest -q tests/test_auth_web_and_portal.py -k public_portal_and_auth_pages`
Expected: PASS.

### Task 2: Typography And Responsive Composition

**Files:**
- Modify: `static/portal/portal.css`
- Modify: `tests/browser_portal_visual_upgrade.py`

**Interfaces:**
- Consumes: unchanged `.hero`, `.manifesto`, `.capabilities`, `.flow-story` and platform structure.
- Produces: compact title scale, two-column desktop hero and one-column mobile hero.

- [x] **Step 1: Add browser expectations for the new hero**

Assert the new title and CTA text, and add 1680/1440 viewports.

- [x] **Step 2: Run the browser test and verify RED**

Expected: old copy fails before the page update.

- [x] **Step 3: Add focused CSS overrides**

Use relative grid layouts and `clamp()` typography. Preserve the existing release-stage styling.

- [x] **Step 4: Run all viewport and interaction checks**

Run: `python tests/browser_portal_visual_upgrade.py`
Expected: all viewports have zero horizontal overflow; console and page errors are empty.

### Task 3: Interaction Labels And Final Verification

**Files:**
- Modify: `static/portal/portal.js`
- Verify: `static/portal/index.html`
- Verify: `static/portal/portal.css`

**Interfaces:**
- Consumes: four `[data-flow-step]` entries and four `[data-flow-slide]` entries.
- Produces: matching independent-entry addresses and captions.

- [x] **Step 1: Update scroll-stage addresses**

Map today, literature, Science and Desktop Agent to the matching screenshots.

- [x] **Step 2: Run JavaScript syntax and portal tests**

Run: `node --check static/portal/portal.js` and `python -m pytest -q tests/test_auth_web_and_portal.py tests/test_product_boundary.py`
Expected: all pass.

- [x] **Step 3: Run browser verification**

Run: `python tests/browser_portal_visual_upgrade.py`
Expected: 1920, 1680, 1440, 1366, 1280, 1024, 768, 390 and 360 pass without overflow.
