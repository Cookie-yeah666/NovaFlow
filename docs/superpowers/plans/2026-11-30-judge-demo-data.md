# Judge Demo Data Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Seed a complete, stable `admin123` judge-demo workspace and expose the demo credentials on the login page.

**Architecture:** A new idempotent seeder calls existing domain services and stores. FastAPI startup optionally invokes it; a CLI supports initialization on the server. Ordinary accounts remain empty.

**Tech Stack:** Python 3.12, FastAPI, SQLite, ReportLab, Pillow, existing StudyForge stores/services.

**Spec:** `docs/superpowers/specs/2026-11-30-judge-demo-data-design.md`

## Global Constraints

- Demo owner: `admin123`.
- Local password: `88888888`.
- Anchor date: `2026-11-30`.
- Never seed any other owner.
- Seeder must be idempotent.
- Do not populate `data` or `internships`.

## Review Focus

- Re-running startup must not duplicate tasks/questions/papers.
- A missing compiler must not fail startup.
- Generated PDFs/images must be safe release assets and excluded from Git.
- Existing non-demo users must remain empty.
- The C++ workspace must be visible in the Agent UI, not only on disk.

---

### Task 1: Seed Marker And Demo Identity

**Files:**
- Create: `app/demo/judge_seed.py`
- Modify: `app/config.py`
- Modify: `START_STUDYFORGE.bat`
- Test: `tests/test_judge_demo_seed.py`

**Interfaces:**
- Produces: `seed_judge_demo(container, owner_id: str, *, force: bool = False) -> dict[str, Any]`
- Produces: settings `judge_demo_seed_enabled: bool`, `judge_demo_owner: str`

- [ ] Add additive `demo_seed_runs(owner_id, seed_version, seeded_at)` marker.
- [ ] Seed marker returns `already_seeded=True` on repeat.
- [ ] Point local launcher credentials to `admin123 / 88888888`.

### Task 2: Learning, Calendar, And Growth Fixtures

**Files:**
- Modify: `app/demo/judge_seed.py`
- Test: `tests/test_judge_demo_seed.py`

- [ ] Seed courses, tasks, exams, academic events, focus/activity records.
- [ ] Seed AI conversations and messages.
- [ ] Seed goals, self-assessment, portfolio, and report records.
- [ ] Verify datasets are non-empty and second seed adds no rows.

### Task 3: Wrong Books And Question Bank

**Files:**
- Modify: `app/demo/judge_seed.py`
- Test: `tests/test_judge_demo_seed.py`

- [ ] Generate four question images with Pillow.
- [ ] Create one wrong book and four questions.
- [ ] Create one bank collection and six questions.
- [ ] Add attempts/review records with mixed outcomes.

### Task 4: Library Documents

**Files:**
- Modify: `app/demo/judge_seed.py`
- Test: `tests/test_judge_demo_seed.py`

- [ ] Generate a multi-page PDF with text and an embedded figure.
- [ ] Import PDF, Markdown, and text documents through `LibraryService.ingest`.
- [ ] Add page/block annotations and reading progress.

### Task 5: Literature And Agent C++ Workspace

**Files:**
- Modify: `app/demo/judge_seed.py`
- Test: `tests/test_judge_demo_seed.py`

- [ ] Import three real-paper research summaries with notes/highlights/collections.
- [ ] Create `C++ 奇偶判断实验` workspace and write code/test/readme files.
- [ ] Compile and run when a compiler is available; otherwise record the check.
- [ ] Seed a completed Agent task trace with file changes and terminal output.

### Task 6: Login Copy, CLI, Startup, And Verification

**Files:**
- Create: `tools/seed_judge_demo.py`
- Modify: `app/main.py`
- Modify: `static/portal/login.html`
- Modify: `static/app.js`
- Test: `tests/test_judge_demo_seed.py`
- Test: `tests/browser_judge_demo.py`

- [ ] Show demo credentials on both login renders.
- [ ] Add CLI `--owner admin123`.
- [ ] Invoke startup seed behind `STUDYFORGE_JUDGE_DEMO_SEED_ENABLED=true`.
- [ ] Verify all visible modules with a browser.
- [ ] Verify a second user remains empty.
