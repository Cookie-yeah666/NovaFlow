# Product-First Portal Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the StudyForge product and real interface first, replace the long scroll narrative with a complete static entry grid, and unify navigation, galleries and section treatment.

**Architecture:** Keep the existing static portal. Reorder hero markup, replace the flow section with linked entry cards, add a split download disclosure, and consolidate visual overrides in `portal.css`. Extend Playwright checks for the new layout and states.

**Tech Stack:** HTML, CSS, native JavaScript, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-product-first-portal-redesign.md`

## Global Constraints

- Preserve the existing dark release-stage identity and verified product screenshots.
- Do not modify product APIs, databases, user data or authentication.
- Do not fabricate a macOS download.
- Do not retain scroll-pinned interactions.
- Use `oil-ui` for composition and `emil-design-eng` for control motion.

## Review Focus

- Long Chinese copy must not make hero actions or cards overflow.
- A closed download menu must remain keyboard and screen-reader hidden.
- Four entry cards must retain one image and one copy block each.
- Growth must not retain its unique background or moving hover behavior.
- Experiment data must be marked as coming soon at the end of feature descriptions.

---

### Task 1: Product-First Hero

**Files:**
- Modify: `static/portal/index.html`
- Modify: `static/portal/portal.css`
- Modify: `static/portal/portal.js`
- Test: `tests/test_auth_web_and_portal.py`

- [x] Add failing assertions for centered StudyForge brand and download disclosure.
- [x] Reorder hero to brand → subtitle → actions → screenshot → description.
- [x] Implement split Windows/macOS disclosure with Escape and outside dismissal.
- [x] Verify static markup and JavaScript syntax.

### Task 2: Static Entry Grid

**Files:**
- Modify: `static/portal/index.html`
- Modify: `static/portal/portal.css`
- Modify: `tests/browser_portal_visual_upgrade.py`

- [x] Add failing assertion for seven `[data-entry-card]` elements.
- [x] Replace the pinned `.flow-story` with a complete static entry grid.
- [x] Remove GSAP ScrollTrigger loading and scroll-scrubbed JavaScript.
- [x] Verify four cards at desktop, mobile and reduced motion.

### Task 3: Unified Content And Feature Copy

**Files:**
- Modify: `static/portal/index.html`
- Modify: `static/portal/portal.css`

- [x] Remove unique Growth background, orbit, offset and unique hover movement.
- [x] Remove overlapping-image annotation and AI execution card.
- [x] Remove repeated per-feature link rows.
- [x] Merge scenario routes into the complete feature entry grid.
- [x] Put unfinished experiment data only in the future roadmap with `敬请期待`.
- [x] Redesign the team block as a school/team intro plus compact member rows.

### Task 4: Browser Verification

**Files:**
- Run: `tests/browser_portal_visual_upgrade.py`
- Verify: `artifacts/portal-entry-grid-20261130/`

- [x] Verify 1920, 1680, 1440, 1366, 1280, 1024, 768, 390 and 360 widths.
- [x] Verify download menu open, Escape close and outside close.
- [x] Verify symmetric navigation gaps and screenshot-right alignment.
- [x] Verify Web and Desktop multi-screenshot selectors.
- [x] Verify hovered learning screenshot rises above its neighbor.
- [x] Verify no console errors, page errors, broken images or horizontal overflow.
