# StudyForge 实习招聘模块：开源项目拆解与接入调研

日期：2026-12-01  
调研范围：用户提供的 17 个 GitHub 仓库、公开 ATS 接口文档、隔离前端预览  
结论性质：选型建议，不包含正式业务代码接入

## 1. 先说结论

不建议整体引入任何一个候选项目。最稳妥、维护成本最低的组合是：

| 层 | 建议 | 原因 |
|---|---|---|
| 官方 ATS 采集 | 在 StudyForge 内实现独立 Python Adapter，能力与字段参考 `ats-scrapers` | 与 FastAPI/httpx/Pydantic 兼容，可按来源裁剪 |
| SQLite 生命周期 | 借鉴 `job-boards` 的 `(ats, id)`、`first_seen`、`last_seen`、`closed_at`、ETag | 单机即可运行，不引入 Redis 或消息队列 |
| 去重 | 借鉴 `openings-job-search` 的证据组合法 | 不仅靠标题，综合申请链接、requisition、地点、正文相似度 |
| 国内企业采集 | 从 `career-agent` 中逐个迁移可验证的企业 crawler | 国内覆盖最集中，但必须逐家核验公开性、稳定性和条款 |
| 前端 | 以方案 C 的 StudyForge 原生组件为底座，吸收方案 A 的信息密度和方案 B 的 AI 入口 | 不引入 React/Vue，上线成本最低 |
| AI | 硬条件先用 SQLite/SQL 筛选，再让现有模型解析需求、排序和生成带岗位证据的理由 | 防止 AI 编造岗位、薪资和 URL |

不推荐整体引入 `freehire`、`StillOpen` 或 `Jobot`。它们能提供优秀的产品和架构参考，但会为单一实习模块引入大得多的运行时和运维面。

## 2. 调研与验证方法

本轮做了以下检查：

1. 查询 17 个仓库的默认分支、语言、大小、最近提交、Star、归档状态和 License；
2. 浅克隆源码并读取目录树，不只看 README；
3. 抽查采集器、数据模型、去重、生命周期、调度、前端、测试和依赖文件；
4. 统计截图或演示图只采用仓库 README 自带、可追溯到原仓库的素材；
5. 对常见官方 ATS 文档和示例端点做可达性检查；
6. 在隔离目录中制作三套 HTML/CSS/JavaScript 前端预览，并用本机无头 Edge 检查桌面、移动端渲染和交互状态。

本文的“验证状态”分三种：

- **源码检查**：已读取目录和关键源码；
- **端点探测**：本次对公开文档或示例接口发过请求并检查 HTTP 状态；
- **未运行**：只做源码/文档核验，没有安装和启动项目。

未把 README 中的“支持”视作运行成功。未启动正式招聘采集，未写入 StudyForge 数据库。

## 3. 招聘模块需要拆成的 8 个部分

| 部分 | 必做能力 | 与 StudyForge 的边界 |
|---|---|---|
| 前端 | 大类、搜索、筛选、岗位详情、收藏、AI 找岗、来源状态 | 原生 HTML/CSS/JavaScript，不引入 SPA 框架 |
| 采集 | 官方 API、公开页面、企业站点、RSS/JSON | 每个来源独立 Adapter |
| 标准化 | 公司、标题、技能、地点、薪资、周期、届别、URL | 保存原始值，派生值允许为空 |
| 去重与生命周期 | 来源内 upsert、跨源候选、关闭、重新开放 | 规范岗位和来源链接分表 |
| API | 列表、详情、筛选、收藏、AI 搜索、来源健康 | FastAPI 和现有鉴权 |
| 调度 | 定时、重试、暂停、熔断、日志、最后成功时间 | Python 单体 + SQLite，不默认引入 Redis |
| AI | 需求解析、硬筛选、语义排序、证据化理由 | 先程序筛选，再模型解释 |
| 部署 | Windows 桌面、Linux 云服务器、无浏览器模式 | Qoder Sites 只放静态官网 |

## 4. 逐个候选项目拆解

### 4.1 `Bynlk/JobHunter`

- 仓库：[Bynlk/JobHunter](https://github.com/Bynlk/JobHunter)
- 元数据：Python，MIT，最近提交 `2026-05-07`，约 377 KB
- 结构：Flask + Vue CDN/Bootstrap + SQLite + Playwright；包含实习僧、国家大学生就业服务平台、198 家企业页面和 12 个企业 API 配置。
- 源码事实：`crawler/base_crawler.py` 明确启用 `playwright-stealth` 和反自动化参数；`crawler/api_crawler.py` 内置多个企业内部 JSON 端点；`models.py` 的薪资筛选依赖 SQL 字符串解析，字段统一程度低。
- README 也明确承认“大厂官网爬虫目前基本抓不到数据”，并建议优先 API。
- 判断：
  - **C 类**：企业 API 清单、筛选字段、页面结构可参考；
  - **D 类**：反检测浏览器与通用官网爬虫不建议进入生产；
  - 没有发现测试目录，不能把功能宣称视为验证。

### 4.2 `mengxi111/career-agent`

- 仓库：[mengxi111/career-agent](https://github.com/mengxi111/career-agent)
- 元数据：Python，MIT，最近提交 `2026-11-30`，约 159 MB，最近仍在更新。
- 结构：40 余个国内企业 crawler，`requests`、BeautifulSoup、Playwright；SQLite；Flask 本地投递管理；DeepSeek 匹配分析；CLI/报告页面。
- 源码事实：
  - `crawlers/base.py` 有统一 `BaseCrawler`、重试和 URL 归一；
  - Moka、华为等站点使用 Playwright 渲染或拦截站内 JSON；
  - `db.py` 使用 `last_seen_at`、链接状态、JD 完整性、届别确认和 AI 分析指纹；
  - `analyzer.py` 把匹配拆成方向、技能、项目证据、技术栈和基本条件，并限制证据不足时的评分。
- 判断：
  - **B 类**：单个企业 crawler、去重指纹、JD 完整性、证据化匹配；
  - **C 类**：Flask 报告页和投递管理；
  - 不应整包复制，部分 crawler 使用浏览器环境参数或内部接口，需要逐家确认公开性与条款；
  - 国内首发来源的首要候选，但必须逐个启用并建立离线响应夹具。

### 4.3 `strelov1/freehire`

- 仓库：[strelov1/freehire](https://github.com/strelov1/freehire)
- 元数据：Go，MIT，最近提交 `2026-12-01`，约 174 MB，3.8k Stars。
- 技术栈：Go/Fiber、PostgreSQL/pgvector、Meilisearch、Redis、S3、SvelteKit。
- 源码/架构：按 ATS 分 provider，run-once worker 由 cron 启动；岗位有独立生命周期、关闭原因、搜索 outbox、去重 source/external_id、多来源证据。
- 判断：
  - **C 类**：前端视觉、分类筛选、生命周期、来源健康和 run-once worker 设计；
  - **D 类**：整体引入，因为技术栈和基础设施成本与 StudyForge 不匹配；
  - 适合作为长期规模目标，不适合作为第一阶段实现模板。

### 4.4 `jobspipe/ats-job-apis`

- 仓库：[jobspipe/ats-job-apis](https://github.com/jobspipe/ats-job-apis)
- 元数据：Shell，MIT，最近提交 `2026-11-02`，约 3 KB。
- 内容：官方 ATS 端点清单、探测脚本和已知陷阱，覆盖 Greenhouse、Lever、Ashby、SmartRecruiters、Workable、Recruitee、Personio、Workday。
- 关键事实：Greenhouse 默认可不含描述；SmartRecruiters 对未知公司可能返回 `200 + totalFound: 0`；Workday 列表需要 POST，且公共 CXS 端点不是正式 OAuth API。
- 判断：**C 类**。它是接口核对表，不是采集器；适合在写 Adapter 测试时交叉核对。

### 4.5 `udaninn/career-page-job-monitor`

- 仓库：[udaninn/career-page-job-monitor](https://github.com/udaninn/career-page-job-monitor)
- 元数据：Python，**无 License**，最近提交 `2026-08-30`。
- 内容：Greenhouse、Lever、Ashby、Workable、Recruitee、SmartRecruiters 独立 Actor；统一 schema；delta snapshot 与 `globalId`。
- 源码事实：`actors/greenhouse/src/ats.py` 有各 ATS 归一化；`delta.py` 仅在完整扫描后判断关闭，避免筛选扫描造成虚假关闭。
- 判断：
  - **C 类**：变化检测和生命周期可参考；
  - **D 类**：无许可证，不能复用源码；
  - 不因代码清楚而忽略缺失授权。

### 4.6 `tenltrist/job-hunt`

- 仓库：[tenltrist/job-hunt](https://github.com/tenltrist/job-hunt)
- 元数据：JavaScript，MIT，最近提交 `2026-09-14`，约 57 KB。
- 内容：零依赖 MCP、实习僧 HTML 抓取、DuckDuckGo 聚合、来源失败显式报告。
- 验证证据：仓库 `docs/verification-2.1.md` 记录实习僧先返回 403，之后返回字体编码字段，当前无法可靠提取职位名和薪资；实现会报告错误而不是伪造结果。
- 判断：
  - **C 类**：403/429、验证页、未知 HTML、去重 URL 和“无变化不等于失败”的处理；
  - **D 类**：当前实习僧字段抽取不可作为生产来源；
  - 明确不尝试绕过验证码。

### 4.7 `tomxin7/jiandan_job`

- 仓库：[tomxin7/jiandan_job](https://github.com/tomxin7/jiandan_job)
- 元数据：Python，**无 License**，最近提交 `2019-06-29`。
- 内容：固定高校就业页的 Python selector 集合；`demo.py` 仍是手工修改 URL 和文本边界的教学示例。
- 判断：**D 类**。过期、无许可证、无统一数据模型，不建议使用。

### 4.8 `GetAnything-1/ats-jobs-scraper`

- 仓库：[GetAnything-1/ats-jobs-scraper](https://github.com/GetAnything-1/ats-jobs-scraper)
- 元数据：Python，MIT，最近提交 `2026-07-10`，约 16 KB。
- 内容：Apify Actor，支持 Greenhouse、Lever、Ashby、SmartRecruiters、Workday；使用 `curl_cffi` 和 Actor 数据输出。
- 判断：**D 类**。功能已被 `ats-scrapers` 更完整覆盖，且依赖对 StudyForge 不合适；Workday 接口陷阱可作为文档参考。

### 4.9 `ctriolab/ats-jobs`

- 仓库：[ctriolab/ats-jobs](https://github.com/ctriolab/ats-jobs)
- 元数据：JavaScript，MIT，`2026-10-04`，仅 5 个文件。
- 源码：零依赖 Node，直接支持 Greenhouse、Lever、Ashby，包含 careers URL 解析、HTML 清理、薪资和远程字段。
- 验证：无测试目录。
- 判断：**C 类**。字段映射简洁，但 StudyForge 后端是 Python，只适合作为 Adapter 输出契约参考。

### 4.10 `mherzog4/job-boards`

- 仓库：[mherzog4/job-boards](https://github.com/mherzog4/job-boards)
- 元数据：Python，MIT，`2026-08-10`，约 220 KB。
- 源码：
  - 单文件、仅标准库、无 API key；
  - 支持 Greenhouse、Lever、Ashby；
  - 以 `(ats, id)` upsert；
  - 保存 `first_seen`、`last_seen`、`closed_at`；
  - 只在完整扫描时关闭职位；
  - 使用 ETag 减少重复传输；
  - 保存失败板块，可只重试失败项。
- 判断：**B 类**。是 SQLite 生命周期与轻量调度的最佳代码参考，适合小改后进入 `app/internships/store.py` 和 `worker.py`。

### 4.11 `XploY04/jobs.ai`

- 仓库：[XploY04/jobs.ai](https://github.com/XploY04/jobs.ai)
- 元数据：Python，MIT，`2026-04-27`，约 177 KB。
- 内容：FastAPI + normalizer + PostgreSQL/MongoDB 文档混用，Redis、Pinecone、Gemini，APScheduler。
- 判断：
  - **C 类**：normalizer 的字段映射和 FastAPI 路由结构；
  - **D 类**：整体依赖过重、数据存储说明不一致，不适合低配置服务器；
  - `title+company hash` 去重过粗，不能作为最终去重方案。

### 4.12 `Shailendra53/job-finder`

- 仓库：[Shailendra53/job-finder](https://github.com/Shailendra53/job-finder)
- 元数据：Python/HTML，MIT，`2026-05-14`，约 57 KB。
- 内容：FastAPI 模板页面、SQLite、多招聘源、Ollama/OpenAI、定时 pipeline。
- 前端源码：FastAPI + Jinja，状态、来源、地点、最低分、隐藏岗位、分页、详情和笔记都在服务端模板中。
- 判断：
  - **C 类**：最低成本的表格工作台；
  - 来源中包含 LinkedIn/Indeed 等，稳定性和使用条款风险高；
  - 没有发现测试目录，不能作为采集质量依据。

### 4.13 `Mahmoud-Eltabakh/jobot`

- 仓库：[Mahmoud-Eltabakh/jobot](https://github.com/Mahmoud-Eltabakh/jobot)
- 元数据：Python，MIT，`2026-10-28`，约 1 MB。
- 技术：FastAPI + HTMX + Tailwind + SQLite + ChromaDB + Ollama/云模型。
- 源码事实：`app/scrapers/base.py` 有统一 `ScrapedJob`；“dedup”实际是 company/title/location 的 SHA-256，未做跨源复杂相似度；队列和 UI 较完整；来源依赖 JobSpy/LinkedIn/StepStone。
- 判断：
  - **C 类**：FastAPI + HTMX 的工作台、筛选器和投递看板；
  - **D 类**：整体引入会增加 ChromaDB/Ollama/Playwright 成本；
  - LinkedIn 采集不适合作为本项目公开生产主源。

### 4.14 `Druvo/stillopen`

- 仓库：[Druvo/stillopen](https://github.com/Druvo/stillopen)
- 元数据：Python/TypeScript，Apache-2.0，`2026-11-22`，约 5.4 MB。
- 技术：Django + Next.js/React + SQLite/Postgres。
- 源码事实：
  - `tracker/services/scan.py` 对来源并发抓取，先进快源结果、再补慢源；
  - 单来源失败只记录在 `ScanLogEntry`，不影响其他来源；
  - `sourcehealth.py` 计算最后成功、最近错误和连续失败；
  - 每个 source 有缓存，避免所有用户重复问同一岗位源；
  - AI 只对已进入流程的岗位做可跳过的评分。
- 判断：
  - **C 类**：来源健康、故障隔离、渐进式首屏、repost 证据；
  - **D 类**：整站引入，Django + React 迁移成本过高；
  - 前端非常适合作为信息架构和交互参考。

### 4.15 `nturl/openapply`

- 仓库：[nturl/openapply](https://github.com/nturl/openapply)
- 元数据：TypeScript，MIT，`2026-11-11`，约 848 KB。
- 内容：MCP 工具、7 ATS 源、远程 feeds、SQLite FTS5、审核 UI、自动填表。
- 源码事实：`src/sync.ts` 使用 16 并发；抓取失败记录在 board 状态；截断结果不按缺失关闭岗位；Workday 全局请求间隔 400ms；`src/db.ts` 使用 `(ats,slug,id)`、`POSTINGS`、`job_identities`、FTS5、unlisted 状态。
- 判断：
  - **C 类**：异步来源汇总、关闭规则、来源状态、AI 事实校验和审核 UI；
  - 自动填表不在 StudyForge 首期范围；
  - 不应因为使用 TS 就整体转译成 Python，直接借设计即可。

### 4.16 `VincenzoImp/openings-job-search`

- 仓库：[VincenzoImp/openings-job-search](https://github.com/VincenzoImp/openings-job-search)
- 元数据：Python 3.14 + React，MIT，`2026-11-23`，约 62 MB。
- 技术：FastAPI/SQLite + Next/React；MCP；12+ 招聘板。
- 源码事实：
  - `collectors/company.py` 对 ATS 能力统一抽象；
  - `duplicates.py` 用申请链接、requisition、公司/标题、地点、正文 sketch 组合评分，并输出冲突证据；
  - `schema.sql` 使用规范 `jobs`、多条 `postings`、`job_identities`、FTS5；
  - `worker.py` 是独立定时和采集 lane，有租约、心跳、stalls 检测；
  - 前端是 React，不可直接搬入。
- 判断：
  - **B 类**：去重算法、规范岗位模型、FTS5 schema、worker 模式；
  - **C 类**：前端 Today/jobs workspace；
  - Python 3.14 和 StudyForge 当前一致，是后端抽象层最重要的参考之一。

### 4.17 `kalil0321/ats-scrapers`

- 仓库：[kalil0321/ats-scrapers](https://github.com/kalil0321/ats-scrapers)
- 元数据：Python，MIT，`2026-11-30`，约 54 MB，220 Stars，v0.4.0。
- 技术：Pydantic/httpx/pandas；304 个 Python 文件，30+ ATS 和直接来源。
- 源码事实：
  - `models.py` 是 41 字段统一 Job schema，覆盖薪资组件、地点、技能要求、教育要求、远程、来源原始字段；
  - `identity.py` 处理跨租户 ID；
  - Greenhouse、Lever、Ashby adapter 对页结构、时间和薪资做了防御；
  - 文档明确要求原始字段和派生字段区分；
  - optional extras 包含 stealth browser、httpcloak、AES-CBC 依赖，不能默认全装。
- 判断：
  - **B 类**：Job schema、ID、Greenhouse/Lever/Ashby/SmartRecruiters 适配器；
  - **C 类**：浏览器/强反爬平台代码；
  - 首期只取核心 ATS 和少量依赖，不安装完整 optional extras；
  - 这是官方 ATS 字段设计最完整的候选。

## 5. 采集能力比较

| 能力 | 首选参考 | 说明 |
|---|---|---|
| Greenhouse / Lever / Ashby | `ats-scrapers` | 字段、URL、描述和薪酬处理完整 |
| Workable / Recruitee / SmartRecruiters | `openings-job-search` + `ats-scrapers` | 统一能力抽象和分页陷阱更清楚 |
| Workday | `openapply` + `jobspipe` | 独立限速、20 条分页、详情请求与公共页面不确定性 |
| 国内企业官网 | `career-agent` | 企业级 crawler 最集中，但要逐家验证 |
| 实习僧 | `job-hunt` 作为风险证据 | 已记录字体编码不可靠；不能把旧 parser 当当前可用 |
| BOSS/牛客/公司官网 | 当前无可靠统一接口 | 保留官方搜索深链；不绕过登录、验证码 |
| 高校就业网 | `jiandan_job` 仅历史参考 | 页面普遍陈旧，若使用应新建 adapter |

### 5.1 官方接口探测

2026-12-01 本轮对以下公开文档和示例端点做了 HTTP 可达性检查：

- [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html) 文档 HTTP 200；`stripe` board 示例 HTTP 200，并返回 767 条岗位；
- [Lever Postings API](https://github.com/lever/postings-api) 文档 HTTP 200；示例 board HTTP 200，并返回 10 条岗位；
- [Ashby Public Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api) 文档 HTTP 200；示例请求曾返回 HTTP 200，但后续一次复测超时，因此不能把单次超时判定为接口失效；
- [Workable Jobs API](https://workable.readme.io/reference/jobs) 文档 HTTP 200；一个猜测的 account 返回 HTTP 404，证明必须使用真实 board token；
- SmartRecruiters Postings 示例 HTTP 200，但错误/未知公司也可能返回 `200 + totalFound: 0`，必须校验内容数量而不是只看状态码。

这只证明端点和示例当前可达，不证明所有公司 board 都有岗位、没有被限流或长期稳定。

### 5.2 采集实现边界

- 官方公开接口优先；
- 公开页面只抓无需登录的 HTML/JSON；
- 字体混淆、验证码、登录墙、Cookie 注入一律不绕过；
- 每个 Adapter 有允许域名、速率、超时、重试和暂停开关；
- 单个来源失败不能终止整轮；
- 抓取结果必须有来源、原始 URL 和最后核验时间。

## 6. 标准化、去重和生命周期

### 6.1 数据模型

采用“规范岗位 + 来源链接”两层：

```text
internship_jobs
  job_id, category_id, company, title, requirements_text
  salary_*，locations, duration, days_per_week, education
  skills_required, skills_preferred, published_at, status

internship_job_source_links
  job_id, source_id, source_job_id, apply_url
  raw_salary, content_hash, first_seen_at, last_seen_at
  verification_status
```

一个岗位可以由多个来源共同支持，但每个来源的生命周期独立计算。

### 6.2 薪资

- 保留 `salary_raw`，界面主文本永远显示原始单位；
- 另存 min/max/currency/period；
- 日薪、时薪、月薪只在筛选时换算成月等值；
- 面议或无法解析的文本不参与数值比较；
- 不把奖金、补贴猜测成固定现金。

### 6.3 去重

不建议仅使用 `company+title`：

- 同公司不同城市可以不同；
- 同岗位不同团队可重新发布；
- 招聘代运营可能复制模板正文；
- 同一岗位在 ATS 和聚合站有不同 URL。

推荐组合证据：

1. 已知 ATS 外部 ID / requisition；
2. 申请目标 URL 或 ATS job ID；
3. 规范化公司 + 岗位标题；
4. 城市和远程方式是否冲突；
5. 正文文本 fingerprint 或 bottom-k sketch 相似度；
6. 发布时间是否相差过久。

`openings-job-search/duplicates.py` 提供了可直接借鉴的权重和冲突处理方式；首期可使用简化版，记录“高置信/待确认/独立”而不是全自动合并。

### 6.4 关闭和过期

- 来源内完整扫描后才允许判断缺失；
- 抓取失败、分页截断、筛选查询均不能触发批量关闭；
- 连续失败先标记来源 degraded，不立即删除岗位；
- 多来源岗位只有所有来源链接都失效才关闭；
- 用户收藏的关闭岗位继续保留详情并标注状态；
- 原岗位重新出现时清除关闭状态。

## 7. API、存储与定时调度

### 7.1 API

建议使用现有 FastAPI：

```text
GET  /api/v1/internships/categories
GET  /api/v1/internships/jobs
GET  /api/v1/internships/jobs/{id}
POST /api/v1/internships/ai/search
POST /api/v1/internships/jobs/{id}/save
PATCH /api/v1/internships/applications/{id}
GET  /api/v1/internships/sources
POST /api/v1/internships/admin/sync
```

### 7.2 SQLite

首期不引入 Redis、RabbitMQ、Elasticsearch：

- 岗位、来源、同步日志、收藏、投递状态、AI 查询都在单独的 `internships.db`；
- 关键词检索使用 SQLite FTS5；
- 来源租约和同步锁也用 SQLite 表；
- WAL 模式、短事务、索引；
- 用户数据通过 `owner_id` 隔离，公共岗位目录共享。

### 7.3 调度

推荐 `python -m app.internships.worker --once` 由系统定时器每 15–30 分钟调用，或桌面版 `--loop`：

- FastAPI 请求只读缓存；
- 同一来源有 lease，避免双进程重复抓；
- 每个来源独立重试、暂停、熔断；
- 保留最近成功结果；
- 日志记录新增、更新、关闭、失败和耗时。

## 8. AI 求职助手

### 8.1 分工

AI 负责：

- 把用户自然语言转换为受约束的需求 JSON；
- 对已通过硬筛选的候选岗位做语义重排；
- 说明“为什么可能适合”和“哪些信息还不确定”；

程序负责：

- 城市、薪资、实习周期、到岗时间、学历、届别等硬条件；
- 读取真实数据库；
- 校验岗位 ID；
- 生成分页、来源和申请链接。

### 8.2 防止幻觉

- AI 不得生成岗位；
- AI 只能返回候选集内的 `job_id`；
- 推荐理由必须引用标题、薪资、城市或要求中的真实字段；
- 缺失字段显示“未说明”；
- 模型不可用时自动降级为规则筛选；
- 用户需求不发送无关学习记录或简历内容。

## 9. 许可证与合规

| 项目 | License | 结论 |
|---|---|---|
| JobHunter | MIT | 可采用 MIT 义务，但反检测采集不进入生产 |
| career-agent | MIT | 保留版权和许可；内部接口仍需逐站核验 |
| freehire | MIT | 可参考，不建议整体复制 |
| ats-job-apis | MIT | 可参考 |
| career-page-job-monitor | **无** | 代码不可复用 |
| job-hunt | MIT | 可参考错误处理 |
| jiandan_job | **无** | 不可复用 |
| ats-jobs-scraper | MIT | 可参考；整体不建议 |
| ats-jobs | MIT | 可参考字段 |
| job-boards | MIT | 适合小改后复用 |
| jobs.ai | MIT | 只参考，不整体引入 |
| job-finder | MIT | 只参考前端与 pipeline 思路 |
| jobot | MIT | 只参考 UI/评分思路 |
| stillopen | Apache-2.0 | 复用需保留 NOTICE/声明；整体不建议 |
| openapply | MIT | 只参考采集与审核设计 |
| openings-job-search | MIT | 可小改复用去重/SQLite/worker 逻辑 |
| ats-scrapers | MIT | 可小改复用核心 ATS schema/adapter |

任何直接复用代码都必须：

- 在 `THIRD_PARTY_NOTICES` 中保留原项目、版权和 License；
- 不复制招聘数据的数据库或用户内容；
- 不把第三方示例职位当生产数据；
- 不绕过平台限制。

## 10. 推荐最终组合

### 10.1 采集组合

1. **Base schema/ID**：借鉴 `ats-scrapers`；
2. **官方 ATS Adapter**：自建 Python，覆盖 Greenhouse、Lever、Ashby、Workable、SmartRecruiters；
3. **Workday**：独立限速和分页 Adapter，默认低优先级；
4. **生命周期和 SQLite**：借鉴 `job-boards`；
5. **去重**：借鉴 `openings-job-search`；
6. **国内企业 Adapter**：从 `career-agent` 逐家迁移；
7. **平台深链**：无需登录的搜索链接，不做不可稳定维护的“伪实时聚合”。

### 10.2 前端组合

推荐 **方案 C 为底座 + 方案 A 的信息密度 + 方案 B 的 AI 入口**：

- 保留 StudyForge 现有侧栏和组件；
- 岗位用 A 的横向结构化行，不用重复卡片墙；
- 顶部搜索与 AI 需求输入使用 B 的明确主入口；
- AI 匹配解释放在右侧可收起面板；
- 先实现桌面和移动端都能用的列表、筛选、详情；
- 不引入 React/Vue。

### 10.3 为什么不直接使用现成系统

`freehire` 和 `StillOpen` 已经解决了很多长期问题，但同时带来：

- 非现有技术栈；
- 额外数据库/搜索/缓存/对象存储；
- 用户、认证和部署模型重置；
- 大量与 StudyForge 无关的简历、投递和邮件功能；
- 迁移和测试成本大于自建独立模块。

### 10.4 哪些功能由 StudyForge 自己开发

- 大类选择与权限；
- 岗位统一 API；
- 现有账号下的收藏、投递状态；
- 与现有 AI 模型配置对接；
- AI 需求解析与受控工具调用；
- 和管理员运维状态页；
- 真实的来源健康条。

## 11. 下一阶段开发计划

严格串行，不并行开发全部模块。上一阶段验收通过后再进入下一阶段。

### Phase 1：数据源和 Adapter 基础

目标：证明至少 3 个官方来源可以稳定规范化。

复用：

- `ats-scrapers` 的字段与 Greenhouse/Lever/Ashby 适配器；
- `openapply` 的 Workday 限速与分页处理；
- `career-agent` 的国内企业 crawler 结构。

预计修改：

- `app/internships/sources/base.py`
- `app/internships/sources/greenhouse.py`
- `app/internships/sources/lever.py`
- `app/internships/sources/ashby.py`
- `tests/test_internship_sources.py`

验收：

- 每个 Adapter 输入配置、输出统一 Job；
- 404、403、429、超时和畸形响应可区分；
- 使用离线响应夹具测试；
- 单个来源失败不会终止其他来源；
- 所有来源只访问公开、无登录页面。

风险：

- Greenhouse 描述体积大；
- Lever 有 US/EU 两个区域；
- Ashby 可能隐藏 hosted page 但仍有公开 board；
- 国内 crawler 需要逐家做条款和稳定性检查。

### Phase 2：标准化、去重和 SQLite

目标：不同来源进入同一个规范岗位模型。

复用：

- `job-boards` 的 `(ats,id)`、first/last seen、close 规则；
- `openings-job-search` 的 evidence-based duplicate scoring；
- `ats-scrapers` 的薪资组件、地点、技能和 requirement level。

预计修改：

- `app/internships/models.py`
- `app/internships/normalize.py`
- `app/internships/dedupe.py`
- `app/internships/store.py`
- `tests/test_internship_model.py`
- `tests/test_internship_dedupe.py`

验收：

- 原始薪资、城市、期限永不丢失；
- 缺字段保持 NULL；
- 同来源重复抓取不会增加行；
- 多来源可合并为规范岗位和来源链接；
- 多城市或不同届别的同名岗位不会被误合并；
- `last_seen`、stale、closed、reopened 可测试。

风险：

- 去重过严导致岗位消失，过松导致重复；
- 国内薪资单位不一致；
- 来源没有发布时间或截止时间。

### Phase 3：岗位搜索 API

目标：支持列表、详情、筛选、分页和来源状态。

预计修改：

- `app/api/routes_internships.py`
- `app/main.py`
- `tests/test_internship_api.py`

验收：

- 城市、薪资、时长、远程、技能、更新时间可组合筛选；
- 分页最大 100；
- 详情返回来源证据；
- 岗位目录可共享，收藏状态按 owner 隔离；
- 旧账号和现有路由无回归。

风险：

- 过滤条件增多后的 SQL 组合和索引；
- API 排序结果稳定性；
- 桌面端和网页端认证差异。

### Phase 4：原生前端列表与筛选

目标：用 StudyForge 现有技术实现方案 C，引入方案 A 的信息结构。

预计修改：

- `static/index.html`
- `static/app.js`
- `static/styles.css`
- `static/features/internships/index.js`
- `static/features/internships/internships.css`

验收：

- 左上角“机会大类”仅开放计算机；
- 桌面端左侧筛选、中央岗位、右侧 AI；
- 移动端筛选抽屉与岗位单列；
- 加载、空、错误和缓存过期状态齐全；
- 键盘焦点和 reduced-motion；
- 不引入 React/Vue。

风险：

- `static/app.js` 已经很大，需把实习功能拆成独立文件；
- 旧 `HIDDEN_WORKSPACES` 和现有测试需要同步更新；
- 筛选与 URL 状态同步。

### Phase 5：详情、收藏和投递跟进

目标：从“浏览”进入可行动的个人流程。

预计修改：

- `app/internships/store.py`
- `app/api/routes_internships.py`
- `static/features/internships/index.js`
- `tests/test_internship_bookmarks.py`

验收：

- 收藏/取消收藏幂等；
- 投递状态有历史记录；
- 原岗位链接始终可见；
- 不同用户互相不可见；
- 关闭岗位在收藏列表中明确标记。

风险：

- 只允许状态更新，不做自动提交；
- 状态冲突和重复点击需要幂等键。

### Phase 6：AI 自然语言找岗

目标：把用户需求转换为硬筛选并有证据地推荐。

复用：

- 现有 StudyForge / DeepSeek 文本模型配置；
- `career-agent` 的证据级别与分数拆解；
- `openapply` 的事实校验与人工确认思路。

预计修改：

- `app/internships/ai.py`
- `app/api/routes_internships.py`
- `static/features/internships/index.js`
- `tests/test_internship_ai.py`

验收：

- 用户需求转 JSON；
- 先执行结构化筛选，再调用模型；
- AI 只可引用候选集内 job ID；
- 模型超时自动退回规则筛选；
- 不存在编造薪资、岗位或 URL；
- 推荐理由可展开到字段。

风险：

- 模型延迟和费用；
- 用户描述模糊；
- 多条件冲突；
- 提示词注入存在于岗位正文，因此系统提示与岗位文本必须分隔。

### Phase 7：定时同步与来源健康

目标：让每天运行和演示都稳定。

复用：

- `job-boards` 的增量/关闭；
- `StillOpen` 的来源健康与渐进式抓取；
- `openings` 的 worker 租约与心跳。

预计修改：

- `app/internships/worker.py`
- `app/internships/store.py`
- `scripts/check_internship_sources.py`
- `docs/deployment/...`

验收：

- 单来源暂停、重试、熔断；
- 记录最后成功与错误；
- 完整源失败不会关闭岗位；
- 外网断开时读取上次缓存；
- 24 小时运行测试；
- 演示前健康检查可一键完成。

风险：

- 服务器休眠、任务重复；
- 平台改版；
- 请求被限制；
- 多实例部署必须避免无锁并发。

## 12. 选型所需的最终决定

看完预览后，只需要负责人选择：

1. 前端选 A、B、C 中的哪一套，或采用已推荐的 C+A+B 混合；
2. 国内首期先接入哪些企业官网或校园源；
3. 是否接受 Workday 作为低优先级来源；
4. AI 使用个人模型配置、服务端统一模型，还是两者优先级组合。

在以上四项确定前，不进入正式 StudyForge 接入开发。

## 13. 交付入口

- 前端真实截图与三套方向：[internship_job_ui_comparison.md](./internship_job_ui_comparison.md)
- 模块复用判定：[internship_job_reuse_matrix.md](./internship_job_reuse_matrix.md)
- 数据流和 Adapter 契约：[internship_job_data_architecture.md](./internship_job_data_architecture.md)
- 阶段计划：[internship_job_next_phase_plan.md](./internship_job_next_phase_plan.md)
- 可交互预览：[internship_preview/index.html](./internship_preview/index.html)
