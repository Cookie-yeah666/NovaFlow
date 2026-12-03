# StudyForge 第二轮 UI 与交互优化验收报告

日期：2026-11-28  
工作目录：`D:\Qoder\studyforge`

## 结论

本轮任务书要求已经落地并通过后端、静态、桌面浏览器和 1024px 笔记本宽度回归。没有通过重做项目实现，修改集中在今日页、AI 对话、计划日历和单题导入。

普通聊天现在会在发送前同步模型列表，并把当前模型配置 ID 明确发送给后端。后端只使用该配置对应的模型；如果该配置不存在或未测试成功，请求失败，不会静默退回第一个模型。

## 修改文件

### 后端

- `app/learning/service.py`
- `app/api/routes_learning.py`

### 前端

- `static/index.html`
- `static/app.js`
- `static/styles.css`
- `static/agent-workspace.js`
- `static/agent-workspace.css`
- `static/exambank.js`
- `static/exambank.css`

### 测试与工具

- `tests/test_ui_round_two.py`
- `tests/browser_ui_round_two.py`
- `tests/test_course_conflicts.py`
- `tests/browser_ui_product_optimization.py`
- `tests/test_ui_product_static.py`
- `tests/browser_smoke.py`
- `scripts/cleanup_ui_test_data.py`

## 功能完成情况

| 区域 | 实现 |
| --- | --- |
| 今日日期 | 日期与星期改为标题层中的“今天 · 月日星期”胶囊，不再孤立贴在右上角。 |
| 已完成筛选 | 改为视觉复选框，明确“显示已完成”；勾选和取消只控制任务筛选，不改变任务状态。 |
| AI 环境入口 | 只保留一套“普通对话 / Coding Agent”外部模式切换；删除 Agent 输入区里重复且无效的“普通对话”环境下拉。Agent 显示为 Desktop 本地工作区。 |
| 普通对话定位 | 普通对话收敛为独立模型聊天：左侧仅“新建对话 + 历史对话”，右侧仅标题、模型选择、消息区和输入区。 |
| 普通对话隔离 | 普通对话不再显示工作项目、文件夹、权限、项目资料或本机写文件入口；这些能力只保留在 Coding Agent。 |
| AI 模型选择 | 普通对话顶部显示当前模型；可从下拉切换，也可从模型列表点击已测试模型直接切换。 |
| 模型持久化 | 切换后同步后端 `is_active`，刷新页面恢复当前模型。删除当前模型后自动选择其他已测试模型。 |
| 模型请求一致性 | `POST /api/v1/learning/ai/chat` 新增可选 `model_profile_id`，后端按显式配置解密 Key、Base URL 和官方模型 ID。 |
| 普通聊天隔离 | 普通聊天不读取项目上下文、不执行本机文件操作、不会创建 Agent 任务，不渲染计划、工具卡片、命令或执行日志。 |
| AI 布局 | 页面高度固定在可用视口内；消息区独立滚动，输入区固定在底部；模型信息置于对话顶部。 |
| 深色 Agent | 深色外壳延伸到底层容器，移除外部白缝；滚动条保留滚动能力并改为主题化窄条。 |
| 单题导入 | 图片导入与文字智能分析改为真正的二选一，不再同时展开；默认图片模式。 |
| 单题能力保留 | 图片预览/移除、原图保存、文字 AI 拆解、题干选项编辑、知识点编辑、可选答案解析、错题本/训练题库选择均保留。 |
| 课表 | 移除课程块中的额外“有课堂提醒”装饰；连续同一课程仍由后端按完整课程身份合并。 |
| 考试倒计时 | 下一场考试使用主卡片，后续考试使用紧凑列表；主要信息无需先滚动才能看到，滚动条保持功能并按深色主题收窄。 |

## 模型切换问题的根本原因

问题不是下拉框本身，而是三个状态语义叠在一起：

1. 模型列表里的卡片点击原先只负责“查看详情”，真正切换还要再点另一个“设为当前模型”按钮。用户点击第二个模型时，直觉上认为已经切换，但后端活动配置仍是第一个。
2. 切换成功后，主聊天页在弹窗背后没有立即重新渲染。数据库里的活动模型已经变化，但页面上仍是旧的模型名称和旧控件状态。
3. 聊天请求原先没有携带明确模型配置 ID。一旦前端状态过期，请求就会依赖后端活动模型，造成“看起来是第一项、实际切过又跳回”的不一致。

修复方式：

- 点击已测试模型卡片会直接激活该模型。
- 激活后立即刷新模型列表并重绘主聊天区域。
- 普通聊天发送前再次同步模型列表。
- 请求显式携带 `model_profile_id`。
- 后端使用该 ID 对应用户拥有的模型配置；未测试成功或不存在的配置直接报错。

## 测试数据清理

使用 `scripts/cleanup_ui_test_data.py` 先预览、后执行。脚本只匹配明确测试模式，不按数据库整体清空。

清理项：

- `UI Chat <时间戳>` 自动化模型配置：12 个。
- `你好`、`课程问答-时间戳`、本机文件测试和桌面文件测试会话：28 个。

保留项：

- 原有 `DeepSeek Flash` 真实模型配置及其加密 Key。
- 非匹配的业务数据、课程、错题、资料和成长记录。

清理后模型库只保留一个真实 DeepSeek Flash 配置，AI 对话测试会话数量为 0。

## API 与数据变化

- `AiChatRequest.model_profile_id: str = ""`
- `LearningService.profile_credentials(owner_id, profile_id)`：校验配置归属和测试状态并解密凭据。
- `LearningService.chat(..., model_profile_id="")`：显式模型优先，缺省时兼容旧行为使用当前活动模型。
- 未新增数据库表或字段。

## 测试结果

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests/test_ui_round_two.py tests/test_ui_ai_chat.py tests/test_ui_product_static.py -q` | `14 passed` |
| `python -m pytest -q` | `240 passed, 3 warnings` |
| `python tests/browser_ui_round_two.py` | 通过 |
| `python tests/browser_ui_product_optimization.py` | 通过 |
| `python tests/browser_web_desktop_boundary.py` | 通过 |
| `node --check static/app.js` | 通过 |
| `node --check static/agent-workspace.js` | 通过 |
| `node --check static/exambank.js` | 通过 |

浏览器自动验证覆盖：

- 今日日期标签。
- 已完成任务复选框显示与隐藏。
- 模型列表卡片点击切换、顶部下拉切换、刷新恢复和删除当前模型回退。
- 第二个模型实际收到 `1 + 1` 请求。
- 普通聊天没有新增 Agent 任务或工具卡片。
- 普通对话没有工作项目、文件夹、权限和项目资料控件。
- 新建两个独立会话后，左侧历史记录正确显示两条并可继续打开。
- 普通对话没有任何工作项目、文件夹、权限或项目资料控件。
- 长对话页面不整体增长，消息区内部滚动，输入区保持在视口内。
- Agent 模式只有一个环境入口，深色主题无外部白缝。
- 图片/文字导入互斥，且两种方式都能真实保存题目。
- 下一场考试主卡与两场后续考试紧凑列表。
- 1440×960 与 1024×768 无页面级横向溢出。

截图位于：

- `artifacts/ui-round-two/today-round-two.png`
- `artifacts/ui-round-two/ai-chat-round-two.png`
- `artifacts/ui-round-two/ai-chat-round-two-laptop.png`
- `artifacts/ui-round-two/agent-dark-round-two.png`
- `artifacts/ui-round-two/practice-round-two-text.png`
- `artifacts/ui-round-two/practice-round-two-image.png`
- `artifacts/ui-round-two/calendar-round-two.png`

## 需要人工验收

1. 使用你的真实 DeepSeek Key 配置第二个模型，确认余额和模型 ID 可用。
2. 在 1366×768、系统 125% 或 150% 缩放下再次查看 AI 顶部工具栏和考试卡片。
3. 用学校真实课表截图检查视觉模型识别结果。
4. 用真实多页题目图片确认 OCR 和原图附件效果。

## 已知边界

- 浏览器聊天测试使用本地 OpenAI 兼容服务，验证了真实 HTTP 模型选择链路；没有消耗或验证真实供应商账户余额。
- 普通聊天与 Agent 已分模式，但 Desktop 的终端能力仍受当前机器 Docker 环境约束。
- 清理脚本不会自动运行，后续需要再次清理时先预览，确认后再加 `--apply`。

## 干净初始状态

测试和演示数据随后已进一步整体清理。课程、任务、考试、错题、资料、科研、Agent、成长事件和同步数据均为 0；登录账号及真实 DeepSeek 配置保留。详细记录见 `docs/testing/CLEAN_INSTALL_STATE_REPORT.md`。
