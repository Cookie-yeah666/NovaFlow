# LibreTV 原生追剧完整对齐 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有“本地 LibreTV 能力层 + NovaFlow 原生 UI”架构上，按正确依赖顺序补齐剩余 47 项功能并完成桌面发布。

**Architecture:** 保留已工作的 LibreTV 回环旁车和同源代理，先把浏览器级点播源、直播源、收藏、历史和进度迁移到 `life.db` 的账号隔离存储；随后补来源健康、流式搜索、画质与播放恢复、跳过/下载、直播高级能力、发现与 PWA，最后完成桌面端 Node 运行时打包和真实来源验收。

**Tech Stack:** FastAPI、SQLite、httpx、pytest、原生 ES2022、IndexedDB 迁移、hls.js、mpegts.js、mux.js、Playwright、Electron/Tauri 发布链路。

**Spec:** `docs/superpowers/specs/2026-12-04-libretv-native-watch-design.md`

**Baseline status:** `docs/testing/LIBRETV_NATIVE_WATCH_STATUS_20261205.md`

**Functional ledger:** `docs/research/libretv-2.24.1-functional-ledger.md`

## Global Constraints

- 保留 LibreTV `2.24.1` / 提交 `ddb96fda25c3d671b9277fe2c23ec698176edc55` 作为能力和行为基线。
- 保留 AGPL-3.0 许可证、源码入口和对应源码可获取性。
- 不内置第三方影视源、直播源或成人内容。
- 不绕过 DRM、付费墙、登录墙或其他技术访问控制。
- 所有敏感接口继续要求 NovaFlow 登录。
- 所有用户数据必须按 `AuthUser.user_id` 隔离，禁止从请求体接收 owner。
- 仅接受 HTTP/HTTPS 来源；私网、回环、保留地址和危险重定向由 LibreTV/安全层拒绝。
- 图片与短媒体缓冲代理保持 32MB 上限；直播流保持流式、可取消和连接清理。
- 前端不引入构建步骤；新增第三方浏览器库必须保留许可证并加入 `THIRD_PARTY_NOTICES.md`。
- 不以 mock 代替最终真实来源人工验收，但自动化测试不得依赖真实影视源。
- 当前工作树有用户未提交修改；每个任务只修改其声明的文件。

## Review Focus

1. 不同 NovaFlow 账号是否可能看到对方的来源、收藏、历史、进度和跳过标记。
2. 搜索慢源返回顺序变化时，旧关键词结果是否覆盖新关键词。
3. 播放网络错误是否无限重试，或硬格式失败后没有进入换源。
4. 下载取消、关闭页面、配额不足或分片失败时是否留下空文件或误报成功。
5. 390px 屏幕、触摸设备和键盘操作下，播放器、弹窗、来源切换是否可操作。

---

## 实施顺序总览

| Gate | Phase | 完成条件 |
|---|---|---|
| G0 | 基线固化 | 当前 700 项测试稳定，本次文件可独立追踪 |
| G1 | 账号数据底座 | 来源、收藏、历史、进度跨账号隔离 |
| G2 | 搜索与来源 | 流式搜索、健康度、自动停用和完整来源管理 |
| G3 | 播放可靠性 | 画质、恢复、MP4/TS 和移动端控制 |
| G4 | 高级播放 | 跳过片段、广告过滤和下载 |
| G5 | 直播完整版 | 测活、排序、FLV、EPG、最近和导出 |
| G6 | 发现与产品化 | 三种推荐、自定义栏目、主题、关于和 PWA |
| G7 | 发布冻结 | 真实来源验收、桌面安装包和云端部署 |

禁止调整成“先下载/先 EPG/先桌面”：这些功能依赖账号存储、播放器恢复、媒体代理或 Node 运行时，提前做会重复返工。

---

### Task 1: 固化基线并建立账号级 Watch Store

**Files:**
- Create: `app/life/watch/__init__.py`
- Create: `app/life/watch/models.py`
- Create: `app/life/watch/store.py`
- Create: `tests/test_watch_store.py`
- Modify: `app/api/routes_watch.py`
- Modify: `app/deps.py`
- Modify: `static/features/watch/watch-data.js`

**Interfaces:**
- Produces: `WatchStore(db_path: Path)`.
- Produces: owner-scoped methods for preferences, point/live sources, subscriptions, favorites, history, progress, recent live and skip marks.
- Produces: `GET/PUT /api/v1/watch/preferences`, `GET/POST/PATCH/DELETE /api/v1/watch/sources`, `GET/POST/DELETE /api/v1/watch/history`, and `POST /api/v1/watch/import-local`.
- Consumes: `AuthUser.user_id` and `Settings.life_db_path`.

- [ ] **Step 1: 写账号隔离和迁移失败测试**

测试 A：

```python
def test_watch_sources_are_account_scoped(tmp_path):
    store = WatchStore(tmp_path / "life.db")
    store.save_source("student-a", {"name": "A", "url": "https://a.example/api.php/provide/vod"})
    assert len(store.sources("student-a")) == 1
    assert store.sources("student-b") == []
```

测试 B 断言浏览器 localStorage 迁移后只写入当前用户，重复迁移幂等；测试 C 断言旧 `life_shows` 表不删除。

- [ ] **Step 2: 运行并确认 RED**

Run: `python -m pytest tests/test_watch_store.py -q`

Expected: FAIL because `app.life.watch.store` does not exist.

- [ ] **Step 3: 建表并实现 owner-scoped repository**

在 `life.db` 新增带 `owner_id` 的表：sources、subscriptions、favorites、history、progress、live_sources、live_favorites、live_recent、preferences、skip_marks。所有查询必须同时带 `owner_id`。

- [ ] **Step 4: 增加 Watch API 和一次性浏览器迁移**

前端首次加载时发现旧 localStorage/IndexedDB 数据，调用 `/api/v1/watch/import-local`；成功后标记迁移完成。失败时保留旧数据并提示，不得静默删除。

同时增加账号数据 `revision` 和跨标签通知：任一标签写入后广播新 revision，其他标签重新读取账号快照，避免旧页面覆盖新数据。历史页补“清空全部历史”。

- [ ] **Step 5: 验证**

Run: `python -m pytest tests/test_watch_store.py tests/test_watch_api.py tests/test_watch_ui_static.py -q`

Expected: PASS，且跨账号测试无泄漏。

- [ ] **Step 6: 提交**

```bash
git add app/life/watch app/api/routes_watch.py app/deps.py static/features/watch/watch-data.js tests/test_watch_store.py tests/test_watch_api.py
git commit -m "feat: add account-scoped watch state"
```

---

### Task 2: 流式搜索、来源健康度和自动停用

**Files:**
- Create: `app/life/watch/search.py`
- Create: `tests/test_watch_search.py`
- Modify: `app/api/routes_watch.py`
- Modify: `app/life/watch/store.py`
- Modify: `static/features/watch/watch-data.js`
- Modify: `static/features/watch/index.js`

**Interfaces:**
- Consumes: `POST /api/v1/watch/backend/search?stream=1` NDJSON.
- Produces: `SearchStreamParser`, source health update methods in `WatchStore`, and `searchSource(...)` frontend state.
- Health fields: `failStreak`, `disabledUntil`, `disableCount`, `permanent`, `lastMs`, `lastError`.

- [ ] **Step 1: 写流式解析、失败隔离和旧响应测试**

测试覆盖：三个源乱序返回；一个源超时不影响其他源；关键词 A 的慢响应在关键词 B 开始后不得覆盖 B；连续两次失败后进入 30 分钟停用。

- [ ] **Step 2: 运行并确认 RED**

Run: `python -m pytest tests/test_watch_search.py -q`

Expected: FAIL because search parser and health methods do not exist.

- [ ] **Step 3: 实现 NDJSON 前端消费和搜索代次**

每次搜索生成递增 `searchGeneration`；只有当前 generation 和当前 AbortController 的结果可写入 UI。逐源结果立即聚合渲染。

- [ ] **Step 4: 实现健康度与阶梯停用**

连续失败阈值 2；阶梯 `30m -> 24h -> permanent`；成功一次降低一级。健康状态写入账号级 Watch Store。

- [ ] **Step 5: 验证**

Run: `python -m pytest tests/test_watch_search.py tests/test_watch_store.py tests/test_watch_api.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add app/life/watch/search.py app/life/watch/store.py app/api/routes_watch.py static/features/watch tests/test_watch_search.py
git commit -m "feat: stream search and track source health"
```

---

### Task 3: 完整来源与订阅管理

**Files:**
- Create: `app/life/watch/subscriptions.py`
- Create: `tests/test_watch_subscriptions.py`
- Modify: `app/life/watch/store.py`
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch-data.js`
- Modify: `static/features/watch/watch.css`

**Interfaces:**
- Produces: source edit, subscription entity, format stats, refresh timestamps, failure streak, enable/disable, configuration import/export and export.
- Consumes: LibreTV SourceList/TVBOX/source-catalog parser and `/api/publish` behavior.

- [ ] **Step 1: 写来源编辑、订阅整体停用、刷新暂停和统计展示测试**

断言整体停用订阅不删除单源勾选；连续刷新失败 3 次暂停；导入结果保留 `skippedByReason`、示例和 truncation。

- [ ] **Step 2: 运行并确认 RED**

Run: `python -m pytest tests/test_watch_subscriptions.py -q`

Expected: FAIL。

- [ ] **Step 3: 后端实现订阅记录和刷新**

订阅以 URL 唯一，保存 owner、name、lastSync、failStreak、refreshDays、enabled。刷新由前端打开页面时触发，页面不可见时跳过。

- [ ] **Step 4: 前端补齐管理 UI**

加入来源编辑、批量启停、删除撤销、订阅启停、刷新周期、格式统计、完整设置导入/导出、JSON 导出和“发布为链接”。导入必须兼容当前 Watch 配置；旧 LibreTV 历史配置只迁移可识别字段，无法识别项显示原因。

- [ ] **Step 5: 验证**

Run: `python -m pytest tests/test_watch_subscriptions.py tests/test_watch_store.py tests/test_watch_ui_static.py -q`

Expected: PASS。

---

### Task 4: 画质、测速与播放恢复状态机

**Files:**
- Create: `static/features/watch/quality.js`
- Create: `static/features/watch/playback-recovery.js`
- Create: `tests/js/watch-recovery.test.mjs`
- Create: `tests/js/watch-quality.test.mjs`
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch-data.js`

**Interfaces:**
- Consumes: LibreTV `/api/quality?stream=1`.
- Produces: `resolvePlaybackAction(errorKind, attempts, proxiability) -> retry|proxy|swapAudio|switchSource`.
- Produces: quality cache keyed by `sourceKey:vodId`.

- [ ] **Step 1: 写恢复决策表测试**

断言网络错误 3 次指数退避；媒体错误 2 次后换音轨；格式硬失败立即换源；成功后 3 秒静默窗保留预算。

- [ ] **Step 2: 运行并确认 RED**

Run: `node --test tests/js/watch-recovery.test.mjs tests/js/watch-quality.test.mjs`

Expected: FAIL because modules do not exist.

- [ ] **Step 3: 实现纯决策模块**

状态机不得依赖 DOM；所有定时器返回 cleanup 函数。

- [ ] **Step 4: 接入播放器和换源 UI**

播放失败按决策表执行；换源列表并发测详情耗时，按可用性和耗时排序；目标集数不足时回到第一集。

- [ ] **Step 5: 验证**

Run: `node --test tests/js/watch-recovery.test.mjs tests/js/watch-quality.test.mjs`

Run: `python -m pytest tests/test_watch_ui_static.py tests/test_watch_api.py -q`

Expected: PASS。

---

### Task 5: 完整播放器控制与移动端交互

**Files:**
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch.css`
- Create: `static/features/watch/touch-pointer.js`
- Create: `static/features/watch/volume-boost.js`
- Create: `tests/js/watch-controls.test.mjs`

**Interfaces:**
- Produces: full keyboard map, long-press rate boost, playback rate menu, HLS level menu, volume boost, mini progress.

- [ ] **Step 1: 写控制映射测试**

测试空格、←/→、↑/↓、F、Alt+←/→；长按 800ms 进入 3 倍速，松手恢复；音量增强默认关闭。

- [ ] **Step 2: 运行并确认 RED**

Run: `node --test tests/js/watch-controls.test.mjs`

Expected: FAIL。

- [ ] **Step 3: 实现控制模块并接入播放器**

倍速与 HLS level 选择持久化到账号 preferences；移动端控制条不依赖 hover。

- [ ] **Step 4: 验证**

Run: `node --test tests/js/watch-controls.test.mjs`

Run: `python -m pytest tests/test_watch_ui_static.py -q`

Expected: PASS。

---

### Task 6: 广告过滤、跳过片段与片尾锚点

**Files:**
- Create: `static/features/watch/playlist-filter.js`
- Create: `static/features/watch/skip-marks.js`
- Create: `tests/js/watch-playlist.test.mjs`
- Create: `tests/js/watch-skip.test.mjs`
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch.css`

**Interfaces:**
- Consumes: account skip marks from Watch Store.
- Produces: HLS URI rewriting/filtering and skip segment actions.

- [ ] **Step 1: 写过滤和区间测试**

覆盖广告分片、片头、中段、片尾、区间重叠、撤销、跨集片尾相对锚点。

- [ ] **Step 2: 运行并确认 RED**

Run: `node --test tests/js/watch-playlist.test.mjs tests/js/watch-skip.test.mjs`

Expected: FAIL。

- [ ] **Step 3: 实现播放列表过滤和跳过面板**

片头/中段跳到片段末尾；片尾结束本集；所有动作提供撤销；本剧跳过可整体关闭。

- [ ] **Step 4: 验证**

Run: `node --test tests/js/watch-playlist.test.mjs tests/js/watch-skip.test.mjs`

Expected: PASS。

---

### Task 7: HLS 下载与文件保存

**Files:**
- Create: `static/features/watch/download.js`
- Create: `tests/js/watch-download.test.mjs`
- Create: `static/vendor/mux/mux.min.js`
- Create: `static/vendor/mux/LICENSE`
- Modify: `THIRD_PARTY_NOTICES.md`
- Modify: `static/index.html`

**Interfaces:**
- Consumes: parsed HLS manifest and same-origin proxy.
- Produces: download tasks with `waiting/downloading/paused/completed/error`, bounded concurrency, cancel cleanup and File System Access/Blob fallback.

- [ ] **Step 1: 写取消、404、5xx、解密和空文件测试**

取消后不得调用保存；404 不重试；5xx 指数退避；最终失败返回明确错误；未取得任何分片时不得生成文件。

- [ ] **Step 2: 运行并确认 RED**

Run: `node --test tests/js/watch-download.test.mjs`

Expected: FAIL。

- [ ] **Step 3: 实现下载器**

默认直连；CORS/防盗链失败时可显式切代理；提供 TS 与 MP4 输出；限制并发数。

- [ ] **Step 4: 验证**

Run: `node --test tests/js/watch-download.test.mjs`

Expected: PASS。

---

### Task 8: 直播完整能力

**Files:**
- Create: `static/features/watch/live.js`
- Create: `static/features/watch/live-epg.js`
- Create: `tests/js/watch-live.test.mjs`
- Create: `static/vendor/mpegts/mpegts.min.js`
- Create: `static/vendor/mpegts/LICENSE`
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch.css`

**Interfaces:**
- Consumes: `/api/live/probe`, `/api/live/epg`, `/api/live/stream`.
- Produces: HLS/FLV player, channel sorting, EPG, favorites-only view, recent live and M3U export.

- [ ] **Step 1: 写排序、FLV 回退、EPG 和最近记录测试**

覆盖分片/manifest/HEAD 探活、限速和超时状态；EPG 当前/下一节目；最近直播按 URL 去重且最多 20 条。

- [ ] **Step 2: 运行并确认 RED**

Run: `node --test tests/js/watch-live.test.mjs`

Expected: FAIL。

- [ ] **Step 3: 实现直播高级功能**

直播源启停、批量启停、删除撤销、收藏视图、最近记录和 M3U 导出全部接账号存储。

- [ ] **Step 4: 验证**

Run: `node --test tests/js/watch-live.test.mjs`

Run: `python -m pytest tests/test_watch_ui_static.py tests/test_watch_api.py -q`

Expected: PASS。

---

### Task 9: 发现、主题、关于页与 PWA

**Files:**
- Modify: `static/features/watch/index.js`
- Modify: `static/features/watch/watch.css`
- Create: `static/watch-manifest.webmanifest`
- Create: `static/watch-sw.js`
- Create: `tests/test_watch_product_surface.py`
- Create: `tests/browser_watch_product.py`

**Interfaces:**
- Consumes: `/api/bangumi/calendar`, `/api/hot-list`, `/api/douban`.
- Produces: recommendation mode switch, custom categories, movie favorites, image mode, theme preference, about/version/license/runtime defaults, accessible dialogs and static-assets-only service worker.

- [ ] **Step 1: 写推荐切换、栏目排序和 PWA 测试**

断言推荐模式持久化；自定义栏目排序稳定；离线只缓存静态资源，不缓存影视流或用户 API。

- [ ] **Step 2: 运行并确认 RED**

Run: `python -m pytest tests/test_watch_product_surface.py -q`

Expected: FAIL。

- [ ] **Step 3: 实现发现与产品化界面**

加入 Bangumi、热榜、自定义栏目、亮暗主题、关于页、版本、免责声明和 PWA 安装信息。

同时加入影视收藏页、图片直连/代理/自定义代理、运行状态中的默认源和默认推荐信息，以及弹窗焦点陷阱、Esc/遮罩关闭和确认对话框。

- [ ] **Step 4: 验证**

Run: `python -m pytest tests/test_watch_product_surface.py -q`

Run: `python tests/browser_watch_product.py`

Expected: PASS。

---

### Task 10: 真实来源验收、桌面打包与发布冻结

**Files:**
- Modify: `START_NOVAFLOW.bat`
- Modify: `desktop/runtime` build scripts
- Modify: `scripts/desktop/build_runtime.ps1`
- Modify: `scripts/desktop/build_windows.ps1`
- Modify: `scripts/desktop/installer.nsi`
- Modify: `docs/desktop/INSTALLATION.md`
- Modify: `README.md`
- Create: `docs/testing/LIBRETV_REAL_SOURCE_ACCEPTANCE.md`

**Interfaces:**
- Produces: Windows installer that includes Python + Node + LibreTV + `.next` build, without embedding user sources.
- Produces: real-source acceptance evidence for search, playback, switch, live and download.

- [ ] **Step 1: 写安装包缺失 Node/LibreTV 的失败测试**

测试安装候选必须包含 `node.exe`、LibreTV `server`/`.next` 产物、许可证和版本清单；缺少任一项失败。

- [ ] **Step 2: 运行并确认 RED**

Run: `python -m pytest tests/desktop_installer_smoke.py tests/test_desktop_release_safety.py -q`

Expected: FAIL on missing bundled runtime.

- [ ] **Step 3: 打包旁车运行时**

安装包启动 NovaFlow 后，从资源目录启动 LibreTV；退出时可靠清理；升级时保留用户 `studyforge_data`。

- [ ] **Step 4: 真实来源人工验收**

至少使用两个公开可用的 Apple CMS 点播源和一个 M3U 直播源，记录搜索、选集、续播、换源、跳过、下载和 EPG 结果。源地址不写入自动测试。

- [ ] **Step 5: 最终验证**

Run: `python -m pytest -q`

Run: `npm test && npm run lint && npm run typecheck && npm run build` in `integrations/libretv`.

Run: desktop installer smoke and Playwright desktop/mobile acceptance.

Expected: 全部通过，或形成明确的外部故障清单。

---

## 缺口追踪

下表覆盖当前状态文档中全部 47 个“部分完成或未完成”功能。

| 功能 ID | 归属任务 |
|---|---|
| F02, F03, F31, F54, F55, F56, F57, F60, F61 | Task 9 |
| F04, F14, F15 | Task 2 |
| F08, F32, F33, F34 | Task 6 |
| F11, F48, F49, F50, F51 | Task 3 |
| F17, F18, F19 | Task 4 |
| F20, F21, F22, F23, F24, F26, F27, F28 | Task 4/5 |
| F30, F52, F53, F62 | Task 1/3 |
| F35, F36, F37 | Task 7 |
| F39, F40, F41, F42, F43, F44, F45, F46 | Task 8 |

---

## 完成定义

- 47 个原有缺口均在功能总账中标记完成或明确外部阻塞。
- 两个 NovaFlow 账号之间的所有 Watch 数据隔离测试通过。
- 桌面安装包不依赖用户预装 Node.js。
- 至少一次真实点播源和一次真实直播源人工验收完成。
- `AGENTS.md`、许可证、README、用户指南和设备文档同步。
- 全量 Python、JS、LibreTV 上游和 Playwright 验收通过。

## 高风险项

- **账号数据隔离**：必须先做，否则后面每个功能都可能再次泄漏。
- **真实来源不可控**：自动化只能使用本地协议夹具；真实源验收需要人工确认外部可用性。
- **下载合成**：必须真实落盘验证，不能只根据内存 Blob 声称成功。
- **桌面旁车**：安装包中的 Node、路径、端口和退出清理需要单独验收。
- **AGPL**：新增 LibreTV 行为、代码或库时持续保留来源、许可证与可获取源码。
