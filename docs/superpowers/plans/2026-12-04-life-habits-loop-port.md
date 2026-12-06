# 习惯工作台完整移植 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 StudyForge 桌面端完整实现 Loop Habit Tracker 的用户功能，并保留已有生活打卡数据。

**Architecture:** 扩展现有 `LifeService` 与独立 `life.db`，用纯逻辑模块计算状态、频率、强度和连续；前端新增独立习惯工作台，嵌入生活板块，采用总表加右侧检查器。

**Tech Stack:** FastAPI、SQLite、Pydantic、原生 JavaScript、CSS、Pytest、Playwright。

**Spec:** `docs/superpowers/specs/2026-12-04-life-habits-loop-port-design.md`

> **实施状态（2026-12-05）：** Task 1–9 已完成并通过专项浏览器验收。验收记录与
> 剩余平台限制见 `docs/testing/LIFE_HABITS_WEB_PROGRESS_20261204.md`。

## Global Constraints

- 不复制 GPL 源码和资源，采用独立实现。
- 现有 `life_checkins` 数据必须迁移且不可丢失。
- 所有记录按 `owner_id` 隔离。
- 所有日期使用 `YYYY-MM-DD`，时间使用账号本地时区。
- 桌面日期格不小于 30px，窄屏不小于 44px。
- 不生成演示打卡、假趋势或假统计。

## Review Focus

- 频率不是每天时，未计划日期不能算失败。
- 跳过不能让强度或连续记录下降。
- 同一天重复保存必须覆盖原记录，不能重复插入。
- 数字习惯的至少/最多目标必须按周期而不是单日错误判断。
- 旧基础打卡迁移后必须继续出现在新总表和连续统计中。

---

### Task 1: 习惯状态与频率引擎

**Files:**
- Create: `app/life/habit_engine.py`
- Test: `tests/test_life_habit_engine.py`

**Interfaces:**
- Produces: `HabitFrequency(numerator, denominator)`, `entry_next_value(value, skip_enabled, unknown_enabled)`, `compute_streak(dates, today)`, `compute_strength(values, frequency)`, `period_bounds(date, frequency, first_weekday)`.

- [ ] **Step 1: 写失败测试**：覆盖每天、每 3 天、每周 3 次、X 天 Y 次、跳过、未知、快照窗口和目标周期边界。
- [ ] **Step 2: 运行** `python -m pytest tests/test_life_habit_engine.py -q`，确认因模块不存在而失败。
- [ ] **Step 3: 实现纯函数**，不访问数据库，不使用全局日期。
- [ ] **Step 4: 运行测试至通过。**

### Task 2: 数据库迁移与习惯 CRUD

**Files:**
- Modify: `app/life/service.py`
- Modify: `app/api/routes_life.py`
- Test: `tests/test_life_habits_api.py`

**Interfaces:**
- Produces: `GET /api/v1/life/habits`, `POST /api/v1/life/habits`, `GET/PATCH/DELETE /api/v1/life/habits/{id}`.
- Produces habit fields: `type`, `name`, `question`, `description`, `color`, `frequency_numerator`, `frequency_denominator`, `target_value`, `target_type`, `unit`, `category`, `position`, `archived`, `reminder`.

- [ ] **Step 1: 写 API 测试**：创建两类习惯、编辑、归档、隔离用户、旧 `life_checkins` 迁移。
- [ ] **Step 2: 运行并确认失败。**
- [ ] **Step 3: 增加 schema v2 列与 `life_habit_entries` 表，迁移旧记录。**
- [ ] **Step 4: 实现 CRUD 与迁移。**
- [ ] **Step 5: 运行测试至通过。**

### Task 3: 打卡状态、补录、备注与批量操作

**Files:**
- Modify: `app/life/service.py`
- Modify: `app/api/routes_life.py`
- Test: `tests/test_life_habits_api.py`

**Interfaces:**
- Produces: `PUT /habits/{id}/entries/{date}`, `POST /habits/archive`, `POST /habits/reorder`, `DELETE /habits/bulk`.

- [ ] **Step 1: 写失败测试**：覆盖 yes/no/skip/unknown、数字值、备注覆盖、补签、批量归档和排序。
- [ ] **Step 2: 实现入口状态持久化。**
- [ ] **Step 3: 运行测试至通过。**

### Task 4: 总表查询、搜索、筛选、排序和完整详情

**Files:**
- Modify: `app/life/service.py`
- Modify: `app/api/routes_life.py`
- Test: `tests/test_life_habits_api.py`

**Interfaces:**
- Produces: `GET /habits?days=14&query=&category=&status=&sort=`.
- Produces: `GET /habits/{id}/detail`，包含 overview、targets、scores、bars、history、streaks、weekday_frequency。

- [ ] **Step 1: 写失败测试**：搜索问题/备注、按强度/名称/状态排序、归档过滤、详情统计。
- [ ] **Step 2: 实现查询与聚合。**
- [ ] **Step 3: 运行测试至通过。**

### Task 5: 桌面习惯工作台主界面

**Files:**
- Create: `static/features/life/habits.js`
- Create: `static/features/life/habits.css`
- Modify: `static/index.html`
- Modify: `static/life.js`
- Test: `tests/browser_life_habits.py`

**Interfaces:**
- Consumes: Task 2–4 API。
- Produces: `window.StudyForgeHabits.render()`, `.mount()`, `.unmount()`.

- [ ] **Step 1: 写浏览器测试**：进入“习惯”，创建两类习惯，切换 7/14/30 天，打卡/跳过/数字录入、搜索和选择右侧习惯。
- [ ] **Step 2: 运行并确认页面入口或功能缺失导致失败。**
- [ ] **Step 3: 实现总表、工具栏、右侧检查器和编辑抽屉。**
- [ ] **Step 4: 截图并在 1440px 与 390px 检查布局。**
- [ ] **Step 5: 运行浏览器测试至通过。**

### Task 6: 完整分析页和桌面组件

**Files:**
- Modify: `static/features/life/habits.js`
- Modify: `static/features/life/habits.css`
- Test: `tests/browser_life_habits.py`

**Interfaces:**
- Consumes: `GET /habits/{id}/detail`。

- [ ] **Step 1: 写浏览器测试**：展开完整分析，验证 overview、目标、强度、柱状、历史、最佳连续、星期频率七块存在并可编辑历史。
- [ ] **Step 2: 实现完整分析页及六类桌面快捷组件。**
- [ ] **Step 3: 运行测试至通过。**

### Task 7: 提醒与设置

**Files:**
- Modify: `app/life/service.py`
- Modify: `app/api/routes_life.py`
- Modify: `static/features/life/habits.js`
- Test: `tests/test_life_habits_api.py`
- Test: `tests/browser_life_habits.py`

**Interfaces:**
- Produces: habit reminder fields and `GET/PATCH /habits/preferences`.

- [ ] **Step 1: 写失败测试**：提醒星期、时间、跨天 3 点、短按/长按和跳过开关保存。
- [ ] **Step 2: 实现账号偏好和浏览器通知调度。**
- [ ] **Step 3: 运行测试至通过。**

### Task 8: 导出、备份与导入

**Files:**
- Modify: `app/life/service.py`
- Modify: `app/api/routes_life.py`
- Modify: `static/features/life/habits.js`
- Test: `tests/test_life_habits_api.py`

**Interfaces:**
- Produces: `GET /habits/export.csv`, `GET /habits/export.json`, `POST /habits/import/loop`.

- [ ] **Step 1: 写失败测试**：CSV 字段、JSON 往返、Loop 数据库基础映射。
- [ ] **Step 2: 实现导出与导入。**
- [ ] **Step 3: 运行测试至通过。**

### Task 9: 回归与验收

**Files:**
- Modify: `tests/browser_life_workspace.py`
- Modify: `README.md`

- [ ] **Step 1: 更新生活浏览器回归，保留原有锻炼/账本/心情流程。**
- [ ] **Step 2: 运行 `python -m pytest tests/test_life_habit_engine.py tests/test_life_habits_api.py tests/test_life_service.py tests/test_static_shell.py tests/test_office_fusion.py -q`。**
- [ ] **Step 3: 运行 `node --check static/life.js` 和 `node --check static/features/life/habits.js`。**
- [ ] **Step 4: 运行桌面与移动浏览器测试，检查控制台和 HTTP 错误。**
- [ ] **Step 5: 记录未完成的手机构建能力。**
