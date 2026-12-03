# StudyForge Internship Hub P0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a feature-flagged computer-internship discovery, filtering, detail, bookmark and AI-search loop backed by a normalized SQLite job catalog and independently testable source adapters.

**Architecture:** Add an isolated `app/internships` domain to the existing FastAPI application. Source adapters write one normalized job model into `internships.db`; the public catalog is shared while bookmarks are owner-scoped; the existing native HTML/CSS/JS shell renders the new view through the existing `StudyForge.registerView` hook. AI parses a user request into a constrained intent, deterministic code performs hard filtering and scoring, and the model may only explain or reorder jobs returned by the database.

**Tech Stack:** Python 3.14, FastAPI, Pydantic 2, httpx, SQLite/FTS5, existing FastAPI auth/session middleware, existing native HTML/CSS/JavaScript, pytest, Playwright browser smoke tests.

**Spec:** `docs/superpowers/specs/2026-12-02-internship-experience-master-design.md`

## Global Constraints

- Do not rewrite StudyForge outside the internship domain.
- Do not introduce React, Vue, Redis, RabbitMQ, Elasticsearch, PostgreSQL, ChromaDB, or Ollama.
- Keep the P0 feature hidden behind `STUDYFORGE_INTERNSHIP_HUB_ENABLED=false` until the P0 acceptance gate passes.
- P0 navigation contains only `发现` and `收藏`; comparisons, saved searches, alerts and the application board are P1.
- Public job tables contain no `owner_id`; bookmarks and other user rows always use the authenticated `AuthUser.user_id`.
- Every production job must have `source_id`, `source_job_id`, an official URL and `last_seen_at`.
- Never scrape behind login, CAPTCHA or access controls; only fixed, allow-listed public source URLs may be requested.
- Default tests use fixtures and injected HTTP transports; they must not call the network.
- Keep raw source values; unknown derived fields remain `NULL`.
- A failed, partial or truncated source scan must not close jobs.
- AI cannot create job IDs, salary values, deadlines, companies or application URLs.
- Stage only files named by the current task. The branch already contains unrelated user changes.

## Review Focus

- A source returning an incomplete list must not close jobs that were simply not returned.
- A job with an unmet hard requirement must not receive a high match score.
- A source update must never overwrite a user's bookmark note or application state.
- Two users must never see each other's bookmarks.
- An AI response containing a fabricated `job_id` must be rejected and replaced by deterministic ranking.

---

## File Structure

```text
app/internships/
  __init__.py
  catalog.py
  models.py
  store.py
  normalize.py
  dedupe.py
  scoring.py
  service.py
  ai.py
  worker.py
  sources/
    __init__.py
    base.py
    http.py
    greenhouse.py
    lever.py
    ashby.py
    smartrecruiters.py
    workday.py
    beisen.py

app/api/routes_internships.py

static/features/internships/
  index.js
  internships.css

tests/
  fixtures/internships/
  test_internship_store.py
  test_internship_sources.py
  test_internship_normalize.py
  test_internship_dedupe.py
  test_internship_lifecycle.py
  test_internship_api.py
  test_internship_saved.py
  test_internship_scoring.py
  test_internship_ai.py
  browser_internships.py

scripts/check_internship_sources.py
```

Each source file owns one wire format. `service.py` owns use cases. `store.py` is the only code that executes internship SQL. `scoring.py` contains no network calls. `ai.py` contains no SQL.

### Task 1: Feature Configuration, Domain Types, and SQLite Store

**Files:**
- Create: `app/internships/__init__.py`
- Create: `app/internships/models.py`
- Create: `app/internships/store.py`
- Modify: `app/config.py`
- Test: `tests/test_internship_store.py`

**Interfaces:**
- Consumes: `Settings.data_dir`, `AuthUser.user_id`.
- Produces: `InternshipJob`, `JobSourceLink`, `JobFilters`, `JobPage`, `SavedJob`; `InternshipStore(path: Path)`; `search(filters: JobFilters, *, limit: int, offset: int) -> JobPage`; `get_job(job_id: str) -> dict | None`; `save_job(owner_id: str, job_id: str) -> dict`; `remove_saved_job(owner_id: str, job_id: str) -> bool`; `list_saved_jobs(owner_id: str) -> list[dict]`.

- [ ] **Step 1: Write store tests**

Cover:

```python
def test_raw_salary_is_preserved_and_unknown_remains_null(tmp_path):
    store = InternshipStore(tmp_path / "internships.db")
    store.upsert_job(fixture_job(salary_raw="面议"), source_link())
    job = store.get_job("job-1")
    assert job["salary_raw"] == "面议"
    assert job["salary_min"] is None

def test_save_job_is_idempotent_and_owner_scoped(tmp_path):
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")
    assert store.save_job("user-a", "job-1")["saved"] is True
    assert store.save_job("user-a", "job-1")["saved"] is True
    assert store.list_saved_jobs("user-a")[0]["job_id"] == "job-1"
    assert store.list_saved_jobs("user-b") == []
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_store.py -v`  
Expected: FAIL because `app.internships.store` does not exist.

- [ ] **Step 3: Implement schema and types**

Store schema:

```text
internship_sources
internship_jobs
internship_job_source_links
internship_job_locations
internship_job_skills
internship_saved_jobs
internship_sync_runs
internship_source_health
internship_jobs_fts
```

Add `internship_hub_enabled: bool = False` and `internship_db: str = "internships.db"` to `Settings`; add `internship_db_path` property.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_store.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/__init__.py app/internships/models.py app/internships/store.py app/config.py tests/test_internship_store.py
git commit -m "feat: add internship catalog foundation"
```

### Task 2: Connector Contract and Allow-Listed HTTP Fetcher

**Files:**
- Create: `app/internships/sources/__init__.py`
- Create: `app/internships/sources/base.py`
- Create: `app/internships/sources/http.py`
- Create: `app/internships/catalog.py`
- Test: `tests/test_internship_sources.py`

**Interfaces:**
- Consumes: `SourceDefinition`, `httpx.Client`, injected `httpx.MockTransport`.
- Produces: `RawPosting`; `FetchBatch(postings: list[RawPosting], complete: bool, truncated_reason: str | None)`; `SourceConnector.fetch() -> FetchBatch`; `SourceFetchError(code: str, message: str, retryable: bool)`; `AllowlistedHttpClient.get_json(url: str) -> object`; `get_connector(source: SourceDefinition, client: AllowlistedHttpClient) -> SourceConnector`.

- [ ] **Step 1: Write failing connector-contract tests**

Cover:

```python
def test_rejects_url_outside_source_allowlist():
    client = AllowlistedHttpClient({"boards-api.greenhouse.io"})
    with pytest.raises(SourceFetchError) as exc:
        client.get_json("https://127.0.0.1/private")
    assert exc.value.code == "host_not_allowed"

def test_maps_429_to_retryable_error(monkeypatch):
    client = client_returning(429)
    with pytest.raises(SourceFetchError) as exc:
        client.get_json("https://boards-api.greenhouse.io/v1/boards/acme/jobs")
    assert exc.value.code == "rate_limited"
    assert exc.value.retryable is True
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_sources.py -k "contract or allowlist or 429" -v`  
Expected: FAIL because the connector modules do not exist.

- [ ] **Step 3: Implement contract**

`RawPosting` fields:

```text
source_id, source_job_id, company, title, source_url, apply_url,
location_raw, salary_raw, requirements_text, description_excerpt,
employment_type, posted_at_raw, deadline_raw, raw
```

No source connector writes the database. `catalog.py` contains fixed source definitions and company board tokens; it cannot accept an arbitrary URL from an HTTP request.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_sources.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/catalog.py app/internships/sources/__init__.py app/internships/sources/base.py app/internships/sources/http.py tests/test_internship_sources.py
git commit -m "feat: add internship source connector contract"
```

### Task 3: Greenhouse, Lever, and Ashby Connectors

**Files:**
- Create: `app/internships/sources/greenhouse.py`
- Create: `app/internships/sources/lever.py`
- Create: `app/internships/sources/ashby.py`
- Create: `tests/fixtures/internships/greenhouse_jobs.json`
- Create: `tests/fixtures/internships/lever_jobs.json`
- Create: `tests/fixtures/internships/ashby_jobs.json`
- Modify: `tests/test_internship_sources.py`

**Interfaces:**
- Consumes: `AllowlistedHttpClient`.
- Produces: `GreenhouseConnector`, `LeverConnector`, `AshbyConnector`, each implementing `fetch() -> FetchBatch`.

- [ ] **Step 1: Add connector tests**

Assert:

- Greenhouse uses `content=true`;
- description HTML is converted to text and truncated;
- Lever maps `hostedUrl`, `categories.location` and `descriptionPlain`;
- Ashby maps `jobUrl`, `location`, `descriptionHtml`;
- stable `source_job_id` is retained;
- malformed entries without title/id/URL are skipped and counted.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_sources.py -k "greenhouse or lever or ashby" -v`  
Expected: FAIL because the connectors do not exist.

- [ ] **Step 3: Implement the three mappings**

Use bounded response sizes and `include_descriptions=True`. Never call one detail endpoint per job for these three providers unless the list response has no description and the configured cap is not exceeded.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_sources.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/sources/greenhouse.py app/internships/sources/lever.py app/internships/sources/ashby.py tests/fixtures/internships/greenhouse_jobs.json tests/fixtures/internships/lever_jobs.json tests/fixtures/internships/ashby_jobs.json tests/test_internship_sources.py
git commit -m "feat: add primary ATS connectors"
```

### Task 4: SmartRecruiters and Workday Connectors

**Files:**
- Create: `app/internships/sources/smartrecruiters.py`
- Create: `app/internships/sources/workday.py`
- Create: `tests/fixtures/internships/smartrecruiters_jobs.json`
- Create: `tests/fixtures/internships/workday_jobs.json`
- Modify: `tests/test_internship_sources.py`

**Interfaces:**
- Produces: `SmartRecruitersConnector.fetch()`, `WorkdayConnector.fetch()`.
- Workday consumes `tenant`, `wd_host`, `site` from a fixed `SourceDefinition`.

- [ ] **Step 1: Add tests for the documented traps**

Assert:

- SmartRecruiters `200 + totalFound=0` is a valid empty board, not a connector exception;
- SmartRecruiters paginates using `limit=100`;
- Workday uses POST JSON with page size at most 20;
- Workday inserts the configured inter-page delay;
- Workday treats a failed page as an error and marks the result truncated, never as end-of-list.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_sources.py -k "smartrecruiters or workday" -v`  
Expected: FAIL because the connectors do not exist.

- [ ] **Step 3: Implement connectors**

Return `FetchBatch` from both connectors so lifecycle code can distinguish a full scan from a partial one.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_sources.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/sources/smartrecruiters.py app/internships/sources/workday.py tests/fixtures/internships/smartrecruiters_jobs.json tests/fixtures/internships/workday_jobs.json tests/test_internship_sources.py
git commit -m "feat: add SmartRecruiters and Workday connectors"
```

### Task 5: Beisen Public Careers Connector

**Files:**
- Create: `app/internships/sources/beisen.py`
- Create: `tests/fixtures/internships/beisen_jobs.json`
- Create: `THIRD_PARTY_NOTICES.md`
- Modify: `tests/test_internship_sources.py`

**Interfaces:**
- Produces: `BeisenConnector.fetch() -> FetchBatch`.
- Consumes only fixed `*.zhiye.com` source origins from `catalog.py`.

- [ ] **Step 1: Add tests**

Assert:

- POST body includes page, page size, category and display fields;
- job ID, title, locations, duty and requirement map to `RawPosting`;
- an HTML fallback is used only when the public JSON endpoint fails;
- missing title or job ID entries are skipped;
- no login/cookie is required.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_sources.py -k beisen -v`  
Expected: FAIL because the Beisen connector does not exist.

- [ ] **Step 3: Implement the adapter**

Port the field mapping from `career-agent/crawlers/beisen.py` into the local connector contract under MIT attribution. Do not import Career Agent as a runtime dependency.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_sources.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/sources/beisen.py tests/fixtures/internships/beisen_jobs.json tests/test_internship_sources.py THIRD_PARTY_NOTICES.md
git commit -m "feat: add Beisen careers connector"
```

### Task 6: Normalization and Explainable Salary Parsing

**Files:**
- Create: `app/internships/normalize.py`
- Create: `tests/test_internship_normalize.py`

**Interfaces:**
- Consumes: `RawPosting`.
- Produces: `normalize_posting(raw: RawPosting, source: SourceDefinition) -> NormalizedPosting`; `parse_salary(text: str | None) -> SalaryRange`; `extract_skills(requirements: str | None) -> tuple[list[str], list[str]]`.

- [ ] **Step 1: Write normalization tests**

Assert:

```python
def test_day_rate_preserves_raw_and_derives_monthly_equivalent():
    salary = parse_salary("260-350元/天")
    assert salary.raw == "260-350元/天"
    assert salary.min == 260
    assert salary.max == 350
    assert salary.period == "DAY"
    assert salary.monthly_min == Decimal("5655.00")

def test_negotiable_salary_is_not_numeric():
    salary = parse_salary("面议")
    assert salary.min is None
    assert salary.max is None

def test_required_and_preferred_skills_keep_wording():
    required, preferred = extract_skills("必须熟悉Python；有RAG项目经验优先")
    assert required == ["Python"]
    assert preferred == ["RAG"]
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_normalize.py -v`  
Expected: FAIL because normalization functions do not exist.

- [ ] **Step 3: Implement deterministic normalization**

Use 21.75 working days/month. Preserve all raw values. Unknown fields remain `None`. Do not infer deadline or graduation year from publication time.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_normalize.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/normalize.py tests/test_internship_normalize.py
git commit -m "feat: normalize internship postings"
```

### Task 7: Deduplication and Job Lifecycle Rules

**Files:**
- Create: `app/internships/dedupe.py`
- Modify: `app/internships/store.py`
- Create: `tests/test_internship_dedupe.py`
- Create: `tests/test_internship_lifecycle.py`

**Interfaces:**
- Produces: `DuplicateDecision`; `match_existing_job(candidate: NormalizedPosting, existing: list[NormalizedPosting]) -> DuplicateDecision`; `finish_source_scan(source_id: str, seen_source_job_ids: set[str], complete: bool) -> LifecycleResult`.

- [ ] **Step 1: Write tests**

Assert:

- exact apply URL merges across sources;
- same company/title in different cities does not merge by default;
- changed content hash updates the source link;
- a failed/truncated scan closes nothing;
- two complete scans without a job mark its link `stale`;
- all source links closed marks canonical job `closed`;
- a live source link keeps the canonical job `live`.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_dedupe.py tests/test_internship_lifecycle.py -v`  
Expected: FAIL because lifecycle logic does not exist.

- [ ] **Step 3: Implement evidence-based decisions**

Use exact source keys first, canonical apply URL second, and conservative company/title/location/text similarity only as a review candidate. Store evidence JSON on the merge decision. Never delete a source link or user row during lifecycle updates.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_dedupe.py tests/test_internship_lifecycle.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/dedupe.py app/internships/store.py tests/test_internship_dedupe.py tests/test_internship_lifecycle.py
git commit -m "feat: add internship dedup and lifecycle"
```

### Task 8: Sync Service, Worker, Source Health, and Quality Metrics

**Files:**
- Create: `app/internships/service.py`
- Create: `app/internships/worker.py`
- Modify: `app/internships/store.py`
- Create: `scripts/check_internship_sources.py`
- Create: `tests/test_internship_worker.py`

**Interfaces:**
- Produces: `InternshipService.sync_source(source_id: str) -> SourceSyncResult`; `sync_all() -> SyncSummary`; `source_health()`; `catalog_metrics()`.
- Produces CLI: `python -m app.internships.worker --once [--source KEY]`.

- [ ] **Step 1: Write tests**

Assert:

- one source exception does not stop other sources;
- retryable timeout/429 increments consecutive failures;
- successful full scan updates `last_success_at`;
- two consecutive successes mark source `healthy`;
- partial scan records `truncated` and never closes jobs;
- quality metrics include active jobs, 24h new, salary completeness, official-link completeness, duplicate rate and stale/closed ratios.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_worker.py -v`  
Expected: FAIL because the worker and service do not exist.

- [ ] **Step 3: Implement worker**

Use a SQLite source lease with `lease_owner`, `lease_until`, heartbeat updates and stale-lease recovery. The FastAPI request path never fetches a source synchronously.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_worker.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/service.py app/internships/worker.py app/internships/store.py scripts/check_internship_sources.py tests/test_internship_worker.py
git commit -m "feat: add internship sync worker and source health"
```

### Task 9: Search, Detail, Category, and Source APIs

**Files:**
- Create: `app/api/routes_internships.py`
- Modify: `app/main.py`
- Modify: `app/deps.py`
- Test: `tests/test_internship_api.py`

**Interfaces:**
- Produces: `GET /api/v1/internships/categories`; `GET /api/v1/internships/jobs`; `GET /api/v1/internships/jobs/{job_id}`; `GET /api/v1/internships/sources`; `POST /api/v1/internships/admin/sync`.
- Container exposes `internships: InternshipService`.

- [ ] **Step 1: Write API tests**

Assert:

- only `computer` is enabled;
- filters combine correctly;
- pagination is capped at 100;
- detail includes all source links and evidence;
- default list excludes `closed`;
- bookmarked/stale behavior is explicit;
- `admin/sync` rejects non-admin users;
- response includes `last_refreshed_at`, `cache_state` and `source_summary`.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_api.py -v`  
Expected: FAIL because the routes are not registered.

- [ ] **Step 3: Implement routes**

Use `get_current_user` for user routes. Admin sync additionally checks `user.role == "admin"`. The API never starts a source sync inline.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_api.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/api/routes_internships.py app/main.py app/deps.py tests/test_internship_api.py
git commit -m "feat: expose internship catalog APIs"
```

### Task 10: Owner-Scoped Bookmarks

**Files:**
- Modify: `app/api/routes_internships.py`
- Modify: `app/internships/store.py`
- Create: `tests/test_internship_saved.py`

**Interfaces:**
- Produces: `POST/DELETE /api/v1/internships/jobs/{job_id}/save`; `GET /api/v1/internships/saved`.

- [ ] **Step 1: Write tests**

Assert:

- same user repeated save is idempotent;
- users cannot read or remove another user's bookmark;
- saved jobs remain accessible after canonical job becomes `closed`;
- source resync cannot overwrite bookmark notes.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_saved.py -v`  
Expected: FAIL.

- [ ] **Step 3: Implement bookmark use cases**

Use `(owner_id, job_id)` unique keys and idempotent insert/delete.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_saved.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/api/routes_internships.py app/internships/store.py tests/test_internship_saved.py
git commit -m "feat: add owner-scoped internship bookmarks"
```

### Task 11: Deterministic Match Scoring

**Files:**
- Create: `app/internships/scoring.py`
- Create: `tests/test_internship_scoring.py`

**Interfaces:**
- Consumes: `JobFilters`, canonical job fields, optional user skills.
- Produces: `score_job(job: dict, preferences: JobPreferences) -> JobScore`.
- `JobScore` contains `score: int`, `coverage: int`, `label: str`, `reasons: list[Evidence]`, `conflicts: list[str]`.

- [ ] **Step 1: Write tests**

Assert:

- weights total 100: role 25, required skills 30, preferred 10, location 15, salary 10, availability 10;
- explicit hard conflict is not returned as high match;
- unknown salary contributes zero and is shown as unknown;
- unknown core field prevents a confident numeric recommendation;
- AI reranking cannot mutate `score`.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_scoring.py -v`  
Expected: FAIL because scoring does not exist.

- [ ] **Step 3: Implement scoring**

Pure functions only. No network, no model, no SQL.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_scoring.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/scoring.py tests/test_internship_scoring.py
git commit -m "feat: add explainable internship match scoring"
```

### Task 12: AI Intent Parsing and Bounded Search

**Files:**
- Create: `app/internships/ai.py`
- Modify: `app/learning/service.py`
- Modify: `app/api/routes_internships.py`
- Create: `tests/test_internship_ai.py`

**Interfaces:**
- Add `LearningService.complete(owner_id: str, messages: list[dict[str, str]], *, max_tokens: int = 1200, timeout_seconds: float = 60.0) -> str`.
- Produces: `InternshipIntent`; `InternshipAIService.parse_intent(owner_id: str, query: str) -> IntentResult`; `search(owner_id: str, query: str) -> AISearchResult`.
- Route: `POST /api/v1/internships/ai/search`.

- [ ] **Step 1: Write tests**

Assert:

- Chinese sentence maps city, salary, duration, remote, skills and exclusions to `InternshipIntent`;
- invalid model JSON falls back to local rule parser;
- model unavailable still returns SQL-filtered jobs;
- fabricated `job_id`s are removed;
- returned job IDs all exist in the candidate set;
- missing model configuration never causes a 500.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_ai.py -v`  
Expected: FAIL.

- [ ] **Step 3: Implement AI pipeline**

Order:

```text
parse intent
→ validate Pydantic model
→ hard filters in InternshipStore
→ deterministic scoring
→ optional model rerank/explanation on top 30
→ validate IDs and cited fields
→ return candidates or rule fallback
```

Use the user's active tested model through `LearningService.complete`. Do not send learning history. Limit query length and context size.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_ai.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/internships/ai.py app/learning/service.py app/api/routes_internships.py tests/test_internship_ai.py
git commit -m "feat: add bounded AI internship search"
```

### Task 13: Feature Flag, Left Category Selector, Navigation, Routing

**Files:**
- Modify: `app/main.py`
- Modify: `static/index.html`
- Modify: `static/app.js`
- Create: `static/features/internships/index.js`
- Create: `static/features/internships/internships.css`
- Create: `tests/test_internship_ui_static.py`

**Interfaces:**
- Consumes: existing `window.StudyForge.registerView`, `window.StudyForge.api`, `window.StudyForgeToast`.
- Produces: `window.StudyForgeInternships = { render, mount, unmount }`.
- Adds view key `internships` only when `internship_hub_enabled` is present in health features.

- [ ] **Step 1: Write static and API feature tests**

Assert:

- disabled feature does not expose the nav item;
- enabled health response includes `internships.hub`;
- selecting `计算机` reveals the internship nav item;
- `#/internships` routes to the feature;
- other categories are disabled and labelled `后续开放`;
- no unfinished `投递` tab is present in P0.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_ui_static.py -v`  
Expected: FAIL.

- [ ] **Step 3: Implement shell integration**

Add feature script and stylesheet before `app.js`. Remove `internships` from `HIDDEN_WORKSPACES` only when the server feature flag is enabled; keep hidden by default during implementation.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_ui_static.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/main.py static/index.html static/app.js static/features/internships/index.js static/features/internships/internships.css tests/test_internship_ui_static.py
git commit -m "feat: add internship hub shell entry"
```

### Task 14: Discovery Page, Filters, Feed, and URL State

**Files:**
- Modify: `static/features/internships/index.js`
- Modify: `static/features/internships/internships.css`
- Create: `tests/browser_internships.py`

**Interfaces:**
- Consumes: `/categories`, `/jobs`, `/jobs/{id}`.
- Produces: visible desktop feed with filter rail, summary chips, job rows, pagination and cache/source state.

- [ ] **Step 1: Write browser tests**

Assert:

- default view shows `发现` and `收藏`, never `投递`;
- selecting city and salary changes the request query;
- active filters appear as removable chips;
- reload restores query state from URL;
- job row shows title, company, salary, location, duration, requirements, source and freshness;
- empty state names the restrictive filters;
- source-degraded response still renders cached rows.

- [ ] **Step 2: Run tests to verify failure**

Run: `python tests/browser_internships.py`  
Expected: FAIL because the feature view is incomplete.

- [ ] **Step 3: Implement discovery layout**

Use responsive CSS grid. Desktop filters are an aside; mobile filters use a bottom sheet. Render job rows from DOM nodes created with `document.createElement` or escaped templates from the existing app utilities.

- [ ] **Step 4: Run tests**

Run: `python tests/browser_internships.py`  
Expected: PASS for discovery scenarios.

- [ ] **Step 5: Commit**

```bash
git add static/features/internships/index.js static/features/internships/internships.css tests/browser_internships.py
git commit -m "feat: build internship discovery experience"
```

### Task 15: Context Rail, Job Detail, Bookmark, and AI Interaction

**Files:**
- Modify: `static/features/internships/index.js`
- Modify: `static/features/internships/internships.css`
- Modify: `tests/browser_internships.py`

**Interfaces:**
- Produces: right side rail tabs `AI 助手` and `岗位详情`; bookmark API calls; AI intent chips; evidence cards; open original link.

- [ ] **Step 1: Write browser tests**

Assert:

- clicking a job switches the rail to detail and preserves AI conversation state;
- salary and requirements are visible before “apply”;
- bookmark toggle is idempotent;
- AI prompt displays parsed chips and result count;
- clearing one chip reruns filters;
- model failure shows rule-fallback banner and still renders jobs;
- no `94分` appears when core fields are missing.

- [ ] **Step 2: Run tests to verify failure**

Run: `python tests/browser_internships.py`  
Expected: FAIL for context-rail scenarios.

- [ ] **Step 3: Implement rail interactions**

Keep only one overlay/drawer open. Escape closes the detail drawer. Apply actions use one shared API wrapper with loading-state deduplication.

- [ ] **Step 4: Run tests**

Run: `python tests/browser_internships.py`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/internships/index.js static/features/internships/internships.css tests/browser_internships.py
git commit -m "feat: add internship detail and AI rail"
```

### Task 16: Responsive and Accessibility Hardening

**Files:**
- Modify: `static/features/internships/internships.css`
- Modify: `static/features/internships/index.js`
- Modify: `tests/browser_internships.py`
- Create: `tests/test_internship_ui_accessibility.py`

**Interfaces:**
- Produces the four breakpoint behaviors in the master design.

- [ ] **Step 1: Add viewport and accessibility tests**

Assert at 1440, 1280, 1024, 768 and 390 CSS pixels:

- three-column layout only when available;
- filter and rail collapse before job content becomes narrower than 520px;
- no horizontal overflow at 390px;
- tab order begins at search, then filters, then results, then rail;
- focused backdrop closure returns focus to the invoking button;
- all icon-only controls have accessible names;
- reduced-motion disables drawer transitions.

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_internship_ui_accessibility.py -v` and `python tests/browser_internships.py`  
Expected: FAIL at narrow widths.

- [ ] **Step 3: Implement responsive rules**

Use content-container breakpoints and `minmax(0, 1fr)`. Do not rely on hard-coded 330px columns at widths where the app sidebar is present.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_internship_ui_accessibility.py -v` and `python tests/browser_internships.py`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/internships/internships.css static/features/internships/index.js tests/browser_internships.py tests/test_internship_ui_accessibility.py
git commit -m "fix: harden internship experience responsiveness"
```

### Task 17: P0 Acceptance, Stable Demo, and Documentation

**Files:**
- Modify: `README.md`
- Modify: `docs/USER_GUIDE.md`
- Create: `docs/testing/INTERNSHIP_HUB_P0_REPORT.md`
- Modify: `scripts/check_internship_sources.py`
- Modify: `tests/test_internship_api.py`
- Modify: `tests/browser_internships.py`

**Interfaces:**
- Produces one repeatable pre-demo check and one release report.

- [ ] **Step 1: Add acceptance assertions**

Assert:

- enabled source groups ≥ 6;
- target companies ≥ 20;
- live jobs ≥ 100;
- official link and source metadata completeness = 100%;
- duplicate rate < 5%;
- source health is present for every enabled source;
- at least one cached-data and one AI-fallback browser scenario passes.

- [ ] **Step 2: Run the full automated suite**

Run: `python -m pytest -q`  
Expected: all tests PASS.

Run: `python tests/browser_internships.py`  
Expected: all scenarios PASS.

- [ ] **Step 3: Run the live source health check manually**

Run: `python scripts/check_internship_sources.py --json`  
Expected: real counts, failures and timestamps for every enabled source. Do not hide failed sources.

- [ ] **Step 4: Enable the feature flag only after every P0 gate passes**

Set `STUDYFORGE_INTERNSHIP_HUB_ENABLED=true` in the relevant environment and verify `/api/v1/health` contains `internships.hub`.

- [ ] **Step 5: Commit**

```bash
git add README.md docs/USER_GUIDE.md docs/testing/INTERNSHIP_HUB_P0_REPORT.md scripts/check_internship_sources.py tests/test_internship_api.py tests/browser_internships.py
git commit -m "docs: record internship hub P0 acceptance"
```

## P1 Holds

Do not start these before P0 is accepted:

- 2–3 job comparison;
- saved searches and alerts;
- application pipeline and status history;
- Moka and Feishu Hire browser adapters;
- resume import and gap analysis;
- additional career categories;
- notification delivery.

## Self-Review

- Spec coverage: navigation and category entry → Task 13; discovery layout and responsive states → Tasks 14 and 16; data layout → Tasks 1, 6 and 14; AI → Tasks 11, 12 and 15; source strategy → Tasks 2–5, 8 and 17; user isolation → Tasks 1, 7 and 10; P0/P1 boundary → Global Constraints and P1 Holds.
- Type consistency: `RawPosting` flows into `normalize_posting`; `NormalizedPosting` flows into `InternshipStore`; `JobFilters` is shared by API, scoring and AI search; all user writes use `AuthUser.user_id`.
- Review Focus tests are owned by lifecycle, scoring, bookmark, worker and AI tasks.
- The plan is intentionally serial and may be split into smaller execution batches at phase boundaries without changing interfaces.
