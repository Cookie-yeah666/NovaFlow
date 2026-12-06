# NovaFlow 今日热点设计（TrendRadar 用户功能原生集成）

日期：2026-12-04  
状态：待用户确认  
规模：完整子系统

## 1. 目标

把 NovaFlow 生活区的“今日热点”从一个 4 个 RSS 源、12 条标题和收藏组成
的轻量列表，升级为原生集成、账号隔离、可后台更新的个人信息雷达。最终产品
必须覆盖 TrendRadar v6.12.0 对终端用户开放的全部核心功能，同时在 NovaFlow
内保持一个页面、一套账号、一套模型设置和一个本地数据目录。

用户目标是：

> 选择“科技、AI、政策、生活服务”等关注方向后，不手动巡站，也能获得可解释、
> 可回查、可收藏、可推送的最新信息。

设计北极星：**先看到已经准备好的内容，后台安静更新；只有在用户需要时才展开
复杂设置。**

## 2. 范围判断

“保留所有功能”按以下边界落地：

- 保留全部终端用户功能：热榜、RSS、联网搜索、筛选、排名轨迹、新增模式、
  独立展示、搜索、收藏、历史、AI 分析、翻译、调度、外部推送、配置与导出。
- 不把 TrendRadar 的 Docker、GitHub Actions、Cloudflare Pages、版本自更新、
  MCP Server 和 S3 远程存储作为 NovaFlow 用户页面功能重复实现。
- 用 NovaFlow 内部后台线程、SQLite、现有桌面/Web 部署方式提供等价运行能力。
- 不复制 TrendRadar 的 GPL 源码、CSS、提示词文件或视觉资产；只复现可观察
  行为和功能契约，代码独立实现。

## 3. 用户与场景

- **快速浏览型**：打开生活区就想看今天最值得关注的 10–20 条内容。
- **方向订阅型**：关注 AI、芯片、汽车、政策、学校通知等关键词或自然语言方向。
- **突发事件型**：只看新增内容，并要求飞书、Telegram、Bark 或邮件提醒。
- **研究型**：查看一条新闻在多平台上的排名轨迹、来源差异和 AI 背景分析。
- **整理型**：搜索历史、收藏热点、导出 Markdown/JSON/CSV，并回看每日报告。

## 4. 目标

1. 一个页面完成浏览、筛选、搜索、收藏、分析、历史和设置。
2. 首次打开先显示缓存内容；刷新作为后台作业执行，不阻塞页面。
3. 所有内容、偏好、收藏、报告、消息凭据按登录账号隔离。
4. 使用 NovaFlow 现有模型配置完成 AI 筛选、分析、翻译和摘要。
5. 数据来源失败时保留上一次成功结果，并明确标记来源健康状态。
6. 所有核心筛选、排序、模式、调度和推送行为有确定性测试。
7. 现有 `/life/trends`、`/life/news` 和收藏数据保持兼容，不破坏已有页面测试。

## 5. 非目标

- 不在本轮引入独立 Python 服务、Docker sidecar 或第二套模型设置。
- 不照搬 TrendRadar 的 YAML 编辑器或运行时目录结构。
- 不承诺抓取任何需要绕过登录、验证码或站点授权的内容。
- 不把 AI 输出当成事实核验；AI 报告必须保留来源链接。
- 不在首轮实现公开热点社区、多人共享订阅或组织级审核后台。
- 不自动替用户打开外部网页、执行网页脚本或下载付费内容。

## 6. 防目标

- 页面打开后长时间只有“加载中”，没有已缓存内容。
- 把所有开关和学习资料、习惯、账本叠在同一屏。
- 用假数据填充失败来源。
- 收藏、通知和 AI 结果跨账号泄漏。
- 后台定时器在测试或只读环境中意外真实联网。
- AI 筛掉内容后，用户看不到原因，也无法切回关键词结果。
- 推送重复发送，或没有新增内容仍然固定轰炸。

## 7. 方案比较

### A. Sidecar 集成

把 TrendRadar 作为独立 GPL 服务运行，NovaFlow 代理其 MCP/CLI。

- 优点：功能保真最快，可以最大程度保留原项目行为。
- 缺点：增加进程、端口、日志、配置、安装和许可证管理；不满足“单应用顺滑”
  的最终目标。
- 结论：不采用，仅作为功能核查参考。

### B. 原生独立实现（采用）

在 NovaFlow 的 FastAPI、SQLite 和原生 JavaScript 中重建用户功能。

- 优点：单进程、单页面、统一账号和模型配置；可按 NovaFlow 视觉与数据边界设计；
  不复制 GPL 代码。
- 缺点：实现规模大，需要自己维护来源适配和调度。
- 结论：采用。功能逐阶段交付，但最终验收以完整用户功能为准。

### C. 只移植信息流界面

保留现有 RSS 抓取，只增加卡片、搜索和收藏。

- 优点：工作量最小。
- 缺点：无法满足“保留所有功能”，不能提供热榜、AI 筛选、排名轨迹、时间线、
  推送和历史。
- 结论：不采用。

## 8. 总体架构

```text
静态热榜 API ─┐
RSS / Atom ───┼─> 来源适配与安全抓取
联网搜索 API ─┘        ↓
                 标准化、去重、排序
                          ↓
            关键词筛选 / AI 兴趣筛选
                          ↓
         当前榜单 / 当日汇总 / 仅新增
                          ↓
       NovaFlow 今日热点页面 ←→ 详情与设置抽屉
                          ↓
                 AI 分析、翻译、收藏、历史
                          ↓
              账号级时间线调度和外部推送
```

只有一个 NovaFlow Python 进程。生命周期由 `StudyForgeContainer` 持有，后台
调度器是 daemon 线程；用户发起的人工刷新使用有界 `ThreadPoolExecutor`，不
创建独立常驻服务。

## 9. 模块边界

新增模块放在 `app/life/radar/`：

| 模块 | 职责 |
|---|---|
| `models.py` | 来源、条目、筛选、报告、调度、消息等跨层类型 |
| `store.py` | SQLite schema、账号隔离查询、历史与幂等记录 |
| `safety.py` | URL/域名校验、大小限制、响应类型和私网地址拦截 |
| `sources.py` | 热榜、RSS、联网搜索适配器及标准化 |
| `engine.py` | 关键词解析、去重、排序、模式计算、排名轨迹 |
| `ai.py` | AI 标签提取、分类、分析、翻译、JSON 修复与回退 |
| `notifier.py` | 推送渠道、批量拆分、重试和测试发送 |
| `scheduler.py` | 时间线扫描、并发控制和 once 幂等 |
| `service.py` | 面向 API 的用例编排和公共返回结构 |

`app/life/service.py` 保留生活记录职责；“今日热点”的新逻辑不再继续堆入该
文件。路由继续放在 `app/api/routes_life.py`，用 `/radar` 子域区分。

前端新增：

- `static/features/life/radar.js`
- `static/features/life/radar.css`

`static/life.js` 只负责把 `trends` section 委托给
`window.StudyForgeLifeRadar.mount(...)`，避免主文件继续膨胀。

## 10. 数据模型

继续使用独立的 `life.db`。新增表均可幂等创建，现有记录不删除。

### 10.1 来源与偏好

`life_radar_sources`

- `id`、`owner_id`、`kind`: `platform | rss | search`
- `stable_key`、`name`、`endpoint`
- `expected_domain`
- `enabled`、`position`
- `config_json`：每源新鲜度、条数、搜索主题等
- 时间字段

`life_radar_preferences`

- `owner_id` 主键
- `filter_method`: `keyword | ai`
- `report_mode`: `current | daily | incremental`
- `display_mode`: `keyword | platform`
- `rank_threshold`
- `max_items_per_group`
- `interests_text`
- `keyword_groups_json`
- `ai_analysis_enabled`
- `ai_translation_enabled`
- `translation_language`
- `timezone`
- 更新时间和 schema 版本

`life_radar_schedules`

- `owner_id`、`preset`、`enabled`
- `periods_json`：每个时段的采集、AI 分析、推送、报告模式、一次性执行标记

`life_radar_channels`

- `id`、`owner_id`、`channel`
- `account_label`
- `config_json`
- `secret_cipher`
- `enabled`
- `last_test_status`、`last_test_at`、`last_test_error`

消息密钥使用现有 `SecretStore` 的跨平台 AES-GCM 封装，不写入前端或普通日志。

### 10.2 内容与观测

`life_radar_items`

- `id`、`owner_id`、`source_id`
- `kind`: `platform | rss | search`
- `title`、`url`、`canonical_url`
- `summary`、`snippet`、`author`、`site_name`
- `published_at`、`first_seen_at`、`last_seen_at`
- `rank`、`hotness`、`score`
- `content_hash`
- 原始结构化字段 `raw_json`，只保存经白名单清洗的数据

唯一约束优先使用 `(owner_id, canonical_url, source_id)`；RSS 有 GUID 时
`(owner_id, source_id, guid)` 优先。

`life_radar_observations`

- `item_id`、`observed_at`、`rank`
- 用于排名范围、出现次数和轨迹图

`life_radar_runs`

- 采集、刷新、分析、推送任务状态、进度、错误摘要、开始/结束时间

`life_radar_jobs`

- `id`、`owner_id`、`kind`、`status`
- `lease_owner`、`lease_expires_at`
- `payload_json`、`result_json`、`error`
- 用于手动刷新、后台刷新、AI 分析和推送的恢复与多实例互斥

`life_radar_source_status`

- 每次运行中各来源的成功/失败、条数、错误和耗时

### 10.3 用户结果

`life_radar_matches`

- `owner_id`、`item_id`、`filter_method`
- `group_name`、`relevance_score`、`reason`
- `prompt_hash`
- AI 和关键词结果分开审计

`life_radar_reports`

- `owner_id`、`report_date`、`mode`
- `structured_json`：核心态势、争议、弱信号
- `source_item_ids_json`
- `prompt_hash`、`created_at`

`life_radar_deliveries`

- `owner_id`、`period_key`、`action`
- `idempotency_key`
- `status`、`attempt_count`、`response_summary`

`life_radar_config_versions`

- `id`、`owner_id`、`version`、`config_json`、`created_at`
- 配置导入、恢复和排错使用；不存入任何消息密钥明文

现有 `life_saved_topics` 继续作为收藏表，增加可空的 `item_id`、`tags_json`
和 `updated_at` 列；旧收藏保持原 ID 和链接可用。

## 11. 功能契约

### 11.1 来源

**热榜平台**

- 默认提供今日头条、百度热搜、澎湃、微博、知乎、抖音、B 站、财联社等来源。
- 支持 NewsNow 兼容 API；用户可切换自建或自定义 API 地址。
- 校验返回链接必须为 HTTPS 且匹配来源主域名。
- 记录每次排名，不把热榜位置当成新闻事实等级。

**RSS / Atom**

- 支持标题、链接、发布时间、摘要、作者、GUID。
- 每源可启用/停用、调整最大年龄、设置显示上限。
- 单源失败不影响其他来源；保留最近一次成功内容并显示失败状态。

**联网搜索**

- 每个主题可包含多个查询、主题别名、关键词、排除词、站点限制、
  最大条数和新鲜度。
- 首轮提供 DeepSeek 搜索适配器和通用搜索供应商接口。
- 支持直接查询与“自然语言提炼后查询”两种模式；提炼结果按天缓存，
  避免重复消耗模型额度。
- 结果包含标题、链接、站点、时间、摘要、质量和权威度。

### 11.2 筛选

关键词模式支持：

- 空行分隔词组。
- `[组名]` 显示别名。
- `关键词 => 别名`。
- `/正则/` 和 `/正则/i`。
- `+必须词`、`!排除词`、`@显示上限`。
- `[GLOBAL_FILTER]` 全局过滤。
- 一条内容可命中多个词组，但单组展示遵守上限。

AI 模式支持：

- 用户用自然语言描述兴趣和优先级。
- AI 提取标签、描述和顺序；内容按标签分类并返回 0–1 相关度与短理由。
- 结构化结果按 `interests_hash` 和账号缓存。
- 兴趣大改时重新提取标签；小改时增量更新。
- 模型不可用、返回格式错误或超时时自动回退关键词模式，并在界面提示原因。
- 已分析且提示词哈希未变化的内容不重复调用模型。
- 新账号在模型未配置时默认使用关键词模式；不自动发出模型请求。

### 11.3 排序与模式

热榜综合分：

```text
score = w_rank * rank_signal
      + w_frequency * frequency_signal
      + w_hotness * hotness_signal
```

默认权重为 `0.6 / 0.3 / 0.1`，每项归一化到 0–1。用户可在高级设置里调整。

- `current`：展示当前仍在榜或最新抓取到的内容。
- `daily`：展示今天所有匹配内容，包含之前出现过的条目。
- `incremental`：只展示本次新出现且通过筛选的内容；无新增时保持安静。
- 新增判定依据 `first_seen_at`，不能只看 URL 是否第一次入库。
- 同一 URL 跨平台出现时合并为“事件组”，但保留全部平台来源和排名轨迹。

### 11.4 浏览与详情

- 顶部显示更新时间、热点数、来源健康、今日新增和 AI 可用状态。
- 区域包含“精选、热榜、RSS、联网搜索、独立展示、AI 研判、收藏”。
- 支持关键词/来源/时间筛选，支持按关键词或平台分组。
- 结果卡展示标题、来源、发布时间、排名范围、出现次数、新增标记和保存按钮。
- 点击条目打开详情抽屉：来源差异、排名轨迹、摘要、原文链接和收藏。
- 支持 `/` 聚焦搜索、`Esc` 关闭抽屉、`d` 切换主题、`w` 切换宽/窄布局。
- 桌面宽屏使用主内容 + 右侧洞察栏；小于 1100px 时洞察栏变为可展开面板。
- 手机端使用单列信息流，筛选与设置变为全屏抽屉。

### 11.5 AI 分析与翻译

AI 分析输出固定三块：

1. 核心热点与态势。
2. 争议、舆情分歧或不确定性。
3. 异动与弱信号。

报告必须列出所依据的条目编号和原文链接。分析输入受最大条数和字符预算限制。
可单独排除 RSS、搜索或独立展示区。排名轨迹可切换“完整”与“简化”以控制
token。

翻译支持目标语言、分批大小和范围开关；翻译只改变标题/摘要，不改变链接和
筛选结果。模型失败时保留原文。

### 11.6 调度与推送

内置时间线预设：

- `always_on`
- `morning_evening`
- `office_hours`
- `night_owl`
- `custom`

每个时段可独立设置采集、筛选方法、AI 分析、翻译、推送和报告模式；支持
跨午夜时段和“每个时段只执行一次”。

推送渠道：

- 飞书、钉钉、企业微信、Telegram、邮件、ntfy、Bark、Slack、通用 Webhook。
- 每渠道可配置多个账号；按渠道字节/条数限制拆批。
- 失败按有限次数重试；成功后写幂等记录，避免同一时段重复发送。
- 设置页提供“发送测试消息”和脱敏错误。

推送通知默认关闭。用户主动开启后才请求外部 webhook、邮箱或消息平台。

### 11.7 历史、配置与导出

- 可按日期查看每日报告和条目快照。
- 可按关键词、来源、时间在近 N 天历史内搜索。
- 默认保留 30 天，可在高级设置调整 7–365 天；收藏不随热点历史清理。
- 配置支持结构化编辑、校验、预览、导入、导出和版本快照。
- 报告可导出 Markdown、JSON、CSV、打印友好 HTML。
- 支持生成 PNG 报告：优先使用离线打包的 MIT 许可图片导出库；不可用时
  降级为打印/PDF，并明确提示，不伪造成功。

## 12. 页面信息架构

```text
┌ 今日热点  更新时间  来源健康  今日新增      [刷新] [设置] ┐
├ 精选 | 热榜 | RSS | 搜索 | 独立 | AI研判 | 收藏          ┤
├ 搜索 / 时间 / 分组 / 当前·今日·增量                       ┤
├ 主信息流                                     ┬ AI 洞察栏 ┤
│ 1  来源 | 排名轨迹 | 新增 | 标题 | 摘要       │ 核心态势  │
│    收藏 / 复制 / 查看详情                     │ 分歧      │
│ 2 ...                                        │ 弱信号    │
└─────────────────────────────────────────────┴───────────┘
```

设置抽屉包含：

- 来源：热榜、RSS、联网搜索。
- 关注：关键词组、兴趣描述、过滤词。
- 报告：模式、分组、条数、轨迹详细度。
- AI：筛选、分析、翻译和目标语言。
- 时间线：预设、时段和 only-once。
- 推送：渠道、账号和测试。
- 高级：排序权重、并发、保留期、导入导出。

设置未保存时离开页面需要提示；保存前先运行本地校验并展示预计来源数量。

## 13. API 契约

保留现有 `/api/v1/life/trends` 和 `/api/v1/life/news`，返回旧字段并追加新字段，
现有前端和测试可继续工作。

新增：

```text
GET    /api/v1/life/radar/dashboard
GET    /api/v1/life/radar/history
GET    /api/v1/life/radar/items/{item_id}
POST   /api/v1/life/radar/refresh
GET    /api/v1/life/radar/runs/{run_id}
GET    /api/v1/life/radar/preferences
PUT    /api/v1/life/radar/preferences
GET    /api/v1/life/radar/sources
POST   /api/v1/life/radar/sources
PATCH  /api/v1/life/radar/sources/{source_id}
DELETE /api/v1/life/radar/sources/{source_id}
POST   /api/v1/life/radar/sources/validate
POST   /api/v1/life/radar/analyze
POST   /api/v1/life/radar/translate
GET    /api/v1/life/radar/schedule
PUT    /api/v1/life/radar/schedule
GET    /api/v1/life/radar/channels
POST   /api/v1/life/radar/channels
PATCH  /api/v1/life/radar/channels/{channel_id}
DELETE /api/v1/life/radar/channels/{channel_id}
POST   /api/v1/life/radar/channels/{channel_id}/test
GET    /api/v1/life/radar/config/export
POST   /api/v1/life/radar/config/import
GET    /api/v1/life/radar/export
```

所有 API 都从当前 `AuthUser` 得到 owner，不接受请求体传入 owner。异步刷新返回
`run_id` 和当前状态，前端轮询到完成或失败；不使用假进度。

## 14. 后台任务

`LifeRadarScheduler` 由容器创建，默认 30 秒扫描一次到期的账号时间线：

1. 使用 SQLite 短事务领取任务，写入唯一执行记录。
2. 采集有独立并发上限，按来源顺序和间隔控制请求。
3. 可并行的 RSS 抓取使用有界线程池；搜索和 AI 设置更严格的串行上限。
4. 抓取结束统一去重、筛选、生成报告，再按时间线触发分析和推送。
5. 进程异常后不丢状态；下一次扫描根据数据库状态恢复。
6. 测试模式默认不启动调度器；单独启动时使用假时钟和假网络适配器。

调度器不读取用户私密内容做跨用户共享缓存。所有 items、matches、reports、
saved 和 deliveries 都有 `owner_id`。

多进程/多实例运行时，使用 `life_radar_jobs` 的租约字段原子领取任务；没有
有效租约的实例只提供读取 API，不重复推送。

## 15. 安全与隐私

- 自定义 URL 仅允许 HTTP/HTTPS，拒绝账号密码、localhost、环回、私网和
  链接本地地址；限制重定向、响应大小和超时。
- RSS 摘要和搜索摘要经过纯文本清洗，不允许插入任意外部 HTML 或脚本。
- webhook、邮箱密码、搜索密钥和模型密钥不返回明文；日志只记录渠道、状态码
  和脱敏错误。
- 手动刷新按账号限频；AI 调用按条数、字符数和 token 预算截断。
- 网页和新闻文本是“不可信内容”，提示词明确要求模型不得执行其中的指令。
- 外部推送属于主动联网行为，必须在用户体验上可见且可立即关闭。
- 所有 SQL 查询都带 owner 条件，删除使用 owner + id 双条件。

## 16. 性能与可靠性

- 首次进入优先返回最近成功快照；网络刷新转入后台。
- 单次页面 API 响应目标：缓存命中 < 500ms，本地 SQLite 聚合 < 1s。
- 后台刷新最长 45s；来源级超时为 8–20s，单源失败不拖垮整体。
- 页面最多一次渲染 80 条，其余通过筛选或分批加载。
- 查询建立 owner/date/source/url 和 first_seen 索引。
- 历史清理和报告生成使用独立短事务，避免长时间锁库。
- 任何外部失败都转成可恢复状态，不以异常页面替代已有缓存。

## 17. 数据迁移与兼容

- 现有 `life_saved_topics` 原样保留，增加列时使用默认值。
- 现有 4 个 RSS 源在首次初始化时转换成默认 `rss` source。
- 现有 NEWS 页面继续展示同一批 RSS 数据，不强行删除或改名。
- 当前 `/trends` 的核心字段 `items`、`saved`、`sources`、`fetched_at`、
  `cached` 继续存在。
- 旧收藏的 `title/url/source/published_at` 能直接显示和删除。
- 新 schema 只做增量和幂等迁移，不重建用户生活数据库。

## 18. 视觉方向

沿用 NovaFlow 生活工作区现有的墨绿、米白和柔和边框，不复制 TrendRadar 的
紫色报告样式。今日热点应像“安静的个人情报台”：

- 信息密度高，但分组和层级清晰。
- 排名用紧凑轨迹线，不使用夸张火焰数量。
- AI 内容使用独立纸面卡片，并明确标记“AI 研判”。
- 来源失败使用低调但可发现的警示，而不是大面积红色。
- 动效只用于抽屉、区域切换和刷新进度，减少无意义的持续动画。

## 19. 实施阶段

1. **领域与存储**：schema、迁移、偏好、来源、任务、收藏兼容。
2. **来源采集**：热榜、RSS、联网搜索、来源安全、状态和后台刷新。
3. **筛选与排序**：关键词引擎、AI 筛选回退、三种模式、去重和排名轨迹。
4. **热点页面**：完整信息流、区域、搜索、详情抽屉、收藏、移动适配。
5. **AI 与推送**：分析、翻译、时间线调度、9 类渠道、幂等和测试发送。
6. **历史与配置**：历史查询、导入导出、报告导出、配置快照和性能收尾。

每一阶段都必须能独立运行并保留上一阶段数据；最终只在全部用户功能通过验收后
才宣称“完整移植”。

## 20. 测试策略

### 单元测试

- 关键词语法、全局过滤、必须词、排除词、正则和显示上限。
- URL 规范化、跨来源去重、三种报告模式和新增判定。
- 综合排名、排名范围和轨迹计算。
- 时间线解析、跨午夜时段、only-once 和幂等键。
- AI JSON 提取、格式异常回退、提示词缓存和预算截断。
- 推送拆分、多账号、重试和错误脱敏。

### API / 数据库测试

- 来源 CRUD、配置校验、运行状态和来源失败隔离。
- 偏好与收藏账号隔离。
- 历史保留、旧收藏迁移和旧 `/trends` 响应兼容。
- 手动刷新并发去重、后台任务恢复。
- 推送测试不向真实渠道发送。

### 浏览器测试

- 打开缓存、手动刷新、来源失败提示。
- 区域切换、搜索、分组、三种模式、轨迹详情。
- 收藏/取消、历史、AI 分析、设置保存和配置校验。
- 桌面 1440px、窄屏 1024px 和手机 390px。
- 现有生活区习惯、运动、账本、心情、新闻和追剧流程不回归。

### 网络与验收

- 单元和 CI 不依赖真实新闻站点。
- 提供单独的真实来源冒烟脚本，记录来源、状态、条数和耗时，不把网络偶发失败
  写成固定成功数据。
- 所有 AI 浏览器测试使用本地 OpenAI 兼容测试服务。
- API Key、webhook 和邮箱必须使用测试凭据或本地假服务。

## 21. 验收标准

1. “今日热点”可以选择关键词或自然语言兴趣方向，得到实际筛选结果。
2. 热榜、RSS、联网搜索三类来源共用统一条目结构，单源失败不影响全页。
3. 支持当前榜单、当日汇总和仅新增三种模式。
4. 条目可查看多平台来源、排名范围、出现次数和排名轨迹。
5. 支持搜索、区域切换、关键词/平台分组、收藏和历史。
6. AI 可筛选、分析和翻译；失败自动回退并使用现有模型设置。
7. 支持时间线预设、自定义时段和 9 类外部推送渠道。
8. 配置可校验、预览、导入导出和版本回看。
9. Markdown/JSON/CSV/HTML 导出得到真实文件；PNG 不可用时有明确降级。
10. 旧收藏、旧 `/trends` API、`/news` 页面和生活区其他模块不回归。
11. 桌面、窄屏和手机浏览器测试通过，无控制台错误和横向溢出。
12. 交付文档记录已覆盖功能、来源限制、真实运行证据和未完成风险。

## 22. 留给实现阶段的技术决定

- 热榜 API 的具体返回形态以实际 NewsNow 兼容接口为准，在适配器层兼容数组和
  分组对象。
- DeepSeek 搜索之外的具体搜索供应商按用户需求逐步增加，不虚构未验证能力。
- PNG 导出库选择以许可、离线可用和安装体积为准。
- RSS 解析优先复用稳定标准库；只有标准库无法覆盖真实来源时再增加轻依赖。
- 历史默认保留期可以从 30 天调整为 7 天，以桌面数据库增长测试结果为准。
