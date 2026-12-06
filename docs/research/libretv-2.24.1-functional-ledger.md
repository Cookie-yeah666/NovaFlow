# LibreTV 2.24.1 功能与结构总账

> 调研日期：2026-12-04  
> 上游：`LibreSpark/LibreTV`  
> 固定提交：`ddb96fda25c3d671b9277fe2c23ec698176edc55`  
> 许可证：`AGPL-3.0-or-later`  
> 用途：作为 NovaFlow 独立功能重建的行为、接口和测试基线。本文不是复制源码的许可，
> 也不授权把 LibreTV 的具体实现伪装成原创闭源代码。

## 1. 盘点口径

本次盘点覆盖仓库 `src/` 下全部 TypeScript/TSX 页面、API、组件、领域模块、状态管理
和测试：

- 共 157 个 `.ts` / `.tsx` 文件。
- 121 个 `.ts`，35 个 `.tsx`。
- 45 个测试文件。
- 23 个 `src/app/api/` 文件，其中 19 个 API 路由文件和 4 个路由测试文件。
- 33 个组件/React hook 文件。
- 92 个 `src/lib/` 模块及测试文件。
- 4 个页面：首页、播放页、直播页、关于页。

“所有功能”按用户可观察行为、服务端接口契约、本地数据状态和关键失败模式记录；
不把 Next.js、React、Tailwind 或 Zustand 当成必须照搬的产品能力。

## 2. 用户功能总表

| 编号 | 功能域 | 行为 | 上游证据 |
|---|---|---|---|
| F01 | 访问认证 | 配置密码后登录；会话签名、过期、篡改拒绝、登录限流 | `src/lib/auth.ts`、`src/app/api/auth/route.ts`、`auth.test.ts` |
| F02 | 首页发现 | 豆瓣分类、Bangumi 日历、影视热榜三种推荐模式 | `src/app/page.tsx`、`douban-section.tsx`、`douban.ts`、`bangumi.ts`、`douban-weekly.ts` |
| F03 | 自定义推荐栏目 | 用户配置豆瓣 type/tag 栏目并排序 | `douban-categories.ts`、settings UI |
| F04 | 搜索 | 多采集站并行搜索、分页、缓存、逐源流式返回 | `client-api.ts`、`api/search/route.ts`、`search/route.test.ts` |
| F05 | 搜索相关性 | 标题归一化、完整匹配、前缀匹配、多关键词、季数数字 | `cms-parser.ts`、`cms-parser.test.ts` |
| F06 | 搜索失败隔离 | 单源失败/超时不影响整体，失败原因进入响应 | `SearchResponse.failures`、`search/route.test.ts` |
| F07 | 搜索结果去重 | 单源内去重，跨源同名保留来源关系 | `cms-parser.ts`、`video-card.tsx` |
| F08 | 内容过滤 | 成人内容开关；广告过滤/片头中插过滤 | `store.ts`、`cms-parser.ts`、`m3u8.ts` |
| F09 | 详情 | 影片元数据、剧集、线路、简介、来源信息 | `api/detail/route.ts`、`detail-modal.tsx`、`cms-parser.ts` |
| F10 | 详情兜底 | 接口缺播放地址时从详情 HTML 提取 m3u8 | `cms-parser.ts`、`parseDetailPageHtml` |
| F11 | 来源配置 | 添加、编辑、删除 Apple CMS 来源和可选详情页 | `source-manager.tsx`、`store.ts` |
| F12 | 来源勾选 | 决定哪些点播源参与聚合搜索 | `store.ts`、`selectedKeys` |
| F13 | 来源测活 | 检查来源接口和返回格式 | `api/source/test/route.ts`、`use-source-probe.ts` |
| F14 | 来源健康 | 搜索耗时、失败、超时、连续失败、自动停用、手动恢复 | `store.ts`、`source-manager.tsx` |
| F15 | 自动停用阶梯 | 30 分钟 → 24 小时 → 长期停用；成功逐级恢复 | `SOURCE_DISABLE_LADDER`、`store.test.ts` |
| F16 | 换源搜索 | 按当前标题在所有已选来源搜索同名资源 | `switch-source.tsx`、`client-api.ts` |
| F17 | 换源测速 | 并发请求详情并比较延迟和可用性 | `switch-source.tsx`、`use-quality-probe.ts` |
| F18 | 换源集数保持 | 切换源时保留当前集数，超出目标集数回第一集 | `switch-source.tsx` |
| F19 | 画质探测 | m3u8 多码率、TS SPS、fMP4/moov、MP4 解析；播放实测覆盖探测 | `quality-probe.ts`、`codec-parse.ts`、`quality.ts` |
| F20 | 播放 HLS | ArtPlayer + hls.js | `player-shell.tsx`、`hls-loader.ts` |
| F21 | 播放 MP4/TS | 浏览器视频及转封装兼容 | `mp4-transmuxer.ts`、`player-shell.tsx` |
| F22 | 播放恢复 | 网络指数退避、媒体恢复、音轨切换、最终换源 | `playback-recovery.ts`、测试 |
| F23 | 播放快捷键 | 空格、左右、上下、F、Alt+左右 | `player-shell.tsx` |
| F24 | 移动端手势 | 长按 3 倍速 | `touch-pointer.ts`、`player-shell.tsx` |
| F25 | 自动连播 | 当前集结束后进入下一集 | `autoplayNext`、`player-shell.tsx` |
| F26 | 倍速与清晰度 | 用户选倍速、m3u8 renderer 切档 | `player-shell.tsx` |
| F27 | 音量增强 | Web Audio 增益链，用户显式开启 | `volume-boost.ts`、测试 |
| F28 | 细进度条 | 控制栏隐藏后底部持续显示 3px 进度线 | `mini-progress-bar.ts`、测试 |
| F29 | 续播 | 进度和观看历史进入本地 IndexedDB，精确到秒 | `db.ts`、`history-panel.tsx` |
| F30 | 观看历史 | 最近观看、继续观看、清空 | `history-panel.tsx`、`store/db` |
| F31 | 收藏 | 影视收藏与快捷继续观看 | `video-card.tsx`、store |
| F32 | 跳过片段 | 片头/中段/片尾任意区间，按归一化剧名共享 | `skip-marks.ts`、`skip-mark-panel.tsx` |
| F33 | 跳过控制 | 本剧总开关、微调边界、试跳、撤销、进度条着色 | `skip-marks.ts`、`player-shell.tsx` |
| F34 | 片尾相对锚点 | 按距结尾长度保存，适配不同集时长 | `skip-marks.ts`、测试 |
| F35 | HLS 下载 | 下载当前集、多清选择、并发分片、解密、合成、保存 | `download-manager.tsx`、`m3u8-downloader.ts`、`download-saver.ts` |
| F36 | 下载代理 | 直连被 CORS/防盗链/混合内容阻断时可显式使用服务器代理 | `download-settings.ts`、downloader |
| F37 | 下载容错 | 404 快速失败、5xx 退避、缓存降级、取消不产空文件 | 下载测试 |
| F38 | 直播列表 | M3U 解析、分组、频道搜索、tvg-id/name/logo、相对 URL | `m3u-parser.ts`、`live-channel-list.tsx` |
| F39 | 直播播放 | HLS 与 HTTP-FLV，直连失败后代理回退 | `live-player.tsx`、`api/live/stream` |
| F40 | 直播测活 | 分片/manifest/HEAD 验证、超时、限速、编码识别、6h 缓存 | `api/live/probe`、`use-live-probe.ts`、`live-cache.ts` |
| F41 | 直播排序 | 默认/名称/分组/可用性排序，稳定次序 | `live-channel-filter.ts` |
| F42 | EPG | XMLTV 解析、当前/下一节目、节目单和时间进度 | `xmltv.ts`、`live-epg-panel.tsx`、`api/live/epg` |
| F43 | 直播收藏 | 按流 URL 收藏频道 | `liveFavorites` |
| F44 | 最近直播 | 每用户最多 20 条，按 URL 去重 | `liveRecent` |
| F45 | 直播源管理 | 添加 M3U、EPG、启停、批量启停、删除、撤销 | `live-source-manager.tsx`、`store.ts` |
| F46 | M3U 导出 | 订阅导出为标准 M3U | live source manager |
| F47 | 数据源订阅 | LibreTV SourceList、TVBOX、source-catalog 三种格式 | `source-list.ts`、`tvbox-parser.ts`、`api/source-list` |
| F48 | 订阅统计 | 识别格式、跳过原因、示例、截断数量 | `SourceListPayload.stats`、测试 |
| F49 | 订阅刷新 | 手动/周期刷新、失败状态、连续失败暂停 | `subscription-sync.ts`、测试 |
| F50 | 订阅启停 | 整体停用不影响各源自己的勾选状态 | `subscriptions` store |
| F51 | 分享导出 | 点播源 + 直播源导出为统一 JSON | `source-list-publish.ts` |
| F52 | 配置迁移 | 设置导入/导出，旧历史配置兼容 | `db.ts`、settings UI |
| F53 | 多标签同步 | localStorage 快照、节流写入、外部变更合并、删除不复活 | `persist-storage.ts`、测试 |
| F54 | 图片加载 | 直连、服务端代理、自定义代理 | `smart-image.tsx`、`env-image-mode.ts` |
| F55 | 主题 | 亮/暗主题，首屏不闪烁 | `theme.tsx`、`layout.tsx` |
| F56 | PWA | Web App manifest、桌面/主屏安装 | `app/manifest.ts`、public assets |
| F57 | 状态与反馈 | 加载、空、错误、Toast、确认框、抽屉、下拉菜单、焦点陷阱 | components |
| F58 | 安全出网 | SSRF、DNS rebinding、重定向、私网、代理、超时、请求并发 | `ssrf.ts`、`fetch-utils.ts`、`host-gate.ts` |
| F59 | API 鉴权 | 所有敏感 API 检查会话；未配置密码给出配置错误 | `api-guard.ts` |
| F60 | 运行状态 | 版本、认证状态、部署默认来源、默认推荐源 | `api/status`、types |
| F61 | 关于页 | 产品来源、版本、免责声明 | `app/about/page.tsx` |
| F62 | 兼容回滚 | 旧配置、旧跳过标记、旧历史数据和旧订阅结构迁移 | store migrations、db |

## 3. 页面结构

| 页面 | 核心区域 | 关键交互 |
|---|---|---|
| 首页 `/` | Header、搜索历史、豆瓣/Bangumi/热榜推荐、视频卡、设置/源/历史抽屉 | 搜索、切推荐源、收藏、打开详情、恢复历史 |
| 播放页 `/watch` | 播放器、剧集/线路、来源信息、换源、跳过片段、下载 | 播放、切集、切源、续播、快捷键、下载 |
| 直播页 `/live` | 分组标签、频道搜索、频道列表/播放器、EPG、收藏/最近 | 过滤、排序、播放、收藏、EPG |
| 关于页 `/about` | 产品信息、版本、许可/免责声明 | 阅读 |

全局组件包括 Header、Drawer、Dropdown、Toast、确认对话框、主题、图标、焦点陷阱、
图片代理、加载/空/错误状态。

## 4. API 结构

| 方法/路由 | 输入 | 输出/职责 |
|---|---|---|
| `GET/POST /api/auth` | 密码、会话 Cookie | 登录、状态、部署默认源 |
| `GET /api/status` | 无 | 版本、认证配置、默认推荐/图片模式 |
| `POST /api/search` | query、sources、过滤、stream | 聚合结果、失败源或 NDJSON 逐源事件 |
| `POST /api/detail` | source、vodId | 元数据、剧集、线路 |
| `POST /api/quality` | 来源+影片集合 | 画质探测，支持流式结果 |
| `GET /api/proxy` | 目标 URL、可选签名 | 点播/图片/分片安全代理 |
| `GET /api/live/playlist` | M3U URL | 频道和分组 |
| `POST /api/live/probe` | 频道集合、stream | 可用性、耗时、等级、带宽、编码 |
| `GET /api/live/stream` | 直播流 URL | HLS/FLV 长连接代理 |
| `GET /api/live/epg` | XMLTV URL、channelId | 当前/下一/节目列表 |
| `GET /api/douban` | category/type/tag | 豆瓣推荐 |
| `GET /api/bangumi/calendar` | 无/筛选 | 每日放送 |
| `GET /api/hot-list` | 无 | 影视榜单 |
| `POST /api/source/test` | 点播源 | 来源有效性 |
| `POST/GET /api/source-list` | 订阅 URL 或导出数据 | 三格式解析/发布 |
| `GET /api/publish` | 源列表 | 生成分享 JSON |

URL 路径兼容变体 `[url]` 用于部分平台上避免路径编码问题。

## 5. 前端状态结构

### 5.1 用户设置

- `customAPIs`：用户添加的点播源。
- `selectedKeys`：参与搜索的点播源。
- `yellowFilter`：敏感内容过滤。
- `adFilter`：播放列表广告段过滤。
- `doubanEnabled`。
- `recommendSource`：豆瓣、Bangumi、热榜。
- `recommendSourceTouched`。
- `doubanCategories`。
- `autoplayNext`。
- `volumeBoost`。
- `miniProgressBar`。
- `skipMarks`。
- `autoSkipSegments`。
- `imageProxyMode`。
- `imageProxyModeTouched`。
- `customImageProxy`。
- 下载设置：是否让分片通过代理。

### 5.2 来源状态

- 部署预置点播源和已见 key。
- 用户点播源、订阅归属、启用状态。
- 点播源健康度、失败次数、自动停用截止时间、长期停用。
- 来源测速、画质缓存。
- 预置/用户直播源、选中状态。
- 直播频道收藏和最近观看。
- 直播测活缓存。

### 5.3 播放与内容状态

- 当前影片、来源、vodId、集数、线路。
- 当前清晰度、播放进度、时长。
- 播放器状态、加载/恢复错误。
- 播放历史、续播位置。
- 跳过片段及每剧开关。
- 下载任务：状态、总片数、已完成、速度、错误、产物。

### 5.4 持久化规则

- 普通配置进 localStorage，单一快照并节流写入。
- 多标签外部变更合并，不能复活已删除源。
- 高频测活和播放缓存进 IndexedDB。
- 配置导入需要 flush 当前待写数据。
- 旧版本迁移必须容错，损坏数据不能导致启动崩溃。

## 6. 来源格式与解析

### Apple CMS 点播源

- 搜索：`ac=detail`/兼容 query，返回 `list/vod_id/vod_name/vod_pic/type/year/area/remarks`。
- 详情：`ac=detail&ids=`，解析 `vod_play_url` 与多条线路。
- 线路格式：`线路名$$$线路名`、`集名$URL#集名$URL`。
- 第一条线路若为中转页，优先选择后续 m3u8。
- 摘要中也可提取 m3u8。
- 详情页 HTML 兜底提取去重 m3u8。

### LibreTV SourceList

- 顶层 `name/version/sources/liveSources`。
- 点播源：`name/url/detail/isAdult`。
- 直播源：`name/url/epg`。

### TVBOX

- 读取 `sites` 和 `lives`。
- 仅导入能直接通过 HTTP 使用的接口。
- Spider、JS/JAR/PY、仅 XML、不可搜索源按原因跳过。
- 支持 fastjson 风格注释。

### 接口目录

- 裸数组：`name/baseUrl/enabled`。
- 只导入点播源。

### M3U

- `#EXTINF` 属性：`tvg-id/name/logo/group-title`。
- `EXTGRP` 补充分组。
- 相对流和 logo URL 按订阅地址绝对化。
- 非 HTTP(S)、无地址、重复 URL 丢弃。
- 裸 URL 也能生成兜底频道。

### XMLTV

- 频道和节目元数据。
- epoch 时间。
- 当前、下一和节目时间轴。

## 7. 播放器状态机与恢复

上游把播放失败恢复策略从 UI 中抽成纯决策模块。

```text
booting -> ready -> playing <-> paused
                    |
                    +-> buffering
                    +-> networkError -> 指数退避 -> retry/switch
                    +-> mediaError -> recover -> swapAudio -> switch
                    +-> hard format error -> switch
                    +-> ended -> autoplay next / stop
```

关键策略：

- 网络错误最多 3 次指数退避：800ms、1600ms、3200ms，上限 8s。
- 媒体错误最多 2 次；第二次换音轨。
- 格式硬失败直接换源。
- 重试后 3 秒静默窗，避免瞬时成功清空错误预算。
- 页面销毁清理全部定时器。

## 8. 画质与编码探测

- HLS master playlist 读取 `RESOLUTION` 和 `CODECS`。
- 单码率 HLS 读取 TS 分片 SPS。
- fMP4 优先读取 init segment 的 moov。
- MP4 直链读取 moov/trak/stsd。
- 支持 AVC/HEVC/Dolby 控件识别。
- SAMPLE-AES 等无法解析时安全放弃，不输出错误分辨率。
- 画质值来源分 `probe` 与 `play`，播放实测优先级更高。
- 探测队列限并发、合并在途请求、缓存成功结果、可取消。

## 9. 下载结构

```text
download manager
  → HLS manifest parser
  → resolution/bandwidth selection
  → ad and skip-range removal
  → segment queue with bounded concurrency
  → Cache Storage / memory fallback
  → AES-128 decrypt
  → TS or MP4 transmuxer
  → File System Access API / Blob saver
```

失败模式：

- 404：确定性缺失，不重试，提示换源。
- 5xx：有限退避重试。
- CORS/防盗链：提示开启代理或换源。
- HTTPS 页面播放 HTTP 资源：明确混合内容拦截。
- Cache Storage 不可用：串行边下边写。
- 用户取消：不生成空文件。
- 大文件：保存前确认。

## 10. 模块地图

### 页面与全局

`src/app/page.tsx`、`layout.tsx`、`globals.css`、`error.tsx`、
`global-error.tsx`、`manifest.ts`、`watch/page.tsx`、`live/page.tsx`、
`about/page.tsx`。

### API 路由

`auth`、`status`、`search`、`detail`、`quality`、`proxy`、
`live/playlist`、`live/probe`、`live/stream`、`live/epg`、
`douban`、`bangumi/calendar`、`hot-list`、`source/test`、
`source-list`、`publish`。后缀 `[url]` 为兼容路径。

### 组件

- 壳层与导航：`header`、`theme`、`providers`、`drawer`、`dropdown`。
- 状态：`states`、`toast`、`confirm-dialog`、`icon`。
- 发现：`douban-section`、`video-card`、`search-history`、`history-panel`。
- 详情与来源：`detail-modal`、`switch-source`、`source-manager`、
  `quality-badge`、`use-quality-probe`、`use-source-probe`。
- 播放：`player-shell`、`skip-mark-panel`、`download-manager`。
- 直播：`live-channel-list`、`live-player`、`live-epg-panel`、
  `live-source-manager`、`use-live-probe`。
- 通用：`auth`、`settings-shared`、`site-footer`、`smart-image`、
  `use-focus-trap`、`use-in-view`。

### 领域模块

- 认证/安全：`auth`、`api-guard`、`ssrf`、`fetch-utils`、`host-gate`、
  `proxy-handlers`、`live-private-ssrf`。
- 搜索/来源：`cms-parser`、`client-api`、`source-list`、`tvbox-parser`、
  `source-list-publish`、`env-sources`、`env-subscriptions`。
- 推荐：`douban`、`douban-categories`、`douban-weekly`、`bangumi`、
  `recommendation-pages`、`env-recommend-source`。
- 播放：`hls-loader`、`m3u8`、`m3u8-parse`、`mp4-transmuxer`、
  `playback-recovery`、`control-hide`、`mini-progress-bar`、
  `touch-pointer`、`volume-boost`、`video-cache`、`video-prefetcher`、
  `codec-parse`、`quality`、`quality-probe`、`quality-probe-queue`。
- 下载：`m3u8-downloader`、`download-saver`、`download-settings`。
- 直播：`m3u-parser`、`xmltv`、`live-cache`、`live-channel-filter`、
  `env-live-sources`。
- 状态/存储：`store`、`persist-storage`、`db`、`types`、`utils`、
  `clipboard`、`skip-marks`、`remarks`、`subscription-sync`。

### 测试矩阵

共 45 个测试文件：

`api/live/probe`、`api/publish`、`api/quality`、`api/search`、
`api/source-list`、`auth`、`bangumi`、`cms-parser`、`codec-parse`、
`control-hide`、`douban-categories`、`douban-weekly`、`download-saver`、
`env-image-mode`、`env-recommend-source`、`env-subscriptions`、
`fetch-utils`、`host-gate`、`live-channel-filter`、`live-private-ssrf`、
`m3u-parser`、`m3u8-downloader`、`m3u8`、`mini-progress-bar`、
`mp4-transmuxer`、`persist-storage`、`playback-recovery`、
`proxy-ssrf`、`quality-probe-queue`、`quality-probe`、`quality`、
`recommendation-pages`、`remarks`、`skip-marks`、`source-list-publish`、
`source-list`、`ssrf`、`store`、`subscription-sync`、`touch-pointer`、
`tvbox-parser`、`utils`、`video-prefetcher`、`volume-boost`、`xmltv`。

## 11. 不可遗漏的非功能要求

1. 网络来源不受信任，任何 URL 在首请求和每次重定向都要安全校验。
2. HLS 代理必须保留 Range 和流式语义，不能把视频整段读进内存。
3. 搜索每页、每源、总请求均有并发和超时上限。
4. 账号隔离必须由服务端当前用户决定，不接受前端 owner。
5. 播放进度写入节流，页面隐藏/切集/暂停立即 flush。
6. 每个外部失败要能落到具体来源/步骤，不使用统一“播放失败”。
7. 旧片单、旧配置、旧收藏和旧历史迁移必须可回滚。
8. 所有“下载成功”必须有真实文件或明确浏览器不支持。
9. 手机端播放器、抽屉和触控不能依赖 hover。
10. 测试默认不访问真实影视或直播来源。

## 12. 重建边界结论

LibreTV 的完整价值不在于视觉，而在于：

- 多源聚合与确定性匹配；
- 播放失败恢复与换源；
- 来源健康与安全出网；
- HLS/FLV 流处理和画质探测；
- 本地播放状态、跳过片段和下载；
- 订阅格式兼容。

NovaFlow 重建必须逐项覆盖这些能力，但可以替换其 React/Tailwind/Next.js 结构，
使用现有 FastAPI、SQLite、原生 JavaScript 和 NovaFlow 设计语言。
