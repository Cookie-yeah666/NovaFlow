# StudyForge 科学研究工作台

> 第二阶段可靠性修复、已完成项、压力测试和环境限制见
> [SCIENCE_WORKBENCH_RELIABILITY_REPORT.md](SCIENCE_WORKBENCH_RELIABILITY_REPORT.md)。

## 定位

科学研究工作台当前采用实验优先结构：

```text
实验库（软搜索、原理、图示、讨论、教材）
我的实验（原有项目式数据处理闭环）
模板中心（本地模板、识别、保真填充）
```

项目内部继续使用：

```text
科研项目
→ 只读原始文件与版本化数据集
→ 质量检查与显式预处理
→ AI/规则候选方案
→ 用户确认参数
→ 注册式 Python 计算
→ Analysis Run
→ Plotly / Matplotlib 图表
→ 完整性与报告导出
```

系统边界固定为：

- AI 负责实验识别、方法建议和文字解释。
- 规则引擎检查列、样本量、参数和单位。
- Python 计算库只执行经过注册的 `MethodSpec`。
- 用户确认关键实验条件、单位、分布和相关性假设。
- Analysis Run 保存数据版本、方法版本、参数、依赖版本、结果、日志与关联图表。

## 启动

```powershell
cd D:\Qoder\studyforge
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100
```

内联 Worker 适合本地开发：

```env
STUDYFORGE_SCIENCE_WORKER_MODE=inline
```

独立 Worker：

```powershell
$env:STUDYFORGE_SCIENCE_WORKER_MODE = "external"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8100
python -m app.science.worker
```

也可运行 `START_SCIENCE_WORKER.bat`。Web 服务和 Worker 必须连接同一个
`STUDYFORGE_DATA_DIR`，并挂载同一持久磁盘。

## 数据库

科学模块复用 `learning.db`，新增以下表：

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

首次创建这些表前，如果旧 `learning.db` 已存在，会自动复制到
`studyforge_data/backups/learning-before-science-<timestamp>.db`。
本次迁移为加法迁移，不删除或重命名旧表。

在线备份数据库和科学文件：

```powershell
python -m app.science.backup D:\backups\studyforge-science-20261127
```

目标目录必须不存在或为空。备份使用 SQLite 在线 backup API，并复制
`science/` 文件树及 `manifest.json`。

验证和恢复到空目录：

```powershell
python -m app.science.backup --verify D:\backups\studyforge-science-20261127
python -m app.science.backup D:\backups\studyforge-science-20261127 --restore-to D:\restore-test
```

启用每日自动备份：

```env
STUDYFORGE_SCIENCE_AUTO_BACKUP_ENABLED=true
STUDYFORGE_SCIENCE_BACKUP_INTERVAL_HOURS=24
STUDYFORGE_SCIENCE_BACKUP_RETENTION=7
```

项目删除和数据集删除先把文件移动到账号隔离的 `science/<owner-hash>/trash/`
回收目录，再从数据库删除记录。该操作显式要求 `confirm=true`。

## 文件布局

```text
studyforge_data/
  learning.db
  science/
    <owner-hash>/
      projects/<project-id>/datasets/...
      projects/<project-id>/assets/...
      projects/<project-id>/figures/...
      reports/...
      trash/...
```

路径由后端生成，不接受用户传入服务器路径。原始数据文件只读保存；
工作表导入和预处理会产生新的数据版本，不覆盖原始文件。

## 科学方法

统一注册表位于 `app/science/methods.py`，当前包含：

1. 描述统计与分布摘要
2. Pearson / Spearman 相关与显著性
3. 一元/多元线性回归
4. 多项式拟合
5. 指数/对数/幂函数拟合
6. 线性/多项式/样条插值
7. A/B 类合成不确定度
8. 单样本/独立/配对 t 检验
9. 单因素方差分析
10. Shapiro-Wilk 正态性检验
11. 化学标准曲线、浓度反算与基础 LOD/LOQ
12. 线性目标函数与约束检查
13. 协方差矩阵不确定度传播
14. 非参数组间/配对检验
15. 基础线性规划（HiGHS）

每个方法声明唯一 ID、版本、参数 Schema、公式、变量解释、依赖、输出、
单位规则、限制和测试用例。API 路由、前端和 Agent 都不能直接执行任意代码。

## 实验目录与模板

- 实验目录支持标题、别名、关键词、分类和近似拼写搜索。
- 新增实验包使用受校验 JSON，不允许脚本或交互式 HTML。
- 内置普朗克常数实验包含原理、公式、SVG 图示、短讨论和数据要求。
- 教材导入复用 PDF/DOCX/DOC/TXT/Markdown 解析，AI 只压缩带来源定位的候选片段。
- 模板中心支持 DOCX、AcroForm PDF 和旧版 DOC；普通 PDF 只生成独立草稿。
- 报告生成支持自由/模板模式、用户 token 预算和分阶段可滚动进度。

完整交付与保真契约见
[SCIENCE_EXPERIMENT_ECOSYSTEM_DELIVERY.md](SCIENCE_EXPERIMENT_ECOSYSTEM_DELIVERY.md)。

## Worker 与任务

- SQLite `science_jobs` 是任务队列。
- Worker 原子领取 `queued` 任务并写入租约。
- 任务去重键由数据版本、方法、参数和分析方案计算。
- 超时会将任务和 Analysis Run 标记为失败。
- 租约过期任务会恢复为失败状态，可复用原参数重跑。
- 独立 Worker 入口为 `python -m app.science.worker`。

当前 Worker 把注册方法放入独立子进程，父进程通过心跳续租，并在超时或用户取消时
终止进程树。Windows 使用 Job Object 限制进程 CPU 时间和内存，POSIX 使用 RLIMIT
与父进程死亡信号。当前未自动启用 Docker，生产环境仍建议增加无网络、只读基础镜像、
独立临时目录的容器。

本地 OCR 使用 Tesseract。当前开发机未安装 Tesseract，因此 OCR 接口会明确返回
不可用；不会默认把 PDF 发送到付费视觉模型。只有用户显式允许时，图片才可发送到
当前账号配置的外部视觉模型。

## 数据限制

默认值可通过 `STUDYFORGE_` 环境变量调整：

| 配置 | 默认值 |
|---|---:|
| 单文件上传 | 50 MB |
| Excel 解压后 | 200 MB |
| 最大行数 | 200,000 |
| 最大列数 | 200 |
| 最大工作表数 | 20 |
| 任务超时 | 90 秒 |
| 预览每页 | 50 行 |

20 MB 内以完整交互为目标。20–50 MB 数据仍受行列数、服务器内存和计算时长
限制；当前版本不会承诺百万行流畅交互。

## AI 与 Agent

Agent 已注册：

- `science_get_project_context`
- `science_profile_dataset`
- `science_search_research_documents`
- `science_propose_analysis_plan`
- `science_validate_method_parameters`
- `science_create_protocol`
- `science_run_registered_method`
- `science_generate_figure`
- `science_check_research_completeness`
- `science_export_artifacts`

工具调用使用当前登录用户作为 owner，不能跨项目读取。AI 推荐的参数仍需规则
校验；执行工具只能提交注册方法 ID，不接受代码、表达式或服务器文件路径。

## 部署边界

本机已验证：

- FastAPI 路由与 Cookie Session。
- SQLite 持久化。
- 文件上传和下载。
- 独立 Worker 命令入口。
- 后台任务轮询。
- SSE 不用于科学任务，任务状态通过轮询获取。
- Matplotlib 与 Plotly 图表。

仍待目标平台验证：

- Qoder Sites 是否提供 Web 与 Worker 共享的持久磁盘。
- Qoder Sites 是否允许常驻后台 Worker 和足够长的任务。
- Qoder Sites 的内存、磁盘、CPU 与 Docker/进程隔离能力。

在平台能力未确认前，不应宣称 Qoder Sites 已满足后台 Worker 和持久文件要求。

## 资源建议

最低本地演示：

- 2 vCPU
- 2 GB RAM
- 5 GB 持久磁盘

面向多用户小规模部署：

- 2–4 vCPU
- 4–8 GB RAM
- 独立 Web 与 Worker 进程
- 20 GB 以上持久磁盘
- 定期备份 `learning.db` 与 `science/` 原始文件

