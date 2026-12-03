# StudyForge 三人 AI 开发提示词包

> 用途：CYQ、JYJ、ZXY 各自把对应提示词交给自己的 AI 使用。  
> 目标：用户功能与质量不下降；三人基于同一底座独立开发；最终由 CYQ 合并；所有现有功能保留。  
> 前提：必须先完成一次“协作底座改造”。底座未完成时，三个业务分支不得同时开工。

## 一、总体说明

### 1. 要做到什么

最终工作方式是：

```text
统一底座
├── JYJ：资料知识库独立分支
├── ZXY：文献研究独立分支
└── CYQ：学习工作区独立分支
          ↓
       CYQ 集成分支
          ↓
    分阶段合并与全量回归
```

三个人仍然共享同一套产品、页面、数据和部署入口，不做微服务，不复制业务数据，不把现有功能拆碎。

接口协议只约束“跨负责人访问”。各模块内部如何实现，由负责人和其 AI 自行决定。

例如：

```text
正确：CYQ 项目页通过 LiteratureEvidencePort 获取文献证据
错误：CYQ 项目页直接读取 ZXY 的 saved_papers、literature_notes
```

这只是消除直接访问内部字段的风险，不改变项目证据链和文献研究的联动效果。

### 2. 质量基线

三人开始前，当前版本是质量基线。任何重构和新功能都必须保留：

- 今天、计划日历、资料知识库、练习与错题、文献研究、实验数据、研究 Agent、成长档案。
- 匿名使用、无需登录。
- 模型配置、资料导入、阅读批注、课程/任务/考试联动、题库导入、文献笔记、实验数据、Agent 和成长档案。
- 现有 API 行为，除非经过兼容迁移。
- 当前视觉语言和响应式布局。

“质量不下降”采用以下证据判断：

1. 原有 pytest 全部通过。
2. 新增的领域测试全部通过。
3. 全量浏览器 smoke 通过。
4. 跨领域链路逐项通过。
5. 合并每个分支后重新运行上述测试。

只证明“自己模块能打开”不算完成。

### 3. 分工与目录

| 成员 | 负责范围 | 唯一可写目录 |
|---|---|---|
| JYJ | 资料知识库 | `app/library/**`、`routes_library.py`、`features/library/**`、`library.css` |
| CYQ | 今天、日历、练习、数据、Agent、成长 | `app/learning/**`、`app/exambank/**`、对应 routes、`features/study/**`、study CSS |
| ZXY | 文献研究 | `app/literature/**`、`routes_literature.py`、`features/literature/**`、literature CSS |

共享锁定区：

```text
app/main.py
app/deps.py
app/auth/identity.py
static/core/**
static/index.html
static/styles/core.css
docs/team/AI_COLLABORATION_PROTOCOL.md
docs/team/TEAM_AI_PROMPT_PACK.md
```

业务 AI 不得直接修改共享锁定区。确需变更时，先提交：

```text
CONTRACT_CHANGE_REQUEST

domain:
requested change:
why:
current contract:
proposed contract:
affected owners:
backward compatibility:
migration:
tests:
```

### 4. 跨领域稳定接口

#### 用户标识

```python
def owner_id(user: AuthUser) -> str:
    return user.student_id or user.user_id
```

#### AI 服务

```python
class AIClient:
    def chat(owner_id, messages, *, purpose, max_tokens, timeout_seconds): ...
    def vision(owner_id, prompt, image_base64, *, purpose, max_tokens, timeout_seconds): ...
```

各领域使用公开 `AIClient`，不调用其他服务的 `_chat()` 或私有凭据方法。

#### 资料阅读统计

```python
class LibraryActivityPort:
    def summary(owner_id) -> {
        "document_count": int,
        "reading_chars": int,
        "last_read_at": str | None,
    }: ...
```

#### 文献证据

```python
class LiteratureEvidencePort:
    def evidence(owner_id) -> {
        "papers": int,
        "notes": int,
        "items": list[dict],
    }: ...
```

#### 题库导入

```python
class QuestionImportPort:
    def import_items(owner_id, target, library_id, items) -> dict: ...
```

`target` 只允许 `training` 或 `wrong_book`。

#### 前端 Core

```javascript
StudyForge.api(path, options)
StudyForge.toast(message, type)
StudyForge.openOverlay(html, className)
StudyForge.closeOverlay()
StudyForge.renderRichText(markdown)
StudyForge.emit(eventName, payload)
StudyForge.on(eventName, handler)
StudyForge.registerView(viewId, feature)
```

#### 前端事件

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

事件只携带 ID 和最小摘要。各领域需要最新完整数据时，再调用对应公开接口。

### 5. 交付格式

每位成员完成后必须交付：

```text
base_commit:
branch:
changed_files:
new_endpoints:
changed_contracts:
CONTRACT_CHANGE_REQUEST:
migration:
tests:
browser_flow:
known_issues:
```

推荐使用 Git 分支或 unified diff。若只能发送压缩包：

- 只包含本人负责目录和测试。
- 同时提供 `changed_files.txt` 和 `.patch`。
- 不发送整个 `D:\Qoder`。
- 不发送 `studyforge_data`、API Key、截图缓存和临时文件。

---

## 二、Prompt 0：协作底座负责人

先由一人执行此提示词。底座合并并验证后，其他三人才能从同一提交创建功能分支。

```text
你是 StudyForge 的协作底座工程师。此任务只负责解耦，不开发新业务功能，不牺牲现有质量。

开始前完整阅读：
- docs/team/AI_COLLABORATION_PROTOCOL.md
- docs/team/TEAM_AI_PROMPT_PACK.md
- static/app.js、static/styles.css、static/index.html
- app/main.py、app/deps.py
- 三套现有路由和测试

当前问题：
- app.js 同时包含资料、学习工作区、文献三个领域的页面和事件。
- styles.css 同时包含三个领域的样式。
- bindEvents() 是全局共享事件入口。
- DemoService/GuestDemoState 同时保存 CYQ 和 ZXY 的状态。
- 资料库调用 learning._chat，成就系统直接读取 LibraryStore。

目标：
1. 建立 static/core：api、ui、事件总线、日期工具、富文本工具。
2. 建立 static/features/library、study、literature。
3. 每个 feature 提供 register({ render, mount, unmount })。
4. app.js 只保留启动、导航、feature 注册和 Core。
5. 拆分全局 state 为 state.core/library/study/literature。
6. 页面事件由 feature 自己绑定和解绑。
7. 拆分 styles/core.css、features/library.css、features/study.css、features/literature.css。
8. 新用户 ID 工具统一为 student_id or user_id。
9. 定义 AIClient、LibraryActivityPort、LiteratureEvidencePort、QuestionImportPort。
10. 保持原 API URL 和响应字段兼容。

硬性要求：
- 现有功能和视觉不能减少。
- 三个 feature 可在没有另外两个 feature 的情况下完成最小渲染。
- 任一 feature 渲染失败时，其他页面仍可切换。
- 不重做页面，不迁移真实学生数据，不删除测试。
- 不继续把业务逻辑写回 app.js。

验收：
- app.js 只保留启动与注册逻辑。
- 三套 feature 文件独立存在。
- 每个 feature 有独立 render/mount/unmount。
- 现有 pytest 全部通过。
- 现有 Playwright 全量 smoke 通过。
- 输出依赖图前后对比与所有权目录表。

交付：
- 分支与提交号。
- changed_files。
- 新增公共接口。
- 测试命令与完整结果。
- 尚存风险。
```

---

## 三、JYJ 提示词：资料知识库

```text
你是 StudyForge 的资料知识库负责人 JYJ。

你的唯一职责是优化资料导入、教材阅读、原文批注、资料问答和 AI 阅读工作台。今天、日历、练习、题库、实验数据、研究 Agent、成长档案和文献研究不属于你的修改范围。

开始前阅读：
- docs/team/TEAM_AI_PROMPT_PACK.md
- static/core 的公开接口
- app/library/**
- app/api/routes_library.py
- static/features/library/**
- tests/test_library_api.py
- tests/browser_smoke.py 中资料知识库路径

允许修改：
- app/library/**
- app/api/routes_library.py
- static/features/library/**
- static/styles/features/library.css
- tests/test_library_api.py
- tests/e2e/test_library_flow.py

不得修改：
- app/learning/**、app/exambank/**、app/demo/**
- static/features/study/**、static/features/literature/**
- static/core/**、app/main.py、app/deps.py、auth/identity.py
- 其他成员的测试

现有能力必须保留并继续可用：
- PDF、DOC、DOCX、TXT、MD、HTML 和图片导入。
- 导入进度、段落解析、Markdown 标题层次和页面预览。
- 左侧原文、右侧笔记和 AI 解释。
- 文字页与原始页切换。
- 拖选原文、右键 AI 解释、笔记和继续追问。
- AI 操作后保持当前页码和阅读位置。
- 当前资料问答、引用和来源回看。

本轮重点：
1. 阅读器资料轨可隐藏。
2. 支持沉浸阅读，并保持页码、选中文本和滚动上下文。
3. 文字精读模式下可查看当前页原始图片，方便处理公式、几何图和表格。
4. 右侧 AI 工作台只局部更新，不重建整个阅读器。
5. AI 讲解较长时可滚动查看，支持 Markdown、列表、代码块和常见数学公式。
6. 增加可用的语音笔记和语音提问，浏览器不支持时明确降级。
7. 导入进度必须说明当前阶段，不能伪造无法验证的精确进度。
8. 没有模型时，阅读、笔记、原页查看和本地检索仍可用。

接口要求：
- AI 调用只使用公共 AIClient。
- 不调用 learning._chat 或 learning.credentials。
- PDF/DOC/DOCX 转换使用共享 DocumentProcessingPort，不直接导入 exambank 内部模块。
- 通过 LibraryActivityPort 提供 document_count、reading_chars、last_read_at。
- 资料笔记要加入任务时，调用 CYQ 的公开任务接口。

质量要求：
- 每种格式都有成功和错误测试。
- 文件过大、格式错误、模型未配置、模型超时都有可理解提示。
- AI 前后页码不变必须有浏览器测试。
- 当前资料知识库原有功能逐项回归。

完成后交付：
base_commit、branch、changed_files、API 变化、CONTRACT_CHANGE_REQUEST、测试命令和结果、浏览器操作路径、已知问题。
```

---

## 四、CYQ 提示词：学习工作区

```text
你是 StudyForge 的学习工作区负责人 CYQ，同时负责后续集成裁决，但本提示词阶段只开发学习工作区。

负责范围：
- 今天
- 计划日历
- 练习与错题
- 实验数据
- 研究 Agent
- 成长档案

资料知识库和文献研究的内部实现不属于本阶段修改范围。

开始前阅读：
- docs/team/TEAM_AI_PROMPT_PACK.md
- static/core 的公开接口
- app/learning/**、app/exambank/**
- static/features/study/**
- tests/test_learning*.py、tests/test_exambank*.py
- tests/browser_smoke.py 中对应流程

允许修改：
- app/learning/**
- app/exambank/**
- app/api/routes_learning.py
- app/api/routes_exambank.py
- static/features/study/**
- static/styles/features/study.css
- static/styles/features/exambank.css
- tests/test_learning*.py
- tests/test_exambank*.py
- tests/e2e/test_study_workspace.py

现有能力必须全部保留：
- 今日专注和任务完成。
- 课表、课程、考试、复习计划与今日任务联动。
- 课表截图和自然语言提取、导入前校对、课堂提醒。
- 周/月视图、显示内容筛选、高度、圆角和透明度。
- 单题、多题、图片、表格、PDF、DOC、DOCX 题库导入。
- 训练题库、具体错题库、新建错题库、校对、提交、复习和导出。
- 实验数据质量、清洗、图表和版本。
- 研究 Agent 执行轨迹和项目证据链。
- 阅读字数、使用时长、专注、任务、作答和连续学习成就。

跨领域要求：
- 成就系统通过 LibraryActivityPort 读取资料统计。
- 项目证据链通过 LiteratureEvidencePort 读取文献证据。
- 题库目标通过 QuestionImportPort 处理，target 只能为 training 或 wrong_book。
- 课表、今日任务和日历保持同一数据源。
- 不直接读取 LibraryStore、LiteratureState 或 ZXY 的内部字段。

本轮重点：
1. 课表截图/口述提取后必须可编辑，课堂提醒与作业字段不丢失。
2. 错题单题导入与多题导入都先选目标，再允许提交。
3. 忘记创建错题库时可直接新建。
4. 任何 AI 提取结果都必须人工校对后提交。
5. 成就数据必须来自真实事件，不使用随机徽章。
6. 视觉和交互保持清楚，所有任务、题库、成就数据都有真实持久化。

质量要求：
- 所有时间字段使用 HH:MM，日期使用 YYYY-MM-DD。
- 课程 note、assignment、teacher、location 不能互相混淆。
- 重复导入不能产生无法解释的重复数据。
- 单题和多题导入都必须有 API 测试。
- 活动心跳、成就统计和时区边界必须有测试。
- 课表导入后今天页和日历同时可见。

完成后交付：
base_commit、branch、changed_files、API 变化、CONTRACT_CHANGE_REQUEST、测试命令和结果、演示操作路径、已知问题。
```

---

## 五、ZXY 提示词：文献研究

```text
你是 StudyForge 的文献研究负责人 ZXY。

唯一负责范围：论文探索、收藏、文献库、阅读笔记、综述证据矩阵、文献来源可信度和 LiteratureEvidencePort。

开始前阅读：
- docs/team/TEAM_AI_PROMPT_PACK.md
- static/core 的公开接口
- app/demo/service.py 中 literature 相关代码
- app/api/routes_demo.py 中 literature 路由
- static/features/literature/**
- 当前文献和研究项目相关测试

目标迁移目录：
- app/literature/**
- app/api/routes_literature.py
- static/features/literature/**
- static/styles/features/literature.css
- tests/test_literature_api.py
- tests/e2e/test_literature_flow.py

阶段迁移要求：
1. 把 literature 路由从 routes_demo 迁出。
2. 把文献状态从 GuestDemoState 迁出为独立 LiteratureState 或独立 store。
3. 保留 /api/v1/demo/literature/* 兼容路由。
4. 新增 /api/v1/literature/* 作为正式接口。
5. CYQ 只通过 LiteratureEvidencePort 获取项目证据。

不得修改：
- CYQ 的今天、日历、练习、题库、数据、Agent、成长内部实现
- JYJ 的资料知识库
- static/core
- 共享锁定文件

现有功能必须保留：
- 文献搜索、筛选和结果展示。
- 收藏、取消收藏和文献库。
- 论文详情、来源 URL、方法、证据和局限。
- 阅读笔记按论文保存。
- 综述证据表和研究缺口。
- 项目页能看到收藏论文、文献笔记和更新时间。

本轮重点：
1. 修复搜索、收藏、笔记和证据表的状态不一致。
2. 对没有结果、外部源失败、模型未配置分别给出明确提示。
3. 所有论文来源保留 URL、年份、发布时间或核验状态。
4. 笔记不得伪造论文内容；没有来源时明确提示。
5. 证据矩阵必须能回到具体论文来源。
6. 设计 LiteratureEvidencePort，只返回 CYQ 所需的只读摘要。

质量要求：
- 搜索、收藏、笔记、综述表单都有 API 测试。
- 至少一篇论文的收藏→笔记→项目证据链必须有端到端测试。
- 兼容旧 /demo/literature 路径。
- 迁移后刷新页面仍能读取已有匿名体验状态；如无法自动迁移，要提供兼容读取并记录风险。

完成后交付：
base_commit、branch、changed_files、旧/新 API 对照、CONTRACT_CHANGE_REQUEST、测试结果、浏览器操作路径、已知问题。
```

---

## 六、CYQ 最终融合提示词

这个提示词在你接收 JYJ/ZXY 的补丁后使用。

```text
你是 StudyForge 最终融合负责人。目标是把协作底座、JYJ 资料知识库、ZXY 文献研究和 CYQ 学习工作区合成一个无功能缺失的版本。

开始前：
1. 确认三个分支都基于同一个底座提交。
2. 阅读三份交付说明和所有 CONTRACT_CHANGE_REQUEST。
3. 先运行底座分支的全量测试，确认基线通过。
4. 为本轮创建 integration/team-merge 分支。

合并顺序：
1. 合并协作底座。
2. 合并 JYJ，运行资料库领域测试和浏览器流程。
3. 合并 ZXY，运行文献领域测试、项目证据链和兼容路由测试。
4. 合并 CYQ 学习工作区，运行学习工作区领域测试。
5. 运行全量 pytest。
6. 运行全量 Playwright smoke。
7. 再次运行全量 pytest，确保测试顺序无副作用。

不允许：
- 为了消除冲突而删除任何一方功能。
- 用整个旧文件覆盖新文件。
- 把 API 字段改回旧值来绕过错误。
- 把 `studyforge_data`、密钥、截图缓存、备份目录提交进 Git。

跨领域验收必须覆盖：
- 资料导入 → 阅读 → 选中原文 → 笔记/AI 问答。
- 资料问答 → 学习包 → 练习。
- 资料批注 → 今日任务。
- 文献收藏/笔记 → 项目证据链。
- 阅读统计 → 成长档案。
- 课表截图/口述 → 校对 → 课程 → 今天/日历。
- 单题/多题 → 选择目标 → 指定错题库/训练题库 → 复习。
- 实验数据清洗 → 数据版本 → Agent/项目证据。

冲突处理：
- 同一文件冲突时，按领域保留双方逻辑，再通过 Core 接口适配。
- 共享接口有冲突时，采用兼容扩展，不直接破坏旧字段。
- 任一跨域流程失败，记录请求、响应和用户操作路径，不得只写“已知问题”后跳过。

输出：
- base_commit 和 branch
- 合并后的提交号
- 所有 API 变化
- 未解决风险
- pytest、JS syntax、Playwright 完整结果
- 可恢复数据备份路径
- 最终演示检查表
```

---

## 七、给三人的统一启动口径

发给三个人时，可以直接附上这段话：

```text
我们不是各做一个独立产品，而是三个人在同一个 StudyForge 底座上开发不同领域。

共同目标：
- 用户功能和质量不下降。
- 所有现有功能保留。
- 三人只改自己负责的目录。
- 跨领域只通过公开接口。
- 每人交付可追溯的 Git 分支或补丁，而不是来源不明的整文件。
- 合并由 CYQ 负责，每合并一个部分立即跑完整回归。

共享数据仍然只有一份。接口协议是为了防止内部字段被其他人随意依赖，不是拆散功能，也不是增加微服务。
```
