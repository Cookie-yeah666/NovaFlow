# 实习招聘模块前端证据与复用判断

调研日期：2026-12-01  
范围：用户给出的 17 个 GitHub 仓库中的前端能力  
边界：本文件不是正式产品实现，未修改 StudyForge 业务代码

## 1. 证据分级

- **实测页面**：本次使用 Playwright 打开公开站点并截图。
- **仓库真实截图**：图片由项目仓库维护，README 或源码引用明确；不等于本次重新运行。
- **源码但无截图**：只确认存在页面与交互代码，不声称页面已经成功运行。
- **无前端**：项目是命令行、MCP、采集器或数据模块。

所有截图只作为公开页面/仓库页面的视觉证据。标记为“设计示例数据”的页面不能冒充真实招聘数据。

## 2. 总表

| 项目 | 前端证据 | 技术栈 | 主要页面 | 对 StudyForge 的价值 |
|---|---|---|---|---|
| [Bynlk/JobHunter](https://github.com/Bynlk/JobHunter) | 源码；未发现仓库截图 | Flask + Vue 3 CDN + Bootstrap | 岗位搜索、侧栏筛选、公司/地区/薪资、爬虫状态、导出 | 国内地点树与多维筛选逻辑值得小改；视觉普通 |
| [mengxi111/career-agent](https://github.com/mengxi111/career-agent) | README 真实截图 | Flask 静态报告 + 原生前端 | 校招总览、评分、公司/平台/届别筛选、投递表 | 国内计算机校招字段和表格结构最贴近；框架不是复用重点 |
| [strelov1/freehire](https://github.com/strelov1/freehire) | 公开站点实测截图 | Go + Svelte 设计系统 | 全局搜索、技能/地区入口、实时岗位、来源指标 | 搜索优先和来源透明度强；不适合直接搬代码 |
| [Druvo/stillopen](https://github.com/Druvo/stillopen) | 公开站点与仓库截图 | Django + Next.js/React | 仪表盘、列表/看板、岗位状态、来源、AI 设置 | 求职跟踪和“是否仍开放”表达很成熟；产品过重 |
| [nturl/openapply](https://github.com/nturl/openapply) | 公开站点与仓库截图 | Node/TypeScript + 原生本地 UI | AI 审批、真实表单预览、事实校验、投递流程 | AI 结果可核验与人工确认的设计值得借鉴 |
| [VincenzoImp/openings-job-search](https://github.com/VincenzoImp/openings-job-search) | 仓库真实截图 | Django REST + React/Vite | 三栏岗位列表/详情、来源健康、申请跟踪、Agent 状态 | 岗位浏览页与来源页最适合作为交互参考 |
| [Shailendra53/job-finder](https://github.com/Shailendra53/job-finder) | 源码；无截图 | Flask + Jinja + Tailwind | 总览、岗位列表、详情、个人档案 | 页面结构简单，但视觉和字段不够针对实习 |
| [Mahmoud-Eltabakh/jobot](https://github.com/Mahmoud-Eltabakh/jobot) | 源码；无截图 | FastAPI + Jinja + HTMX | 表格、看板、筛选栏、任务队列、设置 | 后端语言最接近；前端形态偏个人求职管理工作台 |
| [tenltrist/job-hunt](https://github.com/tenltrist/job-hunt) | 无前端 | Node MCP | 多来源搜索工具 | 无 UI 可复用；采集/工具契约需另行验证 |

其余候选主要是 ATS 采集、标准化或命令行项目，不提供可比较的产品前端：

- `jobspipe/ats-job-apis`
- `udaninn/career-page-job-monitor`
- `GetAnything-1/ats-jobs-scraper`
- `ctriolab/ats-jobs`
- `mherzog4/job-boards`
- `XploY04/jobs.ai`
- `kalil0321/ats-scrapers`

这些项目即使有 logo、流程图或终端输出，也不能作为“真实招聘前端”截图。

## 3. 真实证据与页面分析

### 3.1 Career Agent：最贴近国内校招信息表

证据：

- [仓库](https://github.com/mengxi111/career-agent)
- [真实面板截图](https://github.com/mengxi111/career-agent/blob/main/docs/screenshots/dashboard.png)
- 本地证据：`docs/research/internship_ui_evidence/career-agent-dashboard.png`

页面结构：

```text
侧栏：届别 / 今日新增 / 公司排行 / 往届 / 投递记录
顶部：岗位总数 / 企业数 / 高匹配数 / 隐藏数
主区：高匹配区 + 全部岗位表
表格：公司 / 岗位 / 匹配度 / 地点 / 平台 / 操作
```

优点：

- “27 届校招”“平台”“匹配度”“我投了”都是国内学生马上能懂的字段；
- 表格信息密度高，适合一次扫很多岗位；
- 筛选入口贴近列表，适合计算机实习岗位；
- 有清晰的高匹配区与全部岗位区分。

缺点：

- 设计偏工具后台，缺少岗位详情阅读区；
- 表格在手机端会挤压；
- 没有自然语言找岗界面；
- AI 匹配结果主要是分数，解释深度不足。

适合 StudyForge：

- 设计参考优先级最高；
- 不能直接搬 Flask/静态报告页面；
- 可借鉴岗位表列、匹配分层、国内字段和状态操作；
- 用现有 HTML/CSS/JS 重做为可响应式列表。

### 3.2 Openings：最清晰的岗位浏览骨架

证据：

- [仓库](https://github.com/VincenzoImp/openings-job-search)
- [真实岗位页截图](https://github.com/VincenzoImp/openings-job-search/blob/main/docs/images/jobs.png)
- [真实来源页截图](https://github.com/VincenzoImp/openings-job-search/blob/main/docs/images/sources.png)
- 本地证据：`docs/research/internship_ui_evidence/openings-jobs.png`
- 本地证据：`docs/research/internship_ui_evidence/openings-sources.png`

页面结构：

```text
左侧：全局导航
中栏：New / Dismissed / All、搜索、筛选、按日期分组的岗位列表
右栏：当前岗位详情、来源、申请入口、笔记与历史
独立页：每个来源的检查时间、发现数、shortlist、applied
```

优点：

- 三栏结构让“扫列表”和“读详情”同时发生；
- 薪资、地点、来源、发布时间在详情顶部集中出现；
- 键盘操作和分页清晰；
- 来源页的“上次检查 / 找到 / 应用”信息非常适合 StudyForge 的数据健康模块。

缺点：

- React + TypeScript + Vite，不能直接替换现有原生前端；
- 功能偏全球招聘，不包含中国实习常见的届别、每周天数、到岗时间；
- 信息层级在笔记本小屏上容易拥挤。

适合 StudyForge：

- 这是方案 A 的主参考；
- 三栏结构可降为“筛选 + 列表 + 可展开详情”；
- 来源健康页可直接借鉴信息结构，不必搬 React 代码。

### 3.3 StillOpen：求职状态和来源透明度最成熟

证据：

- [仓库](https://github.com/Druvo/stillopen)
- [公开站点](https://stillopen.rnd.place)
- [真实列表截图](https://github.com/Druvo/stillopen/blob/main/docs/images/dashboard.png)
- [真实看板截图](https://github.com/Druvo/stillopen/blob/main/docs/images/board.png)
- 本地证据：`docs/research/internship_ui_evidence/stillopen-live.png`
- 本地证据：`docs/research/internship_ui_evidence/stillopen-dashboard.png`
- 本地证据：`docs/research/internship_ui_evidence/stillopen-board.png`

优点：

- 岗位状态“Open / Closed”、匹配分、投递阶段在列表中可直接理解；
- 右侧“下一步”和本周数据让工具具有持续使用理由；
- 列表/看板切换自然；
- README 明确标记截图为虚构 demo 数据，没有把演示当真实岗位。

缺点：

- 首页较长，产品功能远超当前需求；
- English-only；
- Next.js、React、DnD、Tailwind 依赖明显超出 StudyForge 当前前端；
- 默认是完整求职 CRM，不是轻量实习聚合。

适合 StudyForge：

- 借鉴岗位状态、来源可信度、收藏/投递阶段；
- 不采用整页仪表盘和看板作为首期首页；
- 后期若做投递管理，可参考其列表/看板切换。

### 3.4 Freehire：搜索和来源透明度最强

证据：

- [仓库](https://github.com/strelov1/freehire)
- [公开站点实测](https://freehire.me)
- 本地证据：`docs/research/internship_ui_evidence/freehire-live.png`

页面结构：

```text
首屏：地点 + 岗位搜索
技能/地区快捷入口
实时岗位与来源规模
AI 助手和浏览器扩展说明
最新岗位列表
```

优点：

- 打开后立刻知道这是搜索工具，克制清晰；
- “来自招聘源、不是转载”的表达建立信任；
- 岗位列表有实时时间；
- 技能、地区入口适合快速缩小范围。

缺点：

- 偏全球英文科技岗，不是中国实习；
- 信息量非常大的官网不是 StudyForge 内部页面的工作量范本；
- Go + Svelte 与现有架构不兼容。

适合 StudyForge：

- 借鉴首屏搜索逻辑与“来源”可信度表达；
- 不照搬视觉和底部大段内容；
- 岗位列表应当在自己的工作台内部，而不是成为独立营销首页。

### 3.5 OpenApply：AI 输出可核验的交互参考

证据：

- [仓库](https://github.com/nturl/openapply)
- [公开站点实测](https://noelturlington.xyz/openapply/)
- [真实 AI 审核截图](https://github.com/nturl/openapply/blob/main/docs/dashboard-review.webp)
- 本地证据：`docs/research/internship_ui_evidence/openapply-live.png`
- 本地证据：`docs/research/internship_ui_evidence/openapply-dashboard.webp`

优点：

- “AI 做了什么、来源是什么、哪些事实未核验”放在同一屏；
- 高风险动作需要明确人工批准；
- 本地数据和“未提交”声明清楚。

缺点：

- 深色视觉不是 StudyForge 当前体系；
- 核心是申请自动化和事实审核，不是岗位搜索；
- TypeScript/Playwright/MCP 依赖不适合直接接入当前 FastAPI。

适合 StudyForge：

- 借鉴 AI 解释卡、来源证据和“AI 不得自动执行”的边界；
- AI 找岗结果必须显示“依据了哪些岗位字段”，不显示未核验的推断。

### 3.6 JobHunter：国内筛选逻辑可参考，页面未验证

证据：

- [仓库](https://github.com/Bynlk/JobHunter)
- [模板源码](https://github.com/Bynlk/JobHunter/blob/main/templates/index.html)
- [前端逻辑](https://github.com/Bynlk/JobHunter/blob/main/static/app.js)

源码确认有：

- Vue 3 CDN 应用；
- 侧栏搜索建议；
- 中国省市树；
- 公司、地点、类型、薪资、日期、来源、行业、学历等筛选；
- 爬虫状态与导出操作。

限制：

- 未发现仓库真实页面截图；
- 依赖 Vue CDN 和 Bootstrap；
- README 自述大厂官网爬虫基本抓不到数据；
- 不能把源码存在视为页面已验证。

适合 StudyForge：

- 只借鉴地点树和筛选字段；
- 用现有原生 JS 重新实现；
- 不引入 Vue 和 Bootstrap。

## 4. 三套 StudyForge 前端方向

### 方案 A：清晰高效型，推荐

借鉴：

- Career Agent：国内校招表格与匹配分层；
- Openings：三栏列表/详情；
- Openings Sources：来源健康；
- JobHunter：地点树、薪资与学历筛选。

结构：

```text
顶部：计算机实习、岗位数、来源状态、搜索
左：搜索 + 筛选
中：按更新时间分组的岗位列表
右：岗位详情（薪资、地点、要求、周期、原链接）
底部/抽屉：AI 找岗
```

优点：

- 一次能扫很多岗位；
- 薪资、地点、要求不经过二次点击；
- 适合桌面高频使用；
- 原生 HTML/CSS/JS 可完成。

代价：

- 小屏需要把详情改成抽屉；
- 筛选字段多时必须分组折叠。

### 方案 B：产品感优先

借鉴：

- Freehire：搜索首屏和来源可信度；
- StillOpen：状态、匹配分、收藏/投递阶段；
- OpenApply：AI 核验与人工确认。

结构：

```text
首屏：一句真实任务说明 + 自然语言找岗框
下方：AI 解析出的条件 chips + 推荐岗位
侧栏：收藏/投递阶段
详情：匹配理由、来源、仍开放状态
```

优点：

- AI 入口最自然；
- 更像完整产品；
- 适合比赛答辩与展示。

代价：

- 开发和状态管理更多；
- 首屏会挤压直接搜索；
- 容易为了视觉牺牲高密度筛选。

### 方案 C：最低开发成本

借鉴：

- JobHunter 的筛选字段；
- Career Agent 的表格；
- 现有 StudyForge 的页面头、按钮、标签和抽屉样式。

结构：

```text
单列页面头
一行搜索
筛选标签栏
岗位表格/列表
点击行展开详情
右侧固定 AI 抽屉
```

优点：

- 最小改动、最易测试；
- 不引入新框架；
- 与当前 StudyForge 视觉最连续。

代价：

- 产品感弱于 A/B；
- 详情和 AI 的并存体验一般。

## 5. 前端复用矩阵

| 参考项目 | 可借鉴 | 直接代码复用 | 修改范围 | 结论 |
|---|---|---|---|---|
| Career Agent | 国内字段、匹配分层、表格 | 否 | 用现有 JS 重写 | C |
| Openings | 三栏列表、详情、来源健康 | 否 | 信息结构重做，组件不复用 | C |
| StillOpen | 状态、看板、投递阶段 | 否 | 只借鉴表达 | C |
| Freehire | 搜索首屏、来源可信度 | 否 | 只借鉴结构 | C |
| OpenApply | AI 事实边界与审核 | 否 | 只借鉴交互原则 | C |
| JobHunter | 地点树数据、筛选逻辑 | 部分 JS 可小改 | 去掉 Vue 依赖 | B（仅数据/算法） |
| Shailendra/job-finder | 简单 Jinja 页面结构 | 否 | 无真实页面证据，优先级低 | D/C |
| Jobot | 表格/看板结构 | 否 | 用现有 JS 实现 | C |

目前没有一个招聘仓库的前端组件可以“直接放进 StudyForge”。最合适的路线是用现有 HTML/CSS/JS 新写，采用方案 A 的信息骨架，吸收方案 B 的 AI 解释，不搬迁 React/Next/Vue 代码。

## 6. UI 侧推荐

**推荐组合：方案 A 作为生产界面，吸收方案 B 的 AI 面板和来源状态表达。**

理由：

- StudyForge 是学习工作台，学生通常带着“找某方向岗位”的任务进入，不是来看营销首页；
- 计算机实习最需要快速比较薪资、地点、技能、周期和届别；
- 三栏骨架在桌面端效率最高；
- 手机端可降级为列表加详情抽屉；
- AI 作为独立侧栏，失败时可以收起，不阻塞筛选；
- 所有参考页面都能在现有原生技术栈重做，不需要引入新框架。

首期不建议照搬：

- StillOpen 的完整 CRM；
- OpenApply 的自动填表和提交；
- Freehire 的长首页与官网级内容；
- JobHunter 的 Vue/Bootstrap；
- Openings 的 React 组件代码。

## 7. 本次证据清单

本地截图目录：

```text
docs/research/internship_ui_evidence/
  career-agent-dashboard.png
  freehire-live.png
  openapply-dashboard.webp
  openapply-live.png
  openings-applications.png
  openings-jobs-mobile.png
  openings-jobs.png
  openings-sources.png
  stillopen-board.png
  stillopen-dashboard.png
  stillopen-live.png
  stillopen-mobile.png
  stillopen-openings.png
```

未验证项：

- Career Agent、Bynlk/JobHunter、Shailendra/job-finder、Jobot 未在本轮完整启动；
- 没有把 README 声明的功能当成实测结果；
- 公开站点截图只证明页面当时可访问，不证明岗位数据实时性或采集器稳定。
