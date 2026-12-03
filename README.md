# NovaFlow · 学研闭环 Copilot

2026 Qoder 高校创造力大赛 StudyHack 独立项目。面向大学生，把教材阅读、带依据问答、练习错题、日历任务、文献研究、实验数据和研究项目连成一条证据链。

> 三人成果融合版本：资料知识库来自 JYJ，文献研究来自 ZXY，学习工作区、Coding Agent、实验数据与成长档案来自 CYQ。融合说明见 [docs/team/TEAM_INTEGRATION_20261129.md](docs/team/TEAM_INTEGRATION_20261129.md)。

## 启动

```powershell
cd D:\Qoder\studyforge
$env:STUDYFORGE_LOCAL_DEMO_STUDENT_ID="2527405091"
$env:STUDYFORGE_LOCAL_DEMO_PASSWORD="740591"
$env:STUDYFORGE_LOCAL_DEMO_DISPLAY_NAME="陈昱麒"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100
```

打开 `http://127.0.0.1:8100`。也可双击 `START_NOVAFLOW.bat`。

```text
学号：2527405091
密码：740591
```

固定演示账号只会在显式设置以上三个开发环境变量时创建。Desktop 发布包不会默认写入该账号。

## 邀请制内测账号

当前公网内测使用一次性邀请码注册。开发或云端环境需先启用 Cloud Auth：

```powershell
$env:STUDYFORGE_CLOUD_AUTH_ENABLED="true"
$env:STUDYFORGE_CLOUD_AUTH_INVITE_ENABLED="true"
$env:STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED="false"
```

查看邀请码状态或新增内测名额：

```powershell
python tools/manage_invite_codes.py list
python tools/manage_invite_codes.py issue --count 10 --prefix BETA
```

初始 10 个可分发邀请码存放在 Git 忽略的
`studyforge_data/beta_invite_codes.txt`。云端部署必须为
`studyforge_data` 和 AuthControl 数据库配置持久磁盘，否则账号与邀请码状态会在重启后丢失。操作细节见
[内测邀请码管理](docs/BETA_INVITE_OPERATIONS.md)。

## 核心能力

- 单学生演示登录，账号数据持久化；右上角管理个人资料与账号，左下角统一设置导航顺序、页面标题说明和今日页网格布局。
- AI 对话已升级为网页 Agent 工作区：可上传项目文件/ZIP，真实读写文件、搜索代码、执行受控终端与测试，查看计划、工具事件、终端和 Diff；支持审批、暂停、恢复、撤销与事件重放。
- 导入 PDF、DOC、DOCX、TXT、MD、HTML；左侧原文、右侧批注和 AI 讲解，PDF/DOCX 可切换原始页面。
- 题库支持 CSV、JSON、XLSX、PDF、DOCX、DOC 和图片；可逐题校对、补答案、提交、复习和导出。
- 今日任务、月度日历、课程表、考试倒计时和复习计划共用任务数据；今日页直接提供错题本与资料续读入口。
- 课表支持截图、口述、文字或手工录入；课程可编辑、复制、删除，支持多时段、指定周次、单双周、学期周数和可配置节次时间。
- 校历支持图片/口述 AI 提取、逐条校对、日期范围展示和编辑；日历可独立筛选课程、任务、考试、校历。
- 阅读器支持资料轨折叠、沉浸模式、原页对照、页内提问、富文本/Markdown/公式/代码回答和语音输入。
- 单题/多题导入均可选择训练题库或具体错题库，并支持现场新建错题库。
- 成长档案已升级为七区域成长中心：基于真实证据生成下一步学习建议，行动只在产生新学习证据后完成；目标支持暂停、恢复和追加式历史，阶段回顾支持 7/30/90 天与自定义范围。
- 实习信息拥有独立左侧入口，不与成长档案的学习成果摘要混在一起。
- 生活工作区与学习、校园并列，提供月度习惯打卡、每日锻炼、收支账本与月预算、心情日记、公开 RSS 热点/新闻聚合、收藏稍后读和追剧分享；数据保存在独立 `life.db` 并按账号隔离。
- 科研工作台采用“实验库 / 模板中心”双入口：实验库支持软搜索、编号目录、分层原理、清晰 SVG 图示、短讨论和实验语境 AI；教材可定位并压缩相关章节；已内置普朗克常数实验。模板中心分为公开模板库、我的常用模板和管理员审核队列，支持 DOCX/AcroForm PDF 保真填充、自由报告、token 预算与分阶段 AI 进度。
- 普朗克常数实验的装置图和截止电压图由 `scripts/generate_science_experiment_figures.py` 使用 Matplotlib 生成，页面加载 SVG 并展示对应 CSV 数据表。
- 文献检索、收藏、笔记、证据矩阵；研究材料来源核验与缺口清单；“学习成果总结与导出”和真实成就系统。

## 文档

- [完整演示指导](docs/DEMO_GUIDE.md)
- [内测邀请码管理](docs/BETA_INVITE_OPERATIONS.md)
- [新用户使用指导](docs/USER_GUIDE.md)
- [AI Agent 工作区与部署说明](docs/AGENT_WORKSPACE.md)
- [科学研究工作台架构与部署](docs/SCIENCE_WORKBENCH.md)
- [科学研究工作台第一阶段交付报告](docs/SCIENCE_WORKBENCH_DELIVERY.md)
- [实验生态与模板报告交付](docs/SCIENCE_EXPERIMENT_ECOSYSTEM_DELIVERY.md)
- [成长档案数据来源、API 与验收说明](docs/GROWTH_ARCHIVE.md)
- [成长档案第四轮质量加固报告](docs/GROWTH_ARCHIVE_QUALITY.md)
- [成长档案第四轮交付报告](docs/GROWTH_ARCHIVE_FOURTH_ITERATION.md)
- [个人生活工作台开源项目调研](docs/research/life-workbench-open-source-research.md)
- [功能开放边界与角色划分](docs/PRODUCT_FEATURE_ACCESS.md)

## 验证

```powershell
python -m pytest -q
node --check static/app.js
node --check static/exambank.js
node --check static/growth.js
python tests/browser_smoke.py
python tests/growth_browser_smoke.py
python tests/browser_life_workspace.py
```

浏览器回归覆盖全部导航及教材、PDF、DOCX、批注、模型设置、任务拆解、课程、考试计划、题库导入、文献、数据、Agent、成长档案；要求 Playwright 和本机 Edge/Chrome。
