# StudyForge Batch 4A 账号闭环与官网交付报告

日期：2026-11-29

## 结论

状态：**PARTIALLY ACCEPTED**。

账号后端、Web 登录、刷新恢复、CSRF、退出、Cloud 身份与业务 owner 映射、用户数据隔离已经完成并通过自动化及浏览器验收。

唯一阻断项是当前部署没有真实邮箱或短信 Provider：

- 注册页面会明确显示邮件验证服务未配置。
- 注册提交按钮和发送验证码按钮会被禁用。
- 后端不会跳过验证，也不会返回虚假发送成功。
- 已有账号的密码登录不受该外部阻断影响。

## 账号闭环

### 注册

- 新增完整注册页面。
- 邮箱、显示名称、可选用户名、学校代码、学号、密码、确认密码和验证码校验完整。
- 前端密码要求与后端 8–256 字符限制一致。
- 密码不写入 localStorage、sessionStorage 或日志。
- 真实 Provider 未配置时 fail-closed。

### 登录

- 支持后端已有的邮箱/用户名密码登录。
- 验证码登录入口由 `/api/v1/auth/capabilities` 的真实 Provider 能力决定。
- 当前 Provider 不可用时，验证码 Tab 不展示。
- 登录错误覆盖无效凭证、账号锁定、验证码失效、CSRF 和会话失效。

### 刷新与退出

- Access Token 和 Refresh Token 由 HttpOnly Cookie 管理。
- 浏览器不持久化 Access Token、Refresh Token 或密码。
- 业务请求遇到 Access Token 过期时自动 Refresh 并重试一次。
- 并发请求共享同一个 Refresh Promise；浏览器实测两个并发请求只产生 1 次 `/auth/refresh`。
- 退出调用 Cloud Auth logout，并携带 CSRF Cookie/Header 双提交凭证。
- 退出后访问 `/app` 会重新进入登录页。

### 用户信息

- `/api/v1/experience/me` 会返回 Cloud 身份来源。
- 账号菜单显示 Cloud 用户 ID 对应的当前身份、学校代码和学号。
- 当前阶段不开放资料编辑、换绑邮箱和多设备管理。

## 身份与数据归属

Cloud Auth 开启时：

- 业务 `AuthUser.user_id` 使用 Cloud 不可变 `user_id`。
- `student_id` 不参与业务 owner 计算，避免不同学校同学号串号。
- 所有受保护 `/api/v1/*` 请求在进入业务路由前验证 Cloud Access Token。
- 没有登录 Cookie 时返回 `401 login_required`。
- Access Token 无效时返回 `401 cloud_session_invalid`。
- Cloud Auth 关闭时继续保留原有本地体验登录，方便开发和 Desktop。

浏览器实测：

- A 登录后创建任务、课程和 AI 对话。
- 刷新后身份与数据仍存在。
- 删除 Access Cookie 后仅依赖 Refresh Cookie 可以恢复。
- A 退出，B 登录后看不到 A 的任务。
- B 通过查询参数伪造 A 的 `owner_id` 仍然得到空结果。
- A 再次登录后任务、课程和 AI 对话恢复。

已有模块测试同时覆盖：

- Growth 用户隔离。
- Library owner 范围。
- Agent workspace owner 范围。
- Literature 收藏、翻译任务、图片资产和 PDF 批注隔离。

## 官网门户

公开入口：

- `/`：官网首页。
- `/app`：StudyForge Web 工作台。
- `/login`：登录。
- `/register`：注册。
- `/download`：Desktop 下载中心。
- `/docs`：使用文档。
- `/docs/user-guide.md`：项目内真实完整 Markdown 指南。
- `/changelog`：真实更新日志。
- `/privacy`、`/terms`：注册所需隐私说明和服务条款。

Desktop-local 运行模式仍将 `/` 解释为业务应用，避免 Tauri Desktop 启动后落入官网。

官网内容包含：

- 动态 Hero 与产品工作区视觉。
- AI、学习管理、科研空间和智能工作流能力。
- Web 与 Desktop 双端边界。
- 学习、工作、科研与开发创造场景。
- 产品理念、底部 CTA 和完整 Footer。
- 真实 `/app`、`/download`、`/docs`、`/changelog` 链接。
- 反馈入口明确标记为尚未开放，不产生无效提交。

官网不使用任何业务数据库依赖。Cloud Auth 开启时，公开首页请求也不会初始化业务容器。

## 视觉与动效

设计系统：

- 深海军蓝/矿物黑基底。
- 克制薄荷绿、蓝色和紫色局部光。
- Bahnschrift/Aptos 与中文系统字体组合。
- 非对称产品工作区拼贴作为主要记忆点。
- 大图文交替、Web/Desktop 对照和场景马赛克，避免重复卡片模板。

动效：

- 首屏标题分层进入。
- 轻量 Canvas 节点网络背景。
- 产品窗口动态漂浮和鼠标视差。
- IntersectionObserver 分段揭示。
- 导航滚动状态和移动端菜单。
- `prefers-reduced-motion` 下关闭 Canvas 和大部分持续动画。

## 浏览器验收

使用真实 Chromium、临时数据目录和临时 Cloud Auth 数据库完成：

- 官网桌面截图。
- 官网手机截图。
- 登录桌面和手机截图。
- 注册阻断截图。
- 登录后业务工作台截图。
- 下载中心截图。
- 登录、刷新、single-flight Refresh、退出和账号切换。
- 手机端无横向溢出。
- 手机导航菜单可打开。
- 减少动态效果模式生效。

截图与浏览器报告：

`C:\Users\123\AppData\Local\Temp\sf-batch4a-browser-final3-073ee60150ef4a7c8c4647c3d36267d6\evidence`

## 自动化结果

| 测试 | 结果 |
| --- | ---: |
| 账号与官网定向组 | 56 passed |
| 跨模块 owner 隔离抽检 | 7 passed |
| 浏览器真实流程 | PASS |
| 全量隔离回归 | 453 passed, 1 skipped |
| Python compileall | PASS |
| 全部新增/修改 JavaScript `node --check` | PASS |
| `git diff --check` | PASS |

全量测试跳过项为当前 Windows 会话没有创建符号链接的权限；路径大小写和 `..` 越界已有自动化覆盖。

测试前后正式数据目录文件级变化：`0`。

## 正式数据保护

- 未打开或查询正式 SQLite。
- 未修改正式数据库、WAL 或 SHM。
- 未停止正式服务。
- 未修改 AuthControl、密钥或 ACL。
- 未开启正式 Cloud Auth。
- 正式 `cloud_auth.db` 仍不存在。
- `$null` SHA-256 未变化。
- 未执行 Batch 3C。
- 未 commit。

## 主要修改

后端：

- `app/main.py`
- `app/experience/middleware.py`
- `app/api/routes_cloud_auth.py`
- `app/api/routes_experience.py`
- `app/api/routes_storage.py`
- `app/auth/models.py`
- `app/auth/verification.py`

前端：

- `static/auth-client.js`
- `static/app.js`
- `static/index.html`
- `static/styles.css`
- `static/portal/index.html`
- `static/portal/portal.css`
- `static/portal/portal.js`
- `static/portal/login.html`
- `static/portal/register.html`
- `static/portal/auth.css`
- `static/portal/auth.js`
- `static/portal/download.html`
- `static/portal/download.js`
- `static/portal/docs.html`
- `static/portal/changelog.html`
- `static/portal/privacy.html`
- `static/portal/terms.html`
- `static/portal/utility.css`

测试：

- `tests/test_auth_web_and_portal.py`
- `tests/browser_batch4a.py`
- `tests/test_static_shell.py`
- `tests/test_product_boundary.py`
- `tests/test_runtime_roles.py`
- 现有浏览器脚本的应用入口统一迁移到 `/app`

## 未完成或未完全验证

- 真实邮箱 Provider。
- 真实短信 Provider。
- 真实注册验证码送达和接收。
- 真实密码重置。
- 正式 Desktop 安装包发布清单。
- 在线多设备管理。
- 云同步冲突与完整端到端同步。
- 所有业务模块在 Cloud 身份下的逐接口浏览器回归；本轮通过统一中间件、定向 A/B 测试和已有 owner 隔离测试覆盖主要路径。

## 下一步建议

1. 配置真实邮件 Provider，并完成真实邮箱注册验收。
2. 在维护窗口内停止正式服务，重新建立稳定正式数据基线。
3. 完成 Batch 3B 正式重新验收后，再决定账号数据与旧账号的迁移接入。
4. 不进入 Batch 3C，直到正式迁移方案获得单独批准。
