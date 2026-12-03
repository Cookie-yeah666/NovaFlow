# StudyForge Portal Release Edition Report

日期：2026-11-29

## 结论

本轮官网视觉改版已完成并通过桌面、平板、移动端和 reduced-motion 的实际浏览器验收。

本轮仅修改官网展示层、官网截图资产和对应测试。未修改认证、业务 API、数据库 Schema、正式用户数据、AuthControl 或生产配置。

## 视觉方向

- 首屏采用从深蓝到矿物黑的自然渐变，保留 StudyForge 原有品牌色。
- 标题改为居中、轻字重发布页结构：预览版、产品名、定位说明、下载入口、版本信息。
- Windows 下载入口指向真实发布状态页；macOS Apple 芯片入口明确标注“敬请期待”，没有生成虚假安装包。
- 首屏下方直接展示保留完整左侧导航的真实 Desktop 产品界面，不再裁切侧栏，也不再倾斜或跟随鼠标旋转。
- 顶部产品导航初始隐藏；滚动后出现固定的半透明胶囊导航，保留产品、核心功能、Web / Desktop、使用场景和文档跳转。
- 新增“写在最后”、后续计划、开发者文档、GitHub 敬请期待状态。
- 新增苏州大学、计算机科学与技术学院及陈昱麒、嵇杨健、张馨月三位开发者名单。

## 演示截图

营销截图已重新采集并转换为 WebP，全部保留完整左侧导航：

- 今日工作台
- 计划日历
- 练习与错题
- 普通 AI 对话
- Coding Agent
- 文献研究
- Science 科研工作台
- 成长档案

已清除截图中旧的测试会话名、`round-two-model-two`、数字项目编号和旧版裁切画面。截图账号头像在隔离演示截图中显示为自然的用户标识。

## 真实交互验收

浏览器测试覆盖：

- 初始首屏导航链接与导航底板不可见。
- 滚动后导航链接和悬挂底板出现。
- 产品截图窗口 computed transform 为 `none`。
- 产品标签切换和地址同步。
- 四阶段滚动叙事。
- Web / Desktop 切换。
- 未来计划区和开发团队区。
- reduced-motion 下内容直接可读。
- 所有内部链接返回 200。
- 所有图片加载成功。

## 响应式结果

| 视口 | 横向溢出 | 结果 |
| --- | ---: | --- |
| 1920×1080 | 0px | PASS |
| 1440×900 | 0px | PASS |
| 1366×768 | 0px | PASS |
| 1280×800 | 0px | PASS |
| 1024×768 | 0px | PASS |
| 768×1024 | 0px | PASS |
| 390×844 | 0px | PASS |
| 360×800 | 0px | PASS |

浏览器控制台错误：0。

页面运行时异常：0。

## 自动化测试

官网、公开入口、截图资产和产品边界定向测试：

```text
12 passed, 1 warning in 4.43s
```

其他检查：

- `node --check static/portal/portal.js`：通过
- Python compileall：通过
- `git diff --check`：通过
- 未执行 Git commit

## 证据

- `artifacts/portal-release-edition-20261129/desktop-1440-hero.png`
- `artifacts/portal-release-edition-20261129/desktop-1366-hero.png`
- `artifacts/portal-release-edition-20261129/mobile-390-hero.png`
- `artifacts/portal-release-edition-20261129/desktop-future.png`
- `artifacts/portal-release-edition-20261129/desktop-team.png`
- `artifacts/portal-release-edition-20261129/desktop-full-page.png`
- `artifacts/portal-release-edition-20261129/mobile-full-page.png`
- `artifacts/portal-release-edition-20261129-test/visual-report.json`

## 修改文件

- `static/portal/index.html`
- `static/portal/portal.css`
- `static/portal/portal.js`
- `static/portal/assets/*.webp`
- `tests/capture_portal_product_shots.py`
- `tests/browser_portal_visual_upgrade.py`
- `tests/browser_batch4a.py`
- `tests/test_auth_web_and_portal.py`
- `tests/test_product_boundary.py`

## 未完成与边界

- macOS Apple 芯片桌面端未适配，官网只显示“敬请期待”。
- Windows 安装包仍以 `/download` 的真实发布状态为准，不提供虚构下载文件。
- GitHub 仍未公开，入口明确显示“版本迭代中，敬请期待”。
- Science 演示截图使用空项目入口状态，避免把测试项目名称继续展示为真实成果。
