# Experiment Ecosystem Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an extensible experiment catalog with fuzzy search, a complete Planck-constant guide, textbook extraction, local template recognition and format-preserving report generation with configurable AI token budgets and visible progress.

**Architecture:** Keep the existing science dataset, registered-method, Analysis Run and report pipeline as the reproducible calculation engine. Add focused catalog, textbook, template and generation services around it, then replace the science page's current first-level tab wall with an experiment-first workspace containing Experiment Library, My Experiments and Template Center.

**Tech Stack:** FastAPI, SQLite, python-docx, pypdf, existing OpenAI-compatible model configuration, existing science job/progress patterns, vanilla JavaScript/CSS, KaTeX, SVG, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-01-experiment-ecosystem-design.md`

## Global Constraints

- Original textbooks, data and templates are immutable; generated files are new artifacts.
- DOCX keeps the source OOXML package, styles, headers, footers, tables, images and page setup.
- AcroForm PDFs fill canonical fields and preserve page geometry.
- Ordinary PDF and DOC cannot claim pixel-perfect in-place filling; they produce an independent draft.
- AI may summarize, plan and map text, but may not invent numerical results or modify system mastery scores.
- Every persisted object and API access is owner scoped.
- AI uses the existing encrypted global text-model configuration.
- Each generation request accepts a user-defined `max_tokens` bounded by a platform maximum.
- Every AI stage is visible in a fixed-height, scrollable progress window.
- Existing science methods, data quality, run history and report downloads remain usable.
- Do not commit unless the user explicitly asks.

## Review Focus

- Searching “普朗克”“普朗克常数” and a typo such as “普朗咳常数” should find the seeded Planck experiment and explain why it matched.
- A DOCX with styles and images must remain structurally identical except for intended slot text and natural document-flow reflow.
- A non-fillable PDF must be clearly labeled as a draft, never silently presented as an unchanged template.
- A generation failure or token exhaustion must stop at a named stage and preserve completed content.
- A template or experiment belonging to another user must never appear in search, listing, generation or download.

---

### Task 1: Catalog Schema, Seed and Soft Search

**Files:**
- Create: `app/science/catalog.py`
- Modify: `app/science/store.py`
- Modify: `app/api/routes_science.py`
- Test: `tests/test_experiment_catalog.py`

**Interfaces:**
- Produces: `CatalogService.search(owner_id: str, query: str, category: str = "", discipline: str = "", limit: int = 20, offset: int = 0) -> dict[str, Any]`
- Produces: `CatalogService.get(owner_id: str, slug: str) -> dict[str, Any] | None`
- Produces: `CatalogService.import_pack(owner_id: str, payload: dict[str, Any]) -> dict[str, Any]`
- Produces: `GET /api/v1/science/catalog`, `GET /api/v1/science/catalog/{slug}`, `POST /api/v1/science/catalog/import`

- [ ] **Step 1: Write catalog tests**

```python
def test_planck_search_accepts_aliases_and_typo(client):
    for query in ("普朗克", "普朗克常数", "普朗咳常数"):
        data = client.get("/api/v1/science/catalog", params={"q": query}).json()
        assert data["items"][0]["slug"] == "planck-constant"
        assert data["items"][0]["match_reason"]

def test_private_catalog_pack_is_owner_scoped(first, second):
    created = first.post("/api/v1/science/catalog/import", json=PRIVATE_PACK)
    assert created.status_code == 200
    assert all(
        item["slug"] != PRIVATE_PACK["slug"]
        for item in second.get("/api/v1/science/catalog").json()["items"]
    )
```

- [ ] **Step 2: Run tests and observe missing tables/endpoints**

Run: `python -m pytest -q tests/test_experiment_catalog.py`

- [ ] **Step 3: Add schema and seed**

Create `science_experiments` and `science_experiment_packs` with the fields in the design. Seed built-in `planck-constant` idempotently. Use owner `""` for built-ins and the authenticated owner for private packs.

- [ ] **Step 4: Implement deterministic soft search**

Normalize case, whitespace and common punctuation. Rank exact title/alias, substring, keywords, then `difflib.SequenceMatcher`. Return `score`, `match_reason`, aliases and summary.

- [ ] **Step 5: Implement validated pack import**

Accept schema version, slug, title, aliases, principles, formulas, diagrams, discussions, keywords, data requirements and safety notes. Reject unsafe HTML/script fields and oversized payloads.

- [ ] **Step 6: Run catalog tests**

Run: `python -m pytest -q tests/test_experiment_catalog.py`

Expected: PASS.

### Task 2: Planck-Constant Experiment Content and Detail API

**Files:**
- Modify: `app/science/catalog.py`
- Modify: `app/api/routes_science.py`
- Create: `static/science-catalog.js`
- Create: `static/science-catalog.css`
- Test: `tests/test_experiment_catalog.py`

**Interfaces:**
- Consumes: `CatalogService.get(...)`
- Produces: experiment detail with `principles`, `formulas`, `diagrams`, `discussion`, `data_requirements`, `safety_notes`.

- [ ] **Step 1: Write content tests**

```python
def test_planck_detail_has_principle_formula_diagrams_and_short_answers(client):
    item = client.get("/api/v1/science/catalog/planck-constant").json()
    assert "eU_0 = hf - W_0" in item["formulas"][0]["latex"]
    assert {"apparatus", "stopping-voltage-plot"} <= {
        diagram["kind"] for diagram in item["diagrams"]
    }
    assert len(item["discussion"]) >= 5
    assert all(20 <= len(answer["answer"]) <= 280 for answer in item["discussion"])
```

- [ ] **Step 2: Add the Planck seed content**

Include the photoelectric principle, stopping-voltage derivation, safe SVG apparatus and plot diagrams, data requirements, and five concise evidence-focused discussions.

- [ ] **Step 3: Implement the experiment-detail UI**

Create a document-like reading surface with a sticky action rail, formula rendering, SVG diagrams and expandable short answers. Search results link to this detail view.

- [ ] **Step 4: Verify static syntax**

Run: `node --check static/science-catalog.js`

### Task 3: Textbook Import, Location and AI Compression

**Files:**
- Create: `app/science/textbooks.py`
- Modify: `app/science/store.py`
- Modify: `app/api/routes_science.py`
- Modify: `app/science/service.py`
- Test: `tests/test_science_textbooks.py`

**Interfaces:**
- Produces: `TextbookService.import_text(owner_id, project_id, filename, data, experiment_slug) -> dict`
- Produces: `TextbookService.extract_excerpts(owner_id, asset_id, experiment_slug) -> dict`
- Produces: `TextbookService.summarize(owner_id, asset_id, experiment_slug, target_characters, max_tokens) -> dict`
- Produces: `POST /api/v1/science/textbooks`, `POST /api/v1/science/textbooks/{asset_id}/excerpts`, `POST /api/v1/science/textbooks/{asset_id}/summary`

- [ ] **Step 1: Write extraction and source-locator tests**

```python
def test_pdf_textbook_finds_planck_pages_and_returns_locations(client):
    uploaded = client.post("/api/v1/science/textbooks", json=...)
    found = client.post(
        f"/api/v1/science/textbooks/{uploaded.json()['asset_id']}/excerpts",
        json={"experiment_slug": "planck-constant"},
    ).json()
    assert found["excerpts"][0]["locator"].startswith("page:")
    assert "普朗克" in found["excerpts"][0]["text"]

def test_summary_requires_configured_model_or_uses_marked_fallback(client):
    response = client.post(...)
    assert response.status_code == 200
    assert response.json()["mode"] in {"model", "extractive_fallback"}
```

- [ ] **Step 2: Reuse document extraction**

Use the existing library/science document extraction path for PDF, DOCX, DOC, TXT and Markdown. Persist extracted segment metadata without modifying the source.

- [ ] **Step 3: Add deterministic candidate ranking**

Score title, aliases, keywords, formulas and nearby headings. Preserve page or paragraph locator and text excerpt.

- [ ] **Step 4: Add AI compression**

Call the existing global model credentials with a prompt containing only selected excerpts and explicit target characters/token budget. Return model text plus source locators. Use a deterministic extractive fallback when no model is configured.

- [ ] **Step 5: Run textbook tests**

Run: `python -m pytest -q tests/test_science_textbooks.py`

### Task 4: Local Template Library and Recognition

**Files:**
- Create: `app/science/templates.py`
- Modify: `app/science/store.py`
- Modify: `app/api/routes_science.py`
- Create: `static/science-templates.js`
- Modify: `static/science-catalog.css`
- Test: `tests/test_science_templates.py`

**Interfaces:**
- Produces: `TemplateService.upload(owner_id, filename, data, name) -> dict`
- Produces: `TemplateService.recognize(owner_id, template_id) -> dict`
- Produces: `TemplateService.list_templates(owner_id, limit, offset) -> dict`
- Produces: `GET|POST /api/v1/science/templates`, `POST /api/v1/science/templates/{id}/recognize`

- [ ] **Step 1: Write template recognition tests**

```python
def test_docx_placeholders_and_styles_are_recognized(docx_factory, client):
    uploaded = upload_template(client, docx_factory())
    result = client.post(f"/api/v1/science/templates/{uploaded['id']}/recognize").json()
    assert {slot["key"] for slot in result["slots"]} >= {"principle", "result"}
    assert result["format"] == "docx"

def test_non_fillable_pdf_is_marked_draft_only(client, pdf_factory):
    result = recognize(client, pdf_factory())
    assert result["fidelity"] == "draft_only"
```

- [ ] **Step 2: Add owner-local template storage**

Store source, `recognized.json` and preview metadata under the owner's science template directory. Add `science_report_templates` metadata.

- [ ] **Step 3: Implement DOCX recognition**

Scan content controls, mustache placeholders, underline blanks, headings, tables and image anchors. Return stable slot IDs and paragraph/control locators.

- [ ] **Step 4: Implement PDF recognition**

Use `pypdf` AcroForm fields. For PDFs without fields, return headings/text blocks as a draft map and fidelity `draft_only`.

- [ ] **Step 5: Implement DOC conversion branch**

Attempt the existing trusted conversion path. Mark fidelity `converted_docx`.

- [ ] **Step 6: Build Template Center UI**

Support upload, rename, preview, recognize, delete and select. Preserve original files and show fidelity clearly.

- [ ] **Step 7: Run tests and syntax checks**

Run: `python -m pytest -q tests/test_science_templates.py`

Run: `node --check static/science-templates.js`

### Task 5: Report Generation Modes, Token Budget and Progress

**Files:**
- Create: `app/science/generation.py`
- Modify: `app/science/store.py`
- Modify: `app/api/routes_science.py`
- Modify: `app/science/service.py`
- Modify: `static/science-templates.js`
- Test: `tests/test_science_generation.py`

**Interfaces:**
- Produces: `GenerationService.start(owner_id, project_id, payload: dict) -> dict`
- Produces: `GenerationService.get(owner_id, job_id) -> dict`
- Produces: `GenerationService.cancel(owner_id, job_id) -> dict`
- Produces: `POST /api/v1/science/generations`, `GET /api/v1/science/generations/{id}`, `POST /api/v1/science/generations/{id}/cancel`

- [ ] **Step 1: Write generation-mode and budget tests**

```python
def test_generation_requires_template_for_template_mode(client):
    response = client.post("/api/v1/science/generations", json={
        "mode": "template", "max_tokens": 1200, "sections": ["principle"]
    })
    assert response.status_code == 400

def test_token_budget_is_persisted_and_bounded(client):
    job = client.post("/api/v1/science/generations", json={
        "mode": "free", "max_tokens": 4096
    }).json()
    assert job["max_tokens"] == 4096
```

- [ ] **Step 2: Implement durable generation job**

Persist stage, progress, used tokens, budget, output, errors and timestamps. Stages are `extracting`, `locating`, `planning`, `generating`, `mapping`, `validating`.

- [ ] **Step 3: Implement free mode**

Compose content from the selected experiment, textbook summaries, confirmed protocol and completed Analysis Runs. AI writes prose only; numerical values come from run outputs.

- [ ] **Step 4: Implement DOCX template mode**

Copy the source DOCX, replace confirmed content-control/placeholder slots while retaining run/paragraph style, then save a new file. Never mutate the template.

- [ ] **Step 5: Implement fillable PDF mode**

Clone and update AcroForm fields with `pypdf`, then reopen and verify field values. Non-fillable PDFs create a separate draft document.

- [ ] **Step 6: Implement progress and cancellation**

Publish each stage and token count to the job record. Cancellation stops before the next model call and preserves completed stages.

- [ ] **Step 7: Run generation tests**

Run: `python -m pytest -q tests/test_science_generation.py`

### Task 6: Experiment-First Science Workspace

**Files:**
- Modify: `static/science.js`
- Modify: `static/science.css`
- Modify: `static/index.html`
- Modify: `static/app.js`
- Delete obsolete code: old first-level tab wall and unused free-floating experiment cards in `static/science.js`
- Test: `tests/browser_science_catalog.py`

**Interfaces:**
- Consumes: catalog, textbook, template and generation APIs.
- Produces: three first-level surfaces `catalog`, `projects`, `templates`; project data/compute screens remain accessible inside a project.

- [ ] **Step 1: Write browser flow**

```python
def test_search_open_planck_then_template_and_progress(page):
    open_science(page)
    page.get_by_placeholder("搜索实验").fill("普朗咳常数")
    page.get_by_text("普朗克常数测量").click()
    expect(page.get_by_role("heading", name="实验原理")).to_be_visible()
    expect(page.locator(".science-progress-window")).to_be_visible()
```

- [ ] **Step 2: Replace first-level navigation**

Use a search-led experiment catalog, project list and template center. Remove tabs whose only role was exposing internal data-processing tools at the top level.

- [ ] **Step 3: Preserve project internals**

Keep data quality, AI plan, registered computation, figures, runs, sources, reports and recycle accessible from the selected project.

- [ ] **Step 4: Add AI progress component**

Implement a fixed-height scroll area with stage list, percentage, token budget, cancel and failure details.

- [ ] **Step 5: Verify responsive and keyboard behavior**

Run the browser flow at desktop and mobile widths; check focus, tab overflow and progress-window scrolling.

### Task 7: Migration, Cleanup and Full Verification

**Files:**
- Modify: `docs/SCIENCE_WORKBENCH.md`
- Create: `docs/SCIENCE_EXPERIMENT_ECOSYSTEM_DELIVERY.md`
- Modify: `README.md`
- Test: full suite and browser suites

**Interfaces:**
- Consumes all prior tasks.
- Produces release documentation with supported fidelity and known boundaries.

- [ ] **Step 1: Verify idempotent schema migration**

Open an existing science database twice and assert no duplicate seed experiments, templates or generation jobs.

- [ ] **Step 2: Remove only superseded UI code**

Delete dead render functions, event branches and CSS selectors that are not referenced after the experiment-first navigation. Keep all backend calculation methods and existing project workflows.

- [ ] **Step 3: Run focused tests**

Run: `python -m pytest -q tests/test_experiment_catalog.py tests/test_science_textbooks.py tests/test_science_templates.py tests/test_science_generation.py tests/test_science_workbench.py`

- [ ] **Step 4: Run browser tests**

Run: `python tests/browser_science_catalog.py`
Run: `python tests/browser_science.py`

- [ ] **Step 5: Run full verification**

Run: `python -m pytest -q`
Run: `node --check static/science.js`
Run: `node --check static/science-catalog.js`
Run: `node --check static/science-templates.js`
Run: `python tests/browser_smoke.py`

- [ ] **Step 6: Update delivery documentation**

Document completed features, format-fidelity contract, token budget behavior, known limitations, test counts and deferred public marketplace features.
