# 实习招聘模块分阶段接入计划

日期：2026-12-01  
前提：本轮只做调研、预览和选型，不修改 StudyForge 业务代码。负责人选好前端与首期来源后，才进入以下阶段。

## 总体原则

- 阶段串行，不一次性同时实现采集、UI、AI 和调度；
- 每阶段必须有可运行验收，不把“代码写完”当完成；
- 每个来源独立 Adapter；
- 先官方接口，再公开页面，再人工/校园源；
- 不在第一阶段接入风控强、结构不稳定的国内平台；
- 任何阶段都不能破坏现有认证、学习数据、文献和桌面端。

## 当前建议选择

| 决策 | 建议 |
|---|---|
| 前端 | C 原生底座 + A 信息密度 + B 的 AI 入口 |
| 官方 ATS | Greenhouse、Lever、Ashby、Workable、SmartRecruiters |
| Workday | 低优先级独立 Adapter |
| 国内首期 | 从 `career-agent` 选 3–5 家公开、可测试企业 |
| 去重 | 规范岗位 + 来源链接，证据评分 |
| AI | 硬筛选先于模型，模型只解释候选集内岗位 |
| 调度 | run-once Python worker + SQLite 租约 |

## Phase 1：招聘数据源和 Adapter 基础

目标：至少三个官方来源能输出统一原始岗位，失败情况可区分。

复用：

- `ats-scrapers/models.py`、`identity.py`；
- `ats-scrapers/scrapers/greenhouse.py`、`lever.py`、`ashby.py`；
- `openapply/src/sources/workday.ts` 的限速规则。

预计修改：

- `app/internships/sources/base.py`
- `app/internships/sources/greenhouse.py`
- `app/internships/sources/lever.py`
- `app/internships/sources/ashby.py`
- `tests/test_internship_sources.py`

测试：

- 正常响应 fixture；
- 404/403/429/timeout；
- 空 board 与坏 board 区分；
- 描述 HTML 清理；
- 时间与 URL 归一；
- 禁止任意 URL。

验收：

- 三个来源都能产出 `RawPosting`；
- 来源失败不影响其他两个；
- 没有登录、验证码绕过或 stealth；
- 不写正式数据库。

风险：

- 大 board 响应体积；
- Lever 区域；
- Ashby 页面开关。

## Phase 2：标准化、去重和 SQLite

目标：统一岗位并建立可维护的生命周期。

复用：

- `job-boards` 的 upsert、first/last seen、closed_at；
- `openings-job-search` 的 schema 和 duplicate evidence；
- `ats-scrapers` 的 Salary/Location/requirements。

预计修改：

- `app/internships/models.py`
- `app/internships/normalize.py`
- `app/internships/dedupe.py`
- `app/internships/store.py`
- `tests/test_internship_normalize.py`
- `tests/test_internship_dedupe.py`
- `tests/test_internship_lifecycle.py`

测试：

- 日/月/年薪资；
- 多城市；
- 缺字段保持 NULL；
- `(source, source_id)`；
- 规范岗位多来源；
- 关闭、stale、reopen；
- `company+title` 不同城市不误合并。

验收：

- 使用隔离 SQLite；
- 重复抓取幂等；
- 完整扫描才关闭；
- 过滤/失败扫描不关闭；
- 每条记录有来源和 URL。

风险：

- 过早自动合并；
- 中文薪资和城市格式；
- 发布时间缺失。

## Phase 3：岗位搜索 API

目标：前端可只通过 API 完成列表、筛选和详情。

预计修改：

- `app/api/routes_internships.py`
- `app/main.py`
- `tests/test_internship_api.py`

测试：

- 分类；
- 城市、远程、薪资、周期、技能；
- FTS；
- 分页；
- 收藏 owner 隔离；
- 来源健康；
- 空/缓存过期。

验收：

- 普通用户只能读目录和自己的收藏；
- 详情完整返回来源；
- 不支持任意爬虫触发；
- 错误码清楚。

风险：

- SQL 查询组合；
- 排序稳定性；
- API 与 URL 筛选参数。

## Phase 4：前端列表与筛选

目标：上线最小可用的实习发现页。

复用：

- 方案 A 的岗位行；
- 方案 C 的 StudyForge 原生组件；
- 方案 B 的 AI 主入口位置。

预计修改：

- `static/index.html`
- `static/app.js`
- `static/styles.css`
- `static/features/internships/index.js`
- `static/features/internships/internships.css`
- `tests/browser_internships.py`

验收：

- 左上角“机会大类”，计算机启用；
- 搜索、城市、薪资、周期、技能筛选；
- 桌面三区和移动抽屉；
- 空/加载/错误/缓存；
- URL 可保存筛选；
- 可访问性和 reduced motion。

风险：

- `static/app.js` 体积；
- 现有隐藏模块和测试；
- 响应式信息过载。

## Phase 5：详情、收藏和投递跟进

目标：用户可把岗位转化为自己的求职流程。

预计修改：

- `app/internships/store.py`
- `app/api/routes_internships.py`
- `static/features/internships/index.js`
- `tests/test_internship_user_flow.py`

验收：

- 收藏幂等；
- 投递阶段有历史；
- 原链接可见；
- 失效岗位提示；
- 用户隔离；
- 支持移动端。

风险：

- 重复点击；
- 状态历史冲突；
- 不自动投递。

## Phase 6：AI 自然语言找岗

目标：把用户需求转化为硬条件并给出真实岗位。

复用：

- 现有 StudyForge AI 配置；
- `career-agent` 分项评分与证据；
- `openapply` 事实校验；
- `StillOpen` 先筛选后 AI 的边界。

预计修改：

- `app/internships/ai.py`
- `app/api/routes_internships.py`
- `static/features/internships/index.js`
- `tests/test_internship_ai.py`

验收：

- 解析结果可见、可修改；
- 硬条件在数据库执行；
- AI 只能返回候选 job ID；
- 缺失字段不补造；
- AI 不可用自动规则筛选；
- 个人资料不会无授权发送。

风险：

- 延迟；
- 费用；
- 自然语言歧义；
- 岗位正文中的 prompt injection。

## Phase 7：定时更新和来源健康

目标：从可演示变成每天运行。

复用：

- `job-boards` 的增量；
- `StillOpen` 渐进抓取、慢源超时；
- `openings` worker 租约；
- `openapply` 截断不关闭。

预计修改：

- `app/internships/worker.py`
- `app/internships/store.py`
- `scripts/check_internship_sources.py`
- 部署定时任务文档
- `tests/test_internship_worker.py`

验收：

- 每来源独立间隔；
- 暂停、重试、退避；
- heartbeat/stall；
- 最后成功和错误；
- 缓存备份；
- 断外网仍可读；
- 24 小时运行验证。

风险：

- 多实例锁；
- 平台改版；
- 单点 SQLite；
- 云服务器长任务。

## 每阶段统一完成条件

1. 测试通过；
2. 不修改无关业务；
3. 不写正式用户数据；
4. 生成真实运行证据；
5. 更新设计或运维文档；
6. 负责人验收后才进入下一阶段。

## 需要负责人先确认的选项

- 前端方案：A / B / C / 推荐的混合；
- 首期 3–5 家国内企业；
- 是否启用 Workday；
- AI 模型来源；
- 演示使用哪个日期与哪些岗位作为“已同步真实缓存”。
