# StudyForge UI and Product Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Correct real data behavior and complete the requested StudyForge page, navigation and interaction refinements without replacing existing business modules.

**Architecture:** Extend `LearningStore`/`LearningService` for local-date focus stats, course identity merging, conflict detection and site history. Keep the native frontend and reshape existing render functions. Growth data remains compatible but low-frequency UI is removed.

**Tech Stack:** FastAPI, SQLite, native HTML/CSS/JavaScript, Playwright, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-ui-product-optimization-design.md`

## Global Constraints

- Do not overwrite uncommitted science/growth work.
- Course data, tasks, notes, practice imports and growth metrics must use real persisted records.
- Cloud must not execute local Agent work.
- Deleted UI features must not leave dead navigation or cross-links.
- Keep existing focus timer interaction.
- Test both desktop and laptop viewport widths.
- Do not use simulated data as a substitute for real behavior.

## Review Focus

- A focus session crossing local midnight must count on the correct local day.
- Two classes at the same time in overlapping weeks must not both be saved.
- Importing the same course with another session must merge, not duplicate.
- A normal “你好” must not produce Agent tool logs.
- A missing model must show a readable configuration error.
- Growth must render useful cached/skeleton content before slow refresh completes.

---

### Task 1: Focus, Tasks and Site History Data

**Files:**
- Modify: `app/learning/store.py`
- Modify: `app/learning/service.py`
- Modify: `app/api/routes_learning.py`
- Test: `tests/test_ui_product_data.py`

**Interfaces:**
- Produces: `focus_today_minutes(owner_id, today=None)`, `focus_between()` local-date filtering, `public_task()["risk_level"]`, `record_site_history()`, `site_history()`.

**Steps:**

- [x] Write failing tests for local-midnight focus, early-exit totals, task risk levels, and persisted site view history.
- [x] Run `pytest tests/test_ui_product_data.py -v`; verify the new expectations fail.
- [x] Implement local-date filtering and the site-history table/API.
- [x] Add task risk labels from priority and remaining days.
- [x] Run task tests and the full suite.
- [x] Commit with `feat: correct focus and task activity data`.

### Task 2: Course Identity Merge and Conflict Detection

**Files:**
- Modify: `app/learning/store.py`
- Modify: `app/learning/service.py`
- Modify: `app/api/routes_learning.py`
- Modify: `tests/test_legacy_learning_integration.py`
- Create: `tests/test_course_conflicts.py`

**Interfaces:**
- Produces: `CourseConflictError`, `LearningService.save_course()`, `LearningService.import_courses()`.
- Adds optional persisted fields: `course_code`, `teaching_class`.

**Steps:**

- [x] Write failing tests for same-course session merge, distinct teacher/class separation, overlap rejection and import deduplication.
- [x] Verify tests fail against the current one-row-per-import behavior.
- [x] Add schema compatibility columns and effective-week overlap calculation.
- [x] Route create, edit and import through the shared merge/conflict service.
- [x] Return `409` with the conflicting course and session details.
- [x] Run course tests and full suite.
- [x] Commit with `feat: merge courses and reject timetable conflicts`.

### Task 3: Normal AI Chat and Cloud Workspace Guidance

**Files:**
- Modify: `static/agent-workspace.js`
- Modify: `static/app.js`
- Modify: `static/styles.css`
- Modify: `app/learning/service.py`
- Test: `tests/test_ui_ai_chat.py`

**Interfaces:**
- Normal chat uses `/api/v1/learning/ai/chat`.
- Agent execution requires `environment=server|device` and an explicit workspace.

**Steps:**

- [x] Write failing tests for normal chat routing, readable missing-model errors and Agent/normal-message separation.
- [x] Implement normal chat in the AI page without task/tool event rendering.
- [x] In Cloud mode render lightweight chat instead of the Desktop Agent demo.
- [x] Add the 2-core/2-GB server-workspace notice and Desktop CTA.
- [x] Verify a model-backed “你好” response with a local fake OpenAI-compatible endpoint.
- [x] Run tests and full suite.
- [x] Commit with `fix: separate normal ai chat from agent execution`.

### Task 4: Today Dashboard and Calendar Notes

**Files:**
- Modify: `static/app.js`
- Modify: `static/styles.css`
- Create: `tests/browser_ui_product_optimization.py`

**Steps:**

- [x] Write failing static/browser assertions for “开启一段专注”, vertical course cards, task completion toggle, add-task entry and direct calendar notes.
- [x] Remove the decorative focus kicker line, note and expected-duration copy.
- [x] Build the vertical today schedule and compact focus panel.
- [x] Add task completion visibility and risk markers from API data.
- [x] Add direct notes add/edit/delete from calendar agenda cells.
- [x] Remove “生成复习计划” controls while keeping plan display/edit.
- [x] Run data/API tests and browser tests.
- [x] Commit with `feat: refine today and calendar workflows`.

### Task 5: Practice Import Layout and Confirmation

**Files:**
- Modify: `static/exambank.js`
- Modify: `static/exambank.css`
- Modify: `app/api/routes_exambank.py`
- Modify: `app/exambank/imports.py`
- Create: `tests/test_single_question_analysis.py`

**Steps:**

- [x] Write failing tests for AI text analysis, optional answer/analysis fields and image preservation.
- [x] Default single import to image mode.
- [x] Create side-by-side image/text intelligence layout.
- [x] Add confirmable AI extraction fields and editable knowledge points.
- [x] Preserve the original image when media exists.
- [x] Improve destination cards, counts and empty/new-library actions.
- [x] Run exam-bank tests and browser import checks.
- [x] Commit with `feat: improve single question intake`.

### Task 6: Growth Simplification and Fast First Paint

**Files:**
- Modify: `static/growth.js`
- Modify: `static/growth.css`
- Modify: `app/growth/service.py`
- Create: `tests/test_growth_dashboard_cache.py`
- Modify: `tests/browser_ui_product_optimization.py`

**Steps:**

- [x] Write failing tests for cache invalidation and cached dashboard reuse.
- [x] Remove Capability, Goals and Portfolio tabs and all cross-links.
- [x] Rename recent activity to “网站使用历史记录” and source it from site-history records.
- [x] Keep only focus minutes and active-day trends.
- [x] Render cached dashboard overview immediately, then refresh summary.
- [x] Keep level, weekly feedback, footprint, achievements and reports.
- [x] Verify no dead links and page first paint under one second with cache.
- [x] Run growth tests and full suite.
- [x] Commit with `feat: streamline growth archive`.

### Task 7: Navigation and Unified Account Settings

**Files:**
- Modify: `static/index.html`
- Modify: `static/app.js`
- Modify: `static/styles.css`
- Modify: `tests/test_static_shell.py`

**Steps:**

- [x] Write failing shell tests for removed internships and two sidebar utility entries.
- [x] Remove internships from navigation, titles and routes.
- [x] Merge profile, workspace settings and model settings into one two-column dialog.
- [x] Keep profile editing, workspace order/visibility/copy and model configuration.
- [x] Remove all decorative red/green rule pseudo-elements.
- [x] Run static and browser tests at 1440px and 1024px.
- [x] Commit with `feat: unify account and workspace settings`.

### Task 8: Full Acceptance and Delivery

**Files:**
- Create: `docs/testing/UI_PRODUCT_OPTIMIZATION_REPORT.md`
- Modify: `.planning/2026-11-28-ui-product-optimization/*`

**Steps:**

- [x] Run all Python tests.
- [x] Run the dedicated browser suite and screenshot every changed page.
- [x] Inspect screenshots for overflow, clipping and spacing.
- [x] Verify no deleted feature remains in nav, page tabs or internal links.
- [x] Record pass/fail/deferred outcomes.
- [x] Commit final test evidence.

## Self-Review

- All task-book first-stage data issues map to Tasks 1–3.
- Page refinements map to Tasks 4–7.
- Removed features have explicit navigation/cross-link tests.
- Real API/model and responsive browser checks are part of acceptance.
