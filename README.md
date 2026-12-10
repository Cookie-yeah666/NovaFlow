# NovaFlow

**v0.6.0** · 面向大学生的学研闭环 AI 工作空间

NovaFlow 把任务管理、课程日历、资料阅读、练习错题、文献研究、实验数据、
成长记录与桌面端 Agent 放在同一个工作空间中。它不是一组彼此割裂的 AI
工具，而是让“提出问题、查找资料、完成练习、验证结论、沉淀成果”形成一条
可以回查和继续推进的学习链路。

![NovaFlow 今日工作台](static/portal/assets/today.webp)

> 当前状态：`v0.6.0` 内部集成基线。功能仍在持续验证，尚未进入 1.0 稳定版。

## 为什么是 NovaFlow

日常学习的信息通常散落在日历、聊天记录、题库、PDF、浏览器收藏和实验文件
里。NovaFlow 把这些零散记录绑定到同一账号和工作空间，让任务、资料、练习、
证据与成长记录能够互相关联，而不是每换一个工具就重新开始。

## 核心功能

### 学习与计划

- 今日工作台汇总任务、课程、考试、错题本和最近资料。
- 月历、课程表、考试安排与复习计划共享结构化数据。
- 支持课程冲突检查、连续课程合并、周次和节次配置。
- 支持图片、文字和智能分析等方式导入题目与课程安排。

### 资料、阅读与练习

- 导入 PDF、DOCX、DOC、TXT、Markdown 和 HTML 学习资料。
- 阅读器支持原页对照、批注、页内提问、公式与代码渲染。
- 题库支持 CSV、JSON、XLSX、PDF、DOCX 和图片导入。
- 单题导入可在图片识别与文字智能分析之间切换。
- 错题记录、作答历史、复习计划和掌握度共同形成练习档案。

### AI 对话与 Agent

- 普通对话调用用户自行配置的模型，不混入 Agent 工具事件。
- Desktop Coding Agent 支持文件读写、代码搜索、受控终端、测试、Diff 和快照回滚；网页版授权文件夹工作台提供文本创建、手工编辑、预览与撤销。
- 支持任务计划、审批、暂停、恢复和执行事件回看。
- 模型连接、默认模型和可用性测试集中在账号设置中管理。

### 文献与科研

- 支持文献检索、收藏、阅读、翻译、批注、笔记和证据矩阵。
- 研究模块可整理材料来源、证据缺口和论文推荐。
- 科研工作台提供实验库、模板中心、数据处理、绘图与报告流程。
- 内置普朗克常数实验示例，并支持实验数据表、SVG 图示与结果导出。

### 实习、成长与生活

- 实习中心提供职位发现、匹配解释、收藏和来源健康状态。
- 成长档案基于真实学习证据生成阶段回顾、目标与行动建议。
- 生活工作区包含习惯工作台、锻炼、原生记账、心情日记、热点和追剧。
- 习惯工作台支持灵活频率、量化目标、跳过/未知状态、历史补录、提醒、
  强度与连续分析、归档、JSON/CSV 导出，以及 Loop/Tickmate/Rewire/HabitBull 导入。
- 原生记账提供多账户、信封预算、拆分/转账、标签、对账、规则、定时交易、
  CSV/OFX/QIF 导入、报表、备份恢复和多端结构化同步。
- 数据按账号和功能模块隔离，不使用演示记录冒充真实学习数据。

### Web 与 Desktop

- Web 端适合学习、资料整理和结构化数据管理；在支持 File System Access API 的浏览器中，用户还可授权一个文件夹供 Coding Agent 预览、写入和撤销文本文件。
- Web 的云端项目工作区保存在服务端，不能直接改动用户电脑上的文件。
- Desktop 端承担完整的本地 Coding Agent、终端、科研计算和原始文件处理。
- 桌面端使用 Tauri、Rust、WebView2 与内嵌 Python Runtime。
- 浏览器本机文件夹中的内容不会因选中目录而自动上传；单独使用云端项目时，项目文件保存在服务端。科研原始文件和本机终端能力依运行环境开放。

## 快速开始

### 环境要求

- Windows 10/11 x64
- Python 3.12 或更高版本
- 开发和构建 Desktop 时需要 Node.js、Rust、Visual Studio C++ Build Tools、
  Windows SDK 与 WebView2；安装正式 Desktop 包的用户不需要预装 Node.js

### Windows 一键启动

```powershell
git clone https://github.com/Cookie-yeah666/NovaFlow.git
cd NovaFlow
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
.\START_NOVAFLOW.bat
```

启动后访问 [http://127.0.0.1:8100](http://127.0.0.1:8100)。

### 追剧板块

NovaFlow 的“生活 → 追剧”是原生页面：搜索、详情、换源、播放器、收藏、
历史、订阅、直播、EPG 和设置由 NovaFlow 自己的 FastAPI/SQLite 与原生
JavaScript 承接，不使用 iframe。LibreTV 2.24.1 作为行为基线和回滚兼容层，
其 loopback 服务在 `127.0.0.1:8110` 由 NovaFlow 自动管理。

Desktop 安装包已经内嵌 Python、Node.js 与 LibreTV standalone，最终用户无需
安装 Node.js、执行 `npm ci` 或手动构建。Web 开发模式仍需在
`integrations/libretv` 安装依赖并构建；独立密码只从本机 `.env` 读取。

点播源与直播源在追剧页的“数据源”面板中添加。项目不内置任何第三方影视
或直播源，不绕过 DRM、付费墙或登录限制；来源合法性和可用性由使用者自行
确认。HLS 下载在浏览器中执行，支持 AES-128、分片并发、广告/跳过区间过滤、
暂停和取消；不支持文件系统直写的浏览器会退回普通 Blob 下载。

真实第三方来源验收步骤见
[`docs/testing/LIBRETV_REAL_SOURCE_ACCEPTANCE.md`](docs/testing/LIBRETV_REAL_SOURCE_ACCEPTANCE.md)。

本地演示启动脚本会设置本机演示账号：

```text
账号：admin123
密码：88888888
```

该账号只用于本地演示。Desktop 发布包不会自动包含这组开发凭证。

### 手动启动

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100
```

没有设置演示账号环境变量时，打开
[http://127.0.0.1:8100/app](http://127.0.0.1:8100/app)，系统会显示首次使用页面，
由当前电脑创建独立的本机账号。

### 邀请制账号

部署 Web 内测环境并启用 Cloud Auth 后，可使用一次性邀请码注册：

```powershell
$env:STUDYFORGE_CLOUD_AUTH_ENABLED="true"
$env:STUDYFORGE_CLOUD_AUTH_INVITE_ENABLED="true"
$env:STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED="false"
```

查看或生成邀请码：

```powershell
python tools/manage_invite_codes.py list
python tools/manage_invite_codes.py issue --count 10 --prefix BETA
```

部署时需要为 `studyforge_data` 和 AuthControl 数据配置持久磁盘。详细步骤见
[内测邀请码管理](docs/BETA_INVITE_OPERATIONS.md)。

## AI 模型配置

NovaFlow 不包含默认 API Key，也不会在未配置模型时伪造真实回答。

1. 登录 NovaFlow。
2. 打开“账号与设置”。
3. 进入“模型设置”。
4. 添加服务商、Base URL、模型名称和 API Key。
5. 完成连接测试并启用为默认模型。

API Key 应保存在本机安全存储中，不得提交到 Git、写入 README 或发送到聊天
消息里。不同用户应使用各自的服务商凭证。

## 数据与隐私

- 数据库、上传文件、日志、备份、快照和密钥默认不进入 Git。
- `.env`、`studyforge_data/`、`secrets/` 和桌面安装产物必须保持本地。
- 本机账号与业务数据存放在当前用户的数据目录中。
- Web 与 Desktop 的结构化数据同步以及云端原始文件边界仍在持续完善。
- 修改数据库、账号归属或迁移逻辑前，应先备份并在副本上演练。

> 兼容性说明：部分内部环境变量、Cookie、数据库目录和运行时接口仍使用
> `studyforge` 或 `STUDYFORGE_*` 旧标识。这些名称用于兼容已有数据和已安装
> 客户端，不代表新的产品名称。

## 项目结构

```text
app/                 FastAPI 后端、业务服务与 SQLite 数据访问
static/              原生 HTML / CSS / JavaScript 前端
desktop/             Tauri 2 桌面应用壳与本地 Runtime 启动逻辑
scripts/             构建、发布、备份与版本检查脚本
docs/                使用、部署、架构和验收文档
tests/               单元测试、集成测试和浏览器验收脚本
```

## 验证

```powershell
python scripts/release/check_version.py
python -m pytest -q
node --check static/app.js
node --check static/exambank.js
node --check static/growth.js
```

常用浏览器验收：

```powershell
python tests/browser_smoke.py
python tests/growth_browser_smoke.py
python tests/browser_life_habits.py
python tests/browser_life_workspace.py
```

浏览器测试要求 Playwright 和可用的 Edge/Chrome。桌面端构建还需要执行 Rust
测试与安装包冒烟测试。

## 版本与回档

- 当前版本：`v0.6.0`
- [版本变更记录](CHANGELOG.md)
- [版本更新与回档规则](docs/development/VERSIONING_AND_ROLLBACK.md)
- [发布检查清单](docs/deployment/RELEASE_CHECKLIST.md)

版本号遵循 `MAJOR.MINOR.PATCH`。已发布标签不会移动；需要回滚时使用
`git revert` 保留历史，并为修复发布新的 Patch 版本。

## 文档

- [新用户使用指导](docs/USER_GUIDE.md)
- [v0.5.0 详细使用教程](docs/guides/NOVAFLOW_V0.5_USER_MANUAL.md)
- [完整演示指导](docs/DEMO_GUIDE.md)
- [AI Agent 工作区](docs/AGENT_WORKSPACE.md)
- [科研工作台](docs/SCIENCE_WORKBENCH.md)
- [成长档案](docs/GROWTH_ARCHIVE.md)
- [Web / Desktop 数据边界](docs/architecture/WEB_DESKTOP_BOUNDARY.md)
- [Windows 桌面构建](docs/deployment/WINDOWS_BUILD.md)
- [第三方依赖说明](THIRD_PARTY_NOTICES.md)

## 当前限制

- 项目仍处于 `0.x` 开发阶段，不保证数据库、API 或插件接口完全稳定。
- macOS 桌面端尚未提供可用安装包。
- Windows 安装包尚未配置正式 Authenticode 签名。
- 真实模型回答质量、第三方影视/直播源可用性和云端部署状态需要持续验收。
- Web 习惯提醒仅在浏览器页面打开期间调度；系统级后台提醒、Android Widget
  和相机能力属于后续手机端范围。
