# LibreTV 追剧板块完整移植 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 NovaFlow 的“追剧分享”替换为完整的 LibreTV 2.24.1，并由 NovaFlow 安全启动、配置和承载。

**Architecture:** 将上游 Next.js 源码完整放入 `integrations/libretv/`，由 FastAPI 生命周期启动只监听回环地址的旁车进程；追剧视图通过 iframe 加载该进程，独立密码从 Git 忽略的本机环境注入。

**Tech Stack:** Python 3.14、FastAPI、Pydantic Settings、pytest、Playwright；Next.js 15、React 19、TypeScript、Node.js 24。

**Spec:** `docs/superpowers/specs/2026-12-04-libretv-watch-port-design.md`

## Global Constraints

- 上游固定为 `LibreSpark/LibreTV` 提交 `ddb96fda25c3d671b9277fe2c23ec698176edc55`，版本 `2.24.1`。
- LibreTV 许可证为 `AGPL-3.0-or-later`，必须保留 `LICENSE` 和来源说明。
- LibreTV 只监听 `127.0.0.1:8110`；端口可配置，默认值不得改变。
- 真实密码只能写入 Git 忽略的 `.env`，不得写入源码、测试、文档、日志或 API 响应。
- 旧 `/api/v1/life/shows` 接口和数据库表必须保留。
- 新追剧视图不得依赖旧的 `/api/v1/life/shows` 页面数据。
- 现有生活工作台其他模块的 API 和交互必须保持通过。

## Review Focus

- 密码缺失或配置错误时，追剧板块必须显示可操作的错误，不得泄露密码或一直白屏。
- LibreTV 端口已被其他程序占用时，NovaFlow 必须报告不可用，不得误认为自己启动成功。
- NovaFlow 重复启动时，不得再创建第二个 LibreTV 进程。
- NovaFlow 正常退出时，只终止自己创建的 LibreTV 子进程，不终止复用的已有实例。
- 手机上 iframe 必须占满可用宽度和高度，不能撑破页面或出现双层滚动条。

---

### Task 1: 固定并接入 LibreTV 上游源码

**Files:**
 - Create: `integrations/libretv/**`（来自上游 Git 跟踪文件）
 - Create: `integrations/libretv/UPSTREAM.md`
 - Modify: `THIRD_PARTY_NOTICES.md`
 - Test: `tests/test_libretv_integration.py`

**Interfaces:**

- Consumes: 本地克隆 `D:/Qoder/gits/LibreSpark__LibreTV`，提交 `ddb96fda25c3d671b9277fe2c23ec698176edc55`。
- Produces: `integrations/libretv/package.json`、`integrations/libretv/src/`、`integrations/libretv/LICENSE`。

**Steps**

- [ ] **Step 1: 写失败测试**

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_libretv_upstream_is_vendored_with_license_and_pin() -> None:
    root = ROOT / "integrations" / "libretv"
    assert (root / "src" / "app" / "page.tsx").is_file()
    assert (root / "LICENSE").is_file()
    notice = (root / "UPSTREAM.md").read_text(encoding="utf-8")
    assert "ddb96fda25c3d671b9277fe2c23ec698176edc55" in notice
    assert "2.24.1" in notice
```

- [ ] **Step 2: 验证测试失败**

Run: `python -m pytest tests/test_libretv_integration.py::test_libretv_upstream_is_vendored_with_license_and_pin -v`

Expected: FAIL because `integrations/libretv/UPSTREAM.md` does not exist.

- [ ] **Step 3: 复制上游跟踪文件并补充来源说明**

只复制 Git 跟踪文件到 `integrations/libretv/`，排除 `.git` 和 `.github`。`UPSTREAM.md` 写明仓库 URL、固定提交、版本、许可证和“本地修改须保留 AGPL 源码获取入口”。在 `THIRD_PARTY_NOTICES.md` 增加 LibreTV 条目。

- [ ] **Step 4: 验证源码与许可证**

Run: `python -m pytest tests/test_libretv_integration.py::test_libretv_upstream_is_vendored_with_license_and_pin -v`

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add integrations/libretv THIRD_PARTY_NOTICES.md tests/test_libretv_integration.py
git commit -m "feat: vendor pinned LibreTV source"
```

---

### Task 2: 增加 LibreTV 配置和安全侧车运行时

**Files:**

- Create: `app/libretv_runtime.py`
- Modify: `app/config.py`
- Modify: `tests/test_libretv_integration.py`

**Interfaces:**

- Consumes: `Settings.libretv_enabled: bool`、`settings.libretv_port: int`、`settings.libretv_password: str`、`settings.libretv_proxy_secret: str`。
- Produces: `LibreTVRuntime(settings: Settings)` with `start() -> bool`, `stop() -> None`, `is_running() -> bool`, `is_healthy() -> bool`, `status() -> dict[str, object]`.
- `start()` returns `True` only when this runtime spawned a new child; reuses an already-healthy server and returns `False`.

**Steps**

- [ ] **Step 1: 写失败测试**

```python
def test_runtime_does_not_expose_password_and_requires_build(tmp_path) -> None:
    settings = Settings(
        libretv_enabled=True,
        libretv_root=tmp_path / "missing",
        libretv_password="local-only-secret",
    )
    runtime = LibreTVRuntime(settings)
    assert runtime.start() is False
    status = runtime.status()
    assert status["running"] is False
    assert "local-only-secret" not in repr(status)
```

- [ ] **Step 2: 验证测试失败**

Run: `python -m pytest tests/test_libretv_integration.py::test_runtime_does_not_expose_password_and_requires_build -v`

Expected: FAIL because `app.libretv_runtime` does not exist.

- [ ] **Step 3: 实现配置与运行时**

在 `Settings` 增加：

```python
libretv_enabled: bool = False
libretv_root: Path = BASE_DIR / "integrations" / "libretv"
libretv_url: str = "http://127.0.0.1:8110"
libretv_port: int = 8110
libretv_password: str = ""
libretv_proxy_secret: str = ""
```

`LibreTVRuntime.start()` 依次检查启用状态、密码、Node、`.next/BUILD_ID` 和端口健康状态。健康实例复用；未占用端口时用 `CREATE_NO_WINDOW` 启动 `node node_modules/next/dist/bin/next start -H 127.0.0.1 -p <port>`，子进程环境使用 `PASSWORD`、`PROXY_SECRET`、`NODE_ENV=production`。最多等待 30 秒，失败时记录不含密码的日志。`status()` 只返回 `enabled/running/configured`。

- [ ] **Step 4: 运行单元测试**

Run: `python -m pytest tests/test_libretv_integration.py -v`

Expected: PASS, and test output contains no configured password.

- [ ] **Step 5: 提交**

```bash
git add app/config.py app/libretv_runtime.py tests/test_libretv_integration.py
git commit -m "feat: add secure LibreTV sidecar runtime"
```

---

### Task 3: 在应用生命周期启动侧车并暴露无敏感配置

**Files:**

- Modify: `app/main.py`
- Modify: `app/api/routes_life.py`
- Create: `tests/test_libretv_watch_api.py`

**Interfaces:**

- Consumes: `app.state.libretv_runtime.status() -> dict[str, object]`、`Settings.libretv_url: str`。
- Produces: `GET /api/v1/life/watch -> {"enabled": bool, "url": str, "running": bool}`，永不返回密码。
- Produces: FastAPI lifespan starts and stops the runtime; startup failure is logged and does not prevent NovaFlow from serving other modules.

**Steps**

- [ ] **Step 1: 写失败测试**

```python
from fastapi.testclient import TestClient
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.main import create_app


def test_watch_config_is_authenticated_and_redacts_password(monkeypatch) -> None:
    monkeypatch.setenv("STUDYFORGE_LIBRETV_ENABLED", "0")
    monkeypatch.setenv("STUDYFORGE_LIBRETV_PASSWORD", "do-not-return")
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id="watch-user", username="watch-user", role="student"
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/life/watch")
    assert response.status_code == 200
    assert response.json()["url"] == "http://127.0.0.1:8110"
    assert "do-not-return" not in response.text
```

- [ ] **Step 2: 验证测试失败**

Run: `python -m pytest tests/test_libretv_watch_api.py -v`

Expected: FAIL with HTTP 404.

- [ ] **Step 3: 接入 lifespan 和配置路由**

给 `create_app()` 增加 `lifespan`，在 `yield` 前调用 `runtime.start()`，在 `finally` 调用 `runtime.stop()`。在 `routes_life.py` 增加 `GET /watch`，读取 `request.app.state.libretv_runtime.status()` 并合并配置 URL。

- [ ] **Step 4: 运行 API 测试**

Run: `python -m pytest tests/test_libretv_watch_api.py tests/test_life_habits_api.py -v`

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add app/main.py app/api/routes_life.py tests/test_libretv_watch_api.py
git commit -m "feat: expose LibreTV through life workspace"
```

---

### Task 4: 用完整 LibreTV 视图替换旧追剧页面

**Files:**

- Modify: `static/life.js`
- Modify: `static/life.css`
- Modify: `static/index.html`
- Modify: `tests/test_static_shell.py`
- Modify: `tests/browser_life_workspace.py`

**Interfaces:**

- Consumes: `GET /api/v1/life/watch`.
- Produces: `renderShows(data)` where `data` is `{enabled, url, running}`; the output has selectors `[data-libretv-shell]`, `[data-libretv-frame]`, `[data-life-action="reload-watch"]`, and `[data-life-action="open-watch"]`.

**Steps**

- [ ] **Step 1: 写失败静态与浏览器断言**

在 `tests/test_static_shell.py` 断言 `life.js` 含 `/watch`、`data-libretv-frame`，且追剧板块不含 `form[data-life-form="show"]`。在浏览器测试进入追剧板块后断言：

```python
frame = page.locator("[data-libretv-frame]")
expect(frame).to_be_visible()
expect(frame).to_have_attribute("src", "http://127.0.0.1:8110")
```

- [ ] **Step 2: 验证测试失败**

Run: `python -m pytest tests/test_static_shell.py -v`

Expected: FAIL because `data-libretv-frame` is absent.

- [ ] **Step 3: 替换追剧视图**

把 `endpointFor('shows')` 改为 `'/watch'`。`renderShows(config)` 输出紧凑标题栏、状态说明、刷新、全屏打开和占满剩余空间的 iframe；禁用时输出配置提示；URL 为空时输出故障卡。点击刷新把 iframe `src` 重新设为配置 URL，全屏使用新窗口打开同一 URL。移除追剧表单、旧卡片和不再可达的 show mutation 分支。

增加 `?v=` 缓存版本并更新 `index.html` 对 `life.js`、`life.css` 的引用，避免旧前端缓存。

- [ ] **Step 4: 运行静态测试与浏览器测试**

Run: `python -m pytest tests/test_static_shell.py -v`

Run: `python tests/browser_life_workspace.py`

Expected: PASS with LibreTV iframe visible at desktop and mobile widths.

- [ ] **Step 5: 提交**

```bash
git add static/life.js static/life.css static/index.html tests/test_static_shell.py tests/browser_life_workspace.py
git commit -m "feat: replace watch board with LibreTV"
```

---

### Task 5: 配置本地密码、构建上游并完成端到端验收

**Files:**

- Create: `.env`（Git 忽略，只存在本机）
- Create: `.env.example`
- Modify: `START_NOVAFLOW.bat`
- Modify: `README.md`
- Modify: `tests/test_libretv_integration.py`

**Interfaces:**

- Consumes: Task 2 settings and Task 3 lifecycle.
- Produces: local launch starts LibreTV on `http://127.0.0.1:8110`.

**Steps**

- [ ] **Step 1: 写失败测试**

```python
def test_tracked_sources_never_contain_local_libretv_password() -> None:
    assert "libretv_password" in (ROOT / ".env.example").read_text(encoding="utf-8")
    assert (ROOT / ".gitignore").read_text(encoding="utf-8").count(".env") >= 1
```

- [ ] **Step 2: 验证测试失败**

Run: `python -m pytest tests/test_libretv_integration.py::test_tracked_sources_never_contain_local_libretv_password -v`

Expected: FAIL because `.env.example` does not exist.

- [ ] **Step 3: 写入本机配置并安装构建**

创建 `.env`，设置 `STUDYFORGE_LIBRETV_ENABLED=1` 和 `STUDYFORGE_LIBRETV_PASSWORD=<用户提供的密码>`；`.env.example` 只使用 `change-me`。在 `integrations/libretv/` 执行 `npm ci && npm test && npm run lint && npm run typecheck && npm run build`。

- [ ] **Step 4: 验证启动、登录和嵌入**

Run: `python -m pytest tests/test_libretv_integration.py tests/test_libretv_watch_api.py tests/test_static_shell.py -v`

启动 `START_NOVAFLOW.bat`，用 Playwright 打开 `/app#/life?section=shows`，确认 iframe 加载 LibreTV 登录页；使用本机密码登录并确认首页出现搜索框。停止 NovaFlow，确认 NovaFlow 自己启动的 Node 子进程已退出。

- [ ] **Step 5: 提交**

```bash
git add .env.example START_NOVAFLOW.bat README.md tests/test_libretv_integration.py
git commit -m "feat: launch and document LibreTV watch workspace"
```

---

## Final Verification

- [ ] Run `python -m pytest tests/test_libretv_integration.py tests/test_libretv_watch_api.py tests/test_static_shell.py tests/test_life_habits_api.py -v`
- [ ] Run `npm test && npm run lint && npm run typecheck && npm run build` in `integrations/libretv`
- [ ] Run the NovaFlow browser life workspace test at desktop and mobile viewports
- [ ] Search tracked files for the configured password and confirm zero matches
- [ ] Review `git diff --check` and the full diff for unrelated changes
