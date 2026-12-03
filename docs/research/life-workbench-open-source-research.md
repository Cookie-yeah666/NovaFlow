# 个人生活工作台开源项目调研

> 调研日期：2026-12-03  
> 目标：为 StudyForge 新增的“生活”工作区寻找可借鉴的开源产品、模块设计与许可证边界。  
> 数据口径：GitHub 仓库 README、源码说明、仓库元数据与许可证。Star 和更新时间会变化，以下数值仅代表调研日快照。

## 结论先行

目前没有找到一个成熟、维护活跃、同时完整覆盖“月度打卡、每日锻炼、记账、心情日记、热点新闻、追剧分享”的单一开源项目。更合适的路线是：

1. 用 **OneBench** 借鉴“模块注册 + 首页组件 + 本地优先 + 配置驱动”的产品底座；
2. 用 **Grow-with-Time** 借鉴习惯、专注、心情、账本之间的真实记录闭环和桌面交互；
3. 用 **Edi Life OS** 借鉴多工作区统一总览和自托管实现；
4. 用 **Continuum-Home** 借鉴账本、媒体观看清单与 AI/MCP 接入；
5. 用 **Actual Budget** 和 **Loop Habit Tracker** 分别校准记账与习惯领域的专业交互，不直接复制整套产品。

StudyForge 不建议 fork 任何一个完整前端。现有产品边界、账号、导航、本地数据和桌面能力都已经形成自己的结构，直接整包合并会带来技术栈、许可证和数据模型冲突。应提取领域模型、交互模式和少量本仓库可兼容的实现。

## 候选项目对比

| 项目 | Star | 最近推送 | 许可证 | 定位与技术边界 | 最值得借鉴 |
| --- | ---: | --- | --- | --- | --- |
| [OneBench](https://github.com/diyiwuyan/onebench) | 19 | 2026-12-02 | [MIT](https://github.com/diyiwuyan/onebench/blob/main/LICENSE) | 本地优先、配置驱动的个人工作台；单文件 HTML、PWA、新标签页共用运行时；README 说明 51 个模块和 15 套场景包 | 模块注册表、首页小组件画布、场景包、本地数据边界、RSS 快照 |
| [MiniDesk](https://github.com/cosolar/minidesk) | 2 | 2026-11-20 | [MIT](https://github.com/cosolar/minidesk/blob/main/LICENSE) | Vue 3 + Spring Boot 3 + SQLite/MySQL；明确分为工作、学习、生活三板块；生活域有记账、纪念日、日记、相册、联系人 | 三板块信息架构、生活域页面拆分、统一首页 |
| [Grow-with-Time](https://github.com/xiaolongoba-java/Grow-with-Time) | 15 | 2026-11-03 | [Apache-2.0](https://github.com/xiaolongoba-java/Grow-with-Time/blob/main/LICENSE) | Tauri 2 + React + SQLite，本地优先桌面端；习惯、专注、心情、账本、复盘形成闭环 | 习惯补录、心情日记、月度预算、无痕模式、桌面快捷记账 |
| [Hermes Life OS](https://github.com/Lethe044/hermes-life-os) | 247 | 2026-11-26 | [MIT](https://github.com/Lethe044/hermes-life-os/blob/main/LICENSE) | Python 本地优先个人 OS；跟踪心情、睡眠、运动、习惯、支出、饮食、阅读等；通过 Agent 做关联分析 | 跨域生活时间线、心情/运动/支出关联、个人洞察边界 |
| [Edi Life OS](https://github.com/edrisranjbar/lifeos) | 130 | 2026-11-28 | [MIT](https://github.com/edrisranjbar/lifeos/blob/main/LICENSE) | PHP + MySQL 自托管 Life OS；习惯、目标、财务、专注、看板和笔记共十个工作区，并提供 MCP | 总览页、多工作区统一导航、月度/周度复盘 |
| [Super Productivity](https://github.com/super-productivity/super-productivity) | 24,293 | 2026-12-02 | [MIT](https://github.com/super-productivity/super-productivity/blob/master/LICENSE) | 成熟的离线优先任务、时间追踪与日常规划工具 | 本地持久化、任务/专注计时、稳定的大规模前端交互 |
| [Loop Habit Tracker](https://github.com/iSoron/uhabits) | 10,479 | 2026-10-22 | [GPL-3.0](https://github.com/iSoron/uhabits/blob/master/LICENSE) | Android 长期习惯追踪应用 | 月度习惯热力图、连续天数、频率目标的交互设计 |
| [Actual Budget](https://github.com/actualbudget/actual) | 30,610 | 2026-12-02 | [MIT](https://github.com/actualbudget/actual/blob/master/LICENSE) | 本地优先个人财务应用 | 账户、交易、预算和分类模型；账本数据校验 |
| [HomeHub](https://github.com/surajverma/homehub) | 1,259 | 2026-11-28 | [MIT](https://github.com/surajverma/homehub/blob/main/LICENSE) | 私有、自托管家庭工作台；共享日历、购物清单、家务、家庭支出、菜谱等 | 家庭生活组件、可开关模块、删除恢复与自托管部署 |
| [Continuum-Home](https://github.com/fal3n-4ngel/Continuum-Home) | 30 | 2026-11-30 | [MIT](https://github.com/fal3n-4ngel/Continuum-Home/blob/main/LICENSE) | Node/Firebase 自托管个人仪表盘；支出、订阅、投资组合、影视/动漫/书籍观看清单；提供 MCP/OpenAPI | 账本与片单的产品组合、媒体进度、AI 接口边界 |
| [Desklight / student-life-dashboard](https://github.com/py-amine/student-life-dashboard) | 8 | 2026-04-28 | 无许可证声明 | HTML/CSS/JS + LocalStorage；任务、预算、心情、日记、学习模块 | 轻量学生生活首页与卡片布局；仅可作视觉灵感，不能复制代码 |

## 六类目标功能覆盖

图例：`✓` 明确支持，`△` 部分支持或需要组合实现，`—` 未见明确支持。

| 项目 | 月度打卡/习惯 | 每日锻炼 | 记账 | 心情日记 | 热点/新闻 RSS | 影视追剧 |
| --- | --- | --- | --- | --- | --- | --- |
| OneBench | ✓ | △ | ✓ | △ | ✓ | — |
| MiniDesk | ✓ | — | ✓ | ✓ | — | — |
| Grow-with-Time | ✓ | — | ✓ | ✓ | — | — |
| Hermes Life OS | ✓ | ✓ | ✓ | ✓ | — | — |
| Edi Life OS | ✓ | — | ✓ | — | — | — |
| Super Productivity | ✓ | — | — | — | — | — |
| Loop Habit Tracker | ✓ | — | — | — | — | — |
| Actual Budget | — | — | ✓ | — | — | — |
| HomeHub | △ | — | ✓ | — | — | — |
| Continuum-Home | — | — | ✓ | — | — | ✓ |
| Desklight | — | — | ✓ | ✓ | — | — |

覆盖结论：

- **习惯/打卡** 和 **记账** 最容易被复用，成熟参考最多；
- **运动** 与 **心情** 通常依附于个人健康/生活 OS，独立成熟项目较少；
- **新闻/RSS** 最好复用模块化工作台中的聚合方式，不要将抓取逻辑绑死在某个生活模块；
- **追剧分享** 与记账同时出现得较少，Continuum 的产品组合最接近；
- 用户希望的是一个组合式生活入口，而不是再复制一个单点工具。

## 最推荐的三个参考

### 1. OneBench：最适合作为架构参考

OneBench 的 README 把工作台描述为配置驱动、本地优先的底座，使用 `workspace.json` 保存首页布局，模块有数据边界、来源、版本和权限声明。它同时输出本地 HTML、PWA 和新标签页，并提供日历、习惯打卡、财务月结、RSS 资讯等模块。

建议借鉴：

- 建立 `life` 模块注册表，而不是把八个功能硬编码进一个页面；
- 每个模块声明 `module_id`、数据来源、是否联网、是否允许 AI 读取；
- 首页组件支持显示/隐藏和排序，保存到当前账号偏好；
- 热点和新闻读取公开 RSS 快照，展示标题、来源、发布时间和原文链接；
- 断网时保留最近缓存，但明确标记缓存时间。

不建议照搬：

- 单文件 HTML 与职业包体系不适合直接替换 StudyForge 现有 Web/Desktop 双端；
- 其项目规模和社区验证仍较轻，不能把 README 中的“已实现”直接等同于生产级稳定性。

### 2. Grow-with-Time：最适合借鉴生活记录闭环

这个项目与用户目标最接近的部分是习惯、专注、心情、账本和复盘：习惯支持补录和请假，心情日记支持隐私模式，账本支持月度预算、分类、趋势与快捷记账，并明确区分“记录”和“成长目标”。

建议借鉴：

- 一条打卡同时关联习惯、连续天数与月度统计；
- 运动记录保留类型、时长、强度，不用“完成/未完成”吞掉差异；
- 记账提供全局“记一笔”，但显示前必须确认分类和账户；
- 心情记录默认私密，AI 分析必须由用户单独开启；
- 统计只从真实记录计算，不使用演示数据补齐趋势。

不建议照搬：

- Tauri 本地 SQLite 的数据库和备份实现与 StudyForge 现有后端不同；
- 桌面组件、壁纸和系统托盘属于另一套产品边界，不应借生活模块扩张。

### 3. Continuum-Home：最适合参考“记账 + 追剧”

Continuum 将支出、订阅、财务健康、投资组合、影视/动漫/书籍清单放进一个仪表盘，并通过 MCP/OpenAPI 向 AI 暴露数据。

建议借鉴：

- 追剧条目使用“想看 / 在看 / 看完 / 弃剧”状态，而不是单一收藏；
- 影视条目记录平台、季集进度、评分、短评和推荐理由；
- 分享卡片只展示用户选择公开的字段；
- 财务与片单分离权限，避免 AI 在一次会话中同时读取过多敏感域。

不建议照搬：

- 它依赖 Firebase 配置和自有加密密钥，与 StudyForge 的账号体系、本地数据策略不同；
- 投资组合、银行/支付连接不在本次生活工作台的 MVP 边界内。

## 建议的 StudyForge 生活 MVP

### P0：先让生活入口产生真实价值

1. **生活总览**：今日打卡、运动、支出、心情各一个快速入口；没有记录时显示空状态，不展示示例统计。
2. **月度打卡**：月历 + 连续天数 + 自定义频率；支持补录并记录原因。
3. **每日锻炼**：类型、时长、强度、备注；周活动量按真实记录汇总。
4. **记账本**：收入/支出、分类、账户、月度预算、余额；支持 CSV 导入导出。
5. **心情日记**：心情/能量评分、睡眠、正文、标签；默认仅本人可见。

### P1：让记录可以回看

1. 统一生活时间线，把打卡、运动、记账、心情按日期聚合；
2. 月度、周度趋势与完成率，明确统计口径；
3. 生活数据导出、备份和删除；
4. 移动端快速记录，减少从首页到录入的步骤。

### P2：加入内容型模块

1. **今日热点 / 新闻热点**：使用公开 RSS 或合规内容 API，保存标题、来源、时间、链接和摘要；
2. **追剧分享**：片单状态、进度、评分、短评，生成可撤回的分享卡片；
3. **AI 生活回顾**：默认关闭，需用户选择允许读取的数据域；
4. **跨模块洞察**：例如睡眠与心情、运动与专注的变化，但先展示相关性，不输出因果结论。

## 数据与产品边界

- 账本和心情属于敏感数据，默认不用于公开分享，不自动发送给模型；
- 新闻只保存可核验元数据和用户自己的笔记，避免抓取并持久化完整受版权保护正文；
- 影视元数据如接入 TMDB、Trakt 等，需要遵守对应 API 条款、署名和缓存限制；
- RSS 订阅应保留来源和原文链接，并设置刷新失败提示；
- 所有趋势、连续天数、预算余额和完成率必须来自真实记录；
- 模块删除或停用不能静默删除历史数据，应提供归档、导出和恢复路径。

## 许可证提醒

- MIT 项目通常便于修改和商用，但仍需保留版权与许可证声明；
- Loop Habit Tracker 使用 GPL-3.0。若把代码直接并入 StudyForge 并分发，需要评估整个分发物的 GPL 义务，建议只参考交互，不复制代码；
- Monica 使用 AGPL-3.0，网络服务分发场景还会触发源码提供义务；它与本次功能也不匹配，不建议采用；
- Desklight 仓库当前未声明许可证。没有明确授权时不能复制、修改或再分发其代码，只能查看并重新设计；
- 任何第三方项目代码进入 StudyForge 前，都应记录来源、版本、许可证和修改内容。

## 推荐落地顺序

1. 先做 **月度打卡 + 每日锻炼 + 心情日记**，三者可共用日期、标签、备注和私有设置；
2. 再接 **记账本**，单独设计金额、币种、账户和预算，避免把所有记录都塞进一张通用表；
3. 最后做 **新闻热点 + 追剧分享**，因为它们依赖联网、内容合规和公开/私密字段；
4. 首页始终只展示真实汇总；未接入模块继续显示“待接入”，不生成伪数据。
