# 习惯工作台 Web 验收进度

> 最后更新：2026-12-05  
> 当前状态：习惯工作台 Web 功能、专项浏览器验收、视觉审查和项目全量回归已完成。

## 已完成

### Loop 功能移植

- 是/否习惯与量化习惯。
- 每天、每 X 天、每周 X 次、每月 X 次、X 天完成 Y 次。
- 至少达到和最多不超过两类目标。
- 完成、未完成、跳过、未知、自动状态的数据模型。
- 今日打卡、历史补录、逐日备注、量化数值记录。
- 搜索、分类、状态筛选、归档过滤、五种排序和拖拽排序。
- 单选、多选、批量归档、取消归档和批量删除。
- 分类重命名。
- 习惯强度、当前连续、最佳连续、完成率、累计完成。
- 日/周/月/季度/年目标进度。
- 强度趋势、完成记录、90 天日历、最佳连续和星期频率。
- 提醒时间、提醒星期、浏览器通知调度。
- JSON 完整备份与恢复、CSV ZIP 导出。
- 旧 `life_checkins` 自动迁移到 `life_habit_entries`。

### 本轮新增

- 新增“隐藏已完成 / 隐藏已输入”，并保留过滤前的总数与完成数。
- 新增“日期从旧到新”设置；默认仍为最新日期在左侧。
- 新增真正的彩纸庆祝反馈，并遵守 `prefers-reduced-motion`。
- 快速状态按钮现在会保留当天已有备注，不再意外清空。
- 编辑、记录和设置弹窗支持点击遮罩或按 Esc 关闭。
- 通用导入入口现支持：
  - Loop SQLite 备份
  - Tickmate SQLite 备份
  - Rewire SQLite 备份
  - HabitBull CSV
- 新增上述导入格式的 API 自动化测试。

### UI 优化

- 首屏由多张独立快捷卡片收敛为一条紧凑的“习惯脉搏”栏。
- 顶部标题改为更具体的中文工作台表达，减少英文装饰标签。
- 工具栏、习惯总表、右侧详情检查器统一了边框、阴影和圆角层级。
- 日期总表进一步降低行高和视觉噪音，突出打卡动作。
- 完整分析页改为 12 栏双列布局：总览/目标/强度/完成记录并排，日历与连续记录组合，星期频率通栏。
- 编辑、记录、设置弹窗和输入焦点状态使用统一视觉语言。
- 窄屏、响应式布局和减少动画偏好已完成实际浏览器与截图验收。
- 完成记录和星期频率柱形改为按像素高度绘制，修复柱形被浏览器计算成 `2px` 的问题。
- 使用多日真实测试记录检查强度趋势、月度汇总、日历、最佳连续和星期频率，避免只看空状态截图。

## 已通过验证

```text
python -m pytest tests/test_life_habit_engine.py tests/test_life_habits_api.py tests/test_life_service.py -q
29 passed, 1 warning
```

```text
python -m pytest tests/test_life_habit_engine.py tests/test_life_habits_api.py tests/test_life_service.py tests/test_libretv_runtime.py tests/test_watch_api.py tests/test_watch_ui_static.py tests/test_static_shell.py tests/test_office_fusion.py -q
63 passed, 1 warning
```

```text
python -m pytest -q
756 passed, 1 skipped, 3 warnings
```

```text
python tests/browser_life_habits.py
通过
```

```text
python -m py_compile app/life/service.py app/api/routes_life.py
node --check static/features/life/habits.js
node --check static/life.js
```

以上检查均通过。

习惯浏览器测试现覆盖：

- 新建是/否与量化习惯。
- 编辑、搜索、分类筛选、状态过滤和五种排序。
- 7/14/30 天范围与横向滚动固定习惯列。
- 打卡、跳过、未知、备注和量化值。
- 快速状态切换后仍保留当天备注。
- 隐藏已完成/已输入及恢复全部。
- 日期从新到旧和从旧到新。
- 分类重命名、拖拽排序、批量归档、取消归档和批量删除。
- 提醒、设置持久化、ESC 关闭和窄屏响应式。
- JSON 导出与恢复、CSV ZIP 导出、HabitBull CSV 导入。
- 42 天历史补录、完整分析七块内容、历史日历二次编辑。
- 1440px 与 390px 截图和无横向溢出检查。

## 当前外部阻塞

生活总回归中的“追剧”页面正在并行迁移到原生追剧接口。本轮运行时，前端请求
`GET /api/v1/life/watch/state` 返回 404，导致推荐内容初始化中断。该问题不属于
习惯工作台，也没有用空接口伪装通过。

在追剧原生存储/API 完成前：

- `tests/browser_life_workspace.py` 会在追剧推荐卡片处失败。
- 生活首页、习惯、锻炼、新财务工作台和心情流程已经在该测试中跑通。
- 追剧的 LibreTV 旁车自动恢复已修复；但原生账号状态 API 仍需由追剧迁移任务补齐。

## 下次继续

1. 完成原生追剧 `app/life/watch/` 存储与 `/api/v1/life/watch/state` 等接口后，重新执行：

   ```powershell
   python tests/browser_life_workspace.py
   ```

2. 追剧迁移完成后再跑一次全量 `pytest -q` 和整套生活浏览器回归。

3. 手机原生 App、相机、系统通知渠道和桌面 Widget 仍按用户要求留到后续阶段。

## Web 平台限制

- 浏览器关闭后不能保证继续后台提醒。
- Web 无法提供 Android 系统通知渠道、呼吸灯、通知声音或振动设置。
- 当前“组件”是网页内快捷区，不是操作系统桌面 Widget。
- Android Widget、Tasker、相机和移动端专属能力留到手机端阶段。
- 当前未直接复制 Loop GPL 源码，只做独立实现和格式兼容。

## 关键文件

- API 与数据库：`app/life/service.py`、`app/api/routes_life.py`
- 习惯算法：`app/life/habit_engine.py`
- 前端：`static/features/life/habits.js`、`static/features/life/habits.css`
- 生活入口：`static/life.js`、`static/index.html`
- API 测试：`tests/test_life_habits_api.py`
- 浏览器测试：`tests/browser_life_habits.py`、`tests/browser_life_workspace.py`
- 设计与计划：`docs/superpowers/specs/2026-12-04-life-habits-loop-port-design.md`、`docs/superpowers/plans/2026-12-04-life-habits-loop-port.md`
