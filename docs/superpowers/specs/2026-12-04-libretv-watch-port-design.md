# LibreTV 追剧板块完整移植设计

## 背景与目标

NovaFlow 当前的“生活 → 追剧分享”只提供手动片单、进度、短评和分享文本，不能搜索或观看内容。

本次要将该板块改为完整的 LibreTV 体验，保留 LibreTV 官方应用的能力边界，而不是在现有 FastAPI 单页中重新实现一个缩小版。移植基线为：

- 上游仓库：`https://github.com/LibreSpark/LibreTV`
- 基线提交：`ddb96fda25c3d671b9277fe2c23ec698176edc55`
- 上游版本：`2.24.1`
- 许可证：`AGPL-3.0-or-later`

用户确认使用 LibreTV 独立访问密码，不接入 NovaFlow 当前账号。

## 成功标准

1. 进入“生活 → 追剧分享”后直接看到 LibreTV，而不是旧的手动片单页面。
2. LibreTV 的搜索、详情、换源、剧集播放、续播、直播、IPTV、EPG、源管理、下载、主题和移动端布局均可使用。
3. NovaFlow 启动时可同时启动 LibreTV；重复启动不会产生第二个服务实例。
4. NovaFlow 退出后，由它启动的 LibreTV 子进程同步退出。
5. LibreTV 访问密码仅从本机环境配置注入，不进入 Git、日志、测试快照或前端源码。
6. 服务不可达时，追剧板块显示明确错误和重试/全屏入口，不出现空白 iframe。
7. 现有生活工作台的其他模块、接口和用户数据不受影响。

## 非目标

- 不把 NovaFlow 账号、会话或权限并入 LibreTV。
- 不把 LibreTV 的观看历史迁移到 NovaFlow 数据库。
- 不保留旧追剧页面的编辑交互作为默认入口。
- 本次不承诺公共云服务器的一键多租户部署；云端需要通过独立子域或反向代理暴露 LibreTV。

## 方案选择

### 采用：完整应用作为本地旁车服务并嵌入板块

把 LibreTV 的完整 Next.js 源码放入 NovaFlow 的集成目录，由 NovaFlow 启动一个仅监听回环地址的旁车服务。追剧板块用 iframe 承载其首页，并提供全屏打开。

优点：

- 保留 LibreTV 完整路由、服务端 API、播放器和本地 IndexedDB 数据模型。
- 升级时可按上游提交对齐，不产生两套业务逻辑。
- 与现有 FastAPI 页面隔离，避免路由和样式冲突破坏播放器。

代价：

- 增加 Node.js 构建产物和独立进程。
- 需要明确的进程生命周期管理。
- 需要在发布物中履行 AGPL 源码提供义务。

### 未采用：同源路径反向代理

将 LibreTV 配置为 `/libretv` 子路径并由 FastAPI 代理。视觉上更一体化，但 LibreTV 内部存在大量根相对 `/api`、播放代理和跳转地址，需要大范围改写并持续跟上游分叉，播放链路回归风险高。

### 未采用：在当前前端中重写功能

只能快速做出搜索和播放外观，难以可靠覆盖跨源聚合、流式测活、代理重写、直播长连接、下载和 IndexedDB 续播，不满足“完整功能移植”。

## 架构

### 源码

- LibreTV 源码放在 `integrations/libretv/`。
- 保留上游 `LICENSE`、版本和来源提交。
- NovaFlow 的 `THIRD_PARTY_NOTICES.md` 增加 LibreTV、AGPL-3.0 和源码获取入口。
- 上游测试与生产构建脚本保留，避免复制成不可维护的静态文件。

### 运行

- LibreTV 只绑定 `127.0.0.1`，默认端口 `8110`。
- 启动前检查端口是否已有可用 LibreTV 实例；存在时复用，不重复启动。
- 由 NovaFlow 启动的子进程注册退出清理；NovaFlow 正常结束时终止该子进程。
- LibreTV 的 `PASSWORD` 和 `PROXY_SECRET` 从 NovaFlow 本机环境读取。
- 本机密码配置放在 Git 忽略的 `.env`；仓库只提供 `.env.example` 的空值示例。

### 页面接入

- `static/life.js` 的追剧视图改为 LibreTV 容器。
- 容器包含状态栏、刷新、全屏打开和 iframe。
- iframe 地址优先读取 NovaFlow 后端下发的 LibreTV URL；本地默认使用 `http://127.0.0.1:8110`。
- 页面首次进入时检查服务状态；离线时展示故障说明，而不是一直显示加载动画。
- 现有 `/api/v1/life/shows` 路由和数据库表先保留，用于兼容与回滚，但追剧板块不再默认加载旧片单。

## 配置

NovaFlow 新增以下设置：

- `libretv_enabled`：是否托管并展示 LibreTV，本地默认开启。
- `libretv_url`：浏览器访问 LibreTV 的地址，本地默认 `http://127.0.0.1:8110`。
- `libretv_port`：旁车监听端口，默认 `8110`。
- `libretv_password`：LibreTV 独立访问密码，必须通过本机 `.env` 注入。
- `libretv_proxy_secret`：可选的独立签名密钥。

密码不得出现在源码、提交、日志、异常详情或自动生成的前端配置中。后端配置接口只返回 URL 和启用状态。

## 安全与许可

- LibreTV 服务只绑定回环地址，避免旁车端口直接暴露到局域网。
- iframe 不接收 NovaFlow 会话 Cookie；LibreTV 使用自己的 HttpOnly 会话 Cookie。
- 发布 NovaFlow 安装包或公开提供服务时，必须在界面和发行说明中提供 LibreTV 对应源码，满足 AGPL-3.0 第 13 节要求。
- 不内置第三方视频源或直播源；用户自行添加并自行承担内容来源责任。

## 验证

1. 运行上游 `npm test`、`npm run lint`、`npm run typecheck` 和 `npm run build`。
2. 运行 NovaFlow 相关后端测试与静态资源测试。
3. 浏览器验收：进入追剧板块，出现 LibreTV 登录页；使用独立密码登录后进入搜索首页。
4. 检查刷新、全屏、返回其他生活模块、桌面与移动端布局。
5. 停止 LibreTV 后检查故障态；重新启动后重试可恢复。
6. 扫描仓库确认真实密码未进入被跟踪文件。

## 回滚

- 将追剧视图切回旧 `renderShows` 渲染。
- 关闭 `libretv_enabled`，NovaFlow 不再启动旁车服务。
- 旧追剧接口与数据继续保留，不做删除或迁移。
