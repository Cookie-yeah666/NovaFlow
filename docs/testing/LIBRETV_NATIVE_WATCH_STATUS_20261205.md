# NovaFlow 原生追剧板块进度

> 日期：2026-12-05  
> 状态：原生追剧、桌面运行时和安装包自动化验收完成；真实第三方来源播放仍待人工验收。  
> 上游基线：LibreTV `2.24.1`，提交 `ddb96fda25c3d671b9277fe2c23ec698176edc55`。

## 已完成

### 原生追剧能力

- 使用 NovaFlow 原生页面、卡片、搜索、详情和播放器，不使用 iframe。
- Apple CMS 点播源搜索、逐源流式返回、详情、选集、换源、测活和健康度停用。
- 画质/编码探测、来源测速排序、网络错误有界退避、代理回退和格式失败换源。
- 账号级来源、订阅、收藏、历史、进度、直播收藏、最近直播和跳过标记。
- 自定义分类、豆瓣/Bangumi/热榜推荐、影视收藏、图片代理模式、亮暗主题和关于页。
- HLS/FLV 播放、键盘快捷键、长按倍速、倍速/清晰度菜单、音量增强和底部进度。
- 广告分片过滤、片头/中段/片尾跳过、HLS TS/MP4 下载和取消清理。
- M3U 直播导入、测活/排序、EPG 当前/下一节目、最近直播、收藏视图和 M3U 导出。
- PWA manifest 和只缓存 `/static/` 资源的 service worker，不缓存用户 API 或影视流。

### 桌面与发布

- 安装包内嵌 Python、Node.js `24.18.0` 和 LibreTV standalone `.next` 构建。
- Runtime 使用 `FastAPI 0.115.14 + Starlette 0.46.2` 约束，修复新版组合的 ASGI 500。
- 随包包含 LibreTV AGPL 许可证、Node 许可证、第三方媒体库许可证和版本清单。
- 安装包不包含 `studyforge_data`、数据库、`.env`、密钥或第三方影视源。
- 升级安装保留用户数据；静默卸载保留安装目录外的用户数据。

## 验证结果

- Python 全量回归：`855 passed, 1 skipped`。
- Watch 聚焦测试：通过。
- Node Watch 恢复/画质/控制/过滤/下载/直播测试：`20 passed`。
- LibreTV 上游：`656 passed`。
- LibreTV `npm run lint`、`npm run typecheck`、standalone build：通过。
- Playwright 原生追剧桌面与 390px 移动布局：通过。
- Playwright 产品面验收（PWA、主题、关于、数据源、图片）：通过。
- 随包 LibreTV 旁车启动与健康检查：通过。
- 桌面 NSIS/MSI 构建：通过。
- 安装器解包安全审计：`2492/2492` 文件匹配，`0` blockers。
- Desktop 安装冒烟：首次建号、登录、模块、升级、卸载和数据保留全部通过。

候选安装包：

```text
release/novaflow-0.2.0-20261205-025741/NovaFlow_0.2.0_x64-setup.exe
SHA256: faf353805a4462d9d257daa634e56b05ddce109c253a0beeb9b8ceac9b96e22e
```

## 仍需人工完成

1. 使用两个可合法使用的 Apple CMS 点播源，完成真实搜索、播放、换源、续播、跳过和下载。
2. 使用一个合法 M3U 直播源和可选 XMLTV 地址，完成真实 HLS/FLV 播放、测活和 EPG。
3. 在独立 Windows 用户或干净虚拟机安装候选包，做最终人工签字。
4. 正式公开发布前配置 Authenticode 签名并完成云端部署验收。

仓库不内置第三方影视源或直播源。详细步骤和记录表见
`docs/testing/LIBRETV_REAL_SOURCE_ACCEPTANCE.md`。

## 关键文件

- 原生后端：`app/life/watch/`、`app/api/routes_watch_native.py`
- 原生前端：`static/features/watch/`
- LibreTV 基线：`integrations/libretv/`
- Runtime 构建：`scripts/desktop/build_runtime.ps1`、`scripts/desktop/package_libretv.py`
- 发布构建：`scripts/desktop/build_secure_candidate.py`
- 安装器审计：`scripts/desktop/audit_installer.py`
- 真实来源验收：`docs/testing/LIBRETV_REAL_SOURCE_ACCEPTANCE.md`
