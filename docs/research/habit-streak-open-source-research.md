# 习惯养成与打卡开源项目调研

> 调研日期：2026-12-04  
> 范围：辅助用户建立习惯、坚持、每日/月度打卡、连续天数与进度复盘的开源项目。  
> 来源：仅使用 GitHub 仓库 README、源码说明、许可证 API 和仓库元数据。Star 和更新时间是调研日快照。

## 结论先行

如果只给 StudyForge 选三个参考，我的排序是：

1. **Loop Habit Tracker**：最适合学习“习惯强度”和灵活频率。它不会因为漏掉一两天就把长期积累全部清零。
2. **Table Habit**：最适合学习跨平台、本地优先、WebDAV 同步、JSON 导入导出和克制但完整的界面。
3. **Streak**：最适合学习现代打卡 UX，包括补签、跳过、休假、月历、统计卡片和多类型习惯。

另外：

- **Habo** 值得学习“跳过不破坏连续记录”和端到端加密；
- **Neohabit** 值得学习“任意 X 次 / Y 天”的频率模型；
- **Habitica** 值得研究游戏化，但不建议把整套机制搬进 StudyForge；
- **Beaver Habits** 适合参考极简自托管；
- **HabitSync** 适合参考朋友挑战和外部通知；
- **HabitBuilder** 和 **Super Productivity** 适合参考如何把习惯与任务、统计集成。

## 核心项目对比

| 项目 | Star | 最近推送 | 许可证 | 平台/形态 | 核心特点 |
| --- | ---: | --- | --- | --- | --- |
| [Loop Habit Tracker](https://github.com/iSoron/uhabits) | 10,484 | 2026-10-22 | [GPL-3.0](https://github.com/iSoron/uhabits/blob/dev/LICENSE) | Android、离线 | 习惯强度、灵活频率、提醒、组件、CSV/SQLite 导出 |
| [Table Habit](https://github.com/FriesI23/mhabit) | 1,733 | 2026-12-01 | [Apache-2.0](https://github.com/FriesI23/mhabit/blob/main/LICENSE) | Flutter 全平台、离线优先 | 智能评分、WebDAV、分组、JSON 导入导出、Loop 迁移 |
| [Streak](https://github.com/InlitX/streak) | 1,319 | 2026-12-03 | [GPL-3.0](https://github.com/InlitX/streak/blob/main/LICENSE) | Android / Windows / Linux | 补签、休假、月历、数量习惯、提醒、专注计时、分享卡片 |
| [Habo](https://github.com/xpavle00/Habo) | 1,585 | 2026-11-16 | [GPL-3.0](https://github.com/xpavle00/Habo/blob/main/LICENSE) | Android / iOS，自托管同步 | 跳过不破连续、数字习惯、E2EE、生物识别、月历统计 |
| [Beaver Habits](https://github.com/daya0576/beaverhabits) | 1,869 | 2026-11-30 | [BSD-3-Clause](https://github.com/daya0576/beaverhabits/blob/main/LICENSE) | Web / Docker / PWA | 极简自托管、SQLite 或本地 JSON、API 生态 |
| [Neohabit](https://github.com/Vsein/Neohabit) | 295 | 2026-02-24 | [AGPL-3.0](https://github.com/Vsein/Neohabit/blob/main/LICENSE) | 自托管 Web / Docker / PostgreSQL | 任意 X 次 / Y 天、数字目标、自定义热力图、项目组合 |
| [Habitica](https://github.com/HabitRPG/habitica) | 14,349 | 2026-12-03 | [GPL-3.0 + 素材许可](https://github.com/HabitRPG/habitica/blob/develop/LICENSE) | Web / iOS / Android | RPG 游戏化、奖励、惩罚、组队、挑战 |
| [HabitSync](https://github.com/jofoerster/habitsync) | 350 | 2026-08-20 | [BSD-3-Clause](https://github.com/jofoerster/habitsync/blob/main/LICENSE) | 自托管 Web / PWA / Android | 朋友共享习惯、月度挑战、Apprise 通知 |
| [HabitBuilder](https://github.com/ofalvai/HabitBuilder) | 295 | 2026-12-02 | [Apache-2.0](https://github.com/ofalvai/HabitBuilder/blob/main/LICENSE) | Android、本地数据库 | 简洁打卡、完成率、总体热力图、导入导出 |
| [Super Productivity](https://github.com/super-productivity/super-productivity) | 24,328 | 2026-12-03 | [MIT](https://github.com/super-productivity/super-productivity/blob/master/LICENSE) | 全平台 / Web | 任务、时间追踪、休息提醒、专注、习惯和指标集成 |

## 逐个分析

### 1. Loop Habit Tracker

**做得好的地方**

- 习惯强度不是简单“断一天就归零”。README 明确说明，长期连续后偶尔漏掉几天不会把全部进度清零。
- 支持每日、每周 3 次、隔日等复杂频率，覆盖真实习惯场景。
- 每个习惯可以单独设置提醒，通知里就能完成或忽略。
- CSV 和 SQLite 导出，数据不被锁死。
- 完全离线、无账号、无广告，隐私边界非常清晰。

**不好的地方**

- 只提供 Android 客户端，跨设备体验弱。
- 视觉偏工具型，学习成本不高，但新鲜感和陪伴感有限。
- GPL-3.0，代码不适合直接复制进需要闭源分发的 StudyForge。

**StudyForge 可借鉴**

- 用“习惯强度/稳定度”而不是只看“连续天数”。
- 允许每周 X 次、隔日、指定星期等频率。
- 对长期用户友好：漏一天是扣分，不是全部作废。

### 2. Table Habit

**做得好的地方**

- 覆盖 Android、iOS、Windows、macOS、Linux，且离线优先。
- WebDAV 同步意味着用户可以接 Nextcloud 或自己的服务器，不被单个服务锁死。
- 同时提供智能评分、成长曲线、习惯分组、自定义颜色、JSON 导入导出和 Loop 数据迁移。
- Apache-2.0，许可证对二次开发比 GPL/AGPL 更友好。
- 不需要账号、无遥测、无广告。

**不好的地方**

- 功能面较广，新用户可能需要时间理解“智能评分”与普通连续天数的区别。
- 主要依赖个人维护者，产品能力多但社区治理规模有限。
- WebDAV 对普通学生仍有配置门槛。

**StudyForge 可借鉴**

- 本地优先的数据模型，以及 JSON 导入/导出作为基本能力。
- 将习惯分组、颜色与统计作为进阶功能，不抢首屏主操作。
- 用“成长趋势”替代单纯的红火连胜。

### 3. Streak

**做得好的地方**

- 打卡动作极短：首页、组件、通知都可以一键完成。
- 明确支持补签、跳过、休假模式，能把“计划暂停”与“失败”区分开。
- 支持普通习惯、戒除习惯和数量习惯，并提供日/周/月频率、指定星期、每 N 天。
- 有月历、整年活动图、连续演化、完成率、习惯强度、最佳时段和可分享进度卡。
- 可导入 Loop、HabitKit、Habitica、HabitBull 等数据。

**不好的地方**

- 功能非常丰富，容易从“打卡”膨胀成一整套时间管理产品。
- Android、Windows、Linux 多端意味着不同平台质量不完全一致；README 也提示 Linux 仍较新。
- GPL-3.0，适合学习交互，不适合直接搬代码。

**StudyForge 可借鉴**

- 补签、跳过、休假应该是一等状态，而不是简单的“完成/未完成”。
- 今日视图只露出今天需要完成的习惯，整月数据放到统计页。
- 可以让用户生成进度卡，但默认不公开个人数据。

### 4. Habo

**做得好的地方**

- 隐私设计清晰：本地加密、零知识同步、自托管 Supabase。
- 支持是/否、数字、跳过三种完成类型，跳过不会破坏连续记录。
- 打卡可写文字备注，适合记录“为什么今天没做”。
- 有生物识别、归档、数据导出、月历和趋势统计。
- Android 和 iOS 的产品完成度较高，商店评分也有参考价值。

**不好的地方**

- GPL-3.0。
- 自托管同步依赖 Supabase，普通用户自行搭建门槛较高。
- 主要是单人维护，功能扩展速度受个人精力限制。

**StudyForge 可借鉴**

- 跳过状态必须有，且不应扣掉已完成的历史。
- 日记/备注跟打卡绑定，避免用户只得到一个没有上下文的勾。
- 隐私敏感数据应由用户决定是否跨设备同步。

### 5. Beaver Habits

**做得好的地方**

- 极简、目标明确：只做习惯本身，不把目标、任务、项目管理全部塞进来。
- 自托管方便，支持 SQLite 数据库或本地 JSON 文件。
- BSD-3-Clause，修改和集成约束相对少。
- API、Home Assistant、iOS 客户端等周边生态是亮点。

**不好的地方**

- 刻意不做 Goals，因此无法表达“本月读 100 页”“每周运动 3 次”等目标型习惯。
- 没有原生移动端，依赖 PWA 或第三方客户端。
- 维护和功能节奏相对稳健，但产品能力不如大型应用丰富。

**StudyForge 可借鉴**

- 打卡页应该快速完成一件事，不要首屏塞入过多分析。
- 自托管时优先 SQLite 或简单文件存储，降低部署成本。

### 6. Neohabit

**做得好的地方**

- 频率模型最灵活：任意 X 次 / 任意 Y 天，不强制所有习惯按天计算。
- 支持数字目标和多次打卡，适合喝水、阅读页数、训练组数等量化习惯。
- 提供多种热力图、项目组合和技能树，适合长期规划。
- 多账号、自托管、桌面和移动浏览器都能用。

**不好的地方**

- AGPL-3.0，直接并入网络服务时要认真评估开源义务。
- 依赖 PostgreSQL 和 Docker，部署比 SQLite 项目复杂。
- 最近一次推送是 2026-02-24，更新节奏慢于其他活跃项目。
- 项目、技能树、热力图都较复杂，容易把新用户淹没。

**StudyForge 可借鉴**

- 支持“每 7 天完成 3 次”，而不是只允许每天打卡。
- 对数量型习惯保留目标和当前值，不一定需要多套技能树。

### 7. Habitica

**做得好的地方**

- 游戏化最成熟：等级、生命值、金币、装备、组队和挑战。
- 对需要外部激励的用户，反馈明显，长期社区也较大。
- 项目仍在活跃维护。

**不好的地方**

- 游戏化机制重，用户容易从“养成习惯”转去“经营角色”。
- 失败会扣生命值，可能给焦虑用户带来额外压力。
- 技术栈和业务范围都较大，不适合作为轻量习惯模块的底座。
- 许可证复杂：代码 GPL-3.0，HabitRPG 素材采用 CC-BY-NC-SA 3.0；不能直接把美术资产用于商业产品。
- README 明确不接受 AI 生成代码提交，并有贡献暂停说明。

**StudyForge 可借鉴**

- 可以借鉴“完成后的即时正反馈”和“阶段成就”。
- 不建议照搬扣血、惩罚、装备和经济系统。
- 对大学生来说，学习与生活习惯更适合温和反馈，而不是强惩罚。

### 8. HabitSync

**做得好的地方**

- 社交不是简单排行榜，而是共享习惯、朋友挑战和成就。
- 支持每日、每周、每月、自定义间隔、特定星期和负向习惯。
- Apprise 通知可接 80+ 服务，适合后续接入邮件、Discord、Home Assistant。
- API-first、Docker 自托管、PWA 和 Android App。

**不好的地方**

- 部署、认证和移动客户端配置明显比个人打卡应用复杂。
- 社交功能可能带来攀比和隐私压力，并非所有学生需要。
- 移动端仍在开发，版本需要与服务端保持一致。

**StudyForge 可借鉴**

- 将来可以加入“学习搭子/宿舍小组”的共享打卡，但必须默认私密。
- 通知渠道可以后置，先把站内提醒和权限做好。

### 9. HabitBuilder

**做得好的地方**

- 功能克制：打卡、进度、完成率、总体热力图、导入导出、归档。
- Apache-2.0，代码组织、模块分层和测试方式适合工程参考。
- Android Compose + Room，本地存储清晰。
- 首页不会因为统计功能过多而妨碍打卡。

**不好的地方**

- README 没强调跨设备同步和灵活频率，功能偏向简单每日习惯。
- 平台只有 Android。
- 统计有深度但陪伴感和社交不足。

**StudyForge 可借鉴**

- 适合作为 StudyForge 当前“月度打卡”的功能底线：简单、清楚、可靠。
- 把“归档旧习惯”保留下来，不要删除历史。

### 10. Super Productivity

**做得好的地方**

- 非常成熟，MIT 许可证，离线优先、全平台。
- 把习惯提醒与任务、日程、专注计时、时间记录结合，用户不用切换工具。
- 有休息提醒、反拖延、专注模式和指标。
- 同步支持 WebDAV、Dropbox 和自托管 SuperSync。

**不好的地方**

- 核心是任务与时间管理，不是纯习惯打卡。
- 功能体量很大，学习成本高。
- “习惯”更多是产品理念和提醒机制，不如 Loop/Streak 那样围绕习惯统计设计。

**StudyForge 可借鉴**

- 习惯应该与学习任务、锻炼、心情记录互相连接，但不必复制全部项目管理。
- 休息提醒和专注计时可以成为“学习习惯”的自然延伸。

## 功能覆盖对照

图例：`✓` README 明确支持；`△` 部分支持；`—` 未见明确说明。

| 项目 | 每日打卡 | 灵活频率 | 补签 | 跳过/休假 | 提醒 | 跨端同步 | 数字/多次 | 导出/导入 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Loop | ✓ | ✓ | △ | — | ✓ | — | △ | ✓ |
| Table Habit | ✓ | △ | △ | — | △ | ✓ WebDAV | ✓ | ✓ |
| Streak | ✓ | ✓ | ✓ | ✓ | ✓ | — | ✓ | ✓ |
| Habo | ✓ | △ | △ | ✓ | ✓ | ✓ E2EE | ✓ | ✓ |
| Beaver | ✓ | — | △ | — | — | 自托管 | △ | △ |
| Neohabit | ✓ | ✓ | △ | — | — | 自托管 | ✓ | △ |
| Habitica | ✓ | ✓ | — | — | ✓ | ✓ | △ | ✓ |
| HabitSync | ✓ | ✓ | △ | — | ✓ | 自托管 | △ | △ |
| HabitBuilder | ✓ | △ | △ | — | — | — | — | ✓ |
| Super Productivity | ✓ | △ | — | — | ✓ | ✓ | △ | ✓ |

## 对 StudyForge 的建议

### 当前实现还缺什么

StudyForge 已有自定义习惯、整月点选、月度次数和连续天数，但仍是“每天二选一”的简单模型。调研后看，以下几项不是锦上添花，而是习惯产品的核心表达：

1. **频率规则**：每天、指定星期、每周 X 次、每 N 天、每 Y 天完成 X 次。
2. **例外状态**：完成、跳过、休假、未完成必须分开。跳过和休假不能破坏连续记录。
3. **习惯强度/完成率**：连续天数适合即时反馈，但长期坚持更适合看完成率和衰减后的稳定度。
4. **打卡备注**：长按或展开填写一句“为什么没做/今天做了什么”。
5. **提醒**：没有提醒的打卡工具需要用户主动想起它，留存会较低。
6. **导出与归档**：用户应能导出数据，旧习惯应归档而不是删除。

### 建议优先级

**P0：先把“真实习惯”模型做对**

- 新增 `schedule_type`、`target_count`、`period_days`、`weekdays`；
- 每日状态从布尔值扩展为 `done / skipped / vacation / missed`；
- 月度格子与连续天数按频率计算，而不是一律按自然日；
- 补签可填备注。

**P1：提高每天愿意打开的概率**

- 今日习惯清单只显示今天需要做的项目；
- 一键打卡和长按补记录；
- 每周完成率与最简单的一条趋势；
- 站内提醒/桌面通知，可设置每项习惯的时间。

**P2：做 StudyForge 的差异化**

- 学习习惯可以和“专注计时、今日任务、成长档案”关联；
- 运动习惯可以复用每日锻炼数据；
- 打卡备注可以和心情日记互相引用；
- 成就以“稳定坚持、课程复习完成、运动达标”为主，避免变成游戏经济。

### 不建议照搬

- 不建议照搬 Habitica 的生命值惩罚和装备经济；
- 不建议第一版加入朋友排行、挑战和公开分享；
- 不建议用连续天数作为唯一主指标；
- 不建议为了功能丰富把打卡做得层层展开，主操作必须保持一键完成；
- 不建议直接复制 GPL-3.0 或 AGPL-3.0 项目代码。

## 许可证边界

- Apache-2.0：Table Habit、HabitBuilder，适合做代码级设计参考；
- BSD-3-Clause：Beaver Habits、HabitSync，集成限制较少；
- MIT：Super Productivity，适合参考工程结构；
- GPL-3.0：Loop、Streak、Habo、Habitica 代码，直接并入并分发需评估 GPL 义务；
- AGPL-3.0：Neohabit，网络服务场景还需评估远端源码提供义务；
- Habitica 的代码和素材许可不同，角色、装备和美术素材尤其不能按代码许可证直接复用。

## 最终推荐

StudyForge 最合适的组合不是“抄一个 App”，而是：

- **Loop 的数据观**：习惯要允许偶尔失误，长期稳定比脆弱的连胜更重要；
- **Streak 的交互观**：补签、跳过、休假、提醒、月历必须清楚；
- **Table Habit 的工程观**：本地优先、跨端同步可选、导入导出完整；
- **StudyForge 自己的场景优势**：把习惯和学习、运动、心情连接起来，而不是做第十个孤立打卡软件。
