# StudyForge Portal Deep Visual Upgrade Report

日期：2026-11-29

## 结论

**ACCEPTED**

本轮只修改官网展示层及其测试，没有修改认证、业务数据归属、正式数据库或生产配置。

## 改造总结

原有问题：

- 首屏产品视觉以代码模拟为主，真实产品证据不足。
- 核心功能区虽然内容完整，但构图相似，缺少自己的展示节奏。
- Web 与 Desktop 的区别主要靠文字描述。
- 动效以统一淡入、漂浮和局部鼠标视差为主，没有真正由滚动驱动的产品叙事。
- 1366px 以下标题和固定导航附近存在紧邻、孤行和布局空间问题。

本次解决：

- 首屏改为全宽真实产品舞台，并支持四个真实产品视图切换。
- 首屏标题重新控制成稳定两行，1366×768 不再出现孤立词。
- 新增 GSAP ScrollTrigger 驱动的四阶段工作流：捕获、计划、执行、证据与成果。
- 学习、AI、科研、成长使用不同的截图构图和不同的入场方式。
- Web/Desktop 改为真实截图切换器，支持鼠标和方向键。
- 场景部分改为连续工作路径，不再是四张同尺寸卡片。
- 增加真实产品截图层、图像裁切和图片加载检查。

保留的原有风格：

- 深海军蓝/矿物黑背景。
- 薄荷绿操作色和金色品牌细节。
- 现有 StudyForge 品牌图标。
- 细边框、工作台窗口和克制的科技感。

## 参考研究

已安装到用户级 Skills，不修改项目依赖：

- Oil UI
- emil-design-eng
- animate
- review-animations
- improve-animations
- find-animation-opportunities
- animation-performance
- apple-design
- gestures
- break-ui
- learn-taste

吸收的方法：

- **Oil UI**：保留现有品牌，使用真实截图迭代，区块按内容出场，并至少提供一段滚动驱动叙事。
- **Linear**：以真实高密度产品界面提供可信度。
- **Apple**：用留白、单一焦点和节奏展开复杂产品。
- **Stripe**：把复杂能力转成可视化解释，而不是只写营销词。
- **Vercel**：明确呈现技术能力和运行边界。
- **Emil Kowalski**：UI 动效使用明确属性、强 ease-out、小于 300ms；悬停移动仅在精细指针下启用。

没有引入 React、Motion、Magic UI、React Bits 或 Lenis。当前项目仍是原生 HTML/CSS/JS，GSAP 和 ScrollTrigger 已作为固定版本文件放入项目。

## 最终页面结构

1. 导航：产品、核心功能、Web/Desktop、使用场景、文档、登录、立即体验。
2. Hero：产品定位、真实工作台、四类产品视图。
3. 产品理念：从工具集合转为连续系统。
4. 滚动工作流：捕获 → 计划 → 执行 → 证据与成果。
5. 学习与专注：日历、今天、练习。
6. AI 工作流：普通对话与 Coding Agent。
7. 知识与科研：文献证据、PDF/OCR、Science。
8. 成长与成果：真实成长档案。
9. Web/Desktop 交互对照。
10. 学生、研究者、开发者、知识工作者场景。
11. 产品原则、最终 CTA 和 Footer。

## 真实截图

使用以下真实产品界面，裁掉包含账号信息的侧栏并转换为 WebP：

- 今日工作台
- 计划日历
- 练习与错题
- Coding Agent
- 文献证据矩阵
- Science 科研工作台
- 成长档案

文件位于：

`static/portal/assets/`

## 交互与动效

- Hero 产品视图点击切换。
- 产品视图支持方向键切换并同步 ARIA selected 状态。
- Hero 产品窗口具有低幅度指针景深，触屏和 reduced-motion 下关闭。
- 四个滚动工作流阶段随滚动进度切换，支持反向滚动。
- 工作流步骤标签可点击定位。
- 学习、AI、科研和成长截图使用不同的截图揭幕与错位构图。
- Web/Desktop 使用可交互切换器。
- 导航使用 GSAP ScrollToPlugin，避免长页面原生平滑滚动被中断。
- reduced-motion 下取消固定、视差、位移和缩放，所有内容直接可见。

## 响应式验收

实际测试：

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

额外验证：

- 1366×768 的固定滚动工作流不超出视口。
- 360px 和 390px 下主按钮、产品画面和移动导航可用。
- 所有内部链接返回 200。
- 所有图片加载成功。
- 控制台错误：0。
- 页面运行时异常：0。
- reduced-motion：内容直接可读，固定叙事被取消。

## 自动测试

- 官网、认证入口和静态页面相关 Pytest：`13 passed`
- JavaScript `node --check`：通过
- Python compileall：通过
- `git diff --check`：通过
- 正式数据目录变化：`0`

按照任务约束，没有重新运行与官网无关的大规模业务测试。

## 截图证据

证据目录：

`artifacts/portal-visual-upgrade-20261129/`

主要截图：

- `contact-sheet.png`
- `desktop-hero-1440.png`
- `desktop-hero-agent-tab.png`
- `desktop-flow-story.png`
- `desktop-flow-1366x768.png`
- `desktop-web-desktop.png`
- `desktop-capabilities.png`
- `desktop-proof.png`
- `desktop-final-cta.png`
- `desktop-full-page.png`
- `viewport-1920x1080.png`
- `viewport-1366x768.png`
- `viewport-1280x800.png`
- `viewport-1024x768.png`
- `viewport-768x1024.png`
- `viewport-390x844.png`
- `viewport-390x844-full.png`
- `viewport-360x800.png`
- `viewport-360x800-full.png`
- `visual-report.json`

## 文件变更

主要修改：

- `static/portal/index.html`
- `static/portal/portal.css`
- `static/portal/portal.js`
- `tests/browser_portal_visual_upgrade.py`
- `tests/test_auth_web_and_portal.py`
- `tests/test_product_boundary.py`

新增资产：

- `static/portal/assets/*.webp`
- `static/vendor/gsap/gsap.min.js`
- `static/vendor/gsap/ScrollTrigger.min.js`
- `static/vendor/gsap/ScrollToPlugin.min.js`

设计文档：

- `docs/superpowers/specs/2026-11-29-portal-visual-upgrade-design.md`

## 风险与限制

- **Critical**：无。
- **High**：无。
- **Medium**：产品截图来自已验证的真实测试界面，后续产品 UI 再变化时需要重新采集。
- **Low**：没有派遣独立评审 Agent，因为当前线程明确限制主动使用子 Agent；已完成主流程截图与动效规则自查。
- **Low**：未在真实低端手机硬件上录制 GPU 性能；当前动画只使用 transform/opacity/clip-path，并提供 reduced-motion 降级。

## 未实现

- 未增加虚构用户评价、客户 Logo、市场排名或使用量。
- 未提供不存在的 Desktop 安装包。
- 未修改业务应用、认证、数据模型或正式环境。
