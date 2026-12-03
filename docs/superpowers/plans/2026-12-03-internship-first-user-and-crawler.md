# Internship First-User Flow and Public-Page Crawler Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Deliver a first-user internship flow with major-aware categories, editable AI conditions, owner-scoped saved preferences, and a compliant public-page crawler for internship sites without a documented API.

**Architecture:** Extend the existing internship module in place. The backend adds category coverage and preference persistence, the AI layer emits editable structured intent, the frontend turns the existing right rail into a profile/AI workspace, and a dedicated Playwright adapter ingests public Shixiseng cards without bypassing login or CAPTCHA.

**Tech Stack:** FastAPI, Pydantic v2, SQLite, native HTML/CSS/JavaScript, Playwright, fontTools, pytest

**Spec:** `docs/superpowers/specs/2026-12-03-internship-first-user-and-sourcing-design.md`

## Global Constraints

- AI never creates a job ID that is absent from the database.
- Unknown salary, duration, or requirements remain unknown; they are never guessed.
- Public-page crawling stops on login walls, CAPTCHA, 401/403/429 challenge pages, and never bypasses them.
- Every source runs through the existing `RawPosting` and sync lifecycle.
- A single source failure does not clear jobs from other sources.
- All user preference data is owner-scoped.
- Chinese and English search, `C++`, and punctuation must not produce HTTP 500.

## Review Focus

- A brand-new user with no profile must still understand the page and get useful results.
- AI tags must be inspectable and removable; removing a tag changes the result without another model call.
- Multi-city jobs must match every stored city, not only the first raw location.
- A public-page crawler encountering anti-bot validation must degrade that source instead of returning fake jobs.
- Preference writes from one user must never leak into another user's search state.

---

### Task 1: Category Coverage and Owner Preferences

**Files:**
- Modify: `app/internships/models.py`
- Modify: `app/internships/store.py`
- Modify: `app/internships/service.py`
- Modify: `app/api/routes_internships.py`
- Test: `tests/test_internship_api.py`
- Test: `tests/test_internship_store.py`

**Interfaces:**
- Produces: `InternshipPreferences`, `InternshipStore.get_preferences(owner_id)`, `InternshipStore.save_preferences(owner_id, preferences)`, `InternshipService.categories()`
- Produces API: `GET /api/v1/internships/preferences`, `PUT /api/v1/internships/preferences`

- [x] **Step 1: Add failing API tests for owner-scoped preferences and category coverage metadata**
- [x] **Step 2: Run `python -m pytest tests/test_internship_api.py tests/test_internship_store.py -q` and verify the new tests fail**
- [x] **Step 3: Add the preferences model, SQLite table, owner-scoped methods, category coverage query, and routes**
- [x] **Step 4: Run the same tests and verify they pass**
- [x] **Step 5: Commit only the task files**

### Task 2: AI Intent Tags

**Files:**
- Modify: `app/internships/ai.py`
- Modify: `app/api/routes_internships.py`
- Test: `tests/test_internship_ai.py`
- Test: `tests/test_internship_api.py`

**Interfaces:**
- Extends: `InternshipIntent` with `major_family_id`, `major_detail`, `study_year`, and `remote_preference`
- Produces: `InternshipAIService.tags(intent) -> list[dict]`
- Produces API: `POST /api/v1/internships/intent/parse`
- Produces API: `POST /api/v1/internships/ai/jobs`

- [x] **Step 1: Add failing tests for major-aware parsing, tag serialization, removing a city tag, and rejecting fabricated job IDs**
- [x] **Step 2: Run the task tests and verify RED**
- [x] **Step 3: Implement the new intent fields, tags, structured search, and category filter**
- [x] **Step 4: Run the task tests and verify GREEN**
- [x] **Step 5: Commit only the task files**

### Task 3: First-User and Editable AI Workspace

**Files:**
- Modify: `static/features/internships/index.js`
- Modify: `static/features/internships/internships.css`
- Modify: `static/index.html`
- Test: `tests/browser_internships.py`
- Test: `tests/test_internship_ui_static.py`

**Interfaces:**
- Consumes: categories and preferences APIs from Task 1
- Consumes: intent parse and AI jobs APIs from Task 2
- Produces: `data-first-run-guide`, `data-preferences-form`, `data-clear-intent`, `data-apply-intent`, and `data-load-more`

- [x] **Step 1: Add failing browser assertions for the three-step guide, profile fields, AI tags, tag removal, save, and load-more**
- [x] **Step 2: Run the browser test and verify RED**
- [x] **Step 3: Implement the guide, right-rail profile, editable tags, preference save, and pagination**
- [x] **Step 4: Run static tests and browser test and verify GREEN**
- [x] **Step 5: Commit only the task files**

### Task 4: Shixiseng Public-Page Adapter

**Files:**
- Create: `app/internships/sources/shixiseng.py`
- Modify: `app/internships/sources/base.py`
- Modify: `app/internships/catalog.py`
- Modify: `requirements.txt`
- Test: `tests/test_shixiseng_source.py`
- Fixture: `tests/fixtures/internships/shixiseng_cards.html`

**Interfaces:**
- Produces: `ShixisengConnector(source, client, browser_factory=None).fetch() -> FetchBatch`
- Produces: `decode_font_mapping(font_bytes) -> dict[str, str]`
- Produces source id: `shixiseng`

- [x] **Step 1: Add failing tests for PUA decoding, card parsing, source URL normalization, and anti-bot challenge handling**
- [x] **Step 2: Run `python -m pytest tests/test_shixiseng_source.py -q` and verify RED**
- [x] **Step 3: Implement the browser adapter with public-page rate limiting, font interception, challenge detection, and source degradation**
- [x] **Step 4: Run the task tests and verify GREEN**
- [x] **Step 5: Run one live single-page sync; if challenge appears, verify it is reported as degraded and does not insert partial fake data**
- [x] **Step 6: Commit only the task files**

### Task 5: Integration, Coverage Gate, and End-to-End Verification

**Files:**
- Modify: `app/internships/service.py`
- Modify: `app/internships/worker.py`
- Modify: `app/api/routes_internships.py`
- Test: `tests/test_internship_worker.py`
- Test: `tests/browser_internships.py`
- Test: `tests/test_internship_api.py`

**Interfaces:**
- Consumes: all previous tasks
- Produces: category `enabled` based on persisted coverage, source-level health for Shixiseng, and a single coherent browser flow

- [x] **Step 1: Add failing integration tests for category gating, crawler health, saved preference reuse, and all-source failure isolation**
- [x] **Step 2: Run the integration tests and verify RED**
- [x] **Step 3: Implement category gating and integrate preference/crawler behavior**
- [x] **Step 4: Run `python -m pytest tests -k internship -q` and `python tests/browser_internships.py`**
- [x] **Step 5: Run a real local sync for `shixiseng` and record the observed source state**
- [x] **Step 6: Commit only the task files**

## Self-Review

- Spec coverage: first-user guide, preferences, AI tags, major taxonomy, public-page crawler, source health, and pagination are each assigned to a task.
- Interface consistency: category and preference names match Tasks 1–3; crawler returns the established `FetchBatch`.
- Review focus has a covering test in Tasks 1, 2, 3, 4, and 5.
- Source expansion beyond Shixiseng remains a separate follow-up plan after this vertical slice is green.

