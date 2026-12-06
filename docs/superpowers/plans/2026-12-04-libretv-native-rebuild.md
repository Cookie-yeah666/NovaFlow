# NovaFlow LibreTV Native Reconstruction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild LibreTV 2.24.1's complete user-facing watch and live-TV capabilities as native NovaFlow features, without copying its React/Next.js implementation or shipping a second service.

**Architecture:** Add a `app/life/watch/` FastAPI domain over the existing `life.db`; implement safe aggregation, parsing, quality probes and stream proxying on the backend; use native HTML/CSS/JavaScript plus locally vendored media libraries for NovaFlow search, detail, player, live, source-management and download screens. Preserve the existing account/session boundary and old `life_shows` API as a compatibility layer.

**Tech Stack:** Python 3.12, FastAPI, httpx, SQLite, pytest, Playwright; native ES modules; `hls.js` and `mpegts.js`; browser `fetch`, Cache Storage, File System Access API with Blob fallback.

**Spec:** `docs/superpowers/specs/2026-12-04-libretv-native-rebuild-design.md`

**Functional ledger:** `docs/research/libretv-2.24.1-functional-ledger.md`

## Global Constraints

- Follow `AGENTS.md` for project scope and do not redesign unrelated modules.
- Preserve current user-owned dirty worktree changes; stage only files named by each task.
- Reference LibreTV behavior and tests, but do not copy its source files, Tailwind components or visual assets.
- Do not ship runtime iframe, Sidecar, Next.js or a second HTTP service.
- Use the current NovaFlow account; do not create a second LibreTV account/password.
- Store user-owned watch state in `life.db`, always scoped by `AuthUser.user_id` or username fallback.
- Do not accept `owner_id` from request bodies.
- Do not bundle third-party movie or live-TV sources.
- Do not bypass DRM, paywalls, login walls or other technical access controls.
- Only HTTP/HTTPS source URLs are valid.
- Reject localhost, loopback, link-local, private, unspecified and reserved destinations before every request and redirect.
- Stream proxying must support `Range`, bounded timeouts, client cancellation and cleanup.
- Default download proxy and volume boost are off.
- Do not claim export or download success without a real file/blob or a specific unsupported-browser result.
- Browser code must run without a JS build step.
- Existing `/api/v1/life/shows`, `life_shows`, `/api/v1/life/news` and life-workspace sections must stay functional.
- Tests must not depend on real movie or IPTV sources. Use local fake HTTP servers and fixtures.
- New third-party JS libraries must retain license files and be added to `THIRD_PARTY_NOTICES.md`.
- Run `STUDYFORGE_TEST_MODE=1` test commands only through the repository's existing pytest/Playwright isolation setup.

## Review Focus

1. **Untrusted source and redirect URLs:** a source, poster, HLS segment or IPTV redirect points to a private/loopback/metadata address; expected behavior is rejection before connection.
2. **Playback failure sequences:** network errors repeatedly recover, media errors loop forever, or a hard format failure never reaches source switching; expected behavior is the bounded decision table in the spec.
3. **Cross-account state:** saved progress, favorites, sources, skip marks or live history leak to another NovaFlow account; expected behavior is complete owner isolation.
4. **Interrupted downloads:** cancel, page close, replay or quota failure leaves an empty/corrupt file or reports success; expected behavior is no product on cancel and a specific failure otherwise.
5. **Phone/touch behavior:** player, drawers, source switching and long-press speed depend on hover, overflow horizontally, or move content under the finger; expected behavior is 390px-safe and pointer/touch correct.

---

## File Structure

### Backend

- Create `app/life/watch/__init__.py` — package exports only.
- Create `app/life/watch/models.py` — dataclasses/enums and normalized contracts.
- Create `app/life/watch/store.py` — schema, owner-scoped repositories and migrations.
- Create `app/life/watch/safety.py` — URL validation and safe network primitives.
- Create `app/life/watch/sources.py` — Apple CMS, detail HTML, M3U and XMLTV adapters.
- Create `app/life/watch/search.py` — pagination, relevance, aggregation and health.
- Create `app/life/watch/quality.py` — speed and quality probing.
- Create `app/life/watch/subscriptions.py` — SourceList, TVBOX and catalog import/export.
- Create `app/life/watch/recommendations.py` — Douban, Bangumi and hot-list adapters.
- Create `app/life/watch/streaming.py` — point-video and live stream proxy.
- Create `app/life/watch/service.py` — use-case orchestration.
- Create `app/api/routes_watch.py` — `/api/v1/life/watch` routes.
- Modify `app/deps.py` — construct `WatchStore` and `WatchService`.
- Modify `app/main.py` — register `routes_watch`.

### Frontend

- Create `static/features/life/watch/index.js` — mount, local state, routing and data loading.
- Create `static/features/life/watch/search.js` — discovery, search and result cards.
- Create `static/features/life/watch/detail.js` — detail and source comparison.
- Create `static/features/life/watch/player.js` — video/HLS/FLV lifecycle and controls.
- Create `static/features/life/watch/playlist.js` — HLS URI rewriting and ad-group filtering.
- Create `static/features/life/watch/sources.js` — point source subscriptions and health.
- Create `static/features/life/watch/live.js` — live list, EPG and live playback.
- Create `static/features/life/watch/download.js` — HLS download and save lifecycle.
- Create `static/features/life/watch/settings.js` — preferences and config import/export.
- Create `static/features/life/watch/watch.css` — responsive NovaFlow-native layout.
- Create `static/vendor/hls/hls.min.js` — vendored HLS library.
- Create `static/vendor/hls/LICENSE` — upstream license.
- Create `static/vendor/mpegts/mpegts.min.js` — vendored FLV library.
- Create `static/vendor/mpegts/LICENSE` — upstream license.
- Create `static/vendor/mux/mux.min.js` — vendored MP4 transmux library.
- Create `static/vendor/mux/LICENSE` — upstream license.
- Create `static/manifest.webmanifest` — installable NovaFlow watch manifest.
- Create `static/watch-sw.js` — static-assets-only service worker.
- Modify `static/index.html` — stylesheet and script loading in dependency order.
- Modify `static/life.js` — delegate `shows` section to `StudyForgeLifeWatch`.

### Tests and Documentation

- Create `tests/test_watch_store.py`
- Create `tests/test_watch_safety.py`
- Create `tests/test_watch_cms.py`
- Create `tests/test_watch_search.py`
- Create `tests/test_watch_api.py`
- Create `tests/test_watch_subscriptions.py`
- Create `tests/test_watch_recommendations.py`
- Create `tests/test_watch_streaming.py`
- Create `tests/js/watch-recovery.test.mjs`
- Create `tests/js/watch-playlist.test.mjs`
- Create `tests/js/watch-download.test.mjs`
- Create `tests/browser_watch_native.py`
- Modify `THIRD_PARTY_NOTICES.md`
- Modify `docs/PRODUCT_FEATURE_ACCESS.md`
- Modify `README.md`

---

### Task 1: Owner-Scoped Watch Store and Migration

**Files:**
- Create: `app/life/watch/__init__.py`
- Create: `app/life/watch/models.py`
- Create: `app/life/watch/store.py`
- Create: `tests/test_watch_store.py`

**Interfaces:**
- Consumes: `AuthUser.user_id`, `Settings.life_db_path`.
- Produces: `WatchStore(db_path: Path)`, `WatchPreferences`, `WatchStore.preferences(owner: str) -> WatchPreferences`, `WatchStore.save_preferences(owner: str, payload: dict) -> WatchPreferences`, `WatchStore.migrate_legacy_shows(owner: str) -> int`.

- [ ] **Step 1: Write failing schema and isolation tests**

```python
def test_watch_preferences_are_account_scoped(tmp_path):
    store = WatchStore(tmp_path / "life.db")
    store.save_preferences("student-a", {"autoplay_next": True})
    assert store.preferences("student-a").autoplay_next is True
    assert store.preferences("student-b").autoplay_next is False
```

Also assert that opening the store twice is idempotent and that legacy
`life_shows` rows are copied into `life_watch_favorites` without deleting them.

- [ ] **Step 2: Run the test to verify failure**

Run: `python -m pytest tests/test_watch_store.py -q`  
Expected: FAIL because `app.life.watch.store` does not exist.

- [ ] **Step 3: Implement schema and owner-scoped methods**

Create the tables from the design: watch sources, health, subscriptions,
favorites, progress, history, live sources, live favorites, live recent,
probe cache, settings and skip marks. Enable WAL and busy timeout. Do not alter
or drop `life_shows`.

- [ ] **Step 4: Run store tests**

Run: `python -m pytest tests/test_watch_store.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/__init__.py app/life/watch/models.py app/life/watch/store.py tests/test_watch_store.py
git commit -m "feat: add owner-scoped watch store"
```

---

### Task 2: URL Safety and Bounded Network Client

**Files:**
- Create: `app/life/watch/safety.py`
- Create: `tests/test_watch_safety.py`

**Interfaces:**
- Consumes: `httpx.AsyncClient` or `httpx.Client` supplied by tests.
- Produces: `validate_public_url(url: str, *, allow_private: bool = False) -> str`, `SafeHttpClient.get_bytes(url: str, *, max_bytes: int, timeout: float, headers: dict[str, str] | None = None) -> SafeResponse`, `SafeHttpClient.stream(url: str, *, timeout: float, headers: dict[str, str] | None = None) -> AsyncIterator[bytes]`.

- [ ] **Step 1: Write failing URL and redirect tests**

```python
@pytest.mark.parametrize("url", [
    "http://127.0.0.1/a", "http://10.0.0.1/a", "http://[::1]/a",
    "file:///tmp/a", "http://user:pass@example.com/a",
])
def test_private_or_non_http_targets_are_rejected(url):
    with pytest.raises(WatchUrlError):
        validate_public_url(url)
```

Add a fake redirect handler proving a public URL redirecting to `127.0.0.1`
is rejected before the second request.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_safety.py -q`  
Expected: FAIL because the safety module does not exist.

- [ ] **Step 3: Implement URL/DNS/redirect/size checks**

Resolve hostnames, reject non-global addresses, revalidate every redirect and
enforce content-length and streamed byte limits. Keep `allow_private` as an
explicit deployment/test switch only.

- [ ] **Step 4: Run safety tests**

Run: `python -m pytest tests/test_watch_safety.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/safety.py tests/test_watch_safety.py
git commit -m "feat: add safe watch network boundary"
```

---

### Task 3: Apple CMS Search and Detail Parsing

**Files:**
- Create: `app/life/watch/sources.py`
- Create: `tests/test_watch_cms.py`
- Modify: `app/life/watch/models.py`

**Interfaces:**
- Consumes: safe HTTP client.
- Produces: `CmsSourceAdapter.search(source: WatchSource, query: str, limit: int) -> list[SearchResult]`, `CmsSourceAdapter.detail(source: WatchSource, vod_id: str) -> VideoDetail`, `parse_play_url(raw: str) -> list[Episode]`, `normalize_title(value: str) -> str`, `is_relevant(query: str, title: str) -> bool`.

- [ ] **Step 1: Write failing parser tests**

```python
def test_play_url_prefers_valid_m3u8_route():
    detail = parse_detail_payload(PLAY_URL_FIXTURE)
    assert detail.episodes[0].url.endswith(".m3u8")

def test_season_suffix_without_space_still_matches():
    assert is_relevant("庆余年2", "庆余年 第二季")
```

Add malformed JSON/XML, missing title, invalid URL and HTML-fallback fixtures.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_cms.py -q`  
Expected: FAIL because adapters do not exist.

- [ ] **Step 3: Implement deterministic CMS parsing**

Normalize title punctuation and season suffixes. Parse multiple `$$$` routes,
episode `$URL#` pairs, valid m3u8 preference and deduplicated HTML fallback.

- [ ] **Step 4: Run CMS tests**

Run: `python -m pytest tests/test_watch_cms.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/models.py app/life/watch/sources.py tests/test_watch_cms.py
git commit -m "feat: add normalized cms source adapter"
```

---

### Task 4: Source CRUD, Test and Health State

**Files:**
- Modify: `app/life/watch/store.py`
- Modify: `app/life/watch/sources.py`
- Create: `app/life/watch/search.py`
- Modify: `app/api/routes_watch.py`
- Create: `tests/test_watch_search.py`
- Modify: `tests/test_watch_api.py`
- Modify: `tests/test_watch_store.py`

**Interfaces:**
- Consumes: `CmsSourceAdapter.search`, `WatchStore`.
- Produces: `WatchSourceRepository` methods `list/create/update/delete/test`, `update_source_health(owner: str, source_id: str, ok: bool, latency_ms: int, error: str) -> SourceHealth`, `restore_source_health(owner: str, source_id: str) -> SourceHealth`; routes under `/sources`.

- [ ] **Step 1: Write failing source lifecycle tests**

```python
def test_two_timeouts_disable_source_for_thirty_minutes(store):
    source = store.sources.create("a", {"name": "A", "api_url": PUBLIC_URL})
    store.sources.record_health("a", source.id, False, None, "timeout")
    health = store.sources.record_health("a", source.id, False, None, "timeout")
    assert health.disabled_until is not None
```

Also test manual restore, owner isolation, delete/undo, duplicate URL handling
and `POST /api/v1/life/watch/sources/test`.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_search.py tests/test_watch_api.py tests/test_watch_store.py -q`  
Expected: FAIL because repository/health methods are missing.

- [ ] **Step 3: Implement source lifecycle and health ladder**

Use 30 minutes for first disable, 24 hours for second, and permanent for the
third. Success decrements one disable level. Keep the user's selected flag.

- [ ] **Step 4: Run lifecycle tests**

Run: `python -m pytest tests/test_watch_search.py tests/test_watch_api.py tests/test_watch_store.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/store.py app/life/watch/sources.py app/life/watch/search.py app/api/routes_watch.py tests/test_watch_search.py tests/test_watch_api.py tests/test_watch_store.py
git commit -m "feat: add watch source lifecycle and health"
```

---

### Task 5: Aggregated Search, Pagination and Streaming API

**Files:**
- Modify: `app/life/watch/search.py`
- Create: `app/life/watch/service.py`
- Create: `app/api/routes_watch.py`
- Modify: `app/deps.py`
- Modify: `app/main.py`
- Create: `tests/test_watch_api.py`

**Interfaces:**
- Consumes: source repository, `CmsSourceAdapter`, `SafeHttpClient`.
- Produces: `WatchSearchService.search(owner: str, query: str, source_ids: list[str], adult_filter: bool) -> SearchPage`, `WatchSearchService.stream(...) -> AsyncIterator[SearchEvent]`; routes `POST /api/v1/life/watch/search` and `POST /api/v1/life/watch/search/stream`.

- [ ] **Step 1: Write failing aggregation tests**

```python
def test_failed_source_does_not_drop_successful_results(client, fake_sources):
    response = client.post("/api/v1/life/watch/search", json={...})
    assert response.status_code == 200
    assert response.json()["results"]
    assert response.json()["failures"][0]["source_id"] == "broken"
```

Assert exact-title first, same-source deduplication, adult filtering, unauth
request rejection and NDJSON `source`/`done` events.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_api.py -q`  
Expected: FAIL with missing `routes_watch`.

- [ ] **Step 3: Implement aggregation and routes**

Bound source concurrency, clean up cancelled tasks, return normalized results
and per-source failures. Keep `/api/v1/life/watch/search` non-streaming for
simple callers and `/search/stream` for progressive results.

- [ ] **Step 4: Run API tests**

Run: `python -m pytest tests/test_watch_api.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/search.py app/life/watch/service.py app/api/routes_watch.py app/deps.py app/main.py tests/test_watch_api.py
git commit -m "feat: add native watch search api"
```

---

### Task 6: Detail, Source Comparison and Quality Probing

**Files:**
- Create: `app/life/watch/quality.py`
- Modify: `app/life/watch/service.py`
- Modify: `app/api/routes_watch.py`
- Modify: `tests/test_watch_api.py`

**Interfaces:**
- Consumes: CMS detail, safe stream client.
- Produces: `QualityProbe.probe(items: list[ProbeItem], cancel: asyncio.Event | None) -> list[QualityResult]`, routes `POST /detail` and `POST /quality`.

- [ ] **Step 1: Write failing detail/quality tests**

```python
def test_quality_deduplicates_same_upstream_url(client, fake_streams):
    response = client.post("/api/v1/life/watch/quality", json={"items": [A, B]})
    assert fake_streams.calls == 1
    assert len(response.json()["items"]) == 2
```

Add master-playlist resolution, missing height, malformed response and timeout
tests.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_api.py -q`  
Expected: FAIL because quality routes are missing.

- [ ] **Step 3: Implement detail and quality**

Probe parallel requests with bounded concurrency. Parse HLS master, fMP4 init,
TS SPS and MP4 moov where feasible. Cache successful probes by owner/source/vod.

- [ ] **Step 4: Run detail/quality tests**

Run: `python -m pytest tests/test_watch_api.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/quality.py app/life/watch/service.py app/api/routes_watch.py tests/test_watch_api.py
git commit -m "feat: add watch quality probing"
```

---

### Task 7: Recommendations and Search History

**Files:**
- Create: `app/life/watch/recommendations.py`
- Modify: `app/life/watch/store.py`
- Modify: `app/api/routes_watch.py`
- Create: `tests/test_watch_recommendations.py`

**Interfaces:**
- Consumes: safe HTTP client and watch preferences.
- Produces: `RecommendationService.douban`, `bangumi`, `hot_list`; `WatchStore.record_search(owner, query)`, `WatchStore.search_history(owner) -> list[str]`.

- [ ] **Step 1: Write failing adapter and cache tests**

```python
def test_bangumi_drops_items_without_title_or_cover(fake_upstream):
    result = service.bangumi()
    assert all(item.title and item.cover for item in result.days[0].items)
```

Also assert category normalization, 60-second cache and user-scoped search history.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_recommendations.py -q`  
Expected: FAIL because recommendation service is missing.

- [ ] **Step 3: Implement adapters and caches**

Keep recommendation failures isolated by section. Cache upstream payloads for
60 seconds. Do not fabricate empty success when the upstream returns HTML.

- [ ] **Step 4: Run recommendation tests**

Run: `python -m pytest tests/test_watch_recommendations.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/recommendations.py app/life/watch/store.py app/api/routes_watch.py tests/test_watch_recommendations.py
git commit -m "feat: add watch discovery recommendations"
```

---

### Task 8: SourceList, TVBOX, Catalog and Subscription Sync

**Files:**
- Create: `app/life/watch/subscriptions.py`
- Modify: `app/life/watch/store.py`
- Modify: `app/api/routes_watch.py`
- Create: `tests/test_watch_subscriptions.py`

**Interfaces:**
- Consumes: safe HTTP client and source repositories.
- Produces: `SourceSubscriptionParser.parse(payload: object, base_url: str = "") -> ParsedSubscription`; `SourceSubscriptionService.sync(owner: str, subscription_id: str) -> SubscriptionSyncResult`.

- [ ] **Step 1: Write failing format tests**

```python
def test_tvbox_spider_sources_are_counted_as_skipped():
    parsed = SourceSubscriptionParser.parse(TVBOX_FIXTURE)
    assert parsed.stats.skipped_by_reason["spider"] == 1
    assert parsed.sources
```

Add LibreTV SourceList, raw catalog, malformed HTML, invalid URLs, duplicate URLs,
live M3U, partial imports and configured refresh intervals.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_subscriptions.py -q`  
Expected: FAIL because parser/service is missing.

- [ ] **Step 3: Implement deterministic importers and sync replacement**

Use subscription-specific source IDs, replace only that subscription's imported
sources, preserve user-created sources and disabled subscription state, and
record skip reason counts.

- [ ] **Step 4: Run subscription tests**

Run: `python -m pytest tests/test_watch_subscriptions.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/subscriptions.py app/life/watch/store.py app/api/routes_watch.py tests/test_watch_subscriptions.py
git commit -m "feat: add native watch subscriptions"
```

---

### Task 9: Point Video and Live Stream Proxy

**Files:**
- Create: `app/life/watch/streaming.py`
- Modify: `app/api/routes_watch.py`
- Create: `tests/test_watch_streaming.py`

**Interfaces:**
- Consumes: `SafeHttpClient`.
- Produces: `WatchStreamProxy.open(target_url: str, request_headers: Mapping[str, str]) -> StreamingResponse`, `WatchStreamProxy.rewrite_m3u8(content: str, base_url: str) -> str`; routes `GET /proxy` and `GET /live/stream`.

- [ ] **Step 1: Write failing stream tests**

```python
def test_proxy_forwards_range_and_content_range(client, upstream):
    response = client.get("/api/v1/life/watch/proxy", params={"url": upstream.url}, headers={"Range": "bytes=0-99"})
    assert response.status_code == 206
    assert upstream.last_headers["range"] == "bytes=0-99"
    assert response.headers["content-range"].startswith("bytes 0-99/")
```

Add private redirect, missing Range, oversized body, client disconnect,
m3u8 URI rewriting and live timeout tests.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_streaming.py -q`  
Expected: FAIL because stream proxy is missing.

- [ ] **Step 3: Implement streaming without full buffering**

Forward only allowed request headers. Close upstream connections on client
disconnect. Rewrite HLS URIs through NovaFlow proxy paths and enforce a
remaining-byte/time guard.

- [ ] **Step 4: Run stream tests**

Run: `python -m pytest tests/test_watch_streaming.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/streaming.py app/api/routes_watch.py tests/test_watch_streaming.py
git commit -m "feat: add bounded watch stream proxy"
```

---

### Task 10: Progress, History, Favorites and Settings API

**Files:**
- Modify: `app/life/watch/store.py`
- Modify: `app/life/watch/service.py`
- Modify: `app/api/routes_watch.py`
- Modify: `tests/test_watch_api.py`

**Interfaces:**
- Consumes: watch store.
- Produces: methods `upsert_progress`, `history`, `add_favorite`, `remove_favorite`, `get_settings`, `update_settings`; routes `GET /status`, `GET /dashboard`, `/progress`, `/history`, `/favorites`, `/settings`.

- [ ] **Step 1: Write failing account and progress tests**

```python
def test_progress_is_owner_scoped_and_upserts(client):
    save_as("student-a", 42)
    save_as("student-a", 75)
    assert read_as("student-a")["position_seconds"] == 75
    assert read_as("student-b")["position_seconds"] == 0
```

Also test end-of-video handling, history ordering, legacy show migration and
setting bounds.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_api.py tests/test_watch_store.py -q`  
Expected: FAIL because progress routes/methods do not exist.

- [ ] **Step 3: Implement persistence and API**

Clamp non-negative times. Reject durations where `position > duration + 2`.
Keep favorites after source changes by storing metadata snapshots.

- [ ] **Step 4: Run persistence tests**

Run: `python -m pytest tests/test_watch_api.py tests/test_watch_store.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/store.py app/life/watch/service.py app/api/routes_watch.py tests/test_watch_api.py tests/test_watch_store.py
git commit -m "feat: persist watch state by account"
```

---

### Task 11: Native Watch Shell and Discovery UI

**Files:**
- Create: `static/features/life/watch/index.js`
- Create: `static/features/life/watch/search.js`
- Create: `static/features/life/watch/watch.css`
- Create: `static/manifest.webmanifest`
- Create: `static/watch-sw.js`
- Modify: `static/life.js`
- Modify: `static/index.html`

**Interfaces:**
- Consumes: watch status, recommendations and search APIs.
- Produces: `window.StudyForgeLifeWatch.mount(root, options)`, `unmount()`, `navigate(view, params)`; event contracts `data-watch-view`, `data-watch-search`, `data-watch-card`; static-only PWA registration.

- [ ] **Step 1: Add a failing static contract test**

Extend `tests/test_static_shell.py` to assert the watch bundle, stylesheet,
loading order, delegated `shows` mount, manifest and service-worker registration
exist. The service worker must never cache `/api/v1/life/watch/` responses.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_static_shell.py -q`  
Expected: FAIL because watch assets or delegation are missing.

- [ ] **Step 3: Implement shell, discovery and search stream UI**

Use NovaFlow colors and existing buttons. Render search history, source failures,
recommendation switching and results with source chips. Preserve URL state for
`query`, `view`, `source`. Render posters through direct/proxy/custom-image
modes and fall back to a local placeholder.

- [ ] **Step 4: Run static tests and syntax checks**

Run: `python -m pytest tests/test_static_shell.py -q`  
Run: `node --check static/features/life/watch/index.js`  
Run: `node --check static/features/life/watch/search.js`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/index.js static/features/life/watch/search.js static/features/life/watch/watch.css static/manifest.webmanifest static/watch-sw.js static/life.js static/index.html tests/test_static_shell.py
git commit -m "feat: add native watch discovery shell"
```

---

### Task 12: Detail and Source Comparison UI

**Files:**
- Create: `static/features/life/watch/detail.js`
- Modify: `static/features/life/watch/index.js`
- Modify: `static/features/life/watch/watch.css`
- Modify: `tests/browser_life_workspace.py`

**Interfaces:**
- Consumes: detail/quality APIs and stable keys `source_id:vod_id`.
- Produces: `renderDetail(item) -> Promise<void>`, `openSourceComparison(title) -> Promise<void>`, `switchSource(candidate) -> void`.

- [ ] **Step 1: Extend browser test with failing detail flow**

Add assertions for opening a card, seeing metadata/episodes, opening source
comparison, seeing latency and selecting a source.

- [ ] **Step 2: Run and verify failure**

Run: `python tests/browser_life_workspace.py`  
Expected: FAIL because the detail interaction does not exist.

- [ ] **Step 3: Implement detail and comparison**

Keep candidate identity stable after speed reordering. Use an abort controller
when closing. Preserve the current episode index on source switch.

- [ ] **Step 4: Run browser test**

Run: `python tests/browser_life_workspace.py`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/detail.js static/features/life/watch/index.js static/features/life/watch/watch.css tests/browser_life_workspace.py
git commit -m "feat: add native watch detail and source comparison"
```

---

### Task 13: Native HLS/MP4 Player and Error Recovery

**Files:**
- Create: `static/features/life/watch/player.js`
- Create: `static/features/life/watch/playlist.js`
- Create: `static/vendor/hls/hls.min.js`
- Create: `static/vendor/hls/LICENSE`
- Create: `tests/js/watch-recovery.test.mjs`
- Create: `tests/js/watch-playlist.test.mjs`
- Modify: `static/index.html`
- Modify: `static/features/life/watch/index.js`
- Modify: `static/features/life/watch/watch.css`

**Interfaces:**
- Consumes: vendored `Hls`, media URL, episode and progress contracts.
- Produces: `createWatchPlayer(root, options): WatchPlayer`, methods `load(url)`, `play()`, `pause()`, `seek(seconds)`, `setPlaybackRate(rate)`, `setVolume(value)`, `destroy()`, `getSnapshot()`; `rewriteHlsUris`, `stripLeadAdGroup`, `stripMidrollAdGroups`.

- [ ] **Step 1: Write failing pure recovery tests**

Create tests for max 3 network retries, max 2 media recoveries, hard-format
immediate source switch, healthy quiet window and destroy cleanup. Add playlist
tests for nested proxy URI rewriting, lead ad group stripping, midroll stripping,
periodic discontinuity safety and invalid/truncated playlists.

- [ ] **Step 2: Run and verify failure**

Run: `node --test tests/js/watch-recovery.test.mjs tests/js/watch-playlist.test.mjs`  
Expected: FAIL because the recovery policy is not implemented.

- [ ] **Step 3: Implement media lifecycle and controls**

Use native `<video>` and HLS.js. Preserve one player instance across episode
changes. Add keyboard shortcuts, mobile long-press 3x, fullscreen, quality
selection, auto-next and source-switch callback. Implement ad filtering before
HLS.js receives the playlist.

- [ ] **Step 4: Run recovery and syntax checks**

Run: `node --test tests/js/watch-recovery.test.mjs tests/js/watch-playlist.test.mjs`  
Run: `node --check static/features/life/watch/player.js`  
Run: `node --check static/features/life/watch/playlist.js`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/player.js static/features/life/watch/playlist.js static/vendor/hls/hls.min.js static/vendor/hls/LICENSE tests/js/watch-recovery.test.mjs tests/js/watch-playlist.test.mjs static/index.html static/features/life/watch/index.js static/features/life/watch/watch.css
git commit -m "feat: add native watch player and recovery"
```

---

### Task 14: Player Progress, Resume and Skip Segments

**Files:**
- Modify: `static/features/life/watch/player.js`
- Modify: `static/features/life/watch/index.js`
- Modify: `static/features/life/watch/watch.css`
- Modify: `tests/js/watch-recovery.test.mjs`
- Modify: `tests/browser_watch_native.py`

**Interfaces:**
- Consumes: `/progress`, `/history`, skip settings.
- Produces: throttled `persistProgress()`, `resolveSkipSegments(segments, duration)`, `findCrossedEnding(previous, current)`, skip side panel controls.

- [ ] **Step 1: Add failing progress/skip tests**

Assert 5-second throttle, immediate flush on pause/switch/pagehide, tail-anchored
ending behavior, minimum 3s segment, 5s gap, and no automatic end on a manual seek.

- [ ] **Step 2: Run and verify failure**

Run: `node --test tests/js/watch-recovery.test.mjs`  
Expected: FAIL because progress/skip functions are absent.

- [ ] **Step 3: Implement resume and skip behavior**

Send progress through the existing API wrapper with `keepalive` on pagehide.
Render skip ranges on the timeline and provide undo after auto-skip.

- [ ] **Step 4: Run JS and browser tests**

Run: `node --test tests/js/watch-recovery.test.mjs`  
Run: `python tests/browser_watch_native.py`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/player.js static/features/life/watch/index.js static/features/life/watch/watch.css tests/js/watch-recovery.test.mjs tests/browser_watch_native.py
git commit -m "feat: add watch resume and skip segments"
```

---

### Task 15: Live Source Parsing, Probe and EPG API

**Files:**
- Modify: `app/life/watch/sources.py`
- Modify: `app/life/watch/store.py`
- Modify: `app/life/watch/service.py`
- Modify: `app/api/routes_watch.py`
- Modify: `tests/test_watch_subscriptions.py`
- Create: `tests/test_watch_live.py`

**Interfaces:**
- Consumes: M3U/XMLTV source URLs and safe stream client.
- Produces: `parse_m3u(text: str, base_url: str = "") -> LivePlaylist`, `parse_xmltv(text: str, channel_id: str) -> LiveEpg`, `LiveProbe.probe(channels) -> list[LiveProbeResult]`, routes `/live/playlist`, `/live/probe`, `/live/epg`, `/live/export`.

- [ ] **Step 1: Write failing parser/probe tests**

Assert relative URL resolution, group fallback, URL dedupe, non-HTTP rejection,
channel search normalization, manifest/segment probe levels, codec extraction,
EPG current/next and HTML-fake stream rejection.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_live.py -q`  
Expected: FAIL because live APIs are missing.

- [ ] **Step 3: Implement live APIs**

Cache successful probe results for six hours, limit parallel probes, and treat
EPG failure independently from playlist failure.

- [ ] **Step 4: Run live tests**

Run: `python -m pytest tests/test_watch_live.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/sources.py app/life/watch/store.py app/life/watch/service.py app/api/routes_watch.py tests/test_watch_subscriptions.py tests/test_watch_live.py
git commit -m "feat: add native live sources and epg api"
```

---

### Task 16: Native Live UI, FLV Playback and Channel State

**Files:**
- Create: `static/features/life/watch/live.js`
- Create: `static/vendor/mpegts/mpegts.min.js`
- Create: `static/vendor/mpegts/LICENSE`
- Modify: `static/features/life/watch/player.js`
- Modify: `static/features/life/watch/index.js`
- Modify: `static/features/life/watch/watch.css`
- Modify: `static/index.html`

- [ ] **Step 1: Extend browser test with failing live flow**

Open the live view, filter a group, search a channel, play a local HLS fixture,
toggle favorite, open EPG, verify recent watching and export a standard M3U file.

- [ ] **Step 2: Run and verify failure**

Run: `python tests/browser_watch_native.py`  
Expected: FAIL because the live view is missing.

- [ ] **Step 3: Implement live UI**

Use HLS.js for m3u8 and mpegts.js for HTTP-FLV. Render unavailable/slow/codec
badges. Keep EPG in a side sheet on desktop and bottom sheet on mobile.

- [ ] **Step 4: Run browser test**

Run: `python tests/browser_watch_native.py`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/live.js static/vendor/mpegts/mpegts.min.js static/vendor/mpegts/LICENSE static/features/life/watch/player.js static/features/life/watch/index.js static/features/life/watch/watch.css static/index.html tests/browser_watch_native.py
git commit -m "feat: add native live tv workspace"
```

---

### Task 17: Native Source Manager and Subscription UI

**Files:**
- Create: `static/features/life/watch/sources.js`
- Create: `static/features/life/watch/settings.js`
- Modify: `static/features/life/watch/index.js`
- Modify: `static/features/life/watch/watch.css`

**Interfaces:**
- Consumes: source, subscription and settings APIs.
- Produces: `renderSourceManager()`, `renderSubscriptions()`, `renderWatchSettings()`, `renderWatchAbout()`, `importWatchConfig(file)`, `exportWatchConfig()`.

- [ ] **Step 1: Add failing browser flow**

Add, edit, test, select and delete a source; undo deletion; import a local
SourceList fixture; disable the subscription; export JSON and assert fields.
Open a second tab and verify a saved source selection is reflected after
`BroadcastChannel` notification or a fresh API refresh.

- [ ] **Step 2: Run and verify failure**

Run: `python tests/browser_watch_native.py`  
Expected: FAIL because source-management UI is absent.

- [ ] **Step 3: Implement source and settings UI**

Separate point sources, live sources and subscriptions. Show skip reasons and
owner-scoped health. Do not show unsupported Spider entries as successful. Use
`BroadcastChannel` for non-authoritative cross-tab refresh hints; server data is
always reloaded after the hint.

- [ ] **Step 4: Run browser test**

Run: `python tests/browser_watch_native.py`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/sources.js static/features/life/watch/settings.js static/features/life/watch/index.js static/features/life/watch/watch.css tests/browser_watch_native.py
git commit -m "feat: add native watch source management"
```

---

### Task 18: HLS Download Pipeline

**Files:**
- Create: `static/features/life/watch/download.js`
- Create: `static/vendor/mux/mux.min.js`
- Create: `static/vendor/mux/LICENSE`
- Create: `tests/js/watch-download.test.mjs`
- Modify: `static/features/life/watch/index.js`
- Modify: `static/index.html`

- [ ] **Step 1: Write failing download tests**

Use a fake manifest and fake segment fetch. Assert:

- 404 stops immediately without retry.
- 5xx retries only a bounded number of times.
- explicit IV decrypts AES-128 correctly.
- missing IV derives media sequence plus segment index.
- cancel produces no blob.
- repeated close is idempotent.
- File System Access unavailable chooses Blob fallback.
- proxy flag routes manifest and segments through proxy.

- [ ] **Step 2: Run and verify failure**

Run: `node --test tests/js/watch-download.test.mjs`  
Expected: FAIL because download pipeline is missing.

- [ ] **Step 3: Implement parser, queue, decrypt, save UI**

Bound concurrency, support cancel, display bytes/speed/errors, and never create
an empty artifact.

- [ ] **Step 4: Run download tests**

Run: `node --test tests/js/watch-download.test.mjs`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/features/life/watch/download.js static/vendor/mux/mux.min.js static/vendor/mux/LICENSE tests/js/watch-download.test.mjs static/features/life/watch/index.js static/index.html
git commit -m "feat: add native hls downloads"
```

---

### Task 19: Configuration Migration and Old Watch Compatibility

**Files:**
- Modify: `app/life/watch/store.py`
- Modify: `app/life/watch/service.py`
- Modify: `app/api/routes_watch.py`
- Create: `tests/test_watch_migration.py`

- [ ] **Step 1: Write failing migration/import tests**

Seed legacy `life_shows`, import a LibreTV-style settings fixture, and assert
old IDs remain, short notes survive, invalid sources skip with reason, and no
data is deleted.

- [ ] **Step 2: Run and verify failure**

Run: `python -m pytest tests/test_watch_migration.py -q`  
Expected: FAIL because migration endpoints are absent.

- [ ] **Step 3: Implement guarded import/export**

Validate schema version, field bounds, URLs and per-source limits. Return
`applied`, `skipped`, `skipped_by_reason` and warnings.

- [ ] **Step 4: Run migration tests**

Run: `python -m pytest tests/test_watch_migration.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/life/watch/store.py app/life/watch/service.py app/api/routes_watch.py tests/test_watch_migration.py
git commit -m "feat: migrate legacy watch configuration"
```

---

### Task 20: Full Browser Acceptance, Security and Regression Pass

**Files:**
- Modify: `tests/browser_watch_native.py`
- Modify: `tests/test_static_shell.py`
- Modify: `THIRD_PARTY_NOTICES.md`
- Modify: `docs/PRODUCT_FEATURE_ACCESS.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: every prior task.
- Produces: complete user flow evidence and documented support boundary.

- [ ] **Step 1: Add final failing acceptance scenarios**

Cover discovery, search, detail, play, switch source, resume, favorites,
history, live, EPG, subscriptions, downloads, settings import/export, 1440px,
1024px and 390px layouts. Verify no console errors and no horizontal overflow.

- [ ] **Step 2: Run complete focused suites before final implementation**

Run: `python -m pytest tests/test_watch_*.py tests/test_static_shell.py -q`  
Run: `node --test tests/js/watch-*.test.mjs`  
Expected: any missing final integration behavior fails.

- [ ] **Step 3: Fix integration defects and document feature status**

Update third-party notices for HLS/FLV/media libraries. Document that no source
is bundled and that source legality remains the user's responsibility.

- [ ] **Step 4: Run complete verification**

Run: `python -m pytest -q`  
Run: `node --check static/features/life/watch/index.js`  
Run: `node --check static/features/life/watch/search.js`  
Run: `node --check static/features/life/watch/detail.js`  
Run: `node --check static/features/life/watch/player.js`  
Run: `node --check static/features/life/watch/sources.js`  
Run: `node --check static/features/life/watch/live.js`  
Run: `node --check static/features/life/watch/download.js`  
Run: `node --check static/features/life/watch/settings.js`  
Run: `node --test tests/js/watch-recovery.test.mjs tests/js/watch-playlist.test.mjs tests/js/watch-download.test.mjs`  
Run: `python tests/browser_life_workspace.py`  
Run: `python tests/browser_watch_native.py`  
Expected: PASS, with no real third-party source dependency.

- [ ] **Step 5: Commit**

```bash
git add tests/browser_watch_native.py tests/test_static_shell.py THIRD_PARTY_NOTICES.md docs/PRODUCT_FEATURE_ACCESS.md README.md
git commit -m "test: complete native watch acceptance"
```

## Coverage Matrix

| Ledger group | Implementing tasks |
|---|---|
| F01–F16 source/search/detail | 1–6, 11–12 |
| F17–F29 quality/player | 6, 13–14 |
| F30–F37 history/skip/download | 10, 14, 18 |
| F38–F46 live/IPTV | 9, 15–16 |
| F47–F52 subscriptions/config | 8, 17, 19 |
| F53–F57 persistence/theme/UI states | 1, 10–17 |
| F58–F62 safety/status/migration | 2, 9, 19–20 |

## Self-Review

- Spec coverage: all 62 ledger behaviors map to one or more tasks.
- Failure coverage: Review Focus items are tested in Tasks 2, 13, 10, 18 and 20.
- Interface consistency: source IDs are `source_id`, movie IDs are `vod_id`,
  episode index is zero-based, progress uses seconds, and owner is never in a
  request body.
- Security coverage: safe URL checks are centralized in Task 2 and reused by
  Tasks 3–9; stream Range and cancellation are Task 9.
- Migration coverage: legacy `life_shows` remains in Task 1 and is explicitly
  imported in Task 19.
- Scope control: Tasks 1–10 build independently testable backend slices;
  Tasks 11–18 build one usable UI flow at a time; Task 20 is the only final
  acceptance gate.
