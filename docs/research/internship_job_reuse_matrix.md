# 实习招聘开源模块复用矩阵

日期：2026-12-01  
等级说明：

- **A**：可直接复用或作为依赖接入；
- **B**：小改后复用；
- **C**：只借鉴设计、算法或架构；
- **D**：不建议使用。

本表不把 Star 数或 README 宣称当作质量证明。验证状态仅描述本轮实际做到的程度。

## 1. 推荐直接采用的能力

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| ATS 统一 Job schema | [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | 41 字段 Job、Salary、Location、Skill/Education requirement | B | 去掉 StudyForge 不用的字段和 pandas 快照客户端，保留 Pydantic 核心 | MIT | 已检查 `src/ats_scrapers/models.py` |
| ATS 唯一 ID | [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | `{ats}:{id}`，租户型 ATS 加 board | B | 增加 StudyForge 的规范岗位链接表 | MIT | 已检查 `identity.py` |
| Greenhouse Adapter | [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | `content=true`、描述清理、首次/更新时间 | B | 换成 Service 级 httpx client 和统一错误码 | MIT | 已检查 adapter 源码 |
| Lever Adapter | [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | US/EU 区域、薪酬、远程、commitment | B | 裁剪为中文岗位需要的字段 | MIT | 已检查 adapter 源码 |
| Ashby Adapter | [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | API、补偿、混合办公、详情与 hosted board 回退 | B | 首期只保留公开 API，复杂回退按需启用 | MIT | 已检查 adapter 源码 |
| 可配置 ATS Adapter | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | Greenhouse/Lever/Ashby/SmartRecruiters/Workable/Workday 等统一能力表 | B | 用 StudyForge 的 `SourceConnector` 重写接口 | MIT | 已检查 `collectors/catalog.py`、`company.py` |
| Workday 限速与分页 | [openapply](https://github.com/nturl/openapply) | 20 条分页、全局 400ms 间隔、截断标记 | B | 翻译为 Python async client | MIT | 已检查 `src/sources/workday.ts`、`src/sync.ts` |

## 2. SQLite 与生命周期

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| `(ats,id)` upsert | [job-boards](https://github.com/mherzog4/job-boards) | 复合键避免跨平台碰撞 | B | 扩展为规范岗位 + source link 两表 | MIT | 已检查 `job_boards.py` |
| `first_seen` / `last_seen` | [job-boards](https://github.com/mherzog4/job-boards) | 首次出现与最后核验 | B | 改字段名以匹配 StudyForge | MIT | 已检查 SQLite `save()` |
| `closed_at` / reopen | [job-boards](https://github.com/mherzog4/job-boards) | 完整扫描后关闭缺失岗位，重现时重开 | B | 关闭放在来源链接层 | MIT | 已检查 `save()`、README 数据模型说明 |
| ETag | [job-boards](https://github.com/mherzog4/job-boards) | board 级 304 减少重复传输 | B | 映射到 `source_etags` | MIT | 已检查源码 |
| 失败板块重试 | [job-boards](https://github.com/mherzog4/job-boards) | `*.failed.json` + `--boards-from` | B | 改为 `sync_failures` 表和按来源重试 | MIT | 已检查源码 |
| delta 快照 | [career-page-job-monitor](https://github.com/udaninn/career-page-job-monitor) | 比较前后两次 run 的 job 集合 | C | 仅借鉴 scope 和 baseline 思路 | **无 License** | 已检查 `delta.py`，不可复制代码 |
| 规范岗位 + postings | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | 一个 job 多条 posting、identity 表 | B | 去掉 application/document 等非招聘字段 | MIT | 已检查 `schema.sql` |
| FTS5 job 搜索 | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | jobs + FTS5 虚拟表和触发器 | B | 使用 jieba 或 unicode tokenizer | MIT | 已检查 `schema.sql` |

## 3. 去重、数据质量与状态

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| 多证据重复评分 | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | 申请 URL、requisition、title、地点、正文 sketch 组合证据 | B | 首期简化，保留 job pair 证据审计 | MIT | 已检查 `duplicates.py`、`duplicate_signals.py` |
| 标题/地点冲突 | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | 识别 seniority/location/text 冲突 | B | 调整中文城市和岗位同义词 | MIT | 已检查源码 |
| JD 完整性 | [career-agent](https://github.com/mengxi111/career-agent) | 区分完整、list-only、incomplete | B | 字段融入 source link | MIT | 已检查 `db.py`、`job_details.py` 路径 |
| 链接状态 | [career-agent](https://github.com/mengxi111/career-agent) | 区分详情页、列表页、失效链接 | B | 统一为 `verification_status` | MIT | 已检查 `db.py` |
| 来源健康 | [StillOpen](https://github.com/Druvo/stillopen) | 最后成功、最近错误、连续失败 | B | Django ORM 改写为 SQLite 查询 | Apache-2.0 | 已检查 `sourcehealth.py` |
| Repost 证据 | [StillOpen](https://github.com/Druvo/stillopen) | 两个日期、两个 URL 才提示重复 | B | 只作为提示，不自动惩罚 | Apache-2.0 | 已检查 `scan.py` 路径 |
| 岗位重新开放 | [freehire](https://github.com/strelov1/freehire) | soft close，不删除历史 | C | 用简单状态字段实现 | MIT | 已阅读官方架构文档 |

## 4. 调度与失败隔离

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| run-once worker | [freehire](https://github.com/strelov1/freehire) | 每个 provider 独立进程，由 cron 调用 | C | StudyForge 使用单 worker CLI | MIT | 已阅读架构文档 |
| worker 租约/心跳 | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | task lease、heartbeat、stall 检测 | B | 简化为来源级 lease | MIT | 已检查 `worker.py` |
| 并发分源抓取 | [StillOpen](https://github.com/Druvo/stillopen) | 不同域并发，慢源不阻塞快源 | C | Python `ThreadPoolExecutor` 即可 | Apache-2.0 | 已检查 `scan.py` |
| 单源失败隔离 | [StillOpen](https://github.com/Druvo/stillopen) | 错误写入 ScanLogEntry，其他来源继续 | B | 映射到 `sync_runs`/`source_health` | Apache-2.0 | 已检查 `scan.py` |
| 来源缓存 | [StillOpen](https://github.com/Druvo/stillopen) | 不同用户不重复抓同一来源 | C | StudyForge 共享全站岗位缓存 | Apache-2.0 | 已检查 README/scan 源码 |
| 全局请求节流 | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | provider 级间隔和 cooldown | B | 增加 robots 检查 | MIT | 已检查 `collectors/policy.py` |

## 5. 国内招聘来源

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| Moka 通用 crawler | [career-agent](https://github.com/mengxi111/career-agent) | 多企业 Moka 招聘页、分页、岗位 URL | B | 逐企业配置、加 robots/条款门禁 | MIT | 已检查 `crawlers/moka.py` |
| 华为 crawler | [career-agent](https://github.com/mengxi111/career-agent) | 拦截站内 JSON，按 advertisementId 建详情链接 | B/D | 需重新验证公开与条款；“反自动化参数”不复制 | MIT | 已检查 `crawlers/huawei.py` |
| 企业 API 清单 | [JobHunter](https://github.com/Bynlk/JobHunter) | 阿里/腾讯/字节/美团等内部 JSON 配置 | C | 只作为待验证线索 | MIT | 已检查 `api_crawler.py`；未逐家验证 |
| 实习僧 HTML | [job-hunt](https://github.com/tenltrist/job-hunt) | 解析搜索页卡片 | D | 不采用当前 parser | MIT | 仓库验证记录明确字体编码不可靠 |
| 高校就业页 | [jiandan_job](https://github.com/tomxin7/jiandan_job) | 固定 selector | D | 完全重写，不复用 | **无 License** | 已检查 2019 年示例代码 |
| 平台搜索深链 | 新开发 | 带着用户条件打开 BOSS/实习僧等官方搜索 | 自建 | 不抓取、不自动投递 | 不适用 | 产品方案建议 |

## 6. 前端与交互

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| 公开岗位搜索布局 | [StillOpen](https://github.com/Druvo/stillopen) | 搜索、地点、筛选和岗位列表同一阅读流 | C | 用 Vanilla HTML/CSS 重画 | Apache-2.0 | 已看真实截图 |
| Today/申请流程 | [openings-job-search](https://github.com/VincenzoImp/openings-job-search) | Ready/Needs attention/Waiting | C | 转为岗位收藏/投递跟进 | MIT | 已看真实截图 |
| 高密度校招表格 | [career-agent](https://github.com/mengxi111/career-agent) | 公司/岗位/匹配/地点/平台/状态横向展示 | C | 去掉固定 27 届硬编码，扩为可配筛选 | MIT | 已看真实截图 + webapp 源码 |
| AI 事实校验 | [openapply](https://github.com/nturl/openapply) | 右侧 Truth Guard 和人工确认 | C | 从“投递审核”改为“匹配理由证据” | MIT | 已看真实截图 + README |
| FastAPI + HTMX UI | [jobot](https://github.com/Mahmoud-Eltabakh/jobot) | 表格/看板/队列/Profile | C | StudyForge 已有原生组件，不引入 HTMX | MIT | 已检查路由、模板结构和依赖 |
| Flask/Jinja 表格 | [job-finder](https://github.com/Shailendra53/job-finder) | 状态、来源、地点、分数、隐藏岗位、分页 | C | 参考字段和空状态 | MIT | 已检查 HTML 模板 |
| 产品感搜索首页 | [freehire](https://github.com/strelov1/freehire) | 搜索与分类入口、类型/freshness 信息 | C | 仅视觉方向 | MIT | 已看仓库 GIF 首帧 |
| 廉价 Vue/Bootstrap 页面 | [JobHunter](https://github.com/Bynlk/JobHunter) | 侧栏筛选、统计、表格、导出 | C | 不建议复用视觉或 stealth 逻辑 | MIT | 已读前端目录说明；未运行 |
| 三套原生前端方向 | 本轮新开发 | A/B/C 可切换预览 | 自建 | 正式接入时选一套 | 本项目 | 无头 Edge 桌面/移动截图与交互检查，设计示例数据 |

## 7. AI 匹配

| 模块 | 开源项目 | 原项目功能 | 复用方式 | 修改范围 | License | 验证状态 |
|---|---|---|---|---|---|---|
| 分项评分与证据 | [career-agent](https://github.com/mengxi111/career-agent) | 方向/技能/项目证据/技术栈/基本条件 | B | 用 StudyForge 当前模型客户端重写 | MIT | 已检查 `analyzer.py` |
| JD 不完整不评分 | [career-agent](https://github.com/mengxi111/career-agent) | 文本不足返回 insufficient | B | 加入岗位 schema | MIT | 已检查分析默认值 |
| AI 前硬筛选 | [StillOpen](https://github.com/Druvo/stillopen) | title/skill/location 先规则筛选，AI 后置 | B | 使用城市/薪资/周期 SQL 条件 | Apache-2.0 | 已检查 scan 源码 |
| AI 输出审核 | [openapply](https://github.com/nturl/openapply) | 事实警告、人工确认 | C | 用于匹配理由而不是自动申请 | MIT | 已看 UI/README |
| 统一需求 JSON | 本轮设计 | 自然语言转可验证筛选结构 | 自建 | Pydantic 定义 | 本项目 | 设计阶段 |
| 传统文本搜索 | [jobs.ai](https://github.com/XploY04/jobs.ai) | normalizer + FTS/向量 | C | 不直接复用 Mongo/Redis | MIT | 已检查源码 |

## 8. 项目整体判定

| 项目 | 整体等级 | 原因 |
|---|---|---|
| ats-scrapers | B | 官方 ATS 采集与 schema 最有价值；optional extras 需裁剪 |
| job-boards | B | 最轻的 SQLite 生命周期参考 |
| openings-job-search | B | 去重、schema、worker 最有价值；整站不引入 |
| career-agent | B | 国内企业 crawler 最集中；逐站审核后使用 |
| stillopen | C | 产品与运维优秀，技术栈重 |
| openapply | C | 采集/审核思路好，TS + 自动填表超出范围 |
| freehire | C | 产品/架构优秀，基础设施过重 |
| jobot | C | FastAPI/HTMX 与 UI 接近，但依赖和 LinkedIn 风险太高 |
| job-finder | C | 简洁模板可参考，来源与测试不足 |
| jobs.ai | D | 数据库描述冲突、Redis/Pinecone/云模型过重 |
| JobHunter | D | README 自承官网 crawler基本失效，stealth 不适合生产 |
| job-hunt | C/D | 错误处理值得借鉴，实习僧当前不可靠 |
| ctriolab/ats-jobs | C | 小且清楚，但 Node/无测试/仅三源 |
| jobspipe/ats-job-apis | C | 官方接口小抄，不是可运行系统 |
| career-page-job-monitor | D | 无 License，禁止代码复用 |
| ats-jobs-scraper | D | 功能被更成熟项目覆盖，Apify 依赖不适合 |
| jiandan_job | D | 2019 年代码、无 License、无统一 schema |

## 9. 直接接入边界

本轮可明确直接进入 StudyForge 的不是任何完整项目，而是以下经过改写的能力：

1. `Job`/`Salary`/`Location`/skill requirement 的数据契约；
2. ATS ID 和 board-scope 规则；
3. Greenhouse、Lever、Ashby 公开 API 映射；
4. SQLite `(source, source_id)`、first/last seen、closed_at；
5. 完整扫描后才关闭、失败不关闭；
6. FTS5 搜索；
7. evidence-based duplicate score；
8. 来源健康与 source-level failure。

以下必须由 StudyForge 自己开发：

- 行业大类；
- 和现有认证/owner 的绑定；
- 岗位筛选 API；
- 与现有 AI 模型设置集成；
- AI 需求解析；
- 原生前端；
- 管理员同步入口；
- 平台合规探测与来源开关。
