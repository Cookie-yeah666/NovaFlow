# 实验生态交付报告

日期：2026-12-01（2026-12-02 交互与生态增补）

## 1. 本轮目标

把科学研究工作台从“先选项目、再理解内部工具”改为“先找实验、再看原理、再进入数据分析与报告”的实验优先工作流。原有真实数据、版本、注册方法、Analysis Run 和报告能力保留，实验目录成为新的入口。

## 2. 已完成

### 2.1 实验库与软搜索

- 一级导航分为“实验库 / 模板中心”。
- 搜索支持标题、别名、关键词、分类和近似拼写。
- “普朗克”“普朗克常数”“测量普朗克常量”“普朗咳常数”均可定位到“普朗克常数测量”。
- 搜索结果会展示命中原因，不把模糊匹配伪装成精确同名。
- 新增受校验 JSON 实验包导入；用户导入进入私人目录，系统内置实验保持只读。
- 桌面端一级导航现为“实验库 / 模板中心”；“我的实验”只保留项目链路，暂不作为主入口展示。
- 实验详情采用顶部小节导航、左侧独立滚动阅读区和右侧固定 AI/教材栏，返回按钮固定在最右。
- 点击“让 AI 分析这个实验”会把实验编号、摘要、公式和数据要求写入 AI 输入框，随后进入统一 AI 对话。

### 2.2 普朗克常数实验

- 分层展示光电效应原理、停止电压关系和斜率求 \(h/e\) 的步骤。
- 明确展示 \(K=\Delta U_0/\Delta F\) 与 \(h=eK\) 的计算关系。
- 实验图不再由页面手绘：新增 `scripts/generate_science_experiment_figures.py`，使用 Matplotlib 生成装置图、截止电压—频率拟合图和残差图，同时输出 SVG、300 DPI PNG、CSV 源数据与拟合摘要。
- 截止电压图包含重复测量均值、样本标准差误差棒、线性拟合、图示不确定带、ΔU/Δf 辅助线和残差面板。
- 页面同时展示同一 CSV 的绘图数据表，明确标注为示意数据，不冒充用户真实测量。
- 公式由 KaTeX 渲染。
- 提供 5 个短回答讨论题，聚焦截止电压、光强、逸出功、仪器偏移和误差控制。
- 提供数据要求、安全提示、教材导入和实验语境 AI 入口。
- 实验详情改为顶部内容导航、左侧独立滚动阅读区和右侧固定 AI/教材栏；数据要求移动到问题讨论之后。
- “创建实验项目/开始实验”入口替换为 AI 实验分析入口，自动把实验编号、摘要、公式和数据要求带入 AI 输入框。

### 2.3 教材导入

- 支持 PDF、DOC、DOCX、TXT 和 Markdown。
- 使用现有安全文档解析器提取原文与页/段落定位。
- 按实验标题、别名、关键词、公式和上下文做确定性候选排序。
- AI 只压缩已定位原文，并返回来源定位；没有模型时使用可追溯的抽取式摘要。
- 原始教材只读保存。

### 2.4 模板中心

- 模板中心分为“公开模板库”“我的常用模板”和仅管理员可见的“审核队列”。
- 成员上传模板后先进入自己的常用模板，可主动提交公开审核。
- 公开模板库只展示审核通过的模板；管理员可查看状态统计和跨端审核队列。
- 模板保存在当前账号的本地 StudyForge 数据目录。
- 支持上传、识别、重新识别、选择、提交审核、下载原始模板和删除。
- DOCX 识别占位符、标题、表格单元格和内容控件。
- PDF 识别 AcroForm 字段；无表单 PDF 明确标记为 `draft_only`。
- 旧版 DOC 尝试本机转换，保真级别标记为 `converted_docx`。

### 2.5 公审与实验生态

- 私人实验包可提交公开审核，内容更新会重新进入审核。
- 管理员可查看待审实验包和模板、按状态统计并填写通过或退回原因。
- AI 预审只给风险清单，公开决定始终由管理员确认。
- 实验包 JSON 规范和可直接下载的示例文件放在静态资源中。
- 实验包与模板都采用“私人/待审/通过/退回”状态；内容修改后公开版本会重新进入审核。

### 2.6 报告生成

- 支持自由报告和固定模板两种模式。
- 用户可设置最大 token、目标字符数和生成章节。
- 使用当前全局文本模型配置；失败时回退到确定性报告草稿。
- 数值只来自已确认的注册式 Analysis Run，AI 不写入虚构结果。

### 2.7 AI 阶段进度

生成阶段固定为：

```text
extracting → locating → planning → generating → mapping → validating
```

界面显示阶段轨道、百分比、已用/最大 token 和固定高度可滚动日志，并支持取消。取消必须在下一模型调用前生效，已经完成的阶段保留。

## 3. 模板保真契约

| 模板类型 | 处理方式 | 保真级别 |
| --- | --- | --- |
| DOCX 占位符/内容控件 | 复制原 DOCX，原位替换，保留样式、表格、图片、页眉页脚和页面设置 | `exact_docx` |
| AcroForm PDF | 写入原字段，保留页面几何 | `exact_pdf_form` |
| 普通 PDF | 识别标题和文字区，生成独立草稿 | `draft_only` |
| 旧版 DOC | 先转换为 DOCX，再原位填充 | `converted_docx` |

“格式不变”指原模板结构、样式和非填写内容不被覆盖。内容长度变化导致的局部换行或续页属于正常文档流，不承诺任意内容长度下逐像素不变。

## 4. 数据库变化

- `science_experiments`：实验目录、原理、公式、图示、讨论与分类。
- `science_experiment_packs`：私人实验包导入审计。
- `science_textbook_excerpts`：教材候选片段、来源定位与匹配分。
- `science_report_templates`：本地模板元数据、识别结果与保真级别。
- `science_report_templates` 同时保存公开状态、审核人、审核说明、AI 预审和下载量。
- `science_generation_jobs`：生成模式、token 预算、阶段、状态和输出。
- `science_generation_events`：可滚动 AI 阶段日志。

所有表都通过 `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS` 幂等创建。

## 5. API

- `GET /api/v1/science/catalog`
- `GET /api/v1/science/catalog/{slug}`
- `POST /api/v1/science/catalog/import`
- `POST /api/v1/science/catalog/{slug}/submit`
- `GET /api/v1/science/catalog/moderation/pending`
- `GET /api/v1/science/catalog/moderation/stats`
- `POST /api/v1/science/catalog/{experiment_id}/review`
- `POST /api/v1/science/textbooks`
- `POST /api/v1/science/textbooks/{asset_id}/excerpts`
- `POST /api/v1/science/textbooks/{asset_id}/summary`
- `GET|POST /api/v1/science/templates`
- `GET /api/v1/science/templates/public`
- `POST /api/v1/science/templates/{id}/submit`
- `GET /api/v1/science/templates/moderation/pending`
- `GET /api/v1/science/templates/moderation/stats`
- `POST /api/v1/science/templates/{id}/ai-review`
- `POST /api/v1/science/templates/{id}/review`
- `GET /api/v1/science/templates/public/{id}/download`
- `POST /api/v1/science/templates/{id}/recognize`
- `GET /api/v1/science/templates/{id}/download`
- `DELETE /api/v1/science/templates/{id}`
- `POST /api/v1/science/generations`
- `GET /api/v1/science/generations/{id}`
- `GET /api/v1/science/generations/{id}/events`
- `POST /api/v1/science/generations/{id}/cancel`
- `GET /api/v1/science/generations/{id}/download`

## 6. 清理

- 删除旧 `renderData()` 实验页及其内嵌图表、拟合、不确定度和报告渲染代码。
- 删除对应旧实验页 CSS。
- 保留现有科研项目、数据管理、质量检查、方法计算、图表、Analysis Run、研究资料和报告后端。
- 旧项目链现在从“我的实验”进入，不再是科研工作台首页。

## 7. 验证

- 实验目录专项测试：4 项。
- 教材导入专项测试：3 项。
- 模板识别专项测试：4 项。
- 生成专项测试：5 项（含 DOCX 样式保留和 AcroForm PDF 字段回写）。
- 模板与实验包审核专项测试：4 项。
- 出版级实验图生成测试：1 项，验证脚本可重跑、SVG/PNG 文件存在、CSV 6 行、拟合摘要有效。
- 科研数据/方法回归：67 项通过。
- 实验生态 Playwright：软搜索、实验详情、SVG、教材摘要、模板识别、阶段生成、移动端通过。
- 原科研浏览器工作流：数据、质量、方案、计算、图表、运行、资料、报告、回收站通过。
- 当前整站浏览器验收（`browser_overhaul_20261130.py`）使用隔离数据目录通过。
- JavaScript 语法检查：`app.js`、`science.js` 通过。
- 全量后端：`576 passed, 1 skipped`；跳过项是 Windows 当前环境不支持创建符号链接。
- 当前整站浏览器流程：通过。

## 8. 已知限制

- 普通 PDF 和旧 DOC 不能承诺逐像素原位回填。
- 扫描版 PDF 依赖可用 OCR；无文字层时需先校对 OCR。
- AI 生成真实耗时取决于用户配置的模型；无模型时进度会快速完成。
- 私人实验包目前没有公共审核/市场发布流程，首轮只进入用户自己的目录。
