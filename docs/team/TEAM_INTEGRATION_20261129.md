# StudyForge 三人成果融合报告

> 融合主体：CYQ 当前 Web/Desktop 工作台  
> 融合日期：2026-11-29  
> 共同底座：`d65c2c39d5b8a5b78cbad7bd9e29a17ef1915879`

## 1. 融合原则

- 以 `D:\Qoder\studyforge` 为唯一产品主体，不用任何成员的旧完整工程覆盖当前版本。
- 每人负责的领域源码按模块移植；共享入口按当前版本做兼容适配。
- 保留 CYQ 已有今天、计划日历、练习与错题、AI 对话、实验数据、成长档案、Desktop 与 Coding Agent。
- 不导入任何成员的运行数据库、API Key、DPAPI 配置、Edge 缓存、上传论文或测试截图。
- 正式数据目录 `studyforge_data/` 保持干净；自动化测试全部使用临时 `STUDYFORGE_DATA_DIR`。

## 2. 已融合功能

### JYJ：资料知识库

- PDF、DOC、DOCX、TXT、MD、HTML 和图片导入。
- 导入阶段、失败信息、页面原图与文档目录。
- 左侧原文、右侧笔记/AI 工作台。
- 文字精读与整页原图切换，AI 操作后保持当前页。
- 文档内图片和公式按原位置显示，支持行内图片。
- 划选原文后高亮、加粗、保存笔记、AI 解释和语音输入。
- 沉浸阅读、资料轨折叠、阅读进度与资料活动统计。
- 教材优先问答、引用来源抽屉、外部补充提示。
- 删除资料、删除笔记、撤销新增标注、级联清理磁盘资产。
- 长文档检索、标题条目展开、无模型时的教材原文降级回答。

### ZXY：文献研究

- 本地论文导入、去重、正文与章节提取、全文检索。
- PDF 原始文件、分页渲染、Range 分段读取和 Viewer。
- 双栏、三栏、长行、跨栏标题、表格、公式与图片的版面结构。
- 结构化阅读与原页阅读、连续阅读、阅读位置恢复。
- PDF 标记、荧光笔、批注坐标、JSON 和带批注 PDF 导出。
- 扫描页 OCR、低置信度提示、整页重识别和局部区域重识别。
- 翻译任务去重、轮询、恢复、重试、取消、缓存与完整译文。
- 文章概览、研究方法、论述概览、未来方向、论文推荐五项 AI 分析。
- 收藏、笔记、证据矩阵、筛选、集合、CSL JSON、BibTeX/RIS。
- OpenAlex/Crossref 外部检索、引用网络与本地回退。
- DeepSeek 默认模型、供应商目录、模型发现、文本/视觉/OCR 连接测试。
- API Key 通过 DPAPI 保存，前端只读取掩码和配置状态。

### CYQ：既有学习工作区

- 今天、计划日历、课程/任务/考试/校历的手动与智能录入。
- 单题/多题导入、错题本、训练题库、复习队列、作答记录。
- AI 普通对话与历史、项目式 Coding Agent、真实终端与工作区权限。
- 实验数据工作台、研究 Agent、成长档案与成就。
- Web/Desktop 双运行模式、账户、持久化偏好和工作台顺序。

## 3. 共享入口适配

- `app/main.py` 新增正式文献路由和模型设置路由。
- `/api/v1/health` 返回资料库、文献、翻译和模型服务能力标记。
- `static/index.html` 加载 `static/features/literature/index.js` 和文献样式。
- `static/app.js` 暴露最小 `StudyForge` Core：API、Toast、Overlay、事件总线、`registerView`。
- 文献导航优先挂载 ZXY 独立 feature；脚本不可用时才保留旧渲染兜底。
- 资料知识库继续使用 CYQ 的 `app.js` 阅读器壳，但后端切换到 JYJ 权威实现。
- 主模型中心新增“文献模型与 OCR”入口，调用 ZXY 的独立模型服务页面。
- 成长作品集日期筛选修正为按本地日期比较，避免 UTC 与上海日期跨天。

## 4. 数据与接口边界

正式数据仍为单一用户目录，但各领域使用独立 SQLite：

| 领域 | 数据文件 |
|---|---|
| 学习、任务、题库、实验、成长 | `learning.db` / `exams.db` |
| 资料知识库 | `library.db` + `library/` |
| 文献研究 | `literature.db` + 文献原文件/页面资产 |
| Coding Agent | `agent.db` + 隔离工作区 |
| 用户与偏好 | `auth.db` |

所有请求继续使用 `student_id or user_id` 作为所有者标识。旧接口保留兼容；正式新 UI 使用 `/api/v1/literature/*` 和 `/api/v1/settings/models/*`。

## 5. 验证结果

| 验证项 | 结果 |
|---|---|
| 全量 Python 测试 | `360 passed` |
| JYJ 资料库专项 | `48 passed` |
| ZXY 文献主测试 | `78 passed` |
| 文献 E2E API 流程 | passed |
| JS 语法 | `app.js`、文献 feature 均通过 |
| CSS 括号完整性 | open = close |
| 浏览器：资料示例导入 → 阅读器 | passed |
| 浏览器：本地 Markdown 论文导入 → 阅读 | passed |
| 浏览器：五项 AI 分析标签 | 5 tabs present |
| 新用户文献库 | 0 收藏、0 笔记 |
| 浏览器控制台错误 | 0 |
| 浏览器 4xx/5xx 请求 | 0 |

浏览器验收使用临时数据目录，截图只写入 Git 忽略的 `artifacts/`。

## 6. 当前外部限制

- 真实 DeepSeek 调用需要用户填写自己的 API Key；没有 Key 时功能明确提示未配置，不伪造 AI 结果。
- `.doc` 转换仍依赖本机 Word/WPS/LibreOffice。
- 扫描 PDF 的 OCR 是否可用取决于本机 OCR 引擎；没有引擎时保留原页并要求人工核对。
- 旧 `/api/v1/demo/literature/*` 为兼容接口，正式文献页已全部迁移到 `/api/v1/literature/*`。

## 7. 启动

```powershell
cd D:\Qoder\studyforge
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100
```

浏览器打开 `http://127.0.0.1:8100`。初始学生账号为 `2527405091 / 740591`。
