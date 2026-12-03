# StudyForge 三人 AI 协作解耦审计与接口协议

> 适用成员：CYQ、JYJ、ZXY  
> 当前分支：`codex/studyforge-learning-fusion`  
> 原则：先建立稳定接口，再并行开发；不直接访问他人的存储和私有方法。

> 可直接复制给三位开发 AI 的最终提示词见：[TEAM_AI_PROMPT_PACK.md](TEAM_AI_PROMPT_PACK.md)。

## 1. 结论

当前项目功能页面已经按板块分开，但工程代码**没有完全解耦**。如果三人现在直接让 AI 并行修改，最可能发生的问题不是接口对不上，而是多人同时修改同一份文件后在合并阶段互相覆盖。

必须先完成一次轻量“协作底座”改造，再开始三个人的独立功能开发。

### 阻塞并行开发的问题

| 严重度 | 现状 | 影响 |
|---|---|---|
| Critical | `static/app.js` 超过 3500 行，包含三人的页面、全局状态和同一个 `bindEvents()` | 三人 AI 都会改同一文件，冲突概率极高 |
| Critical | `static/styles.css` 超过 5500 行，所有页面样式混在一起 | 任何人调整通用选择器都可能改坏别人的页面 |
| Critical | `DemoService`、`GuestDemoState` 同时包含 CYQ 的今天/练习/数据/Agent/成长和 ZXY 的文献状态 | 文献开发会修改 CYQ 的状态、初始化和 bootstrap |
| High | `routes_demo.py` 同时承载 CYQ 与 ZXY 的接口 | 路由文件所有权不清晰 |
| High | `app/library/extractor.py` 直接依赖 `app/exambank/documents.py` | JYJ 的资料库依赖 CYQ 的题库领域 |
| High | `routes_library.py` 直接调用 `learning._chat()` 和 `learning.credentials()` | 资料库依赖学习服务的私有实现 |
| High | 成就接口直接读取 `container.library` | CYQ 依赖 JYJ 的资料库内部结构 |
| High | 文献收藏与研究项目证据链共用 `GuestDemoState.saved_papers` 和 `literature_notes` | ZXY 改文献状态会影响 CYQ 的项目总览 |
| High | `get_owner_id` 规则不统一 | 同一匿名用户在不同模块可能被识别成不同所有者 |
| Medium | `main.py` 和 `deps.py` 是共享装配点 | 三人都可能添加路由或依赖而形成冲突 |
| Medium | `loadBootstrap()` 一次加载所有领域数据 | 任一领域字段变化都可能让首页整体失败 |

### 当前有效的边界

- `app/library` 与 `app/exambank` 已有独立目录，后端主体可以拆分。
- `routes_library.py`、`routes_learning.py`、`routes_exambank.py` 已经是独立路由文件。
- 前端已有统一的 `api()`、`toast()`、`openOverlay()`、`renderRichText()` 等基础能力，可以抽成 Core UI。
- `StudyForgeContainer` 可以继续作为后端装配点。

## 2. 模块依赖图

```mermaid
graph TD
  UI[static/app.js] --> CYQ[CYQ 页面与事件]
  UI --> JYJ[JYJ 阅读器与问答]
  UI --> ZXY[ZXY 文献页面]
  CSS[static/styles.css] --> CYQ
  CSS --> JYJ
  CSS --> ZXY

  MAIN[app/main.py] --> DEMO_R[routes_demo.py]
  MAIN --> LIB_R[routes_library.py]
  MAIN --> LEARN_R[routes_learning.py]
  MAIN --> EXAM_R[routes_exambank.py]

  DEMO_R --> DEMO[DemoService / GuestDemoState]
  DEMO --> CYQ_STATE[CYQ 练习/数据/Agent/成长]
  DEMO --> LIT_STATE[ZXY 文献收藏与笔记]

  LIB_R --> LIB[LibraryService]
  LIB --> EXTRACT[Library extractor]
  EXTRACT -. 跨域依赖 .-> EXAM_DOC[exambank/documents.py]
  LIB_R -. 私有调用 .-> LEARN_CHAT[LearningService._chat]

  LEARN_R --> LEARN[LearningStore / LearningService]
  LEARN_R -. 直接读库 .-> LIB

  classDef critical fill:#ff6b6b,color:#111,stroke:#8b1e1e;
  classDef high fill:#ffd43b,color:#111,stroke:#8a6d00;
  classDef ok fill:#51cf66,color:#111,stroke:#256b32;
  class UI,CSS,DEMO critical;
  class EXTRACT,LEARN_CHAT,LEARN_R high;
  class LIB_R,LEARN_R,EXAM_R ok;
```

虚线表示需要在协作底座阶段替换的跨域调用。

## 3. 三人文件所有权

### JYJ：资料知识库

目标目录：

```text
app/library/**
app/api/routes_library.py
static/features/library/**
static/styles/features/library.css
tests/test_library_api.py
tests/e2e/test_library_flow.py
```

职责：

- 文件导入、解析、原始页预览。
- 阅读器、批注、沉浸模式、图文对照。
- 资料内问答、选中文本讲解。
- 资料库导入进度和阅读体验。
- 阅读活动摘要适配器，供 CYQ 的成长档案读取。

### CYQ：今天、日历、练习、数据、Agent、成长

目标目录：

```text
app/learning/**
app/exambank/**
app/study_workspace/**
app/api/routes_learning.py
app/api/routes_exambank.py
static/features/study/**
static/styles/features/study.css
static/styles/features/exambank.css
tests/test_learning*.py
tests/test_exambank*.py
```

职责：

- 今日行动、专注、任务清单。
- 课表截图/口述提取、周/月视图、课程详情。
- 单题/多题导入、训练题库、错题库、复习队列。
- 实验数据、研究 Agent、成长档案。

### ZXY：文献研究

目标目录：

```text
app/literature/**
app/api/routes_literature.py
static/features/literature/**
static/styles/features/literature.css
tests/test_literature_api.py
tests/e2e/test_literature_flow.py
```

职责：

- 文献搜索、收藏、文献库、阅读笔记。
- 综述证据矩阵和研究缺口。
- 提供只读 `LiteratureEvidencePort`，供 CYQ 的项目证据链消费。

### 共享但锁定

以下文件不得由业务 AI 直接修改：

```text
app/main.py
app/deps.py
app/auth/identity.py
static/core/**
static/index.html
static/styles/core.css
docs/team/AI_COLLABORATION_PROTOCOL.md
```

确需修改共享文件时，AI 必须先输出 `CONTRACT_CHANGE_REQUEST`，由三人确认后再改。

## 4. 必须遵守的公共接口

### 4.1 用户标识

后端统一使用：

```python
def owner_id(user: AuthUser) -> str:
    return user.student_id or user.user_id
```

所有模块禁止自行使用 `username` 作为匿名用户 ID 作为回退值。

### 4.2 错误结构

所有业务错误保持：

```json
{
  "code": "stable_machine_code",
  "message": "可直接展示给用户的中文说明",
  "detail": {}
}
```

HTTP 400 表示输入问题，404 表示不存在，409 表示状态冲突，503 表示可选依赖未配置。

### 4.3 AI 服务

JYJ 和 CYQ 的 AI 功能统一通过：

```python
class AIClient:
    def chat(
        self,
        owner_id: str,
        messages: list[dict],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ) -> AITextResult: ...

    def vision(
        self,
        owner_id: str,
        prompt: str,
        image_base64: str,
        *,
        purpose: str,
        max_tokens: int = 3000,
        timeout_seconds: float = 120,
    ) -> AITextResult: ...
```

禁止跨领域调用 `learning._chat()`、`learning.credentials()` 等私有实现。

### 4.4 资料活动摘要

CYQ 的成就系统不得读取 `container.library`。JYJ 提供：

```json
{
  "document_count": 3,
  "reading_chars": 128400,
  "last_read_at": "2026-11-25T10:20:00+08:00"
}
```

### 4.5 文献证据摘要

ZXY 向 CYQ 提供只读数据：

```json
{
  "papers": 2,
  "notes": 4,
  "evidence": [
    {
      "id": "paper-1",
      "title": "Attention Is All You Need",
      "source": "https://arxiv.org/abs/1706.03762",
      "kind": "paper",
      "created_at": "2026-11-25"
    }
  ]
}
```

`project_snapshot` 只能消费该接口，不能直接读取 `GuestDemoState.saved_papers`。

### 4.6 任务写入

资料库的“保存笔记、加入今日任务、生成学习包”不得直接修改 Demo 状态。统一调用：

```text
POST /api/v1/learning/tasks
POST /api/v1/exam/... 或约定后的题目接口
```

### 4.7 前端 Core 接口

```javascript
StudyForge.api(path, options)
StudyForge.toast(message, type)
StudyForge.openOverlay(html, className)
StudyForge.closeOverlay()
StudyForge.renderRichText(markdown)
StudyForge.emit(eventName, payload)
StudyForge.on(eventName, handler)
StudyForge.registerView(viewId, renderer)
```

每个 Feature 只拥有独立命名空间：

```javascript
state.library
state.study
state.literature
```

不得再增加跨领域全局字段。

### 4.8 前端事件

稳定事件名：

```text
library.document.imported
library.annotation.created
knowledge.answer.created
tasks.changed
courses.changed
practice.attempt.created
question.library.changed
literature.paper.saved
literature.note.created
data.version.created
achievement.refresh.requested
```

事件只传 ID 和最小必要摘要，不传整个领域对象。

## 5. 并行前必须完成的协作底座

必须先由一个负责人执行下面的 Prompt 0。底座合并后再创建三个功能分支。

验收标准：

- `static/app.js` 只保留启动、路由注册和 Core。
- 三个领域各自有独立 JS/CSS 文件。
- `api/toast/overlay/renderRichText` 由 Core 提供，各领域不再复制。
- 每个领域通过 `registerView` 注册页面。
- 现有浏览器测试全部通过。

## 6. 可直接交给 AI 的提示词

### Prompt 0：协作底座改造

```text
你是 StudyForge 的协作底座工程师。先完整阅读：
1. docs/team/AI_COLLABORATION_PROTOCOL.md
2. static/app.js、static/index.html
3. app/main.py、app/deps.py
4. 当前测试和浏览器 smoke

目标：只做解耦，不新增业务功能。

必须完成：
- 把通用 api、toast、overlay、rich text、日期工具抽到 static/core。
- 把资料知识库、CYQ 学习工作区、文献研究拆成独立 feature 模块。
- 每个 feature 导出 register({ render, mount, unmount })，应用通过注册表渲染。
- 把全局 state 分成 state.core/library/study/literature 命名空间。
- 把各页面事件绑定移出 app.js 的统一 bindEvents()，由 feature 自己注册并在 unmount 时解绑。
- 把 CSS 拆成 core 和三个 feature CSS；禁止改变现有视觉结果。
- 新增 app/auth/identity.py，统一 owner_id(user) = student_id or user_id。
- 为跨领域访问建立接口：AIClient、LibraryActivityPort、LiteratureEvidencePort、QuestionImportPort。
- 原 API URL 和响应字段保持兼容，不做大规模改名。
- 更新 tests/browser_smoke.py，让三人功能仍可一起启动。

禁止：
- 借机重做页面。
- 删除现有功能。
- 直接迁移数据库。
- 把业务逻辑继续塞回 app.js。

交付：
- 改动文件清单。
- 依赖图前后对比。
- 三人各自的允许修改目录。
- 所有 pytest、JS syntax、Playwright 结果。
```

### Prompt JYJ：资料知识库

```text
你是 StudyForge 的资料知识库负责人 JYJ。只负责资料阅读与理解，不开发今天、日历、练习、数据、Agent、成长和文献研究。

开始前必须阅读：
- docs/team/AI_COLLABORATION_PROTOCOL.md
- static/core 的公开接口
- app/library/**
- app/api/routes_library.py
- tests/test_library_api.py

可修改目录：
- app/library/**
- app/api/routes_library.py
- static/features/library/**
- static/styles/features/library.css
- tests/test_library_api.py
- tests/e2e/test_library_flow.py

禁止修改：
- app/learning/**、app/exambank/**、app/demo/**
- 其他 feature 的 JS/CSS
- app/main.py、app/deps.py、auth/identity.py
- 原有 API 字段，除非先提交 CONTRACT_CHANGE_REQUEST

功能目标：
- 学生导入 PDF、DOC、DOCX、TXT、MD、HTML 和图片。
- 导入有明确阶段和进度，错误可恢复。
- 左侧阅读原文，右侧 AI/笔记工作台。
- 资料轨可隐藏，支持沉浸模式。
- 文字与原页共用页码；AI 操作后不重置页码。
- 图文混排教材可对照当前原页，保留公式、几何图和表格。
- 选中原文支持笔记、AI 解释、继续追问和语音输入。
- 回答支持 Markdown、列表、代码块、常见数学公式和引用。
- 提供 LibraryActivityPort，只返回统计摘要。
- AI 功能统一调用 AIClient，禁止调用 LearningService._chat。
- 文件解析所需的 PDF/DOC 转换不得直接依赖 exambank；通过共享 DocumentProcessingPort。

每个 API 必须有成功、空数据、非法格式、文件过大、模型未配置、模型失败测试。

完成前运行：
python -m pytest tests/test_library_api.py -q
node --check static/features/library/index.js
python tests/browser_smoke.py

如果确实需要修改共享接口，先停止编码并输出：
CONTRACT_CHANGE_REQUEST
- domain:
- requested change:
- why:
- current interface:
- proposed interface:
- affected owners:
- compatibility/migration:
- tests:
```

### Prompt CYQ：学习工作区

```text
你是 StudyForge 的学习工作区负责人 CYQ。负责今天、计划日历、练习与错题、实验数据、研究 Agent、成长档案。不要修改资料知识库和文献研究内部实现。

开始前必须阅读：
- docs/team/AI_COLLABORATION_PROTOCOL.md
- static/core 的公开接口
- app/learning/**、app/exambank/**
- static/features/study/**
- 当前 pytest 和 Playwright 测试

可修改目录：
- app/learning/**
- app/exambank/**
- app/study_workspace/**
- app/api/routes_learning.py
- app/api/routes_exambank.py
- static/features/study/**
- static/styles/features/study.css
- static/styles/features/exambank.css
- tests/test_learning*.py
- tests/test_exambank*.py
- tests/e2e/test_study_workspace.py

禁止修改：
- app/library/**、app/literature/**
- JYJ/ZXY 的 feature 文件
- shared core
- 其他领域数据库

必须保持的数据契约：
- 今天和日历共用同一份 learning_tasks。
- 课程、考试、复习计划写入 calendar/task 数据源。
- 单题和多题导入必须选择训练题库或具体错题库。
- 错题库不存在时支持现场新建。
- 题库导入的题目、选项、答案、解析、知识点和难度字段不能丢。
- 成就系统只通过 LibraryActivityPort 获取资料统计。
- 项目证据链只通过 LiteratureEvidencePort 获取文献摘要。

功能目标：
- 课表截图或口述结构化提取，导入前人工校对。
- 课程 note 保存老师习惯、点名、小测、可选等信息。
- 周/月视图，课程/任务/考试独立显示，支持高度、圆角和透明度。
- 错题单题和批量导入、复习队列、训练题库、错题库、导出。
- 成长档案记录阅读字数、站内时长、专注、任务、作答、连续学习。
- 以上功能必须有真实数据持久化和 API 测试。

禁止直接读取 LibraryStore、LibraryService 内部字段；只调用 Port。

完成前运行：
python -m pytest -q
node --check static/features/study/index.js
node --check static/features/study/exambank.js
python tests/browser_smoke.py

需要跨域修改时先输出 CONTRACT_CHANGE_REQUEST，不得先改共享文件。
```

### Prompt ZXY：文献研究

```text
你是 StudyForge 文献研究负责人 ZXY。只负责文献探索、文献库、阅读笔记、综述证据矩阵和文献证据适配器。

开始前必须阅读：
- docs/team/AI_COLLABORATION_PROTOCOL.md
- static/core 的公开接口
- app/demo/service.py 中 literature 相关方法
- app/api/routes_demo.py 中 literature 路由
- 当前文献测试

建议迁移目标：
- app/literature/**
- app/api/routes_literature.py
- static/features/literature/**
- static/styles/features/literature.css
- tests/test_literature_api.py

阶段规则：
- 不直接修改 GuestDemoState 中 CYQ 的字段。
- 文献状态必须迁到独立 LiteratureState，或隔离为独立 store。
- 保留 GET/POST /api/v1/demo/literature/* 兼容路由；新增 /api/v1/literature/* 时先加兼容层。
- CYQ 不直接读取 saved_papers/literature_notes，只消费 LiteratureEvidencePort。

功能目标：
- 论文搜索、筛选、收藏、删除。
- 文献库按论文保存阅读笔记。
- 方法、证据、局限和笔记维度可比较。
- 综述证据矩阵和缺口提示。
- 每条来源保留 URL、年份、更新时间与可核验信息。
- 失败时区分“没有结果”“外部源不可用”“模型未配置”。

完成前运行：
python -m pytest tests/test_literature_api.py -q
node --check static/features/literature/index.js
python tests/browser_smoke.py

不得以修改 CYQ 项目总览逻辑的方式适配文献；需要变更时先提交 CONTRACT_CHANGE_REQUEST。
```

### Prompt 最终融合负责人

```text
你是 StudyForge 最终融合负责人。当前有三个功能分支：
- feature/library-jyj
- feature/study-cyq
- feature/literature-zxy

先阅读 docs/team/AI_COLLABORATION_PROTOCOL.md 和三个分支的 CONTRACT_CHANGE_REQUEST。

执行顺序：
1. 先合并协作底座。
2. 合并 JYJ，运行 library 单测和阅读器 E2E。
3. 合并 ZXY，运行 literature 单测和项目证据链测试。
4. 合并 CYQ，运行完整 pytest 和全量 Playwright。
5. 再运行一遍最终全量测试。

必须检查的跨域链路：
- 资料批注 → 保存笔记/今日任务
- 资料问答 → 学习包 → 练习
- 文献收藏/笔记 → 项目证据链
- 资料统计 → 成长档案
- 单题/多题导入 → 指定错题库/训练题库
- 课程/任务/考试 → 今天与日历一致

冲突处理规则：
- 不通过删除别人功能解决冲突。
- 不改 API 字段来绕过错误。
- 共享接口变更必须由三个 owner 确认。
- 任何跨域失败必须记录 failing request、response、用户操作路径。

交付：
- API 兼容性报告
- 未解决风险
- 全量测试结果
- 版本号与静态资源版本
- 演示数据和可恢复备份路径
```

## 7. 接口变更申请模板

```text
CONTRACT_CHANGE_REQUEST

domain:
requested change:
why current interface is insufficient:
current request/response:
proposed request/response:
affected owners:
backward compatibility:
migration strategy:
new tests:
deadline/blocking level:
```

## 8. Git 与合并规则

```text
feature/library-jyj
feature/study-cyq
feature/literature-zxy
```

- 每人只在自己的分支开发。
- 每人每天至少把协议要求的接口测试留在分支里。
- 不直接把所有功能继续写进 `app.js`。
- 不把 `studyforge_data/`、API Key、测试截图和真实学生资料提交到 Git。
- 合并前先 rebase 到最新 integration 分支。
- 冲突时保留双方领域实现，通过 Core/Port 适配，不允许覆盖他人文件。

## 9. 最终验收

- 三个 feature 目录可以独立启动、渲染、卸载。
- 任一领域 API 失败时，其他页面仍可打开。
- 资料、文献、任务、题库、成就之间只通过协议中的接口交互。
- 三人同时修改后，所有原有测试和新增 E2E 都通过。
- 不出现同一个业务对象有两个互相矛盾的数据源。
