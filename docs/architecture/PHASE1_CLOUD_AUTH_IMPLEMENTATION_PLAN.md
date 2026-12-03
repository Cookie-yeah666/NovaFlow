# StudyForge Phase 1：Cloud 统一身份系统安全实施设计

> 文档状态：待负责人评审，未批准实施
> 审计日期：2026-11-29
> 当前分支：`codex/studyforge-learning-fusion`
> 当前 HEAD：`d0617ed73562bdedc276d9219ccc470dea7fc16b`
> 本轮范围：只读审计与本设计文档；不实施代码、Schema 或数据迁移

## 0. 证据等级

本文对关键结论使用以下标记：

- **已验证**：有当前源码、DDL、只读 Schema 或既有测试结果支撑。
- **推断**：根据当前实现可以合理推断，但未通过运行行为完整验证。
- **待验证**：证据不足，进入实施前必须再次检查。
- **建议设计**：目标方案，不代表当前已实现。

## 1. 审计与数据保护基线

### 1.1 Git 工作区

- **已验证**：当前分支为 `codex/studyforge-learning-fusion`。
- **已验证**：HEAD 为 `d0617ed73562bdedc276d9219ccc470dea7fc16b`。
- **已验证**：工作区有 31 个已跟踪修改和 61 个未跟踪条目。

这些修改属于现有开发成果，本轮未执行、也不会执行：

- `git reset --hard`
- `git clean -fd`
- `git checkout --`
- 分支切换、重置、rebase、merge 或提交

### 1.2 正式数据目录

**已验证**：正式数据目录为 `D:\Qoder\studyforge\studyforge_data`。

本轮数据库检查全部使用：

```text
sqlite URI mode=ro
PRAGMA query_only=ON
```

未执行 INSERT、UPDATE、DELETE、CREATE、DROP、ALTER、REINDEX 或 VACUUM。

| 数据库 | `user_version` | `quick_check` | 外键异常 | 关键数据快照 |
|---|---:|---|---:|---|
| `learning.db` | 0 | ok | 0 | 2 个 AI 对话、36 条 AI 消息、1 个模型配置、1 次专注记录 |
| `exams.db` | 0 | ok | 0 | 题目、批次、作答均为 0 |
| `library.db` | 0 | ok | 0 | 文档、批注为 0 |
| `literature.db` | 5 | ok | 0 | 收藏、笔记、本地论文、PDF 批注为 0 |
| `agent.db` | 0 | ok | 0 | 任务、工作区为 0 |
| `auth.db` | 0 | ok | 0 | 1 个账号、1 个 Session |
| `sync.db` | 0 | ok | 0 | records/outbox/conflicts 均为 0 |

**已验证**：本地数据库虽然大部分业务记录为 0，但仍有真实账号、Session、AI 对话、模型配置和专注记录，不能按空库处理。

## 2. 当前身份架构

### 2.1 当前认证链路

```mermaid
graph TD
    BROWSER[Web Browser] --> MW[ExperienceSessionMiddleware]
    TAURI[Tauri WebView] --> MW
    MW --> SID[studyforge_sid guest cookie]
    MW --> SESSION[studyforge_session cookie]
    SESSION --> LOCAL[LocalAccountStore]
    LOCAL --> AUTHDB[(auth.db)]
    AUTHDB --> USERS[local_users]
    AUTHDB --> SESSIONS[local_sessions]
    MW --> CONTEXT[request.state.experience_user: AuthUser]
    CONTEXT --> ROUTES[业务路由]
    ROUTES --> OWNER[各模块自行计算 owner_id]
    OWNER --> DOMAIN[(learning / exams / library /
literature / agent / sync)]
```

### 2.2 关键代码证据

**已验证**：

- `app/main.py` 在模块加载时创建 `account_store = LocalAccountStore(get_settings().auth_db_path)`。
- `app/auth/local_store.py::LocalAccountStore` 负责用户、密码、登录和 Session。
- `LocalAccountStore._init_schema()` 位于第 88 行，创建 `local_users` 和 `local_sessions`。
- `LocalAccountStore._seed_account()` 位于第 117 行，创建固定默认账号。
- `LocalAccountStore._hash_password()` 位于第 170 行，当前算法为 PBKDF2-HMAC-SHA256、120,000 次迭代。
- `LocalAccountStore.login()` 位于第 191 行。
- `LocalAccountStore.user_for_session()` 位于第 220 行。
- `LocalAccountStore.logout()` 位于第 234 行。
- `app/experience/middleware.py` 读取 `studyforge_sid` 和 `studyforge_session`，调用 `LocalAccountStore.user_for_session()`。
- `app/auth/dependencies.py::get_current_user()` 直接返回 `request.state.experience_user`。
- `app/api/routes_experience.py` 当前只有 `/me`、`/login`、`/logout`、修改资料和偏好接口。

### 2.3 当前账号与 Session 特征

**已验证**：

- `local_users.user_id` 是主键。
- `local_users.student_id` 是 `NOT NULL UNIQUE`。
- `local_users.username` 是 `NOT NULL UNIQUE`。
- `local_sessions.token` 是主键。
- Session Token 是 `secrets.token_urlsafe(32)` 生成的随机字符串。
- Session Token 当前以明文直接保存在 `local_sessions.token`。
- `local_sessions` 没有过期时间、设备 ID、最后使用时间或轮换状态。
- 没有 Refresh Token。
- 没有 Token 重放检测。
- 没有“全部设备退出”。
- 没有注册、验证码、忘记密码或密码重置接口。
- 没有第三方身份绑定表。
- `auth_enabled` 配置存在，但当前没有业务逻辑使用。

**已验证风险**：

- `/api/v1/experience/login` 设置 `studyforge_session` HTTPSecure Cookie 时没有传 `secure=True`；生产环境仍依赖部署层保证 HTTPS。
- 当前没有 CSRF Token 机制。
- 默认账号密码逻辑会识别 `student_id == 2527405091` 且密码为 `740591`，即使哈希不匹配也会重新写入该默认密码。
- 因此当前默认账号密码实际不可可靠修改，迁移时也不能直接“重置为默认密码”替代身份确认。

### 2.4 Desktop Runtime Token

**已验证**：

- `desktop/web/index.html` 把本地 Runtime Token 写入 `sessionStorage` 和 `localStorage`。
- `static/desktop.js` 会从两者读取该 Token。
- `desktop/src-tauri/Cargo.toml` 当前没有 Windows Credential Manager 或 keyring 依赖。

这与 Cloud 身份 Token 不是同一种凭证，但都属于敏感认证材料。Phase 1 Desktop 登录设计必须同时移走该 Token 的长期 localStorage 存储，至少改为 Tauri IPC 注入的内存凭证。

## 3. 身份字段调查

### 3.1 字段语义表

| 字段 | 所在数据库/模块 | 当前类型与约束 | 当前生成方式 | 当前实际含义 | 证据等级 |
|---|---|---|---|---|---|
| `user_id` | `auth.db.local_users` | TEXT PK；当前 SQLite `table_info` 返回 `notnull=0` | 种子账号使用学号；匿名用户为 `guest-<sid前缀>` | 本地账号主键，不是统一 Cloud 身份 | 已验证 |
| `student_id` | `auth.db.local_users` | TEXT NOT NULL UNIQUE | 固定种子或未来外部导入 | 当前实际上同时承担登录名和业务 owner 主标识 | 已验证 |
| `username` | `auth.db.local_users` | TEXT NOT NULL UNIQUE | 当前等于学号 | 登录备用标识；当前无修改接口 | 已验证 |
| `user_id` | `local_sessions` | TEXT NOT NULL，无 FK 声明 | 来自 `LocalAccountStore.login()` | Session 关联的本地账号 ID | 已验证 |
| `token` | `local_sessions` | TEXT PK | `secrets.token_urlsafe(32)` | 明文 Session 凭证 | 已验证 |
| `owner_id` | `learning.db` 的绝大多数业务表 | 多数 TEXT NOT NULL；`learning_calendar_settings` 和 `learning_vision_settings` 的 `owner_id` 参与主键但 `notnull=0` | 路由层各自计算 | 业务数据所有者；不是数据库 FK | 已验证 |
| `owner_id` | `exams.db` 业务表 | TEXT NOT NULL | `/exam` 路由计算 | 题库所有者 | 已验证 |
| `owner_id` | `library.db` | TEXT NOT NULL | `/library` 路由计算 | 资料所有者 | 已验证 |
| `owner_id` | `literature.db` | 多数 TEXT NOT NULL；`literature_owner_state.owner_id` 参与主键但 `notnull=0` | `/literature` 路由计算 | 文献所有者 | 已验证 |
| `owner_id` | `agent.db` | TEXT NOT NULL | `/agent` 路由计算 | Agent 所有者 | 已验证 |
| `owner_id` | `sync.db` | TEXT NOT NULL | Sync 路由使用 `user.user_id` | 同步记录所有者 | 已验证 |
| `device_id` | `sync.db` | TEXT NOT NULL | 当前固定为 `local-device` | 名义上的设备标识，当前不能区分设备 | 已验证 |
| `workspace_id` | `agent.db.agent_tasks`、`agent_file_changes`、`agent_terminal_history` | TEXT；部分可空、部分 NOT NULL | Agent 本地创建 | 工作区 ID，与 Cloud workspace 无映射 | 已验证 |
| `session_id` | 当前无独立字段 | — | — | 当前 Session 凭证实际由 `local_sessions.token` 表示 | 已验证 |
| `account_id` | 当前未发现业务字段 | — | — | 当前代码没有正式的 `account_id` 概念 | 已验证 |

### 3.2 字段约束和证据补充

**已验证**：

- `local_users.user_id` 是 TEXT 主键。
- `local_users.student_id` 是 TEXT NOT NULL，并声明 UNIQUE。
- `local_users.username` 是 TEXT NOT NULL，并声明 UNIQUE。
- `local_sessions.token` 是 TEXT 主键。
- `local_sessions.user_id` 是 TEXT NOT NULL，并建有 `idx_local_sessions_user`。
- `local_sessions.user_id` 在 DDL 中没有声明指向 `local_users` 的外键。
- `local_sessions` 当前没有 `expires_at`、`device_id`、`last_seen_at` 或 Token 哈希字段。
- 所有 `sync_records/sync_outbox/sync_changes` 都有 `owner_id` 和 `device_id`。
- `sync_records` 主键为 `(owner_id, entity_type, entity_id)`。
- `sync_outbox` 唯一约束为 `(owner_id, idempotency_key)`。
- `agent_tasks` 和 `agent_file_changes` 使用本地 `workspace_id`，当前没有 Cloud workspace 映射表。
- `owner_id` 没有被声明为跨数据库外键；数据库之间的所有者关系完全由应用层维护。

### 3.3 当前 owner_id 计算规则

**已验证**：

| 模块 | 代码位置 | 当前规则 |
|---|---|---|
| Learning | `app/api/routes_learning.py::_owner` | `student_id or username` |
| Exam | `app/api/routes_exambank.py::_owner` | `student_id or username` |
| Growth | `app/api/routes_growth.py::_owner` | `student_id or username` |
| Science | `app/api/routes_science.py::_owner` | `student_id or username or user_id` |
| Library | `app/api/routes_library.py::_owner` | `student_id or user_id` |
| Literature | `app/api/routes_literature.py::_owner_id` | `student_id or user_id` |
| Agent | `app/api/routes_agent.py::_owner` | `student_id or user_id` |
| Sync | `app/api/routes_sync.py::enqueue/apply_remote` | `user.user_id` |
| Demo | `app/demo/service.py::state` | `user["user_id"]` |

**带证据的结论**：

- 当前 API 不接受客户端传入 owner_id，这是正确的基础。
- 但不同模块从服务端用户对象中选取不同字段作为 owner_id。
- 默认测试账号的 `user_id`、`student_id`、`username` 恰好相同，因此现有测试会掩盖不一致。
- 一旦 Cloud `user_id` 与 `student_id` 分离，新数据会被拆到不同 owner 下。
- 这些结论是 **已验证**，不是仅凭字段名推断。

## 4. 现有数据归属关系

```mermaid
graph TD
    LOCALUSER[local_users.user_id] -->|Session| AUTHUSER[AuthUser]
    AUTHUSER -->|student_id or username| L[Learning owner_id]
    AUTHUSER -->|student_id or username| E[Exam owner_id]
    AUTHUSER -->|student_id or username| G[Growth owner_id]
    AUTHUSER -->|student_id or username or user_id| S[Science owner_id]
    AUTHUSER -->|student_id or user_id| LIB[Library owner_id]
    AUTHUSER -->|student_id or user_id| LIT[Literature owner_id]
    AUTHUSER -->|student_id or user_id| A[Agent owner_id]
    AUTHUSER -->|user_id| SYNC[Sync owner_id]
    AUTHUSER -->|user_id| DEMO[Demo guest state]

    L --> LEARNINGDB[(learning.db)]
    G --> LEARNINGDB
    S --> LEARNINGDB
    E --> EXAMSDB[(exams.db)]
    LIB --> LIBDB[(library.db)]
    LIT --> LITDB[(literature.db)]
    A --> AGENTDB[(agent.db)]
    SYNC --> SYNCDB[(sync.db)]
```

**已验证**：

- `owner_id` 列在多数业务表中为 `TEXT NOT NULL`。
- 这些 `owner_id` 没有指向 `auth.db.local_users` 的外键；数据库之间是逻辑关联。
- `learning_calendar_settings`、`learning_vision_settings`、`literature_owner_state` 等少数表将 `owner_id` 放在主键或复合主键中。
- 因此修改 owner_id 不是单表更新，可能改变主键、索引和跨表关联。

## 5. Cloud Auth 目标架构

### 5.1 推荐方案

**建议设计**：现有 FastAPI 内建 Cloud Auth Adapter。

```mermaid
graph TD
    WEB[Web] --> CLOUD_AUTH[Cloud Auth API]
    DESKTOP[Tauri Desktop] --> CLIENT[Desktop Auth Client]
    CLIENT --> CLOUD_AUTH

    CLOUD_AUTH --> AUTH_SERVICE[CloudAuthService]
    AUTH_SERVICE --> CLOUD_STORE[CloudAuthStore]
    CLOUD_STORE --> CLOUD_AUTHDB[(cloud_auth.db)]
    CLOUD_AUTH -->|迁移期兼容读取| LEGACY_AUTHDB[(legacy auth.db)]

    AUTH_SERVICE --> IDENTITY[Identity / Owner Resolver]
    IDENTITY --> DOMAIN[Learning / Exam / Library /
Literature / Growth / Agent / Sync]

    DESKTOP --> LOCAL_CACHE[Desktop local auth cache]
    LOCAL_CACHE --> LOCAL_AUTHDB[(Desktop auth.db<br/>仅缓存/旧账号兼容)]
    LOCAL_CACHE --> CRED[Windows Credential Manager]
    LOCAL_CACHE --> LOCAL_RUNTIME[Local FastAPI Runtime]
```

选择理由：

- 保持 FastAPI、SQLite、HTML/CSS/JS 和 Tauri 2。
- 可以先用邮件/手机号/密码闭环，第三方 Provider 用 Adapter 独立扩展。
- Cloud 可以签发统一身份，不需要立即购买第三方身份服务。
- 旧 `LocalAccountStore` 可以先作为开发适配器保留，不影响现有页面和数据。
- Cloud 生产环境使用独立 `cloud_auth.db`；旧 `auth.db` 保留为历史账号和迁移来源。
- Desktop 不保存 Cloud 权威账号库，只保存受控身份缓存、设备信息和旧账号兼容数据。

不推荐立即接入托管 Auth 服务，因为会增加域名、回调地址、费用、外部数据和账号迁移的并行风险。

## 6. ID 与身份概念

### 6.1 最终定义

**建议设计**：

```text
user_id
  Cloud 内部不可变用户主键
  由 Cloud 生成，例如 usr_<uuid4hex>
  Web 和 Desktop 共用
  owner_id 的唯一权威来源

owner_id
  业务数据库中的用户归属标识
  新数据 = user_id
  旧数据 = 过渡期 legacy owner，通过映射解析

username
  可选的、可修改的唯一登录名
  仅作为 identity，不作为 owner_id
  旧用户名进入可配置保留期，初始建议 180 天

student_id
  业务学号
  默认不作为全局主键
  暂按当前单校部署设计为学校范围内唯一
  后续应配合 school_code / institution_id

device_id
  单台 Desktop 安装或运行环境的稳定随机 ID
  不等于 user_id，不等于 session_id

session_id
  一次登录会话；可在同一设备上创建多个

workspace_id
  某个用户工作区 ID，只在 Agent/项目内使用
```

### 6.2 生成规则

**建议设计**：

- `user_id = "usr_" + uuid.uuid4().hex`
- `device_id = "dev_" + secrets.token_hex(16)`
- `session_id = "sess_" + secrets.token_hex(16)`
- `refresh_token_id = "rt_" + secrets.token_hex(16)`
- 不把学号、用户名、邮箱或手机号编码进 `user_id`。
- `user_id` 创建后永久不可变、不可复用。
- `username` 允许修改；释放的旧用户名进入 `cloud_username_history`，初始保留 180 天，保留期内不可被其他人注册。
- 180 天后的复用策略作为产品配置保留，不能把用户名作为永久身份主键。
- `student_id` 只更新资料，不改变 `user_id`。

### 6.3 旧 owner 解析

**建议设计**：

引入唯一函数：

```python
effective_owner_id(user: AuthUser) -> str
```

过渡期：

```text
Cloud 用户已绑定合法旧账号
  → 新写入使用 Cloud user_id
  → 读取时通过 OwnerAliasResolver 同时识别已绑定的旧 owner

Cloud 用户尚未绑定旧账号
  → 只使用 Cloud user_id

旧匿名用户
  → 在完成认领前继续使用旧 guest owner

多个旧 owner 指向相同候选
  → 不自动合并，标记 conflict
```

**关键约束**：Phase 1 初始批次不批量重写业务表中的 owner_id。映射先作为兼容读取层存在，数据归属迁移单独立项。

## 7. Cloud Auth 数据库设计

### 7.0 `cloud_auth.db` 与旧 `auth.db`

**建议设计**：Cloud 生产环境使用独立 `cloud_auth.db`，旧 `auth.db` 继续保留。

| 方案 | 优点 | 风险 | 结论 |
|---|---|---|---|
| 继续使用 `auth.db` | 兼容旧代码方便 | Cloud 身份与本地旧账号容易混淆；恢复/迁移边界不清晰 | 不作为正式 Cloud 权威 |
| 新建 `cloud_auth.db` | Cloud 身份边界清晰；旧账号可只读迁移；回滚独立 | 需要单独备份、版本和连接管理 | 推荐 |

职责划分：

```text
Cloud:
  cloud_auth.db = 唯一身份权威
  auth.db       = 旧账号迁移来源，不再签发现代 Cloud Session

Desktop:
  auth.db       = 旧本地账号兼容 + Cloud 会话缓存
  Credential Manager = Refresh Token
  内存           = Access Token
  不下载 cloud_auth.db
```

**已验证**：当前代码只有一个 `auth.db` 路径，由 `LocalAccountStore` 同时服务登录、Session 和偏好；当前没有 `cloud_auth.db` 配置或多存储路由。

**建议设计**：新增 `cloud_auth_db` 配置。Cloud 的 `/api/v1/auth/*` 只连接 `cloud_auth.db`；Desktop 的本地 Runtime 不创建 Cloud 权威账号表，只保存缓存。

以下新表只进入 Cloud 的 `cloud_auth.db`，不进入 Desktop 业务数据库。

### 7.1 `cloud_users`

| 列 | 类型 | 约束 |
|---|---|---|
| `user_id` | TEXT | PK |
| `status` | TEXT | NOT NULL，`active/pending/locked/disabled/deleted` |
| `display_name` | TEXT | NOT NULL DEFAULT '' |
| `school_code` | TEXT | NOT NULL DEFAULT '' |
| `student_id` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |
| `deleted_at` | TEXT | NULL |

索引：

- PK `user_id`
- `(school_code, student_id)` 唯一，仅在 `student_id` 非空且未删除时生效

### 7.2 `cloud_credentials`

| 列 | 类型 | 约束 |
|---|---|---|
| `user_id` | TEXT | PK, FK → cloud_users |
| `password_hash` | TEXT | NOT NULL |
| `algorithm` | TEXT | `argon2id` |
| `password_version` | INTEGER | NOT NULL |
| `failed_attempts` | INTEGER | NOT NULL DEFAULT 0 |
| `locked_until` | TEXT | NULL |
| `password_changed_at` | TEXT | NOT NULL |

密码使用 Argon2id。建议使用成熟的 `argon2-cffi`；具体参数在实施时以本机性能基准确定，不自行实现密码算法。

### 7.3 `cloud_identities`

| 列 | 类型 | 约束 |
|---|---|---|
| `identity_id` | TEXT | PK |
| `user_id` | TEXT | FK → cloud_users |
| `provider` | TEXT | `email/phone/username/github/wechat/qq/apple` |
| `subject` | TEXT | NOT NULL |
| `normalized_identifier` | TEXT | NOT NULL |
| `verified_at` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `revoked_at` | TEXT | NULL |

唯一约束：

- `(provider, subject)`
- `(provider, normalized_identifier)`，仅未撤销记录

不能因为两个 Provider 返回同一邮箱就自动合并账号。邮箱只作为待确认线索。

### 7.4 `cloud_sessions`

| 列 | 类型 | 约束 |
|---|---|---|
| `session_id` | TEXT | PK |
| `user_id` | TEXT | NOT NULL, FK |
| `device_id` | TEXT | NULL |
| `access_token_hash` | TEXT | NOT NULL |
| `csrf_secret_hash` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `last_seen_at` | TEXT | NOT NULL |
| `expires_at` | TEXT | NOT NULL |
| `revoked_at` | TEXT | NULL |
| `revoke_reason` | TEXT | NOT NULL DEFAULT '' |

只存 Token 哈希，不存原始 Access Token。

### 7.5 `cloud_refresh_tokens`

| 列 | 类型 | 约束 |
|---|---|---|
| `refresh_id` | TEXT | PK |
| `session_id` | TEXT | FK → cloud_sessions |
| `family_id` | TEXT | NOT NULL |
| `token_hash` | TEXT | NOT NULL UNIQUE |
| `parent_refresh_id` | TEXT | NULL |
| `issued_at` | TEXT | NOT NULL |
| `expires_at` | TEXT | NOT NULL |
| `used_at` | TEXT | NULL |
| `revoked_at` | TEXT | NULL |

Refresh Token 只保存哈希。轮换时生成新 Token，旧 Token 标记已用。

检测到已用 Refresh Token 再次出现时，撤销整个 `family_id`，防止重放。

### 7.6 `cloud_devices`

| 列 | 类型 | 约束 |
|---|---|---|
| `device_id` | TEXT | 与 `user_id` 联合 PK |
| `user_id` | TEXT | 联合 PK, FK |
| `device_name` | TEXT | NOT NULL |
| `platform` | TEXT | NOT NULL |
| `first_seen_at` | TEXT | NOT NULL |
| `last_seen_at` | TEXT | NOT NULL |
| `revoked_at` | TEXT | NULL |

同一台 Windows 电脑可以由多个 Cloud 用户登录。设备是安装实例，用户数据仍按 `user_id` 隔离。

### 7.7 `verification_codes`

| 列 | 类型 | 约束 |
|---|---|---|
| `code_id` | TEXT | PK |
| `purpose` | TEXT | `register/login/reset/bind` |
| `channel` | TEXT | `email/phone` |
| `identifier_hash` | TEXT | NOT NULL |
| `code_hash` | TEXT | NOT NULL |
| `attempt_count` | INTEGER | NOT NULL DEFAULT 0 |
| `expires_at` | TEXT | NOT NULL |
| `consumed_at` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |

验证码只存哈希；验证码和 Session 都设置发送和尝试频率限制。

### 7.8 `login_logs`

记录登录成功、失败、刷新、重放、设备撤销、密码重置等安全事件。IP 和 User-Agent 只保存哈希或受控摘要，不记录密码、Token、Cookie。

### 7.9 `legacy_identity_links`

| 列 | 类型 | 约束 |
|---|---|---|
| `link_id` | TEXT | PK |
| `source_scope` | TEXT | NOT NULL；Web 实例或 Desktop 安装范围 |
| `legacy_user_id` | TEXT | NOT NULL |
| `legacy_student_id` | TEXT | NULL |
| `legacy_username` | TEXT | NULL |
| `cloud_user_id` | TEXT | NOT NULL, FK → cloud_users |
| `status` | TEXT | NOT NULL；建议 `CHECK(status IN ('candidate','confirmed','conflict','rejected'))` |
| `proof_method` | TEXT | 密码确认、一次性迁移码、管理员审核 |
| `proof_hash` | TEXT | 确认证据摘要，不保存原始凭证 |
| `created_at` | TEXT | NOT NULL |
| `confirmed_at` | TEXT | NULL |

唯一约束：

- `UNIQUE(source_scope, legacy_user_id, cloud_user_id)`：阻止同一旧账号针对同一 Cloud 用户重复生成完全相同的候选记录，但不单独承担“唯一确认归属”的职责。
- 使用 SQLite 部分唯一索引约束已确认归属：

```sql
CREATE UNIQUE INDEX ux_legacy_identity_confirmed_claim
ON legacy_identity_links (source_scope, legacy_user_id)
WHERE status = 'confirmed';
```

- 同一个 `source_scope + legacy_user_id` 在所有行合起来最多只能有一条 `status='confirmed'`。`candidate` 和 `conflict` 行可以保留多个候选 Cloud 用户作为核查材料，但它们不构成数据归属，任何 owner 解析都必须只读取 `status='confirmed'`。
- `status='confirmed'` 的行必须同时具有非空 `cloud_user_id`、`confirmed_at`、`proof_method` 和 `proof_hash`；其他状态不得被解释为已确认绑定。
- 建议用 `CHECK` 约束状态枚举，并用数据库或等价服务层约束保持 `status` 与 `confirmed_at` 的一致性。具体 DDL 在 Batch 1 实施前再次审核，本轮不创建 Schema。

确认事务规则：

1. 确认接口使用 `BEGIN IMMEDIATE` 获取写锁，在同一事务内读取当前 confirmed 映射、验证候选证据、更新目标行为 `confirmed`、写入审计日志并提交。
2. 如果同一旧账号已经被相同 `cloud_user_id` 确认，可以按幂等成功处理，不新增第二条 confirmed 行。
3. 如果同一旧账号已经被其他 `cloud_user_id` 确认，拒绝普通用户重新认领，返回不泄露对方身份的统一冲突错误。
4. 两个并发认领事务中，只允许一个通过；另一个必须由部分唯一索引或事务内复核拒绝，不得通过后覆盖。
5. 一次性迁移码的验证、防重放消费和映射确认必须在同一事务边界内完成；在防重放机制设计完成前，Batch 3 不得向真实用户开放。
6. 保留的 `candidate`、`conflict` 和 `rejected` 记录可继续用于审计和人工裁决，但不得参与业务 owner 计算。
7. 捕获部分唯一索引触发的 `IntegrityError` 后必须回滚整个事务，返回统一的“旧账号已被确认”冲突；不得自动改用其他 Cloud 用户重试。

状态转换规则：

- 允许：`candidate → confirmed/rejected`；`conflict → confirmed/rejected`，其中 `conflict → confirmed` 仅能在完成人工裁决并再次执行原子确认事务后发生。
- `confirmed` 在 Phase 1 中不得通过普通用户接口重新绑定到其他 `cloud_user_id`。
- 若确需纠正已经 confirmed 的错误绑定，必须另立受审计的安全修复流程，至少包含双人审批、旧新归属影响评估、独立恢复点和严格测试；普通用户接口和管理页面都不能静默改写归属。
- 不对候选记录做删除式“解决冲突”；未选中的候选保留审计信息，但不能被视为归属。

### 7.10 `cloud_username_history`

| 列 | 类型 | 约束 |
|---|---|---|
| `username` | TEXT | PK |
| `user_id` | TEXT | NOT NULL, FK → cloud_users |
| `released_at` | TEXT | NOT NULL |
| `reusable_at` | TEXT | NOT NULL |

用户名修改后，旧用户名写入该表。初始保留期建议 180 天；具体天数应配置，而不是写死在身份规则中。

### 7.11 暂不新增的表

以下实体先复用现有配置或后续再决定：

- 独立 `user_security`：失败次数和锁定先放 `cloud_credentials`
- `invitations`：在邀请码规则明确前不新增
- `invitation_redemptions`：同上
- 单独 workspace 表：Agent/Science 已有本地工作区概念，先不做 Cloud workspace 迁移

## 8. API 设计建议

新增 `/api/v1/auth/*`，旧 `/api/v1/experience/*` 保持兼容。

### 8.1 注册与验证码

```text
POST /api/v1/auth/register/email/request-code
POST /api/v1/auth/register/email/confirm
POST /api/v1/auth/register/phone/request-code
POST /api/v1/auth/register/phone/confirm
POST /api/v1/auth/verification/send
POST /api/v1/auth/verification/verify
```

### 8.2 登录与 Token

```text
POST /api/v1/auth/login/password
POST /api/v1/auth/login/code
POST /api/v1/auth/refresh
POST /api/v1/auth/logout
POST /api/v1/auth/logout-all
GET  /api/v1/auth/me
```

### 8.3 密码与安全

```text
POST  /api/v1/auth/password/forgot
POST  /api/v1/auth/password/reset
PATCH /api/v1/auth/password
GET   /api/v1/auth/security
GET   /api/v1/auth/login-logs
```

### 8.4 设备

```text
GET    /api/v1/auth/devices
DELETE /api/v1/auth/devices/{device_id}
POST   /api/v1/auth/devices/{device_id}/revoke
```

### 8.5 第三方身份

```text
GET  /api/v1/auth/providers
POST /api/v1/auth/identities/{provider}/link/start
GET  /api/v1/auth/identities/{provider}/callback
POST /api/v1/auth/identities/{provider}/unlink
```

统一 Provider Adapter：

```python
class OAuthProvider(Protocol):
    def authorization_url(...): ...
    def exchange_code(...): ...
    def parse_identity(...): ...
```

Provider 文件建议：

```text
app/auth/providers/base.py
app/auth/providers/github.py
app/auth/providers/wechat.py
app/auth/providers/qq.py
app/auth/providers/apple.py
```

没有真实凭证时只能返回 `not_configured` 或使用测试 Mock，不能伪造成功登录。

## 9. Session 与 Token 生命周期

### 9.1 三类 Token 必须严格分离

| 凭证 | 所有者 | 生命周期 | 允许存放 | 严禁用途 |
|---|---|---|---|---|
| Desktop Runtime Token | Desktop 本地 Runtime | 单次进程 | Tauri 内存/IPC | 不能作为 Cloud 身份，不能发送给 Cloud |
| Cloud Access Token | Cloud Auth | 15 分钟 | Web HttpOnly Cookie；Desktop 本地可信进程内存 | 不写入 localStorage；不作为本地 Runtime 准入凭证 |
| Cloud Refresh Token | Cloud Auth | 30 天，轮换 | Web HttpOnly Cookie；Desktop Windows Credential Manager | 不暴露给 WebView JavaScript；不写普通配置或 SQLite 明文 |

**已验证**：当前 Desktop Runtime Token 被 `desktop/web/index.html` 写入 `sessionStorage` 和 `localStorage`，这不是最终安全设计。

**建议设计**：

- Tauri 在进程启动时通过 IPC 把 Runtime Token 注入可信桥接层，不持久化到 localStorage。
- WebView 前端只能访问本地 Runtime API；Cloud Access/Refresh Token 由本地可信进程代理使用，不直接交给 WebView。
- 本地 Runtime Token 与 Cloud Token 不共享 Cookie 名称、请求头名称或存储位置。
- 账号切换时删除三类身份状态：Runtime 内存上下文、Cloud Access Token、Cloud Refresh Token/Lease。

### 9.2 生命周期

**建议设计**：

- Access Token：32 字节随机不透明字符串，有效期 15 分钟。
- Refresh Token：48 字节随机不透明字符串，有效期 30 天。
- 数据库只保存两类 Token 的哈希。
- Web 使用 HttpOnly、Secure、SameSite Cookie。
- Web mutation 使用 CSRF Token，不使用 localStorage 保存长期身份凭证。
- Desktop Access Token 只在内存。
- Desktop Refresh Token 存入 Windows Credential Manager。
- Session 每 5 分钟最多更新一次 `last_seen_at`。
- 用户改密码、撤销设备、全部退出或 Token 重放时，相关 Session 立即撤销。
- Access Token 过期后，前端只能通过 `/refresh` 换取新 Token。
- Refresh Token 轮换：旧 Token 只能使用一次。

## 10. 旧账号兼容与迁移

### 10.1 迁移分类

| 分类 | 条件 | 处理 |
|---|---|---|
| 身份已确认 | Cloud 账号已验证 + 旧账号密码或本地迁移码确认 | 产生 `candidate` 候选；只有原子确认事务成功后才改为 `confirmed` |
| 身份存在歧义 | 同一旧 user_id/学号出现在多个来源 | 禁止自动合并，生成 conflict |
| 身份无法确认 | 没有 Cloud 账号或无法证明旧账号 | 保留旧账号和数据，不迁移 |

### 10.2 `source_scope`

不能只使用 `user_id` 判断身份，因为多个 Web/Desktop 数据目录可能都有 `2527405091`。

建议来源范围：

```text
web:<deployment_instance_id>
desktop:<device_id>
development:<machine_id>
```

来源范围 ID 在首次初始化时生成并持久化；不得使用当前固定账号或绝对路径。

### 10.3 身份确认流程

1. 用户登录或创建 Cloud 账号。
2. Desktop 产生一次性本地迁移码 `ABCD-EFGH`，只显示给本机用户。
3. Web/Cloud 要求已登录账号输入迁移码，或 Desktop 在 Cloud 登录页输入该码。
4. Cloud 校验该码来自同一 device/source_scope，且未过期。
5. 对旧密码执行原有 PBKDF2 验证。
6. 两项都通过后，在 `BEGIN IMMEDIATE` 事务中重新检查该 `source_scope + legacy_user_id` 是否已被 confirmed，并原子消费一次性迁移码、写入 `legacy_identity_links.status=confirmed` 和审计日志。
7. 若部分唯一索引或事务内复核发现已有其他 confirmed 归属，整个事务失败，不覆盖原归属；并发重复认领必须被拒绝。
8. Batch 3A 已实现迁移码哈希、source_scope 绑定、过期时间、尝试上限和事务内一次性消费；在此流程通过 Batch 3B 脱敏演练前，仍只能用于隔离开发，不得开放给真实用户。
9. 不保存密码或原始迁移码。

### 10.4 旧密码兼容

**已验证**：旧密码为 PBKDF2-HMAC-SHA256 + 随机 salt + 120,000 次迭代。

**建议设计**：

- 只在身份确认时验证一次旧 PBKDF2。
- 验证通过后迁移为 Argon2id。
- 不把旧哈希直接当新 Cloud 密码。
- 不允许通过“重置为 740591”完成迁移。
- 账号映射失败时保留旧账号和原始 hash，不做破坏性修改。

### 10.5 默认测试账号

- 默认账号数据保留。
- 生产模式不再自动种子化。
- 开发模式可继续使用，但必须在 UI/日志中标注为开发账号。
- 真实迁移必须走身份确认。
- 不删除旧的 `local_users` 行。

### 10.6 旧客户端兼容

- `/api/v1/experience/login` 在 Feature Flag 关闭时继续保持当前行为。
- 新 Cloud Auth 使用不同 Cookie 名称，避免覆盖 `studyforge_session`。
- Desktop 旧版本没有 Cloud 登录能力时继续使用本地账号；明确标记为未同步。
- 新版本 Desktop 才启用 Cloud 登录和身份映射。

## 11. Desktop 在线登录

**建议设计**：

1. Tauri 启动本地 Runtime。
2. Desktop 读取本地设备状态，但没有有效 Cloud 会话时显示“登录 Cloud”。
3. 用户选择 Cloud 登录。
4. 打开系统默认浏览器。
5. Cloud 使用 Authorization Code + PKCE。
6. 回调返回一次性授权码到 `studyforge://auth/callback` 或随机 loopback callback。
7. Desktop 使用 code verifier 换 Access/Refresh Token。
8. Refresh Token 写入 Windows Credential Manager。
9. Access Token 仅保存于 Rust/Python 内存。
10. 本地 Runtime 获得经过签名/验证的 `RequestIdentity`。
11. 业务服务只从该上下文读取 `user_id`。

当前 Rust 端需要后续评估并加入 Tauri Deep Link 或等价 callback 能力；本轮未修改依赖。

## 12. Desktop 离线身份

**建议设计**：

- 完整离线宽限期：72 小时。
- 72 小时后进入 4 天只读宽限期：可查看和导出，不可新建/修改。
- 最长离线 7 天后必须联网重新认证。
- 具体时长需负责人确认。

离线凭证：

- Cloud 在在线登录时签发短期离线 Lease。
- Lease 使用 Cloud Ed25519 私钥签名，包含 `user_id`、`device_id`、`issued_at`、`expires_at`、`token_version`。
- Desktop 使用内置公钥离线校验。
- Refresh Token 保存在 Windows Credential Manager。
- 本地缓存只存 Lease、用户展示信息和设备 ID，不存明文密码。

离线数据元数据：

每条离线创建或修改的结构化数据必须在本地写入：

```text
owner_id            已认证的 Cloud user_id
device_id           产生数据的 Desktop 安装 ID
entity_id           稳定的本地数据 ID
created_at          用户本机记录的创建时间
sync_state          pending/synced/conflict
schema_version      实体 Schema 版本
```

这些字段可以保存在同步事件 Envelope 或模块元数据表中，不要求每个旧业务表立即新增列。原始文件路径仍必须使用相对存储键，不上传 Cloud。

离线数据归属规则：

- A 用户离线创建的数据，`owner_id` 永远写 A 的 Cloud `user_id`。
- 切换为 B 后，A 的 pending outbox 不能被 B 的同步 Worker 领取。
- 同一 Windows 设备可绑定多个 Cloud 用户，但每个用户的缓存、Lease、队列和数据库查询上下文必须独立。
- 退出当前账号后，立即清除当前身份上下文；数据仍保留但不可由新账号读取。

账号切换清理清单：

- 清空内存中的 Access Token、Cloud 请求头和当前 `RequestIdentity`。
- 清空旧用户离线 Lease 和前端用户级缓存。
- 停止或解绑旧用户的 Sync Worker、SSE 连接和正在展示的后台任务。
- 重置当前页面、选中项目、对话上下文和本地 HTTP 缓存。
- 只允许新的认证上下文访问新 owner 的数据。

Desktop 重装：

- 默认生成新的 `device_id`。
- 不根据 Windows 用户名、电脑名或同名本地数据库自动恢复旧设备身份。
- 旧设备数据恢复必须由用户登录 Cloud 后重新授权，并经过一次性设备/数据认领流程。
- 新设备与旧设备可同时保留；旧设备的 Session 可以被单独撤销。

## 13. 多用户隔离设计

### 13.1 后端约束

**建议设计**：

```python
class RequestIdentity:
    user_id: str
    session_id: str
    device_id: str | None
    role: str
```

业务 API：

- 不接受客户端 `owner_id`。
- 不信任客户端 `user_id`。
- 只通过认证中间件/依赖产生 `RequestIdentity`。
- repository 查询一律带服务端计算的 owner 条件。
- 后台任务在任务记录中保存 `owner_id`，Worker 不依赖请求线程。

### 13.2 隔离测试矩阵

| 场景 | 预期 |
|---|---|
| A 请求伪造 `owner_id=B` | owner 参数被忽略或拒绝 |
| A 修改 URL 中 B 的资源 ID | 404/403，不泄露存在性 |
| A 使用 B 的 Refresh Token | 拒绝并撤销可疑 token family |
| 用户注销后使用旧 Access Token | 401 |
| Desktop A 切换到 B | B 看不到 A 的本机 UI 数据 |
| 离线 A 创建数据后切到 B | outbox owner 仍是 A |
| 同步 A 数据到 B | 拒绝并记录安全事件 |
| 两个旧账号同 student_id | 进入 conflict，不自动合并 |
| 同一设备多次登录不同用户 | device 绑定多个用户，但 owner 隔离 |

## 14. 备份与恢复方案

本节定义后续获批的 Batch 0 必须遵守的安全方案。它们目前只是待实施设计，不代表已经完成备份、恢复或一致性验证。

### 14.1 备份原则与写停止边界

**建议设计**：

- 正式数据目录以第 1.2 节记录的实际路径为准；当前基线为 `D:\Qoder\studyforge\studyforge_data`。若路径发生变化，必须重新审计并在报告中写明新路径。
- 数据库和用户文件属于同一个逻辑备份集合。只备份数据库、只备份用户文件，或在两者之间允许业务写入，都不构成有效备份。
- 在开始备份前，识别并记录所有可能写入正式数据的进程，包括 Web 服务、Desktop Runtime、后台 Worker、定时任务、同步进程、索引/解析任务以及人工打开的数据库工具。
- 由负责人批准服务停止窗口后，正常停止这些写入进程，并记录进程名、PID、启动命令、监听端口、停止时间和停止结果。
- 必须确认没有已知业务进程仍持有正式数据库或用户文件。若无法证明所有潜在写入者已停止，不得开始备份。
- 不停止与 StudyForge 无关的系统进程。不得使用“结束所有 Python 进程”这类范围不明确的命令。
- 从一致性快照开始到数据库快照和用户文件复制全部结束，写入进程保持停止。任何写入恢复都必须发生在整套备份完成或明确失败并终止之后。

### 14.2 正式数据目录完整枚举

**建议设计**：Batch 0 必须递归枚举正式数据目录中的全部文件和子目录，包括隐藏文件、空目录、`.db-wal`、`.db-shm`、日志、临时文件和无法识别的文件。

最低分类：

| 分类 | 典型内容 | 处理要求 |
|---|---|---|
| 数据库 | `.db`、WAL、SHM、journal | 记录路径、大小、哈希、Schema；`.db` 通过 SQLite Backup API 处理。WAL 是持久化事务数据，SHM 是可由 SQLite 重建的临时共享内存索引；WAL/SHM 均不单独作为恢复源 |
| 用户文件 | 原始文档、图片、文献文件、实验数据、Agent 文件和工作区内容 | 与数据库快照纳入同一一致性集合，记录文件引用 |
| 秘密材料 | `secrets/master.json`、密钥、Token、凭据和类似文件 | 单独加密保护、限制访问，不进入普通明文备份包 |
| 配置 | `.env`、配置文件、设备或部署配置 | 默认不进入实验数据库；完整枚举并评估是否需要恢复 |
| 缓存 | 可重建缓存、临时导出、派生文件 | 不因“可重建”而擅自排除；记录分类理由和排除依据 |
| 未知文件 | 无法确认用途、归属或敏感性的文件 | 一律保留并标记 `unknown`，不得擅自排除 |

枚举规则：

- 清单至少记录相对路径、绝对路径指纹、对象类型、分类、大小、修改时间、SHA-256、是否为链接/重解析点、分类依据和读取状态。
- 目录也进入清单；空目录不能被静默遗漏。
- 默认不跟随符号链接、目录联接或其他重解析点。记录其存在和目标信息，未经负责人批准不得遍历到数据目录之外。
- 不允许使用扩展名、目录名或经验规则静默排除未知文件。每项排除都必须有负责人可见的书面依据。
- SQLite `-shm` 文件即使以只读方式打开 WAL 数据库，也可能更新共享内存索引。应记录其前后哈希和“volatile SQLite coordination file”状态，但该变化本身不构成业务数据写入；一致性门禁必须独立比较主 `.db`、`-wal` 和所有非易失文件。
- 正式目录不可读、清单期间内容变化或出现无法解释的新文件时，立即停止并进入失败报告流程。

### 14.3 SQLite 一致备份

**建议设计**：

不能直接复制活跃 `.db` 文件作为有效备份，也不能仅凭备份文件存在就认为备份成功。

执行顺序：

1. 完成进程识别并停止所有潜在写入者，确认没有残留写连接。
2. 记录停止后的数据库文件状态和 Schema/表数量基线。
3. 使用只读源连接和 `sqlite3.Connection.backup()` 把每个数据库写入正式数据目录之外的临时目标。
4. 备份目标必须是新创建的受控目录；不得覆盖任何已有数据库或正式文件。
5. 对每个备份副本以只读方式执行 `PRAGMA quick_check`、外键检查和 Schema 读取。
6. 记录每个数据库的表数量、表清单、Schema 版本、各表记录数以及关键记录摘要。
7. 只有在数据库快照和用户文件复制都已完成且清单闭合后，才允许恢复业务进程。

约束：

- `PRAGMA wal_checkpoint(TRUNCATE)` 会改变正式数据库所在目录的文件状态，不属于纯读取操作。Batch 0 不默认执行 checkpoint；如确需执行，必须作为单独写入动作再次申请批准。
- 备份工具不得用普通文件复制冒充 SQLite Backup API 的结果。
- 数据库复制完成前后必须比较源库与副本的逻辑结构；不能只比较文件大小。
- 停止写入后，所有主 `.db` 和 `-wal` 文件必须保持内容哈希不变。`-shm` 哈希变化须单独记录为 SQLite 临时共享内存更新；若 `.db` 或 `-wal` 发生变化，立即停止。
- 如果数据库无法以只读方式打开、Backup API 报错、快照期间发现写入或 quick_check 不为 `ok`，立即停止，不得继续下一数据库。

### 14.4 一致性集合、清单与哈希

**建议设计**：

数据库快照和用户文件共同组成一个备份集合，并生成可审核的恢复材料：

```text
backup-set/
  manifest.json
  sha256sums.txt
  inventory-before.json
  schema-and-counts.json
  file-reference-report.json
  restore-instructions.md
  restore-drill-report.md
  failure-log.md
  databases/
  user-files/
  protected-secrets/
```

清单要求：

- `inventory-before.json` 覆盖正式数据目录的完整枚举结果。
- `manifest.json` 记录备份 ID、开始/结束时间、正式目录、工具版本、停止进程、每个源对象与快照对象、分类、大小、哈希、Schema 版本和生成顺序。
- `sha256sums.txt` 对备份集合中的每个普通文件生成 SHA-256；秘密材料的哈希清单本身也必须按秘密材料保护。
- 恢复说明必须包含恢复前置条件、恢复目标规则、文件顺序、数据库验证命令、秘密材料恢复的额外审批要求以及失败回滚方式。
- 清单与备份文件必须相互闭合：不得存在“清单有但备份缺失”“备份有但清单未记录”或“备份后哈希变化”的对象。
- 文件引用报告必须核对数据库记录到用户文件的逻辑引用。不能仅凭目录相同就认定引用完整。

恢复点原则：

- Batch 0 生成的是实施前基线恢复点。当前 `cloud_auth.db` 尚不存在，因此 Batch 0 不保证包含该数据库，也不得在报告或恢复说明中声称包含未来才创建的 Cloud Auth Schema。
- 每个可能修改数据的批次都必须建立与自身范围对应的独立恢复点；后续恢复不得默认依赖 Batch 0。
- 每个恢复点必须有唯一 `recovery_point_id`、批次编号、阶段（`pre`/`post`）、覆盖的数据库和文件范围、独立 `manifest.json`、独立 SHA-256 清单、Schema/记录数校验报告和恢复说明。
- 恢复点生成同样遵守停写、SQLite Backup API、数据库与用户文件一致性、秘密材料保护和隔离恢复演练要求。
- 后续批次只能从其声明的恢复点恢复。若该恢复点未通过校验，必须停止该批次，不能回退为“使用 Batch 0 试试”。

### 14.5 秘密材料保护

`secrets/master.json` 以及其中的密钥、Token、凭据都属于高敏感材料。

**建议设计**：

- 秘密材料不进入普通明文备份包，不与业务数据库和用户文件混放。
- 备份必须默认静态加密，使用与备份文件分离保存的保护密钥或受控密钥服务。不得把解密密钥写在备份目录、恢复说明或源码中。
- 备份目录使用最小权限 ACL；仅指定备份负责人和恢复审批人可以读取。每次读取、复制、解密和恢复都需要审计记录。
- 秘密内容、密钥值、Token 和完整环境变量不得写入终端输出、普通日志、manifest 摘要或错误报告。
- 秘密材料不得同步到 Cloud、聊天附件、公共网盘或未经批准的本机临时目录。
- 恢复秘密材料需要单独审批。恢复演练默认只验证加密包存在、受控访问和哈希一致性；若需要实际解密恢复，必须在隔离的受保护目录中进行并记录审批人和访问记录。

本次负责人已批准的保管方案：

- `secrets/master.json` 单独打包为 `protected-secrets/secrets-master.sfsecrets`。
- 使用项目现有 `cryptography` 依赖提供的 AES-256-GCM；每个密文使用独立随机 nonce，并把备份标识写入认证数据。
- 备份密钥是独立生成的 32 字节随机密钥，不复用 `secrets/master.json` 内的任何 keyring key。
- 备份密钥不得写入 `backup_root`、恢复说明、源码或普通日志。
- 当前 Windows 账户的可操作密钥副本存入 Windows Credential Manager；离线恢复副本由负责人在密码管理器或离线介质中保存。
- 备份目录 ACL 仅允许当前 Windows 账户和指定恢复审批人访问；读取、解密和恢复均记录审计日志。
- DPAPI 只保留本机兼容能力，不作为唯一灾备方式。

### 14.6 隔离恢复演练

**建议设计**：

- 负责人必须分别批准两个不同的根目录：

```text
backup_root
  只存放按该根目录组织、受访问控制的备份集合和恢复点。

restore_drill_root
  只存放隔离恢复演练目标，不存放正式备份集合。
```

本次负责人已批准：

```text
backup_root         = D:\StudyForge_Backups\phase1
restore_drill_root  = D:\StudyForge_RestoreDrills\phase1
```

- `backup_root` 与 `restore_drill_root` 必须互不重叠，不能相同、互相包含或以链接/重解析点方式指向同一位置。
- 两者都必须与正式数据目录和源码工作区互不重叠；正式数据目录不得位于任一备份或演练根目录内。
- 每次恢复演练的目标必须是已批准的 `restore_drill_root` 的后代目录，不能直接使用 `restore_drill_root` 本身，也不能只凭“路径看起来不同”就通过。
- 执行前把 `backup_root`、`restore_drill_root`、正式数据目录、源码工作区和本次恢复目标解析为规范化绝对路径，包括大小写归一化、分隔符归一化、尾部分隔符处理和重解析点解析。
- 对五个规范化路径做两两关系检查，判断是否相等、祖先包含后代或后代被祖先包含。任一路径不存在、解析失败、跨卷行为不明确或出现重叠时立即停止。
- 恢复目标验证通过后，在创建任何文件之前再次检查最终父目录仍位于 `restore_drill_root` 内；创建后再次验证最终路径未越界。
- 恢复演练只能写入上述已验证目标，不得覆盖或写入正式数据目录、源码工作区或 `backup_root` 中的备份材料。
- 恢复只从已经完成哈希校验的备份集合读取，不得重新读取正式数据库作为恢复源。
- 恢复后的每个数据库都执行 `PRAGMA quick_check`、外键检查、Schema 版本检查、表数量检查和关键记录数量比对。
- 恢复后的每个用户文件都重新计算 SHA-256，并与 `sha256sums.txt` 比对。
- 文件引用完整性使用恢复后的数据库和恢复后的用户文件副本进行核对。
- 演练结束后不自动删除临时目录、失败现场或报告。清理属于新的独立操作，必须另行审批。

### 14.7 Batch 0 验收标准

只有以下项目全部通过，Batch 0 才能标记完成：

- 正式数据目录已完整枚举；未知文件和隐藏文件均有记录，没有静默排除。
- 若 `cloud_auth.db` 在 Batch 0 时不存在，恢复点清单必须明确记录为“预期不存在”，不能生成伪造副本或宣称已包含该库。
- `backup_root` 与 `restore_drill_root` 已分别批准且互不重叠；两者均不与正式数据目录、源码工作区重叠。
- 每个恢复目标都位于 `restore_drill_root` 内，规范化路径和重解析点检查通过。
- 备份期间所有已知潜在写入进程均已停止，并有可审计的停止记录。
- 每个数据库均来自 SQLite Backup API 生成的一致快照，没有把直接复制活跃 `.db` 当作有效备份。
- 每个备份数据库的 `PRAGMA quick_check` 返回 `ok`。
- 每个备份数据库的外键检查没有未解释的违规项。
- 备份前后表数量、Schema 版本和关键记录数量符合预期；任何差异均有书面解释或导致失败。
- 正式目录与备份集合中的所有文件都有 SHA-256，且恢复副本重新校验后一致。
- 数据库记录与用户文件的引用完整性检查通过，或无法判定的引用被明确列为待验证且阻止进入 Batch 1。
- 隔离目录恢复演练完成，且正式数据目录没有被恢复流程写入。
- 秘密材料备份满足访问控制、静态加密、密钥分离和审计要求。
- 文件清单、哈希清单、恢复说明和恢复演练报告齐全并相互一致。

### 14.8 立即停止条件

出现以下任一情况时，立即停止 Batch 0，不执行后续步骤，也不进入 Batch 1：

- 任一正式数据文件或子目录无法读取、无法枚举或枚举过程中发生变化。
- 任一潜在写入进程无法停止，或无法证明数据库没有残留写连接。
- SQLite 源库无法打开，Backup API 失败，目标路径冲突或备份文件已存在。
- `PRAGMA quick_check` 不为 `ok`，或外键检查、Schema、表数量、关键记录数量与基线不一致。
- 任一非易失文件哈希计算失败或发生无法解释的变化，或恢复副本哈希与清单不一致。
- 用户文件与数据库的引用完整性无法闭合。
- 秘密材料访问控制、加密或密钥分离未达到要求。
- `backup_root` 与 `restore_drill_root` 相同或重叠。
- 任一批准根目录与正式数据目录或源码工作区相同或重叠。
- 恢复目标不在已批准的 `restore_drill_root` 内，或规范化/重解析点检查失败。
- 备份集合中的清单、数据库和用户文件不能相互闭合。

失败处理：

- 保留现有失败现场、日志和已生成的备份材料。
- 记录失败时间、阶段、目标路径、错误摘要、影响范围和已经停止/恢复的进程。
- 不删除 `$null`、其他未跟踪文件、已有工作区修改、临时快照或失败材料。
- 不自动修复、不绕过失败项、不继续执行后续数据库或恢复步骤。

## 15. 分批实施计划

### Batch 0：一致性备份、完整清单与隔离恢复演练

| 项目 | 内容 |
|---|---|
| 修改范围 | Batch 0 初始阶段只允许生成经批准的备份、完整文件清单、SHA-256 校验报告、Schema/记录数报告、文件引用报告和隔离恢复演练报告 |
| 不允许修改 | 业务代码；数据迁移脚本；数据库 Schema；正式数据库；现有账号、Session 或业务表；`$null`；其他未跟踪文件；已有工作区修改 |
| 前置条件 | 负责人已批准本设计；`backup_root = D:\StudyForge_Backups\phase1`；`restore_drill_root = D:\StudyForge_RestoreDrills\phase1`；二者互不重叠且均不与正式数据目录、源码工作区重叠 |
| 允许停止的服务 | `python -m uvicorn app.main:app --host 127.0.0.1 --port 8100`；`python -m app.science.worker`；队列模式下的 `python -m app.agent.worker`；`python -m app.desktop.runtime` 或 Tauri Desktop；其他已确认正在使用正式数据目录的 Agent、Science、文献翻译、同步或后台任务 |
| 停机窗口 | 最长 60 分钟，目标 20 分钟内完成写入停止和数据快照；45 分钟仍未完成时中止 Batch 0、保留现场并恢复服务 |
| 秘密材料保管 | AES-256-GCM 独立加密；32 字节随机备份密钥与备份分离；Windows Credential Manager 保存可操作副本；负责人另行保存离线恢复副本 |
| 实施内容 | 按第 14 节建立实施前基线恢复点；该恢复点不包含尚未创建的 `cloud_auth.db`。执行完整枚举、写入进程停止、SQLite Backup API 快照、数据库/用户文件一致性备份、哈希与引用核对、秘密材料受控归档和隔离恢复演练 |
| 明确不包含 | 不创建或运行正式数据迁移脚本；不新增 Cloud Auth 表；不修改 owner_id；不清理或重写正式数据 |
| 风险等级 | 中；备份过程涉及服务停止、敏感文件和恢复目标验证，但不改变业务数据结构 |
| 测试项目 | `backup_root`/`restore_drill_root`/正式目录/源码工作区规范化路径门禁、完整清单闭合、停止进程记录、Backup API 产物检查、quick_check、外键检查、Schema/表数/关键记录数、哈希复核、文件引用检查和隔离恢复演练 |
| 数据验证 | 正式数据集合在备份前后逻辑一致；`cloud_auth.db` 当前不存在时必须在清单和报告中明确记录“预期不存在”，不能伪造或误报；备份集合与清单和哈希相互闭合；恢复副本通过第 14.7 节全部验收项 |
| 回滚方法 | Batch 0 生成实施前基线恢复点；该恢复点不保证包含尚未创建的 `cloud_auth.db`。Batch 0 不执行正式迁移，因此不需要回滚数据结构；失败时保持正式目录不变并保留全部失败材料，不自动删除临时目录或副本 |
| 验收条件 | 第 14.7 节全部通过；第 14.8 节没有任何未解决停止条件；负责人完成书面验收后才可讨论 Batch 1 |

### Batch 1：新增 Cloud Auth Schema

| 项目 | 内容 |
|---|---|
| 修改范围 | `app/auth/cloud_store.py`、`app/auth/models.py`、`app/desktop/migrations.py`、`tests/test_cloud_auth_schema.py` |
| 不允许修改 | 删除 `local_users`/`local_sessions`；修改现有 owner_id |
| 前置条件 | Batch 0 通过；建立独立 `pre-Batch1` 基线恢复点，并在其中明确记录 `cloud_auth.db` 当前是否存在 |
| 实施内容 | 新增 Cloud Auth 表；暂时不挂业务路由 |
| 风险等级 | 中低 |
| 测试项目 | 空库初始化、旧库新增表、confirmed 部分唯一索引、重复迁移、事务失败回滚 |
| 数据验证 | 旧表记录数不变；新表为空；新 `cloud_auth.db` 的 Schema、quick_check、外键和表数量通过校验 |
| 回滚方法 | 代码开关关闭；需要恢复时只能使用独立 `pre-Batch1` 恢复点，不能默认使用 Batch 0；不 DROP 新表 |
| 验收条件 | 旧登录仍正常；新表只在 feature flag 下创建；Schema 创建和一致性校验完成后，再建立独立 `post-Batch1` 恢复点 |

### Batch 2：Cloud 注册、登录和 Token 核心

| 项目 | 内容 |
|---|---|
| 修改范围 | `app/auth/service.py`、`app/api/routes_cloud_auth.py`、Provider base、验证码 sender adapter、相关测试 |
| 不允许修改 | 旧 `/experience/login` 行为；业务模块 owner_id |
| 前置条件 | Batch 1 通过；执行前建立独立 `pre-Batch2-cloud-auth` 恢复点 |
| 实施内容 | 密码哈希 Argon2id、验证码、登录、Access/Refresh、撤销和日志 |
| 风险等级 | 中高 |
| 测试项目 | 注册、验证码过期、密码登录、Refresh 轮换、重放、退出、全部退出、日志脱敏 |
| 数据验证 | 只写新 Cloud 表；不写业务模块 owner |
| 回滚方法 | Feature flag 关闭；撤销新 Session；需要恢复时只使用 `pre-Batch2-cloud-auth` 恢复点；旧 `auth.db` 保持不变 |
| 验收条件 | 新接口测试通过；旧认证仍通过；恢复点清单、哈希、校验报告和恢复说明齐全；Token 回滚失效机制尚未完成设计并验收前，只能进行开发/隔离环境验证，不得开放给真实用户 |

### Batch 3：旧账号映射与冲突检测

| 项目 | 内容 |
|---|---|
| 修改范围 | `app/auth/legacy_mapping.py`、迁移 CLI、管理员/确认接口、测试 |
| 不允许修改 | 旧用户记录；不自动合并 |
| 前置条件 | Batch 2 通过；执行前建立独立 `pre-Batch3-legacy-mapping` 恢复点 |
| 实施内容 | source_scope、legacy link、歧义检测、确认码、旧 PBKDF2 验证和 Argon2 升级 |
| 风险等级 | 高 |
| 测试项目 | 相同 ID 不同来源、唯一账号、错误密码、过期迁移码、并发重复确认、部分唯一索引、冲突、重复确认、迁移码重放 |
| 数据验证 | 旧表只读；每个 `source_scope + legacy_user_id` 至多一条 confirmed；candidate/conflict 不参与 owner 计算；`legacy_identity_links` 可追溯 |
| 回滚方法 | 需要恢复时使用 `pre-Batch3-legacy-mapping` 恢复点；不能默认使用 Batch 0；旧 `auth.db` 和业务数据保持不变 |
| 验收条件 | 无自动合并；所有映射可审计；原子确认和并发拒绝测试通过；迁移码防重放机制完成并验收前，不得向真实用户开放 |

### Batch 4：Desktop Cloud 登录

| 项目 | 内容 |
|---|---|
| 修改范围 | Tauri Rust auth commands、Desktop 登录页、PKCE callback、`static/desktop.js` |
| 不允许修改 | Desktop 文件、Agent、Science 业务 |
| 前置条件 | Batch 2、3；执行前建立独立 `pre-Batch4-desktop-login` 恢复点 |
| 实施内容 | 系统浏览器登录、PKCE、Refresh Token 安全存储、设备注册 |
| 风险等级 | 高 |
| 测试项目 | 成功登录、取消、state 不匹配、超时、设备撤销、Token 不落 localStorage |
| 数据验证 | auth cache 只新增本地身份映射；业务数据不变 |
| 回滚方法 | 关闭 Desktop Cloud 登录开关；需要恢复 Cloud Auth 数据时使用 `pre-Batch4-desktop-login` 恢复点；旧本地登录继续 |
| 验收条件 | Token 不出现在 localStorage/普通配置/SQLite 明文；Token 回滚失效机制完成并验收前不得面向真实用户启用 |

### Batch 5：离线 Lease 与多账号隔离

| 项目 | 内容 |
|---|---|
| 修改范围 | Cloud Lease 签发、Desktop 离线验证、Runtime Identity、切换账号 UI |
| 不允许修改 | 业务数据文件结构；不同用户数据目录混用 |
| 前置条件 | Batch 4；执行前建立独立 `pre-Batch5-offline-lease` 恢复点 |
| 实施内容 | 72 小时离线、7 天限制、账号切换清理、设备绑定 |
| 风险等级 | 高 |
| 测试项目 | 断网、Lease 过期、刷新失败、退出登录、A/B 账号切换、同机多用户 |
| 数据验证 | 离线 outbox owner 仍为已认证 user_id |
| 回滚方法 | 关闭离线 Lease；停止写入后使用 `pre-Batch5-offline-lease` 恢复点处理 Cloud Auth 数据；本地 lease 的清理需单独审批；线上登录继续可用 |
| 验收条件 | 账号切换后无法访问上一账号数据 |

### Batch 6：统一身份适配层

| 项目 | 内容 |
|---|---|
| 修改范围 | `app/auth/identity.py`、`app/auth/ports.py`、所有路由 owner helper、Deps |
| 不允许修改 | 现有 owner_id；不批量 update 业务表 |
| 前置条件 | Batch 3、5；执行前建立独立 `pre-Batch6-identity-adapter` 恢复点 |
| 实施内容 | `effective_owner_id(RequestIdentity)` + legacy alias resolver；旧路由兼容 |
| 风险等级 | 高 |
| 测试项目 | 不同 UUID/学号/用户名、A/B 伪造、所有模块 owner 一致性 |
| 数据验证 | 新数据写 canonical user_id；旧数据仍可读 |
| 回滚方法 | 切换回 compatibility resolver；需要处理 Cloud Auth 数据时使用 `pre-Batch6-identity-adapter` 恢复点；不删除 alias 表 |
| 验收条件 | 所有模块一致；旧数据可读；无 owner 批量变更；Token 回滚失效机制完成并验收前不得面向真实用户启用 |

### Batch 7：第三方登录接入

| 项目 | 内容 |
|---|---|
| 修改范围 | Provider Adapter、链接/解绑、回调 UI |
| 不允许修改 | 未配置 Provider 的登录成功状态 |
| 前置条件 | 外部应用凭证；Batch 2、3、4；执行前建立独立 `pre-Batch7-provider-login` 恢复点 |
| 实施内容 | GitHub/微信/QQ/Apple 逐个启用 |
| 风险等级 | 中高 |
| 测试项目 | Mock 流程、state/PKCE、回调重放、邮箱冲突、解绑、撤销 |
| 数据验证 | 每个 identity 唯一；不自动按邮箱合并 |
| 回滚方法 | Feature flag 关闭 Provider；撤销绑定 token；需要恢复 Cloud Auth 数据时使用 `pre-Batch7-provider-login` 恢复点 |
| 验收条件 | 无凭证时明确 `not_configured`；Token 回滚失效机制完成并验收前不得面向真实用户启用 |

### Batch 8：正式旧数据迁移

| 项目 | 内容 |
|---|---|
| 修改范围 | 单独迁移工具；迁移记录表；业务表 owner_id 映射 |
| 不允许修改 | 未经确认自动迁移；不删除旧 owner 字段 |
| 前置条件 | Batch 6 多用户测试通过；用户再次明确批准；执行前建立独立 `pre-Batch8-owner-migration` 全量恢复点 |
| 实施内容 | 在副本验证后，按已确认映射更新指定表 owner_id；建立旧 owner→新 owner 审计记录 |
| 风险等级 | 极高 |
| 测试项目 | 副本迁移、回滚、主键冲突、外键、关联、文件目录、权限 |
| 数据验证 | 每表前后数量、owner、主键、关键字段、业务统计一致 |
| 回滚方法 | 仅使用 `pre-Batch8-owner-migration` 恢复点恢复数据库和用户文件；撤销迁移后 Token；不能默认依赖 Batch 0 |
| 验收条件 | 通过独立人工验收；任一核心校验失败即停止 |

## 16. 风险清单

| 风险 | 等级 | 原因 | 缓解 |
|---|---|---|---|
| 旧 user_id 在多实例相同 | Critical | 仅凭 ID 会错误合并不同人 | source_scope + 本地确认 |
| 直接重写 owner_id | Critical | 可能改变主键、索引和跨表关联 | 单独 Batch 8，副本演练 |
| 默认账号密码固定 | High | 无法证明真实身份 | 保留为 dev seed，人工确认 |
| Token 存 localStorage | High | XSS 或本机脚本可读取 | HttpOnly Cookie / Credential Manager |
| Session Token 明文入库 | High | DB 泄露即会话泄露 | 只存 token hash |
| 无 Refresh 轮换 | High | 重放无法发现 | family + rotation |
| 多模块 owner 规则不同 | Critical | 数据拆到不同 owner | 统一 RequestIdentity |
| 本地 DB 同名但未同步 | High | 用户误以为数据共享 | UI 标记“仅本设备”，后续 sync |
| WAL 活跃时复制 DB | Critical | 备份可能与用户文件和事务状态不一致 | 停止写入进程后使用 SQLite Backup API |
| 数据目录枚举遗漏 | Critical | 未知文件或被排除文件可能在恢复后永久丢失 | 全量清单；未知项默认保留并要求人工确认 |
| 数据库与用户文件快照漂移 | Critical | 恢复后记录可能指向不存在或已变化的文件 | 在整个快照窗口保持服务停止并建立一致性集合 |
| 秘密材料进入普通备份 | Critical | API Key、Token 或主密钥泄露 | 独立加密、最小权限、密钥分离和访问审计 |
| 恢复演练误写正式目录 | Critical | 备份演练本身可能覆盖正式数据 | 独立临时目录、规范路径重叠检查和写入前停止门禁 |
| 后续批次误用 Batch 0 恢复 | Critical | Batch 0 不包含尚未创建的 `cloud_auth.db`，会造成误恢复或错误宣称已恢复 | 每批独立恢复点；清单、哈希、校验报告和恢复说明齐全 |
| 旧账号并发重复认领 | Critical | 复合唯一键无法阻止同一旧账号确认给多个 Cloud 用户 | confirmed 条件唯一索引 + `BEGIN IMMEDIATE` + 事务内复核 |
| 备份与恢复演练目录重叠 | Critical | 演练可能覆盖备份材料或正式数据的某个父目录 | `backup_root` 与 `restore_drill_root` 独立批准和规范化路径门禁 |
| 旧 Demo 数据未迁移 | High | 文献和 Growth 读旧状态 | 单列迁移批次 |
| 第三方邮箱相同 | High | 错误合并账号 | 必须显式绑定 |
| Web Cookie 无 Secure | High | 网络泄露 | production 强制 Secure |

## 17. 回滚设计

### 代码回滚

- Cloud Auth 全部位于新模块和 Feature Flag 后面。
- 关闭 flag 后恢复旧 `/experience/*` 认证入口。
- 不删除旧表和旧字段。

### 数据库回滚

- Batch 0 只建立实施前基线恢复点，不包含尚未创建的 `cloud_auth.db`，不能作为所有后续批次的默认回滚源。
- Batch 1 在创建 Cloud Auth Schema 前建立 `pre-Batch1` 恢复点，并在 Schema 创建和一致性校验完成后建立独立的 `post-Batch1` 恢复点。
- Batch 2 及以后，每个可能修改 Cloud Auth 数据或业务归属数据的批次，在执行前建立独立恢复点。恢复点必须包含其声明范围内的数据库、用户文件、清单、哈希、校验报告和恢复说明。
- 每个后续批次只能从其声明的恢复范围内恢复。若该恢复点缺失或校验失败，停止该批次，不得退回到 Batch 0。
- 新表不立即删除，只标为 disabled。
- 若必须恢复 `cloud_auth.db`，恢复前撤销所有新 Session；旧 `auth.db` 保持原状。
- 业务 owner 迁移批失败时，使用 `pre-Batch8-owner-migration` 一致恢复点恢复所有声明范围内的数据库和用户文件。
- 任何恢复都必须先在 `restore_drill_root` 内完成隔离演练和校验；没有通过演练的恢复点不能用于正式恢复。

### Token 回滚

- 恢复 `cloud_auth.db` 可能恢复其中已有的新 Session；恢复后必须使所有已签发 Token 失效。具体采用 token epoch、session version、签名密钥轮换还是组合机制，仍属于后续批次待设计事项。
- 已签发 Access/Refresh Token 全部失效。
- Desktop 重新联网认证。
- Token 回滚失效机制完成设计、实现和恢复演练之前，不得将注册、登录、Refresh、Desktop Cloud 登录或第三方登录等依赖该机制的功能投入真实用户使用。

## 18. 初始决策与仍需确认事项

### 18.1 本次纳入设计的初始决策

| 决策 | 初始选择 | 状态 |
|---|---|---|
| Auth 实现 | FastAPI 内建 Cloud Auth Adapter | 已采纳 |
| 离线策略 | 72 小时完整使用 + 4 天只读 | 已采纳，可后续调整 |
| `student_id` | 增加 `school_code`；普通用户可不填学校 | 已采纳 |
| `username` | 可修改；旧用户名初始保留 180 天 | 已采纳 |
| 首发验证渠道 | 邮箱优先 | 产品初选 |
| 首批第三方登录 | GitHub 优先，微信/QQ 后续 | 产品初选 |
| 固定测试账号 | 仅 development 创建 | 已采纳 |
| 旧 `owner_id` 迁移 | 推迟到 Batch 8，单独审批 | 长期保护原则 |
| Cloud 身份数据库 | 独立 `cloud_auth.db` | 已采纳 |
| Desktop 重装 | 默认生成新 `device_id`，旧数据重新授权 | 已采纳 |
| Batch 0 备份目录 | `D:\StudyForge_Backups\phase1` | 负责人已批准 |
| Batch 0 恢复演练目录 | `D:\StudyForge_RestoreDrills\phase1` | 负责人已批准 |
| Batch 0 停机窗口 | 最长 60 分钟，目标 20 分钟，45 分钟未完成即中止 | 负责人已批准 |
| 秘密材料备份 | AES-256-GCM；Credential Manager + 离线恢复副本 | 负责人已批准 |

### 18.2 仍需外部条件或负责人确认

1. 邮箱验证码服务商和发件域名。
2. 短信服务商；首发阶段可暂不启用。
3. GitHub OAuth App 的 Client ID、Secret 和回调地址。
4. 微信开放平台、QQ 互联和 Apple Developer 的应用审核与凭证。
5. 学校代码的具体格式与来源。
6. 旧用户名 180 天后的复用规则。
7. 旧 Desktop 数据认领时是否需要管理员双重审核。
8. Batch 8 正式 owner_id 迁移的最终窗口与人工验收人。

### 18.3 后续批次待设计事项

以下事项当前只确认必须实现，尚未选择最终实现机制，不得标记为已实现：

| 事项 | 当前要求 | 待完成设计 |
|---|---|---|
| Token 回滚失效机制 | 本地单机 AuthControl Epoch/Authority 已实现；整个系统一起回退和远程多实例可信代际仍待设计 | 将本地 AuthControl 迁移到中央服务或可信硬件；定义整机回滚检测、远程不可用时 fail-closed 和跨区域恢复策略 |
| 旧账号迁移码防重放 | Batch 3A 已实现 Argon2id 哈希、短时 TTL、source_scope 绑定、尝试上限和事务内一次性消费 | 在 Batch 3B 中完成脱敏并发压力、跨设备用户流程和撤销/补发演练 |
| Desktop 本地文件物理隔离 | A 用户文件不能被 B 用户通过路径、缓存、归档或工作区读取 | 设计每用户物理目录、Windows ACL、路径规范化和重解析点防护、文件句柄隔离、归档/备份排除、删除语义及跨账号迁移审批 |

## 19. 推荐结论

最安全的 Phase 1 顺序：

```text
一致性备份与隔离恢复演练
→ 新增 Cloud Auth 表
→ Cloud 注册/登录/Token
→ 旧账号映射 dry-run
→ Desktop Cloud 登录
→ 离线 Lease
→ 统一身份适配层
→ 多用户隔离验收
→ 经单独批准的旧 owner 数据迁移
```

关键决定：

- `user_id` 是 Cloud 不可变主键。
- `owner_id` 新数据使用 `user_id`。
- 旧数据在映射确认前不重写。
- `student_id` 和 `username` 只作为身份属性，不作为新数据主键。
- 设备 ID 每台安装独立。
- 旧密码只用于一次验证，不重置成固定密码。
- 同一 `source_scope + legacy_user_id` 最多存在一条 confirmed 映射，候选和冲突记录不代表归属。
- Batch 0 是实施前基线，不包含未来创建的 `cloud_auth.db`；每个后续批次必须使用自己的独立恢复点。
- Token 回滚失效机制完成并验收前，认证相关功能不得开放给真实用户。
- 任何正式迁移先备份、副本演练、再申请批准。

## 20. 本轮实际修改

本节记录此前的“只修改方案文档”轮次；其后的正式 Batch 0/Batch 1 执行结果见第 21、22 节。

本轮只更新本文件：

```text
docs/architecture/PHASE1_CLOUD_AUTH_IMPLEMENTATION_PLAN.md
```

本轮：

- 未修改业务 Python 代码。
- 未修改 Rust、HTML、CSS 或 JavaScript。
- 未修改任何数据库 Schema。
- 未创建、删除或迁移数据库表。
- 未修改正式用户数据。
- 未创建或删除正式用户。
- 未修改账号密码。
- 未执行正式迁移、重置、格式化或整理。
- 未启动应用验证登录。
- 未运行自动化测试。
- 未执行任何备份、恢复、文件枚举或目录清理操作。

本次文档补充内容：

- 区分 Desktop Runtime Token、Cloud Access Token、Cloud Refresh Token。
- 明确 Cloud Refresh Token 不得进入 WebView JavaScript。
- 明确离线数据必须带 `owner_id/device_id/entity_id/created_at/sync_state/schema_version`。
- 明确账号切换时的上下文、缓存、SSE、Worker 和 outbox 清理。
- 明确 Desktop 重装生成新 `device_id`，旧设备数据需重新授权。
- 明确 `user_id` 永久不可变，旧 `username` 初始保留 180 天。
- 详细比较 `auth.db` 和 `cloud_auth.db`，选择后者作为 Cloud 身份权威。
- 新增结论按“已验证 / 推断 / 待验证 / 建议设计”标注，不把设计状态写成已实现。
- 将 Batch 0 收紧为只生成备份、清单、校验报告和隔离恢复演练报告，不创建迁移脚本。
- 增加正式数据目录全量枚举、未知文件保留、停写后 SQLite Backup API、一致性备份集合、SHA-256 和恢复验收标准。
- 增加秘密材料访问控制、静态加密、密钥分离、审计和单独恢复审批要求。
- 将 Token 回滚失效、旧账号迁移码防重放和 Desktop 本地文件物理隔离列为后续批次待设计事项。
- 区分 `backup_root` 与 `restore_drill_root`，增加规范化路径、防包含/重叠和恢复目标越界检查。
- 明确 Batch 0 不包含未来创建的 `cloud_auth.db`，Batch 1 前后及后续每个改数批次使用独立恢复点。
- 增加 `legacy_identity_links` confirmed 条件唯一索引、原子确认、并发拒绝和状态转换规则。
- 明确 Token 回滚失效机制完成前，不向真实用户开放相关认证功能。

该文档补充轮次随后已由负责人审阅并批准；Batch 0 和 Batch 1 Schema-only 实施结果见下文。

## 21. Batch 0 实际执行记录

执行日期：2026-11-29

- `backup_root`：`D:\StudyForge_Backups\phase1`
- `restore_drill_root`：`D:\StudyForge_RestoreDrills\phase1`
- 基线恢复点：`batch0-pre-20261129T105551+0800`
- 隔离恢复演练：`batch0-drill-20261129T105803+0800`
- 完整清单：30 个条目，其中 15 个文件、15 个目录，0 个重解析点，未知项未排除。
- SQLite 备份：8 个 `.db` 文件全部通过 SQLite Backup API 生成。
- 数据库校验：8/8 `quick_check=ok`，外键违规 0，逻辑表数量差异 0。
- 持久文件稳定性：主 `.db`、`-wal` 和其他非易失文件变化 0。
- 临时 SQLite `-shm`：3 个可重建共享内存索引更新，已单独记录，不作为业务数据变化。
- 文件引用：检查 0 条数据库文件引用，未解析引用 0。
- 秘密材料：1 个 `secrets/master.json` 使用 AES-256-GCM 加密；Windows Credential Manager 密钥写入和回读验证通过。
- 恢复演练：备份文件哈希复验、8 个数据库恢复、quick_check、外键、表数和秘密材料内存解密全部通过。
- 验收报告：`batch0-acceptance-report.md`
- 技术验收：PASS，可进入 Batch 1 Schema-only 实施。
- 遗留操作：离线恢复密钥需要负责人自行保存到密码管理器或离线介质；完成前不得开放真实用户认证。

## 22. Batch 1 实际执行记录

本轮实现 Cloud Auth Schema 基础设施，不挂载认证路由，不迁移旧 owner 数据。

修改和新增：

- 新增 `app/auth/cloud_store.py`：独立 `cloud_auth.db`、Schema v1、feature flag、初始化、幂等迁移以及 Batch 1 前后独立恢复点。
- 修改 `app/config.py`：增加默认关闭的 `cloud_auth_enabled`、`cloud_auth_db` 和 `cloud_auth_checkpoint_dir` 配置。
- 修改 `app/deps.py`：仅在 feature flag 启用时初始化 Cloud Auth。
- 修改 `app/desktop/migrations.py`：修复同一版本迁移语句被重新排序的问题；修复 Windows 上 WAL 连接未关闭导致回滚恢复失败的问题。
- 新增 `tests/test_cloud_auth_schema.py`。
- 修改 `tests/test_desktop_data_protection.py`，增加迁移顺序和 WAL 回滚回归测试。

Schema v1 包含 10 张表：

- `cloud_users`
- `cloud_credentials`
- `cloud_identities`
- `cloud_sessions`
- `cloud_refresh_tokens`
- `cloud_devices`
- `verification_codes`
- `login_logs`
- `legacy_identity_links`
- `cloud_username_history`

安全约束：

- `cloud_auth_enabled` 默认 `false`。
- 正式目录当前没有创建 `cloud_auth.db` 或 `cloud_auth_checkpoints`。
- 旧 `auth.db`、`local_users` 和 `local_sessions` 未修改。
- `access_token_hash` 和 `refresh token hash` 不允许明文 Token。
- `legacy_identity_links` 使用 `status='confirmed'` 部分唯一索引，确保同一 `source_scope + legacy_user_id` 最多一条 confirmed 归属。
- confirmed 行必须同时具有确认时间、证明方式和证据摘要。
- 本批没有新增任何 `/api/v1/auth/*` 路由。

测试结果：

- Cloud Auth Schema 与旧登录保护：13 passed（包含桌面迁移回归）。
- 全量 Python 测试：368 passed，0 failed。
- 现有警告：Starlette `httpx` 弃用提示、SciPy 精度提示和 TestClient timeout 参数提示；均不是本批新增失败。

下一步必须单独批准 Batch 2；在 Token 回滚失效机制、迁移码防重放和离线恢复密钥保管完成前，不得开放真实用户认证。

## 23. Batch 2 实际执行记录

本轮实现 Cloud 注册、验证码登录、密码登录和 Token 核心，不修改旧 `owner_id`，不迁移旧账号，不启用真实用户认证。

新增：

- `app/auth/cloud_service.py`：Argon2id 密码、验证码、Session、Access/Refresh Token、轮换、重放检测、登录锁定、登出和安全日志。
- `app/auth/verification.py`：验证码发送协议和未配置时明确失败的默认 Sender。
- `app/api/routes_cloud_auth.py`：注册、验证码登录、密码登录、Refresh、登出、全部登出和当前身份接口。
- `tests/test_cloud_auth_service.py`。
- `tests/test_cloud_auth_api.py`。

修改：

- `app/config.py`：增加 Token、验证码、登录失败和锁定时间配置。
- `app/deps.py`：仅当 `cloud_auth_enabled=true` 时初始化 Cloud Auth Service。
- `app/main.py`：仅在 feature flag 启用时挂载 `/api/v1/auth/*`。
- `requirements.txt`：增加 `argon2-cffi`。

已实现接口：

- `POST /api/v1/auth/register/email/request-code`
- `POST /api/v1/auth/register/email/confirm`
- `POST /api/v1/auth/register/phone/request-code`
- `POST /api/v1/auth/register/phone/confirm`
- `POST /api/v1/auth/verification/send`
- `POST /api/v1/auth/login/password`
- `POST /api/v1/auth/login/code`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `POST /api/v1/auth/logout-all`
- `GET  /api/v1/auth/me`

安全实现：

- 密码和验证码使用 Argon2id，数据库不保存明文密码或明文验证码。
- Access Token 为 32 字节随机值，15 分钟；Refresh Token 为 48 字节随机值，30 天。
- 数据库只保存 Token 的 SHA-256 哈希。
- Access/Refresh Cookie 为 HttpOnly；CSRF Cookie 可由前端读取但必须与 `X-CSRF-Token` 一致。
- Refresh Token 采用一次性轮换；检测到已使用 Token 再次出现时，撤销同 family 的全部 Refresh Token 和对应 Session。
- 邮箱/手机号验证码具备有效期、发送冷却、尝试次数和一次性消费限制。
- 密码登录具备失败次数计数、临时锁定和不存在的账号的等价密码校验开销。
- IP 和 User-Agent 只写入哈希，不记录原始值。
- 登出撤销当前 Session；全部登出撤销该用户全部 Session 和 Refresh Token。
- 旧 `/api/v1/experience/*` 和本地 `auth.db` 未修改。
- `cloud_auth_enabled` 默认 `false`；正式数据目录仍没有 `cloud_auth.db`，默认应用没有挂载 Cloud Auth 路由。

验证码投递状态：

- 当前没有配置真实邮箱或短信 Provider。
- 默认 Sender 返回明确的 `email_delivery_not_configured` / `phone_delivery_not_configured`，不会伪造发送成功。
- 测试通过注入 Capturing Sender 覆盖验证码流程，不进入生产数据目录。

验证结果：

- Cloud Auth Schema、Service、API 和迁移回归：29 passed。
- 全量 Python 测试：384 passed，0 failed。
- feature flag 启用时路由挂载、禁用时返回 404 的测试通过。
- 明文 Token、验证码和密码不落库测试通过。

尚未完成，继续阻止真实用户开放：

- 真实邮箱/短信 Provider。
- Token 回滚失效机制。
- 旧账号迁移码防重放。
- 离线恢复密钥的负责人外部保存。
- 多实例限流、邮件模板、密码重置、设备管理和第三方登录。

下一步必须单独批准 Batch 3；不得把 Batch 2 的本地/测试闭环等同于生产认证完成。

## 25. Batch 3A 旧账号迁移隔离开发记录

Batch 3A 已完成隔离开发，不代表 Batch 3B 脱敏演练或 Batch 3C 真实迁移完成。

### 25.1 数据模型与映射规则

- 旧用户主键：`auth.db.local_users.user_id`。
- 新用户主键：`cloud_auth.db.cloud_users.user_id`。
- 映射表：`legacy_identity_links`。
- 业务表关联字段：现存模块统一以 `owner_id` 关联旧/新用户。
- 迁移码表：`legacy_migration_codes`。

映射规则：

- 邮箱、手机号、用户名、学号只能产生候选线索，不能自动确认归属。
- 同一 `source_scope + legacy_user_id` 最多一条 confirmed 映射。
- candidate/conflict 记录不参与 owner 解析。
- 迁移码必须绑定 `source_scope`；接收 Cloud 会话的设备 ID 只作为审计信息。
- 用户必须同时提供有效迁移码和旧 PBKDF2 密码。
- 旧密码只用于一次校验，不迁移为 Cloud 密码。
- 已 confirmed 的旧账号不能由普通用户重新绑定到其他 Cloud 用户。
- 疑似重复邮箱、用户名或学号标记为 conflict，不自动合并。

### 25.2 业务数据关联报告

只读扫描识别了数据库中的 `owner_id` 表。当前 Batch 0 快照中的非空数据：

- `auth.db`：1 个旧用户、1 个旧 Session。
- `learning.db`：3 条 activity、2 条 AI conversation、36 条 AI message、1 条 focus、1 条 vision profile。
- `literature.db`：1 条 `literature_owner_state`。
- 其余业务 owner 表当前为空。
- 存在 1 个 guest owner，无法当作旧账号迁移。

Batch 3A 只生成业务引用报告，不修改任何业务 owner_id。

### 25.3 迁移码与事务

- 迁移码格式为 `XXXX-XXXX`，使用无歧义字符集。
- 数据库只存 Argon2id 哈希，不存明文迁移码。
- 默认有效期 10 分钟，最多尝试 5 次。
- 生成新码时撤销同旧账号的旧 active 码。
- 确认使用 `BEGIN IMMEDIATE`。
- 迁移码消费、candidate→confirmed、Session 安全日志在同一事务内完成。
- 数据库错误会整体回滚，不会留下“码已消费但映射未确认”的半完成状态。
- 并发确认同一码时只能有一个成功。

### 25.4 API

本地 Desktop 运行时：

- `POST /api/v1/auth/legacy/scan`
- `POST /api/v1/auth/legacy/migration-code`

Cloud 登录用户：

- `POST /api/v1/auth/legacy/claim`

旧账号迁移路由还受 `cloud_auth_legacy_migration_enabled` 限制，默认关闭。Cloud runtime 不能生成迁移码或执行本地扫描。

### 25.5 Schema 与测试

Cloud Auth Schema 升级到 v3，只新增：

- `legacy_migration_codes`
- active 码唯一索引
- code expiry 索引

验证结果：

- 旧 auth.db 扫描前后哈希一致。
- 邮箱线索不自动确认。
- 重复邮箱标记 conflict。
- 明文迁移码和旧密码不落库。
- 并发确认只成功一次。
- 错误证明受次数限制。
- 事务日志写入失败时映射与迁移码消费整体回滚。
- API 鉴权和 CSRF 生效，旧账号迁移路由默认不挂载。
- 认证、迁移、备份和 Windows ACL 定向测试：61 passed。
- 全量回归：415 passed，0 failed。

仍未完成：

- Batch 3B 脱敏数据迁移演练。
- 跨多个 SQLite 数据库的业务 owner_id 重写。
- 文件引用和业务索引的完整迁移验证。
- Batch 3C 人工授权、双人复核和真实账号迁移。
- 旧账号迁移 UI。

## 26. Batch 3B 脱敏数据迁移演练记录

Batch 3B 已完成隔离执行器开发，但最终验收被测试隔离问题阻断，当前状态为 **NOT ACCEPTED**。

开发过程中未执行真实 owner_id 迁移；但在最终全量测试后发现正式数据目录中的 `learning.db`、`learning.db-wal`、`literature.db` 与 Batch 0 基线哈希不一致，同时两个零字节 WAL 文件消失。逻辑表数量与 `quick_check` 仍正常，尚未发现记录级数据丢失，但文件级变化违反本轮安全边界。

目前已停止继续运行测试、停止恢复尝试，也未修改正式 ACL。需要先定位是哪条测试或设置重置路径连接了正式数据目录，再决定恢复方案。

### 26.1 跨库事务结论

- 业务数据分布在 learning、exams、library、literature、agent、sync 六个 SQLite 数据库。
- 数据库之间没有声明级联外键，用户归属主要按各表 `owner_id` 逻辑关联。
- 当前不能把整个迁移过程称为跨库原子事务。
- 采用的机制是：不可变源副本 + 每个数据库独立事务 + 持久化批次/步骤账本 + 整批恢复点回滚。
- 状态明确区分 `pending/running/partially_completed/completed/failed/rollback_required/rolled_back`。

### 26.2 迁移范围与预览

- 扫描 80 张直接包含 `owner_id` 的业务表。
- 识别没有 owner_id、但通过同库外键依附于 owner 表的子表。
- 文献 FTS、规则表、Schema 迁移表等没有直接用户列的实体被列为 global/unknown，不静默当作用户数据修改。
- confirmed 映射是唯一可执行来源；candidate/conflict/possible_match 不迁移。
- 一个旧账号对应多个 Cloud 用户或一个 Cloud 用户合并多个旧账号时阻断执行。
- 预览包含数据库、表、旧/新 owner、记录数、文件引用、缺失文件、冲突和无法映射 owner。
- 保留 guest owner 等非旧账号 owner 并报告，不自动迁移。

### 26.3 执行器与幂等性

- 新批次要求源目录和目标目录均与正式数据目录隔离，且源/目标互不重叠。
- 源数据库通过 SQLite Backup API 建立一致性目标副本，源目录只读。
- 源 Manifest 记录数据库哈希、表数量、表记录数和文件哈希。
- 每张直接 owner 表、每个旧/新用户组合都有独立 migration step。
- 每库执行 `BEGIN IMMEDIATE`，单库内部提交；不声称跨库原子。
- 已经完成的数据库不会重复更新。
- 已提交数据库但尚未写步骤账本时，重新执行通过 old-owner 计数和 idempotent UPDATE 恢复。
- 源数据库或目标文件/表数量在批次创建后变化时拒绝执行。

### 26.4 失败恢复

- 中间数据库失败时，批次转为 `partially_completed`。
- 已完成数据库和未执行数据库在账本中可区分。
- `rollback_batch` 使用不可变源副本恢复全部目标数据库和文件。
- 回滚前验证源 Manifest、AuthControl 和批次状态。
- 验证失败时批次转为 `rollback_required`。

### 26.5 文件与附件

- 不复制 `secrets` 或 `runtime` 敏感目录。
- 复制用户文件目录到隔离目标目录，内容保持不变。
- 对已知路径字段建立引用清单并计算 SHA-256。
- 迁移后重新检查文件存在性与哈希。
- 缺失、越界或无法解析的引用进入报告，不静默跳过。

### 26.6 Schema 与测试

Cloud Auth Schema 升级到 v4，新增：

- `legacy_data_migration_batches`
- `legacy_data_migration_steps`
- `legacy_data_migration_files`

自动化验证：

- 正常双用户、双目标 Cloud 用户隔离迁移。
- 源数据库在扫描期间哈希不变。
- 直接 owner 表和间接外键子表记录数保持。
- 文件内容哈希不变。
- 同一批次重复执行不重复修改。
- 数据库事务已提交但步骤账本未更新时可继续恢复。
- 中途数据库失败产生 partial 状态，并可从源副本整体回滚。
- 迁移后错误 owner 可被核对发现。
- candidate 不可迁移。
- 多旧账号合并到同一新用户被阻断。
- 文件复制失败时源数据不变且不创建迁移批次。
- 定向认证、迁移、备份和 ACL 测试：61 passed。
- Batch 3B 迁移演练测试：10 passed。
- 全量回归：425 passed，0 failed。

### 26.7 尚未覆盖的数据类型

- `literature_pdf_annotations.path_json` 等复杂 JSON 已尽力解析，但任意自定义路径 Schema 仍需继续扩展。
- 无外键、无 owner_id 且非全局表的业务关系只能标记为 unknown，不应在 Batch 3C 静默迁移。
- 外部 URL 不作为本地文件迁移；远程对象存储重新绑定尚未实现。
- Agent 工作区中的程序生成文件只做整目录复制和引用哈希，不做项目语义重写。
- 大文件、磁盘空间不足、强制终止进程和 SQLite 锁超时目前有设计边界，但未做真实压力演练。

### 26.8 阶段边界

- Batch 3A：账号映射与迁移码隔离开发完成。
- Batch 3B：工具开发完成，但自动化演练的最终测试隔离验收未通过。
- Batch 3C：真实账号与业务数据迁移尚未获准，也未执行。

进入 Batch 3C 前仍需要：

- 对真实数据库的脱敏副本执行一次人工监督的全量演练。
- 明确每个 confirmed 映射的人工复核人。
- 备份、恢复和回滚责任人同时在场。
- 确认所有 unknown/global 表是否允许保留或必须转换。
- 准备完整停止写入窗口和可恢复的云认证恢复点。

### 26.9 最终验收阻断

- 全量测试结果本身为 425 passed，但测试结束后正式数据文件哈希发生变化。
- 变化文件：`learning.db`、`learning.db-wal`、`literature.db`。
- 消失文件：原基线中的零字节 `agent.db-wal`、`sync.db-wal`。
- 已确认 `quick_check=ok`，且 `learning.db` 和 `literature.db` 的逻辑表记录数量与 Batch 0 快照一致。
- 这仍不能视为无影响：WAL checkpoint、连接关闭或测试误连正式目录都会改变非易失文件。
- 未执行恢复，避免在根因未明时覆盖用户数据。
- Batch 3B 只有在测试隔离根因修复、正式目录恢复到可审计状态并重新演练后才能验收。

## 24. Batch 2.1 安全收尾实施记录

本轮完成认证安全收尾的第一阶段实现，不进入 Batch 3。

### 24.1 Token 回滚失效

新增 `app/auth/control.py`：

- 使用独立于 `cloud_auth.db` 的 AuthControl SQLite 状态。
- 保存随机 `authority_id`、单调 `epoch` 和 `restore_pending`。
- 默认路径位于用户本地应用数据目录，生产环境可通过 `cloud_auth_control_db` 配置到独立受保护位置。
- AuthControl 路径不能与正式数据目录重叠。

Cloud Auth Schema 升级到 v2：

- `cloud_sessions` 和 `cloud_refresh_tokens` 增加 `auth_epoch`。
- 新增 `cloud_auth_meta`，保存数据库绑定到的 `auth_epoch` 和 `auth_authority_id`。
- 每次 Access 验证、Refresh、登录签发都会比对外部 AuthControl 的 Epoch 和 Authority ID。
- AuthControl 不可用、Authority 不匹配、Epoch 不匹配时，认证 API 返回 503 并 fail-closed。

受控数据库恢复：

- `restore_database(..., auth_control=...)` 在恢复 `cloud_auth.db` 时必须提供 AuthControl。
- 恢复开始先设置 `restore_pending`。
- 恢复完成后递增外部 Epoch、更新数据库 Epoch、撤销全部 Session 和 Refresh Token，再解除阻断。
- 未通过 AuthControl 的直接 `cloud_auth.db` 恢复会被恢复函数拒绝。
- 已验证：旧库恢复后原 Access Token 和 Refresh Token 均不能再次使用。

仍需注意：

- 若整台机器连同 AuthControl 和备份一起回退，本地 Authority ID/Epoch 也可能回退。
- 若管理员绕过应用，直接替换一个与当前 AuthControl 完全匹配的旧文件，纯本地系统无法可靠区分。
- 生产环境应把 AuthControl 放入中央可信服务或远程持久化权威。

### 24.2 密钥 ACL 与限流

- 新增 Windows ACL 收紧函数 `app/auth/windows_security.py`。
- `SecretStore` 在读取、创建和替换 keyring 后都会收紧目录与文件 ACL。
- 现有正式 `studyforge_data/secrets` 和 `master.json` 已收紧为仅当前 Windows 账户与 SYSTEM。
- `cloud_auth.db` 和 Cloud Auth 恢复点目录创建时也会应用相同 ACL。

限流：

- 验证码发送、冷却检查和验证码写入改为同一 `BEGIN IMMEDIATE` 事务。
- 新增 `auth_rate_limits` 表。
- 验证码增加标识符小时/日限制、IP 小时/日限制和全局小时限制。
- 密码登录增加 IP 窗口和每日尝试限制。
- 并发测试验证：同一标识符的两个并发验证码请求只允许一个成功。

### 24.3 并发、Token 生命周期与清理

- Refresh 不再轮换整个 Session 的 CSRF secret；Refresh 只轮换 Access/Refresh Token。
- Logout 和 Logout All 同时接受 Access/Refresh Cookie；Access 已被并发 Refresh 替换时，仍可通过 Refresh Token 对应的 Session 撤销并校验原 CSRF。
- SQLite 连接增加 10 秒 busy timeout；Schema 迁移在读取版本前获取 `BEGIN IMMEDIATE`。
- 新增 `CloudAuthService.cleanup_expired()`。
- 清理保留仍未到期的 Session、Refresh Token 和安全日志。
- 已过期 Refresh Token 按配置保留 90 天，避免过早删除破坏重放检测。
- 新增维护入口：`python -m app.auth.maintenance --once`。
- Science 备份在 Cloud Auth 启用时会包含 `cloud_auth.db`。

### 24.4 验证结果

- Cloud Auth 回滚、并发、清理、Schema、Migration 和 Windows ACL 定向测试全部通过。
- 回滚实验确认旧库恢复后 Access/Refresh Token 均失效。
- 并发验证码请求只生成一个验证码。
- 并发刷新只有一个请求成功，重放请求撤销整个 family。
- 并发注册只创建一个用户和邮箱身份。
- 当前正式 `cloud_auth.db` 仍不存在，Cloud Auth 仍默认关闭。
- Cloud Auth、回滚、并发、清理、备份和 Windows ACL 定向测试：46 passed。
- 最终全量回归：400 passed，0 failed。

仍未完成：

- 真实邮箱/短信 Provider。
- 整个操作系统或整机快照回滚的远程防护。
- 离线备份密钥的外部副本。
- 设备级限流与稳定设备 ID。
- 密码重置、设备管理、安全日志查询和认证 UI。
- Batch 3 旧账号映射和迁移码防重放。
