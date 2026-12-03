# StudyForge UI 与功能优化验收报告

日期：2026-11-28  
工作目录：`D:\Qoder\studyforge`

## 结论

本轮任务书范围内的功能已经完成代码修改，并通过后端、静态入口和浏览器回归。普通 AI 对话会调用 `/api/v1/learning/ai/chat`，课程导入支持合并、冲突拒绝和原子写入，今日专注使用本地自然日统计，网站使用历史与学习足迹分开保存。删除项已从可见导航、页面路由和主要渲染入口移除。

测试中没有使用固定数据冒充功能结果。浏览器聊天测试启动了一个本地 OpenAI 兼容测试服务，通过真实 HTTP 请求验证模型配置、连接测试、启用和普通对话链路。真实商业供应商与真实教材图片识别仍需使用项目持有者的密钥手工验收。

## 修改文件

### 后端与数据

- `app/learning/store.py`
- `app/learning/service.py`
- `app/api/routes_learning.py`
- `app/api/routes_exambank.py`
- `app/growth/service.py`

### 前端

- `static/index.html`
- `static/app.js`
- `static/styles.css`
- `static/agent-workspace.js`
- `static/exambank.js`
- `static/exambank.css`
- `static/features/study/practice.js`
- `static/growth.js`
- `static/growth.css`

### 测试与验收材料

- `tests/test_ui_product_data.py`
- `tests/test_course_conflicts.py`
- `tests/test_ui_ai_chat.py`
- `tests/test_ui_product_static.py`
- `tests/test_single_question_analysis.py`
- `tests/test_growth_ui_product.py`
- `tests/browser_ui_product_optimization.py`
- `tests/browser_web_desktop_boundary.py`
- `tests/test_static_shell.py`
- `tests/test_sync_service.py`
- `tests/test_growth_quality_hardening.py`
- `artifacts/ui-product-optimization/`

## 模块完成情况

| 模块 | 结果 | 验证内容 |
| --- | --- | --- |
| 今日工作台 | 完成 | 专注入口改为“开启一段专注”；删除无效预计时长和下一步文案；今日课程改为真实纵向课程卡片；任务可新增、勾选完成并切换已完成显示；风险颜色来自真实截止时间与优先级。 |
| 今日专注 | 完成 | 结束记录的真实分钟数进入今日统计；按 `Asia/Shanghai` 本地自然日归属；跨午夜记录有测试覆盖。 |
| 计划日历 | 完成 | 课程、任务、考试、校历支持详情、编辑和删除；备注可直接新增、编辑、删除并持久化；考试支持开始/结束时间；复习计划只保留显示与编辑，生成入口已删除。 |
| 课程归并与冲突 | 完成 | 名称、教师、课程编号、教学班、学分组成课程身份；同一课程多次上课合并为多个时段；不同教学班不会误合并；重叠时段返回 `409 course_time_conflict`；导入先预检后写入，冲突不会留下半条导入数据。 |
| 普通 AI 对话 | 完成 | 普通对话与 Coding Agent 分模式；普通消息真实请求聊天 API，不渲染 Agent 工具卡片；缺少模型时显示可读配置错误；服务端工作区提示 2 核/2GB 限制并引导 Desktop。 |
| 练习与错题 | 完成 | 单题导入默认图片入口；图片与“文字智能分析”左右并列；AI 返回可编辑题干、选项和知识点后再保存；答案与解析默认收起；原图保留为附件入口。 |
| 成长档案 | 完成 | 仅保留成长总览、学习足迹、我的成就、阶段报告；总览含等级、反馈、紧凑指标、活跃日、专注分钟/活跃日趋势；网站使用历史与学习足迹分开；低频标签有旧本地偏好回落保护。 |
| 账号与设置 | 完成 | 左下角合并为“账号与设置”和“获取 Desktop”；统一设置包含个人信息、工作台设置、模型设置；模型配置与工作台偏好继续持久化。 |
| 响应式布局 | 完成 | 1440×960 与 1024×768 均执行页面检查和截图；1024 宽度今日页改为两栏，长课程名和管理按钮不再逐字挤压；所有检查页面无横向页面溢出。 |

## 已删除功能与入口

| 删除项 | 已清理范围 |
| --- | --- |
| 实习信息 | 左侧导航、路由标题、旧渲染函数、页面样式、成长页跳转均已删除；旧 `#/internships` 地址回落到今天页。 |
| 能力图谱 | 成长页可见标签和内容入口删除；旧本地标签偏好回落到成长总览。后端兼容接口保留，避免删除既有数据。 |
| 成长目标 | 成长页可见标签和内容入口删除；后端兼容接口保留。 |
| 我的作品集 | 成长页可见标签和内容入口删除；后端兼容接口保留。 |
| 生成复习计划 | 按钮、`data-plan-exam` 事件入口和界面文案删除；已有复习计划展示与编辑保留。 |
| 下一步学习建议 | 从成长总览可见内容删除；推荐接口作为兼容数据保留。 |
| 正在进行的目标 | 从成长总览可见内容删除。 |
| 最近能力变化 | 从成长总览可见内容删除。 |
| 最近成长动态 | 改名为“网站使用历史记录”，数据改为独立页面浏览历史。 |
| 装饰性红色细线 | 专注入口和行动标题前的装饰线删除；专注入口保留纸张横线纹理，不保留红色页边装饰线。 |

## 新增或修改的数据与 API

### 数据字段与表

- `learning_courses` 新增 `course_code`、`teaching_class`。
- `learning_academic_events` 新增可选 `start_time`、`end_time`。
- 新增 `learning_site_history(id, owner_id, view, label, occurred_at)` 及 owner/time 索引。
- 任务公开数据新增 `risk_level`、`risk_label`、`days_left`。

### API

- `POST /api/v1/learning/activity/site-view`：记录页面使用历史，45 秒内同一页面去重。
- `GET /api/v1/learning/activity/site-history`：读取页面使用历史。
- `POST /api/v1/exam/imports/analyze-text`：把整段题目文字拆成可确认结构。
- 课程新增、编辑、导入共用冲突检测；冲突返回 `409`，错误码为 `course_time_conflict`。
- `POST /api/v1/learning/ai/chat`：普通聊天真实模型调用。

## 实际测试结果

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests/test_course_conflicts.py -q` | `7 passed` |
| `python -m pytest tests/test_ui_product_data.py tests/test_ui_ai_chat.py tests/test_single_question_analysis.py tests/test_growth_ui_product.py tests/test_ui_product_static.py -q` | `15 passed` |
| `python -m pytest -q` | `231 passed, 3 warnings` |
| `python tests/browser_ui_product_optimization.py` | 通过；真实聊天 HTTP 链路、旧路由回落、任务、课程、备注、练习布局、成长总览、统一设置、1440/1024 响应式均通过 |
| `python tests/browser_web_desktop_boundary.py` | 通过；云端禁止本地 Agent 执行、显示 2 核/2GB 限制、Desktop 引导正常 |

浏览器截图：

- `artifacts/ui-product-optimization/today.png`
- `artifacts/ui-product-optimization/today-laptop.png`
- `artifacts/ui-product-optimization/ai-chat.png`
- `artifacts/ui-product-optimization/ai-chat-laptop.png`
- `artifacts/ui-product-optimization/calendar.png`
- `artifacts/ui-product-optimization/calendar-laptop.png`
- `artifacts/ui-product-optimization/practice.png`
- `artifacts/ui-product-optimization/practice-laptop.png`
- `artifacts/ui-product-optimization/growth.png`
- `artifacts/ui-product-optimization/career-laptop.png`
- `artifacts/ui-product-optimization/account-settings.png`

## 需要手工验收

1. 在“账号与设置 → 模型设置”中配置你自己的 DeepSeek、通义千问或其他 OpenAI 兼容密钥，分别测试连接并发送一条普通对话。
2. 用一张包含公式或几何图的真实教材/错题截图测试视觉模型；检查识别文字是否可修改，并确认原图仍保留。
3. 导入你学校真实的 PDF、DOCX 或扫描教材，在“资料知识库”确认分页、图表和阅读位置。浏览器自动测试不能替代真实教材版面验收。
4. 在 1024、1366、1440 和更高分辨率屏幕上确认你的系统缩放比例下字体与日历网格观感。自动测试已验证无页面级横向溢出，但不同操作系统缩放策略仍需目视确认。

## 风险与边界

- 普通聊天已验证真实 HTTP 调用链路，但外部供应商可能因密钥、余额、地区或模型权限失败；页面会显示可读错误，不伪造回复。
- 旧成长后端接口保留是为了兼容已有数据和并行开发成果，不代表上述低频入口仍显示在用户界面。
- 当前工作区同时存在科学工作台和成长档案的并行未提交代码。本轮没有覆盖或删除这些模块的数据和测试；提交时不应把无关并行改动混入本任务提交。
