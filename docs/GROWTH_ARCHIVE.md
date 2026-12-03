# 成长档案交付说明

成长档案已从单页统计升级为七区域个人学习成长中心，并完成“成长分析 → 学习行动 → 真实证据 → 阶段回顾”的闭环：

1. 成长总览
2. 学习足迹
3. 能力图谱
4. 我的成就
5. 成长目标
6. 我的作品集
7. 阶段报告与成果导出

所有新增数据都写入现有 `studyforge_data/learning.db`。不会清空、覆盖或迁移删除现有任务、练习、阅读、课程、科研项目与账号数据。新增表由 `GrowthStore` 在启动时通过 `CREATE TABLE IF NOT EXISTS` 幂等建立，无需手工执行 SQL。

## 数据来源

| 来源模块 | 表 | 成长事件 |
| --- | --- | --- |
| 计划日历 | `learning_tasks` | `task_completed` |
| 专注学习 | `learning_focus` | `focus_session_completed`，要求已完成且实际不少于 5 分钟 |
| 资料阅读 | `learning_reading_pages` | `resource_read`，按资料聚合并保留最新阅读时间 |
| 资料笔记 | `library_annotations` | `note_created` |
| 课程资料 | `learning_course_materials` | `note_created` |
| 错题练习 | `learning_attempts` + `learning_questions` | `exercise_submitted`；先前答错后首次答对记为 `mistake_reviewed` |
| 题库练习 | `exam_attempt_events` + `exam_bank_questions` | `exercise_submitted`；先前答错后首次答对记为 `mistake_reviewed` |
| 科研工作台 | `science_analysis_runs` | `analysis_completed` |
| 科研工作台 | `science_reports` | `project_completed` |
| 作品集 | `library_annotations`、`learning_course_materials`、`science_reports`、`science_analysis_runs` | 只建立引用，不复制原始文件 |

页面访问、鼠标移动、普通导航、页面刷新和后台请求不会生成学习事件。`learning_activity` 仍只表示站内使用时长，不作为学习成果或 XP 依据。

## 新增持久化实体

- `learning_events`：统一学习事件，按 `(owner_id, source_key)` 唯一。
- `xp_rules`：可调整的经验值规则。
- `xp_transactions`：不可变经验值交易，按 `(owner_id, source_key, transaction_type)` 唯一。
- `achievement_definitions`：19 个成就定义与四类分类。
- `user_achievements`：用户解锁记录，按 `(owner_id, achievement_key)` 唯一。
- `user_learning_goals`：每日、每周、每月和自定义目标。
- `portfolio_items`：原始成果引用及展示元数据。
- `learning_reports`：阶段报告正文、统计快照和个人反思。
- `report_sources`：报告引用的原始学习事件。
- `growth_recommendations`：基于确定性规则生成的学习建议、证据快照、真实入口与用户处理状态。
- `growth_learning_actions`：用户接受建议后创建的学习行动、开始时间、基线证据和真实完成证据。
- `growth_goal_history`：目标创建、修改、暂停、恢复、取消、进度变化与达标的追加式历史。

## API

所有接口位于 `/api/v1/growth`，用户身份来自当前登录会话，不接收前端传入的 `user_id`。

- `GET /dashboard?range=7|30|90|all`
- `GET /events?preset=today|yesterday|7d|30d|year|all|custom&event_types=&query=&limit=&offset=`
- `GET /events/{event_id}`
- `GET /calendar?year=YYYY`
- `GET /capabilities`
- `GET /achievements`
- `GET /goals`
- `POST /goals`
- `PATCH /goals/{goal_id}`
- `DELETE /goals/{goal_id}`
- `GET /portfolio`
- `POST /portfolio`
- `PATCH /portfolio/{item_id}`
- `DELETE /portfolio/{item_id}`
- `GET /reports`
- `POST /reports/generate`
- `PATCH /reports/{report_id}`
- `DELETE /reports/{report_id}`
- `POST /reports/{report_id}/export`，支持 `md`、`pdf`、`docx`

第三轮新增：

- `GET /metrics/{metric}`：六张统计卡片统一下钻，支持时间范围与分页。
- `GET /events/{event_id}/locator`：返回经过归属校验的精确原始记录定位。
- `GET /capabilities/trends`：按知识点和 7/30/90 天或全部时间聚合真实作答。
- `GET /self-assessments`、`POST /self-assessments`：独立用户自评与追加历史。
- `POST /portfolio/reorder`：持久化作品集自定义顺序。
- `GET /portfolio` 新增日期、关键词、类型组合筛选及关联任务数据。
- `GET /reports?limit=&offset=`：分页读取报告历史。

第四轮新增：

- `GET /recommendations`：读取当前规则命中的建议，支持状态筛选、分页和历史建议查询。
- `PATCH /recommendations/{recommendation_id}`：保存查看、暂不处理、忽略状态。
- `POST /recommendations/{recommendation_id}/action`：接受建议并创建真实学习行动。
- `GET /actions`：读取行动的进行中、系统证据完成或用户自述状态。
- `POST /actions/{action_id}/self-report`：单独保存“我已完成”的自述，不生成能力证据。
- `GET /goals/{goal_id}/history`：读取追加式目标执行历史。
- `POST /reports/generate` 支持 `last_7_days`、`last_30_days`、`last_90_days`、`weekly`、`monthly`、`custom`。

## 经验值与幂等规则

- 完成任务：10 XP。
- 有效练习：3 XP。
- 错题修复：5 XP。
- 新增笔记：5 XP。
- 有效专注：5 XP。
- 实验或科学分析：10 XP。
- 首次阅读一份资料：5 XP。
- 完成成长目标：15 XP。

经验值只由后端发放。同一任务、笔记、专注和成果的来源键唯一；练习 XP 按题目去重，重复作答同一题不会重复领取。刷新、后端重试和并发聚合不会重复增加 XP。

删除原始任务、题目或成果时，历史活动会保留为“原始内容已不存在”，但不再计入累计统计，并写入一次补偿性负向 XP 交易。目标完成奖励也只发放一次。

## 能力状态

能力图谱复用错题与题库中的真实知识点标签。掌握状态只在有作答证据时生成：

- 未接触、已接触、学习中、待复习、初步掌握、已掌握。
- “已掌握”要求至少 3 道不同题目的真实作答，且完全正确计 1、部分正确计 0.5 的加权正确率不低于 85%。
- 低于 65% 的正确率会进入“建议关注”，同时展示样本数、正确率和来源作答。
- 同一道题重复作答会增加作答样本，但不会替代独立题目证据。

不会使用浏览次数、阅读字数或任务创建记录推断掌握。

## 第三轮统计与定位口径

### 六张统计卡片

- 有效学习天数：以 `learning_events.local_date` 去重，同一天无论多少事件只计一天。
- 有效专注时长：继续只使用 `learning_focus.actual_min`，要求已完成且不少于 5 分钟。
- 完成任务：按已完成任务事件去重。
- 阅读资料：按存在实际已读页面记录的资料去重。
- 完成练习：统计真实练习作答和错题修复事件，保留每次作答；XP 仍按题目去重。
- 获得成就：读取 `user_achievements`，同一成就只计一次。

卡片点击后默认使用全部时间，因此明细数量或时长与累计卡片口径一致；切换时间范围后只改变明细查询，不改变原始事件。

### 精确深链

- 任务：`#/today?task=...`
- 专注记录：`#/today?focus=...`
- 资料阅读：`#/knowledge?doc=...&page=...`
- 资料笔记：`#/knowledge?doc=...&page=...&annotation=...`
- 错题练习：`#/practice?mode=practice&library=...&question=...&attempt=...`
- 题库练习：`#/practice?mode=questionBank&question=...&attempt=...`
- 课程笔记：`#/calendar?course=...&material=...`
- 科研分析：`#/data?project=...&run=...&tab=runs`
- 科研报告：`#/data?project=...&report=...&tab=reports`

所有定位先通过当前账号校验来源记录归属。记录已删除时返回 `available=false` 并显示友好提示。

### 知识点目标

- `knowledge_process`：知识点练习数量、复习数量或错题修复数量达到过程要求。
- `knowledge_ability`：相关真实样本达到最低数量且加权正确率达到用户设定阈值。
- 能力目标区分“尚缺乏足够证据”“正在进行”“已达到过程要求”“已达到建议能力标准”。
- 用户自评写入追加式历史，不能覆盖系统评估，也不发放 XP。

### 作品集

- 日期筛选使用 `portfolio_items.business_created_at`，来源新增时写入真实成果时间。
- 关联任务必须属于当前用户；解除关联只修改作品引用，不改原始任务。
- 收藏与置顶仍优先于自定义顺序；桌面支持拖拽，移动端提供上移/下移按钮，均持久化到 `sort_order`。

### 报告性能

报告历史改为分页查询，先批量读取报告元数据，再用一次 `IN` 查询批量获取来源明细，避免逐份报告执行 N+1 查询。新增报告来源与作品时间索引。

## 报告边界

当前报告采用确定性统计规则生成，不调用 AI 补写学习经历。报告明确区分：

- 系统直接统计的数据。
- 由真实作答推导的能力状态。
- 用户自己填写的补充反思。

导出内容包含时间范围、生成日期、学习统计、真实成果、关注项、下一阶段规则建议和数据来源说明。

## 第四轮学习行动闭环

### 推荐规则

推荐由后端确定性规则生成，不依赖 AI 自由判断：

- 有效题目不足 3 道：显示证据不足，建议继续练习。
- 题目与样本足够但正确率低于关注阈值或当前能力目标阈值：生成补强建议。
- 近 7 天与此前窗口各至少 3 次作答，且近期正确率下降至少 15 个百分点：生成近期下滑建议。
- 知识点已有证据但 14 天没有新练习：生成复习建议。
- 进行中目标 14 天没有真实进展：生成目标推进建议。
- 目标接近完成或已经达到用户设置的标准：生成继续积累证据或规划下一步建议。
- 近 7 天至少 3 个有效学习日：生成保持节奏建议。

每条建议保存对象、原因、证据摘要、建议行动、目标模块、精确记录 ID、入口 URL 和完成条件。去重键由规则、领域、知识点和目标稳定生成；刷新只更新证据，不覆盖用户已保存的查看、暂不处理、忽略或完成状态。

### 行动完成规则

- 接受建议只会创建一个“进行中”行动。
- 打开页面、点击链接、课程浏览、创建项目或 AI 对话都不会完成行动。
- 对知识点行动，只有行动开始后新增对应知识点的真实有效作答，才自动标记完成。
- 用户自述完成单独保存为 `user_statement`，其 `capability_effect` 明确为 `none`。
- 原始题目删除后，历史建议仍可按 `include_obsolete=true` 追溯，但不会继续出现在当前建议或能力统计中。

### 目标执行状态

目标展示未开始、进行中、证据不足、过程达标、能力标准达标、已暂停和已取消。暂停不改变历史样本；恢复后重新由真实证据计算。达标不会自动修改用户设置的最低样本数或正确率阈值。

### 阶段回顾

最近 7/30/90 天与自定义回顾复用既有学习统计口径，并增加：

- 与上一同长度阶段的事件、活跃日、专注和练习对比。
- 系统能力变化，明确不含用户自评。
- 用户自评历史，单独展示。
- 目标状态与真实进度。
- 作品集新增成果。
- 值得保持、需要关注与下一阶段建议。
- 经用户确认后创建下一阶段目标；报告本身不会自动创建目标。

## 验证

```powershell
python -m pytest -q
python -m pytest -q tests/test_growth_archive.py
node --check static/growth.js
node --check static/app.js
python tests/growth_browser_smoke.py
```

`tests/growth_browser_smoke.py` 预期运行在 `http://127.0.0.1:8101`，覆盖桌面、移动端、空用户、足迹详情、能力图谱、成就、目标、作品集引用、报告生成和 PDF 下载。

第四轮验收补充：

- `python -m pytest -q`：176 passed。
- 成长档案浏览器回归：7 个标签、推荐接受、真实练习完成、目标暂停/恢复/历史、30 天阶段回顾和 PDF 导出通过。
- 整站浏览器回归：通过。

## 当前边界

- 当前课程模块没有统一的“课程完成”状态，因此不生成虚假的课程完成事件。
- 当前项目没有安全的公开分享机制，作品集仅支持私人引用与收藏，不开放公开分享。
- AI 自然语言阶段总结未接入；现阶段使用确定性报告，避免把不存在的行为写入报告。
- 推荐与能力统计仍需要在请求时聚合当前用户练习证据；响应只返回限量建议和预览，但超大数据量下延迟仍需继续优化。
- 阅读历史沿用现有“每份资料每页最后一次阅读时间”的数据能力，无法还原同一页面每次打开的历史次数。

质量加固后的统一删除、能力独立样本、对账、备份与性能规则见
[GROWTH_ARCHIVE_QUALITY.md](GROWTH_ARCHIVE_QUALITY.md)。

## 第三轮暂缓项

- 公开作品集和安全公开分享。
- 实时成就通知中心与 WebSocket。
- AI 自动判断掌握度和 AI 报告改写。
- 用户自定义时区。
- XP 管理员后台。
- 课程、项目、实验三套独立报告系统。
