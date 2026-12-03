# 实习招聘前端视觉对比

日期：2026-12-01  
交互预览：[index.html](./internship_preview/index.html)  
说明：预览中的岗位均为“设计示例数据”。项目截图均来自对应 GitHub 仓库。

![真实前端参考拼图](./internship_ui_evidence/reference-contact-sheet.png)

## 1. 真实页面证据

### 1.1 StillOpen

仓库：[Druvo/stillopen](https://github.com/Druvo/stillopen)  
技术栈：Django + Next.js/React  
截图来源：[README](https://github.com/Druvo/stillopen#readme)，README 说明演示数据为虚构数据。

![StillOpen 公开招聘岗位页](./internship_ui_preview/assets/stillopen-openings.png)

页面结构：

- 顶部是标题和检索说明；
- 搜索框、国家、岗位类型、级别、发布时间、远程/签证/搬迁筛选放在首屏；
- 岗位列表采用宽卡片，来源和职位摘要清楚；
- 右侧单独说明登录后能做什么。

优点：

- 第一眼就能明白“搜索什么、怎么缩小范围”；
- 来源归属写得很清楚；
- 筛选并不隐藏，适合桌面端。

缺点：

- 首屏筛选区占据较多高度；
- 岗位卡未突出薪资；
- AI 入口不自然，属于后续工作台能力。

适合 StudyForge：

- 借鉴顶部搜索和筛选阅读流；
- 不照搬品牌和整张卡片；
- 筛选区压缩为左侧/抽屉，给岗位信息和薪资更多空间。

### 1.2 Openings · Today

仓库：[VincenzoImp/openings-job-search](https://github.com/VincenzoImp/openings-job-search)  
技术栈：FastAPI + React/Next  
截图来源：[README](https://github.com/VincenzoImp/openings-job-search#readme)，演示数据。

![Openings Today 工作台](./internship_ui_preview/assets/openings-today.png)

页面结构：

- 左侧固定导航；
- 中央用“Ready to apply”“Needs attention”“Waiting for a reply”“New jobs”组织任务；
- 每个岗位只占一行，用户直接看到下一步；
- 状态数字和动作在右侧。

优点：

- 不像搜索结果页，更像每天会打开的求职工作台；
- “下一步做什么”比功能数量更重要；
- 留白很大，阅读压力低。

缺点：

- 对“找新岗位”的搜索与多维筛选覆盖不足；
- 信息密度偏低；
- React 技术栈不适合整体复用。

适合 StudyForge：

- 借鉴“优先查看 / 需要确认 / 等待反馈”的状态组织；
- 用在收藏和投递跟进，不一定用在岗位发现首屏。

### 1.3 career-agent

仓库：[mengxi111/career-agent](https://github.com/mengxi111/career-agent)  
技术栈：Python + Flask 本地投递管理 + 静态报告  
截图来源：[README](https://github.com/mengxi111/career-agent#readme)

![career-agent 校招岗位面板](./internship_ui_preview/assets/career-agent-dashboard.png)

页面结构：

- 左侧发现、投递、日程导航；
- 顶部统计；
- 中部搜索与公司/类型/平台/显示状态筛选；
- 表格列包含公司、岗位、匹配度、地点、平台、操作。

优点：

- 非常贴合中文校招；
- 单位岗位信息高度紧凑，适合大量数据；
- 平台、匹配和投递状态一眼可比较。

缺点：

- 更像数据看板和报告，产品感偏弱；
- 顶部统计和空状态占据首屏；
- 薪资不是表头核心字段；
- HTML 生成逻辑不直接适合现有前端。

适合 StudyForge：

- 借鉴表格列结构和中文校招字段；
- 把“是否投递”换成更适合实习的收藏/准备投递；
- 避免复制大面积统计块。

### 1.4 OpenApply

仓库：[nturl/openapply](https://github.com/nturl/openapply)  
技术栈：TypeScript + 本地 Web 工作台 + Playwright  
截图来源：[README](https://github.com/nturl/openapply#readme)

![OpenApply Review 工作台](./internship_ui_preview/assets/openapply-dashboard.webp)

页面结构：

- 深色左栏 + 搜索；
- 中央是待审核申请；
- 右侧 Truth Guard 展示 AI 写入内容与用户资料不一致的地方；
- 底部显示人工批准动作。

优点：

- AI 的“依据”和警告是界面一等公民；
- 用户明确知道 AI 做了什么、尚未提交什么；
- 信息层级强，可信度高。

缺点：

- 深色大面积不适合长期浏览岗位；
- 交互围绕自动填表，超出 StudyForge 首期；
- 视觉语言与现有 StudyForge 差异大。

适合 StudyForge：

- 借鉴 AI 证据栏、警告色、人工确认；
- 在岗位详情中展示“明确命中 / 推断 / 未说明”；
- 不采用自动填表。

### 1.5 freehire

仓库：[strelov1/freehire](https://github.com/strelov1/freehire)  
技术栈：Go + SvelteKit  
截图来源：[Freehire 公开站点本次实测](./internship_ui_evidence/freehire-live.png)

![freehire 首页](./internship_ui_evidence/freehire-live.png)

页面结构：

- 居中搜索大标题；
- 超宽搜索框；
- 岗位方向 / 地点热度标签；
- 紧凑的全局产品导航。

优点：

- 产品感和视觉完成度最高；
- 搜索入口非常明确；
- 分类标签的数据规模感强。

缺点：

- 更像搜索引擎首页，不适合作为每天查看收藏和进度的首屏；
- 大量数据标签对校内用户可能过载；
- 整体技术栈复杂，不能直接复用。

适合 StudyForge：

- 借鉴搜索入口和岗位方向标签；
- 保留 StudyForge 现有品牌色和组件；
- 不复制其引擎式大数字和全站导航。

### 1.6 有前端但未获得合适官方截图的候选

| 项目 | 技术栈 | 页面结构 | 为什么不放入主视觉对比 |
|---|---|---|---|
| [JobHunter](https://github.com/Bynlk/JobHunter) | Flask + Vue CDN + Bootstrap | 侧栏筛选、统计、岗位表格、导出 | README 无稳定截图；项目自承多数官网 crawler 失效 |
| [job-finder](https://github.com/Shailendra53/job-finder) | FastAPI + Jinja + Tailwind | 统计、筛选条、岗位表、详情、笔记 | README 没有可核验的完整页面截图；未启动项目 |
| [Jobot](https://github.com/Mahmoud-Eltabakh/jobot) | FastAPI + HTMX + Tailwind | 看板/表格/Profile/AI Queue | README 没有可核验的页面截图；启动需大量依赖 |

没有为了凑图而用示意图冒充以上项目的真实页面。

## 2. 三套前端方向

三套预览位于 [internship_preview](./internship_preview/index.html)，使用同一组设计示例岗位。

### 方案 A：清晰搜索型

![方案 A：岗位索引与筛选](internship_preview/scheme-a-ai.png)

```text
┌ 大类选择 ──────────────────────────────────────────────┐
│ [筛选 210] │ 岗位索引                         │ AI 助手 │
│ 城市       │ 公司 · 岗位 · 来源               │ 需求    │
│ 薪资       │ 上海/远程 · ¥250–350/天          │ 条件    │
│ 周期       │ Python / FastAPI / RAG           │ 推荐    │
│            │ [查看原岗位] [收藏]              │ 证据    │
└────────────────────────────────────────────────────────┘
```

设计 token：

- 画布 `#f8faf6`
- 深青 `#173940`
- 交互 `#2b6977`
- 边界 `#d3deda`
- 风险 `#c9553c`
- 字型：Aptos / Noto Sans SC，岗位标题用 Songti / Palatino

适合：

- 需要同时比较很多岗位；
- 薪资、地点、要求是决策主轴；
- 后续原生 HTML 实现成本适中。

主要问题：

- 左侧 + 中央 + 右侧三栏在窄屏需要重新组织；
- 数据量大时需要分页或虚拟滚动。

### 方案 B：产品工作台型

![方案 B：产品感机会卡片](internship_preview/scheme-b.png)

```text
┌ 图标栏 ┬───────────────────────────────────────────────┐
│        │ 计算机 / 互联网       6 源 · 8 分钟前       │
│        │ “我在上海，也能远程，想找 AI/后端……”        │
│        │ [开始找岗]                                  │
│        │ [¥200+/天] [3个月+] [只看新发布]             │
│        │ 岗位卡 + 匹配分         │ 匹配证据/提醒     │
└────────┴───────────────────────┴─────────────────────┘
```

设计 token：

- 深青底 `#0f3033`
- 沙色卡片 `#e8d9c2`
- 暖珊瑚 `#b95c47`
- 正文奶白 `#f5eadb`
- 字型：Aptos / Noto Sans SC + Songti / Palatino

适合：

- 想强化产品辨识度和 AI 入口；
- 比赛演示和对外展示；
- 用户愿意接受更大的视觉空间。

主要问题：

- 视觉 CSS 工作量和响应式细节最多；
- 大量深色浏览会让岗位比较变慢；
- 与现有 StudyForge 的浅色工作台需要调和。

### 方案 C：StudyForge 原生低成本型

![方案 C：StudyForge 原生接入](internship_preview/scheme-c.png)

```text
┌ 现有侧栏 ─┬ 实习机会 ───────────────────────────────┐
│ 大类       │ 搜索 [城市] [薪资] [周期]              │
│ 今天       │ 推荐岗位列表              │ AI 助手    │
│ AI         │ 岗位 · 公司 · 薪资         │ 需求       │
│ 资料       │ 地点 · 周期 · 来源         │ 条件       │
│ 实习机会   │ [收藏] [查看原岗位]        │ [筛选]     │
└────────────┴────────────────────────────┴────────────┘
```

设计 token：

- 现有画布 `#eaf0f0`
- 现有深青 `#173940`
- 现有交互蓝绿 `#2b6977`
- 现有记录纸 `#fbfcf8`
- 现有风险色 `#c9553c`
- 继续使用 StudyForge 的 Aptos/Noto Sans SC 和 Songti/Palatino

适合：

- 立即接入现有 HTML/CSS/JavaScript；
- 复用现有侧栏、设置、账号和页面切换；
- 保持 Web 与 Tauri 桌面版一致；
- 开发成本最低。

主要问题：

- 如果没有把岗位行做得足够清楚，容易像普通后台；
- AI 不能只是多一个输入框，必须显示解析后的条件和证据。

## 3. 量化比较

分数是产品评审用的主观设计判断，不是用户研究结果。

| 维度 | A 清晰搜索 | B 产品工作台 | C 原生低成本 |
|---|---:|---:|---:|
| 岗位信息一眼可懂 | 5 | 4 | 4 |
| 筛选效率 | 5 | 3 | 4 |
| 产品辨识度 | 3 | 5 | 3 |
| AI 找岗自然度 | 4 | 5 | 4 |
| 移动端改造 | 3 | 3 | 4 |
| 现有架构兼容 | 4 | 2 | 5 |
| 开发速度 | 4 | 2 | 5 |
| 视觉维护成本 | 4 | 2 | 5 |
| 推荐结论 | 信息架构首选 | 可借视觉语言 | 实施底座首选 |

## 4. 最终建议

采用 **方案 C 作为基础，加入方案 A 的岗位行结构，再加入方案 B 的 AI 主入口**：

1. 左上角“机会大类”沿用 StudyForge 风格；
2. 页面内使用 A 的横向岗位索引，而不是重复卡片；
3. AI 输入框放在搜索区域旁边或右栏顶部，不抢走常见筛选；
4. AI 输出用 OpenApply 式证据栏区分“明确命中/信息不足”；
5. 收藏和投递状态用 Openings 式分组组织；
6. 颜色、字号、边框继续沿用 StudyForge，不引入第二套设计系统。

这样能同时做到真实可用、产品感可控和低成本接入。方案 B 的整套深色皮肤不作为默认实现，避免增加样式和响应式维护成本。
