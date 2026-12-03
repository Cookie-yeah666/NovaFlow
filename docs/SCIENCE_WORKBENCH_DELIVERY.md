# StudyForge 科学研究工作台第一阶段交付报告

> 2026-11-27 第二阶段可靠性修复完成后，请同时阅读
> [SCIENCE_WORKBENCH_RELIABILITY_REPORT.md](SCIENCE_WORKBENCH_RELIABILITY_REPORT.md)。
> 第一阶段报告中尚未处理的大数据、OCR、容器和平台限制已在该报告重新标记。

交付日期：2026-11-27

## 1. 已完成功能

### 已实现并通过自动化验证

- 项目创建、列表、详情、编辑、显式确认删除。
- 项目级数据集、资料、任务、运行、图表、报告和完整性关联。
- CSV、TSV、XLSX、Parquet 导入。
- Excel 指定工作表导入与切换工作表生成新版本。
- 原始文件只读保存、当前版本与历史版本下载。
- 分页数据预览、列类型与行列表。
- 缺失值、重复行、类型混入、常量列、IQR/Z-score 异常候选、范围、
  相关矩阵、时间异常和单位问题检查。
- 缺失值删除/均值/中位数/指定值填充、去重、IQR/Z-score 标记或删除、
  范围过滤、排序、列选择、列重命名、类型转换、单位转换和 Min-Max 归一化。
- Pint 后端单位校验与转换；量纲不兼容时拒绝计算。
- 规则引擎 + 可选当前账号 AI 模型的实验识别和方法推荐。
- 用户确认的结构化分析方案和参数版本。
- 15 个统一注册的 Python 科学计算方法（第二阶段新增非参数检验和线性规划）。
- SQLite 任务队列、独立 Worker 入口、租约、去重、状态、事件、错误和超时。
- Analysis Run 保存数据版本、方法版本、参数、单位、依赖版本、随机种子、
  时间、状态、结果、日志和解释。
- 相同口径重跑、历史查看、两次运行数值差异对比。
- Plotly 交互图表和 Matplotlib PNG/SVG/PDF。
- 折线、散点、柱状、直方、箱线、饼图、热力、相关、拟合、残差、误差棒、
  标准曲线和多组对比图。
- 误差棒必须明确 SD、SE、标准不确定度或扩展不确定度。
- PDF/DOCX/TXT/Markdown/图片研究资料、资料搜索和图片模型 OCR 尝试。
- 13 项研究完整性清单及依据。
- 完整、质量、计算、拟合、标准曲线和不确定度报告；Markdown/DOCX/PDF。
- 10 个科学 Agent 工具。
- 桌面与移动端科研工作台页面。

### 已实现但验证范围仍有边界

- 20–50 MB 文件可受配置限制执行，但没有承诺百万行或大文件流式交互。
- 图片 OCR 依赖当前账号已测试可用的视觉模型；未配置时保留原件并标记待 OCR。
- 外部 Worker 可独立运行，但本机验证主要覆盖内联 Worker；生产容器编排需在目标平台实施。

### 受部署平台限制或尚未完成

- Qoder Sites 的持久磁盘、常驻 Worker、长任务和 Docker 隔离能力尚未得到可读取的
  平台证据，不能标记为已验证。
- 第一阶段当时线程超时无法强制终止；第二阶段已改为可终止子进程。
- 复杂非线性优化、机器学习模型和完整容器沙箱仍未实现；CSV 已增加分页和分块画像。

## 2. 主要代码文件

- `app/science/store.py`：SQLite 表、迁移备份、权限范围查询、任务与运行存储。
- `app/science/datasets.py`：安全文件解析、工作表、分页预览、文档提取。
- `app/science/quality.py`：数据质量报告和显式预处理。
- `app/science/units.py`：Pint 单位校验、量纲兼容和转换。
- `app/science/methods.py`：MethodSpec 注册表和 15 个计算方法。
- `app/science/figures.py`：Plotly 与 Matplotlib 图表。
- `app/science/worker.py`：内联/独立 Worker、去重领取、超时和失败处理。
- `app/science/service.py`：项目、方案、运行、资料、完整性和报告编排。
- `app/science/reports.py`：Markdown、DOCX、PDF 报告生成。
- `app/api/routes_science.py`：科研 API。
- `app/agent/tools.py`：科学 Agent 工具。
- `static/science.js`、`static/science.css`：九区工作台前端。
- `tests/test_science_methods.py`：方法、单位、绘图和预处理测试。
- `tests/test_science_workbench.py`：完整业务流程、权限和工作表测试。
- `tests/browser_science.py`：真实浏览器验收。
- `docs/SCIENCE_WORKBENCH.md`：架构与部署说明。

## 3. 数据库变化

新增：

- `science_projects`
- `science_assets`
- `science_datasets`
- `science_dataset_versions`
- `science_protocols`
- `science_jobs`
- `science_job_events`
- `science_analysis_runs`
- `science_analysis_artifacts`
- `science_figures`
- `science_completeness_items`
- `science_reports`
- `science_schema_migrations`

首次迁移会创建旧数据库快照：

```text
studyforge_data/backups/learning-before-science-YYYYMMDD-HHMMSS.db
```

本次没有删除、重命名或破坏旧表。

## 4. 新增 API

主要前缀：`/api/v1/science`

- 能力边界：`GET /capabilities`
- 项目：`GET/POST /projects`，`GET/PATCH/DELETE /projects/{id}`
- 数据集：`GET/POST /projects/{id}/datasets`
- 数据详情/编辑/删除：`/projects/{id}/datasets/{dataset_id}`
- 工作表切换：`POST .../sheet`
- 分页预览：`GET .../preview`
- 质量：`GET .../quality`
- 单位：`PUT .../units`
- 预处理：`POST .../preprocess`
- 原始/当前数据下载：`GET .../download`
- 资料：`GET/POST /projects/{id}/assets`，下载、删除、搜索
- AI 方案：`POST /projects/{id}/plan`
- 方案版本：`GET/POST /projects/{id}/protocols`
- 方法注册表：`GET /methods`
- 参数校验：`POST /projects/{id}/validate`
- Analysis Run：`GET/POST /projects/{id}/runs`
- 任务状态：`GET /projects/{id}/jobs/{job_id}`
- 重跑：`POST /projects/{id}/runs/{run_id}/rerun`
- 解释：`POST /projects/{id}/runs/{run_id}/explain`
- 运行对比：`GET /projects/{id}/run-comparison`
- 图表：`GET/POST/DELETE /projects/{id}/figures`
- 图表文件：`GET /projects/{id}/artifacts/{artifact_id}/download`
- 完整性：`GET /projects/{id}/completeness`
- 报告：`GET/POST /projects/{id}/reports` 与下载

## 5. 科学计算方法

1. `descriptive_statistics`
2. `correlation_analysis`
3. `linear_regression`
4. `polynomial_fit`
5. `nonlinear_fit`
6. `interpolation`
7. `uncertainty_analysis`
8. `t_test`
9. `one_way_anova`
10. `normality_test`
11. `standard_curve`
12. `linear_prediction`
13. `uncertainty_propagation`

## 6. 依赖变化

新增：

- NumPy
- Pandas
- SciPy
- Statsmodels
- uncertainties
- Pint
- Matplotlib
- Plotly
- PyArrow

前端本地化 `static/vendor/plotly.min.js`，不依赖运行时 CDN。

## 7. Worker 架构

Web API 只做权限、参数校验和入队。Worker 从 SQLite 原子领取任务，
执行注册方法并写回任务事件与 Analysis Run。

- 开发模式：`STUDYFORGE_SCIENCE_WORKER_MODE=inline`
- 独立模式：`external` + `python -m app.science.worker`
- 去重：数据版本 + 方法 + 参数 + 分析方案
- 超时：默认 90 秒
- 失败：保存错误和日志，用户可重跑
- 租约：防止多 Worker 重复执行

## 8. Agent 工具

已注册 10 个工具，覆盖上下文、数据画像、资料搜索、方案建议、参数校验、
方案保存、注册方法执行、图表、完整性和成果导出。

Agent 执行仍受现有审批和项目权限控制。科学执行工具只接受方法 ID 与结构化参数。

## 9. 文件存储

- 原始数据文件只读保存。
- 每个数据版本独立文件。
- 预处理不覆盖父版本。
- 文件按 owner hash 和 project ID 隔离。
- 图表和报告独立保存。
- 删除项目/数据集/图表/资料时移动到可恢复回收目录。

## 10. 安全机制

- 所有查询带 owner/project 权限过滤。
- 拒绝路径穿越和任意服务器路径。
- 禁止 AI 生成代码后执行。
- 禁止 `eval`/`exec` 用户表达式。
- 禁止科学参数构造 SQL。
- 只有白名单 `MethodSpec` 可执行。
- 文件大小、XLSX 解压大小、工作表数、行列数和任务超时限制。
- 错误写入任务日志并向用户显示。
- Agent 科学写操作和执行操作沿用审批机制。

## 11. 测试结果

自动化后端验证包括：

- 15 个方法注册元数据完整。
- 标准值验证：线性回归、多项式、非线性参数、不确定度、标准曲线、传播。
- 空数据、缺失值、列不存在、非法参数和单位不兼容。
- 全部预处理类型。
- Plotly 与 Matplotlib 全部图表类型。
- 完整 API 业务流程、跨用户越权、原始文件不可变、工作表选择。
- DOCX 报告真实下载。
- Agent 工具注册表。

真实浏览器验证：

- 登录态创建项目。
- 导入 CSV。
- 运行质量、方案、计算、图表、运行、资料和报告页面。
- 线性回归任务完成。
- Plotly 图渲染。
- DOCX 下载。
- 移动端重新加载。

具体最终命令与数量在交付消息中列出。

## 12. 未完成事项

- 目标平台的持久磁盘与常驻 Worker 验证。
- 容器化强制终止的超时隔离。
- 超大文件流式/分块计算。
- 扫描 PDF 的完整 OCR 流水线。
- 高级优化、机器学习、时间序列和复杂统计模型。

## 13. 已知问题

- AI 方案和结果解释依赖用户当前可用模型；无模型时使用明确标注的规则/本地解释。
- 相关性、回归和拟合不能证明因果关系。
- 标准曲线 LOD/LOQ 是基础残差近似，正式方法学验证仍需空白重复和独立验证样。
- 第一阶段内联线程超时问题的第二阶段修复记录见可靠性报告。

## 14. 部署方式

见 `docs/SCIENCE_WORKBENCH.md`。Web 与 Worker 必须共享同一数据目录；
生产环境建议独立 Worker 容器、持久卷、无网络和资源限制。

## 15. 服务器资源需求

- 本地演示最低：2 vCPU、2 GB RAM、5 GB 磁盘。
- 小规模多用户：2–4 vCPU、4–8 GB RAM、独立 Worker、20 GB 以上持久磁盘。
- 20 MB 后的大文件应按实际内存压测，不应只按压缩后文件大小估算。

## 16. 后续优化建议

1. 将 Worker 放入独立容器并强制进程级超时。
2. 为大数据集增加分块读取、临时 Parquet 和受限计算。
3. 增加扫描 PDF 页面渲染 + OCR + 人工校对。
4. 增加多份报告模板和期刊级图表样式模板。
5. 针对真实课程实验模板补充方法参数预设。
6. 增加数据库和原始文件的定期备份/恢复演练。

