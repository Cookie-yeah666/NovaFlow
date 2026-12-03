# 实习招聘数据采集与处理架构

日期：2026-12-01  
状态：选型方案，不是已接入实现

## 1. 完整数据流

```mermaid
flowchart LR
    A1["官方 ATS API"] --> C["来源 Adapter"]
    A2["企业公开 JSON/XML/RSS"] --> C
    A3["允许访问的公开页面爬虫"] --> C
    A4["校园/人工审核数据"] --> C

    C --> R["原始岗位记录"]
    R --> N["标准化"]
    N --> D["跨来源候选去重"]
    D --> V["数据校验"]
    V --> DB[("internships.db")]

    DB --> API["FastAPI 搜索 API"]
    API --> UI["StudyForge 原生前端"]
    UI --> AI["AI 需求解析与重排"]
    AI --> API
    API --> UI

    W["Sync Worker"] --> C
    W --> H["来源健康与同步日志"]
    H --> DB
```

## 2. 来源 Adapter 契约

每个来源单独实现，不把所有站点放在一个巨型爬虫文件里。

```python
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RawPosting:
    source_id: str
    source_job_id: str
    company: str
    title: str
    location: str | None
    url: str
    apply_url: str | None
    description: str | None
    requirements: str | None
    salary_raw: str | None
    published_at: str | None
    deadline: str | None
    raw: dict


class SourceConnector(Protocol):
    source_key: str
    source_kind: str
    sync_interval_minutes: int

    def fetch(self) -> list[RawPosting]:
        ...
```

Adapter 只负责：

1. 请求来源；
2. 识别页面/响应结构；
3. 提取原始岗位字段；
4. 返回 `RawPosting`；
5. 在无法读取时抛出明确错误。

Adapter 不负责：

- 跨来源去重；
- 修改用户收藏；
- 调用 AI；
- 生成 UI 文案；
- 删除其他来源的数据。

## 3. 来源分组

### 3.1 官方 ATS

| ATS | 首期策略 | 证据 |
|---|---|---|
| Greenhouse | 官方 Job Board API，使用 board token | `ats-scrapers`、`job-boards`、公开文档探测可用 |
| Lever | 官方 Postings API，区分 US/EU | `ats-scrapers`、`openapply` |
| Ashby | 官方 Public Job Posting API | `ats-scrapers`、`ctriolab/ats-jobs` |
| Workable | 官方公开 Jobs API | `career-page-job-monitor`、`jobspipe` |
| SmartRecruiters | 官方 Postings API，注意 100 条分页和大小写 | `ats-scrapers`、`openapply` |
| Workday | 公共 CXS JSON，独立限速和截断保护 | `openapply`、`jobspipe`；它不是每个租户的正式 OAuth API |

### 3.2 国内企业

从 `career-agent` 分批移植：

- 先选公开、无需登录、无验证码、接口或 DOM 稳定的企业；
- 每个企业有独立 adapter、测试夹具、健康状态、暂停开关；
- 对方站内 JSON API 需要人工核验是否允许第三方自动访问；
- Playwright 只用于确实需要渲染的公开页面；
- 不采用反检测、验证码解决、Cookie 注入和登录态抓取。

### 3.3 招聘平台

- 有正式授权或稳定公开接口时，按官方 Adapter 接入；
- 没有接口且允许公开访问时，可建立公开页面 Adapter；
- 字体编码、登录、验证码、请求签名不可公开复现时，标记不可接入；
- BOSS直聘、实习僧等保留“前往原平台搜索”的深链；
- “深链”不计入已同步岗位数量。

## 4. 原始字段保留规则

绝不在 Adapter 中丢掉原值：

| 字段 | 原值 | 派生值 |
|---|---|---|
| 薪资 | `salary_raw` | `salary_min`、`salary_max`、`salary_currency`、`salary_period` |
| 地点 | `location_raw` | `city`、`province`、`country`、`remote_mode` |
| 要求 | `requirements_text` | `skills_required`、`skills_preferred`、`education` |
| 周期 | `duration_raw` | `duration_months` |
| 到岗 | `attendance_raw` | `days_per_week` |
| 时间 | `published_at_raw` | UTC ISO 时间 |
| URL | `source_url` | `apply_url` |

派生值为未知时使用 `NULL`。不得用默认值让未知看起来像已知。

## 5. 标准化

### 5.1 公司

- 统一全半角、空白和常见法人后缀；
- 保留原公司名用于展示；
- 不把“集团”“科技”“有限”等词直接当同一公司；
- 合并前需要 ATS job ID 或人工确认高置信证据。

### 5.2 标题

- 去首尾空格、连续空白和装饰符；
- 拆出方向词：AI、算法、后端、前端、数据、测试、安全、客户端等；
- 保留原始标题；
- 不用生成式 AI 改写原岗位名。

### 5.3 城市

- 优先使用来源结构化字段；
- 从文本提取城市时使用允许词典；
- 支持“上海 / 远程”；
- 多城市保留列表；
- 无法确认城市时 `NULL`，不使用“全国”猜测。

### 5.4 薪资

```text
salary_raw = "250-350元/天"
salary_min = 250
salary_max = 350
salary_currency = CNY
salary_period = DAY
monthly_estimate_min = 250 × 21.75
monthly_estimate_max = 350 × 21.75
```

- 月等值只用于比较；
- 展示仍以 `salary_raw` 为主；
- 面议不参与数值筛选；
- 日薪、月薪、时薪、年薪分别保存单位。

### 5.5 要求

要求需要分成：

- `required`: 明确要求；
- `preferred`: 加分项；
- `unspecified`: 原文有提及但未标明优先级；
- `unknown`: 来源没有提供。

AI 可以抽取并要求原文片段，但不能把“优先”升级为“必须”。

## 6. 去重

### 6.1 来源内

唯一键：

```text
(source_id, source_job_id)
```

若来源没有稳定 ID，则：

```text
hash(canonical_apply_url)
```

### 6.2 跨来源

候选阻断键：

- ATS job ID / requisition ID；
- 规范化申请 URL；
- 规范化公司 + 标题；
- 标题 token；
- 正文 fingerprint。

评分证据：

- 相同申请目标：强证据；
- 相同 requisition：强证据；
- 正文近重复：强证据；
- 公司/标题完全相同：中等；
- 地点一致：加分；
- 城市冲突、requisition 冲突、seniority 冲突：扣分。

结论：

- `merge_candidate`: 高置信，进入规范岗位；
- `review_candidate`: 中等置信，保留为候选；
- `distinct`: 不合并。

首期应把自动合并门槛设置得保守，宁可保留少量重复，也不要误把两个岗位合并。

## 7. 岗位生命周期

```mermaid
stateDiagram-v2
    [*] --> Live: 首次成功看到
    Live --> Live: 再次看到，刷新 last_seen
    Live --> Stale: 完整扫描缺失，但未确认关闭
    Stale --> Live: 再次看到
    Stale --> Closed: 连续缺失超过阈值
    Live --> Closed: 来源明确返回已关闭
    Closed --> Live: 来源重新发布
```

规则：

- 失败、超时、限流、部分分页都不允许触发关闭；
- 只有同一 board 的完整扫描可判断缺失；
- 多来源规范岗位只要有一个来源链接 live 就保持 live；
- 用户收藏的关闭岗位继续可查；
- 关闭记录保存原因、来源、时间和核验方式。

## 8. 数据库

推荐表：

```text
internship_categories
internship_sources
internship_source_etags
internship_sync_runs
internship_jobs
internship_job_source_links
internship_job_locations
internship_job_skills
internship_saved_jobs
internship_applications
internship_user_preferences
internship_ai_searches
internship_jobs_fts
```

关键约束：

- `internship_job_source_links(source_id, source_job_id)` 唯一；
- 收藏/投递以 `(owner_id, job_id)` 唯一；
- 来源最后一次成功、错误、连续失败次数独立保存；
- 源配置中的 URL 域名必须在允许列表。

## 9. FastAPI 分层

```text
app/internships/
  models.py
  store.py
  normalize.py
  dedupe.py
  service.py
  ai.py
  worker.py
  sources/
    base.py
    greenhouse.py
    lever.py
    ashby.py
    workable.py
    smartrecruiters.py
    workday.py
    moka.py
    public_web.py
```

调用关系：

```text
FastAPI route
  -> InternshipService
    -> InternshipStore
    -> normalize / dedupe
    -> InternshipAI

Sync worker
  -> SourceConnector
    -> RawPosting
      -> normalize / validate / dedupe
        -> InternshipStore
```

用户请求不能直接启动爬虫，避免一个 HTTP 请求持有很久。可以：

- 读缓存；
- 显示来源状态；
- 管理员触发一次后台同步任务；
- 前端轮询任务状态。

## 10. AI 检索链

```text
用户自然语言
  -> LLM / 规则解析为 InternshipIntent JSON
  -> Pydantic 校验
  -> SQLite FTS + 硬条件查询
  -> 规则打分（最多 50 条）
  -> 取前 30 条给 LLM 重排
  -> 校验 job_id 与字段
  -> 返回岗位 + 条件 + 匹配证据
```

硬条件：

- 城市；
- 远程；
- 最低薪资；
- 实习时长；
- 每周到岗天数；
- 学历；
- 毕业届别；
- 发布时间。

软条件：

- 技能重合；
- 项目方向；
- 岗位内容语义；
- 岗位偏好；
- 匹配解释。

模型不可用时：

- 使用规则把用户文本映射到关键词；
- 仍执行硬条件；
- UI 明确提示“规则筛选模式”。

## 11. 稳定演示

```text
演示前 30 分钟
  -> 运行各来源同步
  -> 成功结果写入 internships.db
  -> 控制器或页面显示健康摘要

演示中
  -> 先读本地缓存
  -> 来源状态异步刷新
  -> 外网或招聘源失败只把对应来源标黄
  -> 已同步岗位仍可显示
```

演示承诺：

- 招聘平台失败时仍可展示；
- AI 服务失败时仍可筛选；
- 单来源失败不影响其他来源；
- 超过 24 小时的缓存明确标“数据可能过期”；
- 不伪造“实时更新”。

## 12. 接入一个来源的完成定义

1. 有公开访问与条款结论；
2. 有明确请求频率；
3. 有关键字段的原始样本；
4. 有离线 fixture；
5. 有 mapper；
6. 有失败分类；
7. 有来源健康状态；
8. 有暂停开关；
9. 有至少一次人工运行结果；
10. 不依赖登录、验证码或反检测。

未达到 10 条中的任何关键项，来源不能进入生产启用列表。
