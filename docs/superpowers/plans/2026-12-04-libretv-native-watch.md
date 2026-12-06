# NovaFlow 原生追剧板块 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用 NovaFlow 原生界面替换旧追剧页，并由本地 LibreTV 提供搜索、详情、换源、直播和媒体代理能力。

**Architecture:** 固定 LibreTV 源码作为回环旁车服务；FastAPI 自动登录并代理其 API；NovaFlow 静态度量页提供搜索、卡片、详情、播放器、直播和数据源管理。

**Tech Stack:** FastAPI、httpx、pytest、Playwright、原生 ES2022、IndexedDB、hls.js；LibreTV Next.js 15。

**Spec:** `docs/superpowers/specs/2026-12-04-libretv-native-watch-design.md`

## Global Constraints

- 不保留旧片单、短评、分享界面。
- LibreTV 固定为提交 `ddb96fda25c3d671b9277fe2c23ec698176edc55`，版本 `2.24.1`。
- 真实密码只放在 Git 忽略的 `.env`。
- LibreTV 仅监听回环地址，浏览器只调用 NovaFlow 同源接口。
- 不调用官方演示站或抓取网页结果。
- 旧生活接口和数据库不删除。

## Review Focus

- 未配置数据源时不得伪造结果。
- LibreTV 未运行、构建缺失或端口冲突时必须出现明确状态。
- 搜索并发返回时，过期的慢响应不得覆盖新关键词。
- HLS 直连失败后必须能通过同源代理恢复。
- 手机端卡片、详情抽屉和播放器不得横向溢出。

---

### Task 1: 固定 LibreTV 源码、配置和旁车鉴权

**Files:**
- Create: `integrations/libretv/**`
- Create: `app/libretv_runtime.py`
- Modify: `app/config.py`
- Modify: `.gitignore`
- Modify: `THIRD_PARTY_NOTICES.md`
- Test: `tests/test_libretv_runtime.py`

**Interfaces:**
- Produces: `LibreTVRuntime.start() -> bool`, `stop() -> None`, `status() -> dict`, `async proxy(request: Request, path: str) -> Response`.
- Produces: settings `libretv_enabled`, `libretv_root`, `libretv_port`, `libretv_password`, `libretv_proxy_secret`.

**Steps**
- [ ] Write failing tests for vendored source, missing password redaction, unavailable build, and `.gitignore`.
- [ ] Run tests and verify expected failures.
- [ ] Vendor tracked upstream files; implement runtime and secure backend login/session cache.
- [ ] Run `python -m pytest tests/test_libretv_runtime.py -v`.

### Task 2: 同源 Watch API 和媒体代理

**Files:**
- Create: `app/api/routes_watch.py`
- Modify: `app/main.py`
- Modify: `app/api/__init__.py`
- Test: `tests/test_watch_api.py`

**Interfaces:**
- Produces: `GET /api/v1/watch/config` with `{enabled, running, configured, source_revision}`.
- Produces: `/api/v1/watch/backend/{path:path}` methods GET/POST/DELETE.
- Produces: `/api/proxy` and `/api/live/stream` GET media compatibility proxies.
- Consumes: `LibreTVRuntime.proxy`.

**Steps**
- [ ] Write failing API tests with fake runtime for config, forwarding, auth redaction, and unavailable service.
- [ ] Run tests and verify expected failures.
- [ ] Implement routes and lifecycle without blocking unrelated NovaFlow modules.
- [ ] Run `python -m pytest tests/test_watch_api.py tests/test_life_habits_api.py -v`.

### Task 3: NovaFlow 原生发现、搜索和详情

**Files:**
- Create: `static/features/watch/index.js`
- Create: `static/features/watch/watch.css`
- Create: `static/features/watch/watch-data.js`
- Modify: `static/life.js`
- Modify: `static/index.html`
- Test: `tests/test_watch_ui_static.py`

**Interfaces:**
- Consumes Watch API and LibreTV JSON contracts.
- Produces `window.StudyForgeWatch.render()`, `mount()`, and `setSection('shows')`.
- Produces selectors `[data-watch-search]`, `[data-watch-results]`, `[data-watch-card]`, `[data-watch-detail]`.

**Steps**
- [ ] Write failing static tests for native shell, no legacy show form, local assets, and source onboarding.
- [ ] Run tests and verify expected failures.
- [ ] Implement source storage, recommendations, search aggregation, cards and detail drawer.
- [ ] Run `python -m pytest tests/test_watch_ui_static.py -v`.

### Task 4: 原生播放器、换源、直播和观看记录

**Files:**
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch.css`
- Create: `static/features/watch/watch-store.js`
- Create: `static/vendor/hls/hls.min.js`
- Test: `tests/test_watch_ui_static.py`

**Interfaces:**
- Produces IndexedDB stores `history`, `progress`, `searchHistory`, `liveSources`.
- Produces player view with `[data-watch-video]`, episode buttons, source switching, direct-to-proxy fallback.

**Steps**
- [ ] Write failing tests for player markup, persisted progress, live tabs, and proxy fallback.
- [ ] Run tests and verify expected failures.
- [ ] Implement HLS player, progress/history, episode navigation, switch-source modal, live source manager and live playback.
- [ ] Run `python -m pytest tests/test_watch_ui_static.py -v`.

### Task 5: 构建、配置和端到端验收

**Files:**
- Create: `.env.example`
- Create: `.env` (ignored)
- Modify: `START_NOVAFLOW.bat`
- Modify: `README.md`
- Modify: `tests/browser_life_workspace.py`

**Steps**
- [ ] Write failing browser test for native watch board, source onboarding and unavailable state.
- [ ] Run test and verify expected failure.
- [ ] Install/build LibreTV and configure local password outside Git.
- [ ] Run relevant pytest suite and browser test at desktop and mobile sizes.
- [ ] Run upstream `npm test`, `npm run lint`, `npm run typecheck`, `npm run build`.
