# Experiment Data Worksheet Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an editable raw-measurement worksheet for the Planck experiment that computes grouped statistics and regenerates the chart with Python.

**Architecture:** A focused backend module validates raw rows, groups by wavelength, calculates sample SD and linear regression, and renders SVG/PNG. A FastAPI endpoint exposes that fixed calculation. The experiment page owns editable row state, local draft persistence, CSV import/export, and result rendering.

**Tech Stack:** FastAPI, Pydantic, NumPy, SciPy, Matplotlib, vanilla JavaScript, CSS.

**Spec:** `docs/superpowers/specs/2026-12-03-experiment-data-worksheet-design.md`

## Global Constraints

- Each row is one raw repeat measurement.
- Group rows by wavelength and calculate sample standard deviation with `ddof=1`.
- At least two distinct wavelengths are required for a fit.
- Reject non-finite numbers, blank cells, more than 500 rows, and wavelengths outside `(0, 2000] nm`.
- Use a medium fit-line width of `1.65 pt`; error bars stay at `0.9 pt`.
- Keep existing experiment, template, generation, and account behavior intact.
- Do not commit the already-dirty worktree unless explicitly requested.

## Review Focus

- Duplicate wavelengths with unequal repeat counts must group correctly.
- One-repeat groups must remain usable while warning that SD is unavailable.
- Blank rows and partially filled rows must not silently disappear from a calculation.
- A stale browser draft must not make the page fail when its JSON is invalid.
- Rapid add/delete/input actions must not lose the current editable values.

---

### Task 1: Planck Calculation And Renderer

**Files:**
- Create: `app/science/experiment_worksheet.py`
- Create: `tests/test_experiment_worksheet.py`

**Interfaces:**
- Produces: `analyze_planck_measurements(rows: list[dict[str, Any]]) -> dict[str, Any]`
- Produces: `render_planck_plot(analysis: dict[str, Any], *, title: str, data_status: str) -> dict[str, bytes]`

- [ ] **Step 1: Write failing tests for grouping, sample SD, regression, invalid rows, and SVG output.**
- [ ] **Step 2: Run `python -m pytest -q tests/test_experiment_worksheet.py` and confirm failure.**
- [ ] **Step 3: Implement validation, grouping, least-squares fit, 95% fitted-mean band, statistics, and Matplotlib SVG/PNG rendering.**
- [ ] **Step 4: Rerun the focused test and confirm it passes.**

### Task 2: Authenticated Experiment Plot API

**Files:**
- Modify: `app/api/routes_science.py`
- Modify: `tests/test_experiment_worksheet.py`

**Interfaces:**
- Adds: `POST /api/v1/science/catalog/{slug}/plot`
- Request: `{"rows": [{"wavelength_nm": 577.0, "stopping_voltage_v": 0.438}, ...]}`
- Response: `{"svg": "<svg...>", "analysis": {...}}`

- [ ] **Step 1: Add a failing API test for `planck-constant`, invalid slug, and invalid row data.**
- [ ] **Step 2: Add the request model and route without allowing arbitrary execution.**
- [ ] **Step 3: Verify the endpoint returns SVG and structured fitting results.**

### Task 3: Editable Experiment Worksheet UI

**Files:**
- Modify: `static/science.js`
- Modify: `static/science.css`
- Modify: `tests/browser_science_catalog.py`

**Interfaces:**
- Adds worksheet state keyed by experiment slug in `localStorage`.
- Adds row actions: `planck-add-row`, `planck-delete-row`, `planck-clear`, `planck-load-example`, `planck-download`.
- Adds form submission for `science-planck-lab-form`.

- [ ] **Step 1: Extend the browser test to require three initial rows, add/delete behavior, example loading, computation, result cards, and a regenerated chart.**
- [ ] **Step 2: Implement draft loading/saving, editable inputs, derived frequency, CSV import/export, and script-safe SVG preview URLs.**
- [ ] **Step 3: Style the worksheet for desktop, tablet, and mobile without nested page scrolling.**
- [ ] **Step 4: Run the catalog browser test and inspect the captured worksheet screenshot.**

### Task 4: Shared Visual Output And Final Verification

**Files:**
- Modify: `scripts/generate_science_experiment_figures.py`
- Modify: `tests/test_science_figure_assets.py`
- Modify: `app/science/catalog.py`

**Interfaces:**
- Keeps generated static assets compatible with the catalog contract.
- Uses the same medium line treatment as the interactive renderer.

- [ ] **Step 1: Route static Planck chart generation through the shared worksheet renderer or keep equivalent output with a `1.65 pt` line.**
- [ ] **Step 2: Run figure asset, worksheet, catalog, JavaScript syntax, and browser tests.**
- [ ] **Step 3: Inspect the generated PNG for clipping, overlap, Chinese glyphs, and readable line weights.**
- [ ] **Step 4: Run the complete relevant test set and report any unrelated failures separately.**
