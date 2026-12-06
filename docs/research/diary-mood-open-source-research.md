# 日常记录与心情日记开源项目调研

> 调研日期：2026-12-04  
> 目标：寻找适合个人长期使用的开源日记、心情追踪和“赛博日记本”项目，并分析各自的产品取舍、数据边界和可借鉴能力。  
> 数据口径：GitHub 仓库元数据、README、Release、Issue 和许可证。Star、Release 和提交时间均为调研日快照。

## 结论先行

这次没有只看 Star。按“普通用户能否装完就用”和“数据是否真正属于自己”筛过之后，最值得先看的项目是：

1. **手机端综合体验优先**：
   - iPhone + Android：StoryPad；
   - Android 或想同时用 Windows：Jotsy；
   - 只想快速记录心情，不想写长日记：Pixy Mood Tracker。
2. **隐私和本地加密优先**：Fenmark（原 Mini Diarium）。
3. **自托管、多设备访问**：Journiv 功能最完整，但仍是 Beta，且许可证有商业限制；Nightlio 更轻，但维护更新明显偏慢。
4. **AI 自动整理日常碎片**：Memex 最贴近“AI 赛博日记本”，但它要求用户自己配置大模型，成本和复杂度都明显更高。
5. **极客/可移植优先**：jrnl；桌面端传统日记则看 RedNotebook。

如果只是选一个个人产品先用起来：**iPhone 用户偏 StoryPad + Pixy，Android/Windows 中文用户偏 Jotsy，隐私至上选 Fenmark**。

如果目的是给 StudyForge 的“生活”模块找参考，最值得吸收的不是某个项目的界面，而是四个机制：

- 极低摩擦的当日快速记录；
- “结构化心情 + 自由文本 + 标签”双轨；
- 日历、热力图、趋势和“那年今日”形成回顾闭环；
- 默认私密、可导出、同步与备份分离、AI 必须显式开启。

Day One 和 Daylio 虽然是常见参照，但核心产品并非开源，因此不纳入正式候选。

## 候选总览

| 项目 | 形态与平台 | Star 快照 | 最近活动 | 许可证 | 最适合谁 | 最大顾虑 |
| --- | --- | ---: | --- | --- | --- | --- |
| [Daily You](https://github.com/Demizo/Daily_You) | Android；离线日记 + 心情 + 多媒体 | 1,451 | 2026-11-28 发布 v3.11.1 | GPL-3.0，附名称/修改版标识条款 | 安卓用户，想无账号、无广告地综合记录 | 仅 Android；整库加密仍是开放需求 |
| [StoryPad](https://github.com/theachoem/storypad) | iOS、Android；时间线日记 | 1,052 | 2026-12-04 仍有提交；2026-09-13 最近 GitHub Release | GPL-3.0 | 重视颜值、照片和跨手机平台的人 | 部分进阶功能收费；资料库整体加密尚未完成 |
| [Jotsy](https://github.com/CikeSeven/jotsy) | Android、Windows、Linux；本地优先 | 230 | 2026-12-03 发布 v1.5.1 | GPL-3.0 | 中文用户、安卓 + Windows、多媒体长日记 | 项目很新，无 iOS，Windows 安装包暂未签名 |
| [Journiv](https://github.com/journiv/journiv-app) | 自托管 Web；日记 + 心情 + 媒体 + 分析 | 1,268 | 2026-09-28 发布 v0.1.0-beta.26 | PolyForm Noncommercial + 自定义补充条款 | 有 NAS/服务器，想统一多端访问的人 | Beta；Breaking change 风险；Web 前端非开源 |
| [Pixy Mood Tracker](https://github.com/mrzmyr/pixy-mood-tracker-app) | iOS、Android；纯心情追踪 | 160 | 2026-12-01 发布 v1.120.0 | MIT | 想快速记录情绪、睡眠和相关因素的人 | 更像情绪分析工具，不是完整的长篇日记 |
| [Fenmark / Mini Diarium](https://github.com/fjrevoredo/mini-diarium) | Windows、macOS、Linux；本地加密桌面日记 | 323 | 2026-12-01 发布 v0.9.0 | MIT | 非常在意日记落盘加密和零联网的人 | 无内置多设备同步；忘记全部凭据无法恢复 |
| [jrnl](https://github.com/jrnl-org/jrnl) | 命令行；纯文本或 AES 加密 | 7,367 | 2026-12-02 仍有提交；2026-08-07 发布 v4.6 | GPL-3.0 | 开发者、终端用户、重视纯文本可迁移的人 | 无图形界面、无移动端、心情统计很弱 |
| [RedNotebook](https://github.com/jendrikseipp/rednotebook) | Windows、Linux、macOS；桌面日记 | 561 | 2026-10-01 发布 v2.43 | GPL-3.0 | 想用传统桌面日记、标签、搜索和导出的人 | 无移动端；无明确心情追踪闭环 |
| [Nightlio](https://github.com/shirsakm/nightlio) | 自托管响应式 Web；心情 + Markdown 日记 | 249 | 最后一次仓库推送为 2026-05-23 | AGPL-3.0 | 想用 Docker 快速搭一个 Daylio 替代品的人 | 更新已停约半年；无本地多用户；迁移能力有限 |
| [Memex](https://github.com/memex-lab/memex) | iOS、Android；本地优先 AI 碎片日记 | 867 | 2026-12-03 仍有提交；2026-07-11 GitHub Release v1.0.37 | GPL-3.0 | 愿意配置 LLM，希望 AI 自动整理照片、语音和碎记的人 | 配置门槛高；发给云端模型的内容会离开设备 |

Star 只代表关注度，不等同于稳定用户量或产品成熟度。

## 逐个项目分析

### 1. Daily You：最像“纯日记 + 心情追踪”的安卓综合选手

**好的地方**

- 定位非常直接：私人日记、照片、视频、音频、心情、标签、搜索和统计集中在一个 App 里。
- 强调离线、无账号、无订阅；README 明确说明不收集数据，并提供密码锁和加密备份。
- 支持提醒、Markdown/富文本、多格式导入导出，长期使用时不容易被单一应用锁死。
- 发布节奏和社区关注度都不错，已有 1,400+ Star，且提供 F-Droid、IzzyOnDroid 和 GitHub Releases。

**不好的地方**

- 仅提供 Android 版本，无法形成手机 + Windows 的原生多端体验。
- “应用密码锁”和“数据库整体加密”不是同一件事。仓库中 [Issue #3：encrypt everything](https://github.com/Demizo/Daily_You/issues/3) 仍是开放需求，说明底层数据在设备上的整体加密还没有按用户预期完成。
- 功能已经相当多，偏好极简记录的人可能会觉得入口和设置偏重。
- 仍由较小团队维护，遇到设备兼容、媒体压缩或备份问题时只能依赖社区修复。

**适合结论**：安卓用户综合首选之一。若设备会被多人共用、或特别在意数据库落盘加密，需要先接受这个边界，或选择 Fenmark。

### 2. StoryPad：手机端设计感与日常写作体验最强

**好的地方**

- iOS 和 Android 都有正式商店版本，时间线式写作比“先建文件夹再写”更接近真实日记习惯。
- 支持照片、多页条目、45+ 情绪、日历、那年今日、标签、搜索、字体和主题，兼顾写与回看。
- 明确强调隐私优先、数据留设备，支持 PIN、Face ID、指纹锁和离线导出。
- 平板布局、纪念回顾和多媒体能力做得完整，适合把日记当成长期生活产品使用，而不只是情绪打卡。

**不好的地方**

- 一些更高阶能力放在 StoryPad Pro 一次性购买之后，例如部分模板、语音、统计和自动备份；开源不等于所有商店功能都默认可用。
- 所谓“私有 Google Drive 同步”仍意味着需要 Google 账号和云盘，并不是纯本地或自托管同步。
- 仓库中 [Issue #568：Encryption](https://github.com/theachoem/storypad/issues/568) 仍处于开放状态。隐私承诺主要建立在设备隔离、系统锁和云端账号安全之上，尚不能等同于零知识加密日记库。
- 缺少 Windows/macOS 原生客户端和自托管方案。

**适合结论**：如果第一诉求是“每天都愿意打开来写，而且手机上有照片、有回忆”，StoryPad 是本次手机产品里体验最均衡的。

### 3. Jotsy：中文用户体验和本地功能密度最高，但非常新

**好的地方**

- 中文文档、中文产品文案和本地化都很完整；同时覆盖 Android、Windows、Linux，对中文桌面 + 安卓用户很友好。
- 心情 Emoji、精力、天气、地点、标签、情绪梳理模板、年度热力图、那年今日、时间胶囊等能力，几乎覆盖了“记录—回顾—再记录”的完整闭环。
- 本地 SQLite + 附件目录，无账号、无自有服务器；ZIP 备份支持 AES-256，且支持 WebDAV、S3 和多种网盘备份。
- 导出格式很丰富，包括 Markdown、CSV、PDF、EPUB、Word 和网页；还支持从 Day One、Daylio 等应用迁移。

**不好的地方**

- 仓库创建于 2026-03，当前 Star 和贡献者规模仍小，项目年龄短，长期维护与数据兼容只能继续观察。
- 没有 iOS 版本；当前公开发布范围只有 Android、Windows、Linux。
- 功能密度很高，可能带来设置复杂、升级回归面较大的问题。Windows 安装程序也明确说明暂未代码签名。
- 本地数据库并非天生等同于加密数据库；更强的保护依赖设备系统、应用锁和加密备份，用户仍需主动做好异地备份。

**适合结论**：值得重点试用，尤其适合中文 Android + Windows 用户。产品能力很强，但重要日记应先做一次完整导出恢复测试，再决定是否长期投入。

### 4. Journiv：最完整的自托管日记平台，但不是一个“装完即用”的普通 App

**好的地方**

- 自托管、响应式 Web、心情、提示词日记、媒体上传、分析、高级搜索、导入导出和多用户能力齐全。
- 可通过 Docker Compose、PikaPods 或 Easypanel 部署，对已经有 NAS/服务器的人比自行写后端更省力。
- 数据掌握在自己的服务器，适合手机、平板和电脑统一访问；README 也说明运行时不依赖 LLM。
- 产品形态最接近“个人生活数据站”，未来扩展统计、搜索、API 和家庭/多用户都有空间。

**不好的地方**

- README 明确标注 Beta，升级可能出现 breaking changes，并要求用户持续备份。
- 完整媒体、导入导出和后台任务需要 Redis/Valkey、Celery worker 等组件，并非单容器就能获得完整体验；HTTPS、反向代理、备份和安全更新都由部署者负责。
- 许可证是最需要注意的一项：[LICENSE.md](https://github.com/journiv/journiv-app/blob/main/LICENSE.md) 使用 PolyForm Noncommercial 1.0.0，并声明预构建 Web Client 是专有软件。个人自托管通常可以使用，但不能直接拿整套产品做商业功能或对外提供服务。
- 最近一次仓库推送和 Release 均停在 2026-09-28；与 12 月的其他项目相比，近期开发节奏需要继续观察。

**适合结论**：适合有运维能力、愿意接受 Beta 和商业许可边界的个人/家庭使用者。若目标是快速上线自己的 StudyForge 功能，它可以参考产品结构，但不适合直接复制整套代码。

### 5. Pixy Mood Tracker：最干净的心情追踪，而不是传统长篇日记

**好的地方**

- 记录的是“情绪 + 睡眠 + 标签 + 备注”，支持 72 种情绪及说明，一天可以有多次记录，比单一 1—5 分更细。
- 月报、年报、标签峰值和 Year in Pixels 直接服务于“什么事情影响我的情绪”，而不是堆功能。
- 无广告、无账号、无 AI，数据留存手机；同时有 iOS、Android 和导出/导入备份。
- 支持从 21 个其他应用迁移，这一点对已经用过 Daylio 类产品的人很有价值。
- MIT 许可证，对二次开发和学习最友好。

**不好的地方**

- 核心是结构化情绪分析，不适合承载大量照片、长文、旅行手账或多页生活记录。
- 跨手机同步能力不是它的重点；换设备更依赖手动导出/导入。
- “留在手机上”不等于自动拥有防丢备份。用户仍然需要建立定期导出习惯。
- 相比综合日记产品，历史回看更多围绕图表与标签，叙事感较弱。

**适合结论**：如果首要目标是“两秒钟记一下今天心情，周末看趋势”，它会比综合日记 App 更轻。若想把心情、照片和故事放在一起，应选 StoryPad、Daily You 或 Jotsy。

### 6. Fenmark（原 Mini Diarium）：隐私和加密做得最认真

**好的地方**

- 核心是本地-only、零网络访问、无遥测、无分析、无更新检查；不是“先上传再承诺不分析”，而是应用本身不联网。
- Windows、macOS、Linux 全桌面覆盖，使用 AES-256-GCM 加密日记数据，并提供加密备份；支持密码和 X25519 key file。
- 自动备份、版本迁移保护、Markdown/JSON 导出、标签、日历和统计都比较完整。
- MIT 许可证，且项目明确针对原 Mini Diary 停止维护后的替代需求重写，产品方向很稳定。

**不好的地方**

- 只有桌面端，没有手机 App；也明确不提供云同步，多设备迁移需要自行复制加密文件。
- 没有全部凭据就无法找回日记，这是安全设计，但对普通用户风险很高。
- 当前 [Issue #196](https://github.com/fjrevoredo/mini-diarium/issues/196) 仍在请求用 Touch ID/系统生物识别解锁；现阶段必须手动输入密码。
- 它更偏“私人 journal”，没有 Pixy/Jotsy 那样强的心情分析、精力和年度情绪热力图。
- 软件仍是 0.x，品牌刚从 Mini Diarium 更名为 Fenmark，名称和文档还在过渡。

**适合结论**：最适合在电脑上写、极其在意本地加密、可以接受手动管理备份与同步的人。它也是本次最值得学习“安全边界如何向用户讲清楚”的项目。

### 7. jrnl：最稳定、最可迁移的极客日记

**好的地方**

- 项目从 2012 年持续维护至今，7,000+ Star，成熟度和长期稳定性明显高于多数新项目。
- 默认保存为人类可读纯文本，也可 AES 加密；数据格式简单，几十年后仍容易读取和迁移。
- 命令快速新增、搜索、过滤、标签和外部编辑器集成，对开发者几乎零摩擦。
- 可通过 Python 包管理器、Homebrew 等安装，跨平台且不依赖某个云服务。

**不好的地方**

- 命令行界面本身就是门槛，不适合手机上随手记录。
- 没有原生心情评分、日历热力图、照片和多维统计；这些需要用户自己用脚本或外部工具补。
- 同步通常自行交给 Git、Syncthing、iCloud 等，冲突处理和安全配置由用户负责。
- 纯文本便于迁移，也意味着更依赖磁盘、编辑器和备份方案的安全性。

**适合结论**：如果你的真实习惯是打开终端，或者把“数据永远能读出来”排在交互体验前面，jrnl 很强。否则不要因为 Star 多就选它。

### 8. RedNotebook：传统桌面日记的稳妥选择

**好的地方**

- 支持 Windows、Linux、macOS，提供日期页、富文本、标签、搜索、模板、拼写检查和图片。
- 可导出纯文本、HTML、LaTeX、PDF，适合有归档、打印或二次处理需求的人。
- 项目长期维护，更新仍在继续，桌面操作对传统日记用户比较直观。

**不好的地方**

- 没有移动端，也没有跨设备同步；每日记录必须回到电脑完成。
- 心情不是核心数据模型，缺少情绪维度、精力、标签峰值和心情趋势这一套闭环。
- README 没有给出类似 Fenmark 的整库加密承诺；隐私主要依赖电脑账户和磁盘安全。
- UI 风格和交互更接近传统桌面软件，不会像 StoryPad/Jotsy 那样有“每天想打开”的产品感。

**适合结论**：适合电脑办公为主、想写传统桌面日记并重视导出的人。若目标是现代手机心情追踪，不应作为首选。

### 9. Nightlio：轻量自托管思路好，但当前维护风险偏高

**好的地方**

- 用 Docker Compose 就能搭建一个响应式 Web 心情日记，支持 5 分制心情、标签、Markdown、日历、趋势和连续记录。
- 数据存 SQLite，无第三方分析；默认单用户，也提供 Google OAuth 多用户能力。
- 产品非常聚焦，界面与部署复杂度都低于 Journiv，适合作为简单 Daylio 替代物。
- AGPL-3.0，开源许可边界清楚。

**不好的地方**

- 最后一次仓库推送是 2026-05-23，截至调研日已经约半年没有代码更新；在快速变化的 Web 项目里，这会增加依赖和安全维护风险。
- 没有可用的 GitHub Release，部署更依赖直接跟踪镜像或源码。
- 本地多用户仍只是一个开放需求：[Issue #8](https://github.com/shirsakm/nightlio/issues/8)；默认更适合单用户。
- 导入迁移不完善，例如 [Issue #48](https://github.com/shirsakm/nightlio/issues/48) 仍在请求 Daylio 导入。
- 需要自己维护服务器、HTTPS、数据库备份和账号安全。

**适合结论**：可以拿来试用或读架构，但不建议把多年日记首先押在一个半年未更新的新项目上。若确定要自托管，Journiv 的功能和更新活跃度更值得继续观察。

### 10. Memex：最接近“AI 赛博日记本”，也最需要用户理解 AI 边界

**好的地方**

- 不要求每天写长文，而是捕获文字、照片和语音碎片，再由 AI 组织成时间线卡片、人物、地点、指标和洞察。
- 本地保存记录和知识库，支持 Markdown 导出；支持 iOS、Android，且可接 OpenAI、Claude、Gemini、DeepSeek、Ollama 等多种模型。
- Agent、自动标签、跨记录关联、AI 陪伴和自定义技能让“记录日常生活”进一步变成可查询、可分析的长期记忆。
- 对“AI 辅助记录”这个方向，它是最值得研究产品的候选，而不是简单在传统日记里塞一个聊天框。

**不好的地方**

- 入门门槛远高于普通日记：需要注册模型服务或填 API Key，并承担模型调用费用。
- “本地优先”只说明日记和卡片存在本机；使用云端模型时，相关提示内容会从手机直接发送给提供商。敏感日记不应在不理解数据流时直接交给云端模型。
- AI 自动分类和洞察可能出现错误、遗漏或过度推断，不能把情绪/健康分析当成诊断。
- 产品复杂度高，Agent、角色、模型和技能系统会分散“记录今天”的核心体验；新项目也需要时间证明长期数据兼容。
- 如果只想做简单日记，Memex 属于明显过度设计。

**适合结论**：适合愿意使用大模型、喜欢碎片输入、想让 AI 自动整理生活的人。最稳妥的使用方式是先用 Ollama 或经过脱敏的测试记录，确认数据边界后再导入真实长期日记。

## 横向对比：它们分别解决了什么

| 需求 | 更合适的项目 | 原因 |
| --- | --- | --- |
| 手机随手写、照片、心情 | StoryPad / Daily You | 综合能力完整，移动端使用路径最自然 |
| 中文界面 + Android + Windows | Jotsy | 本地化、多端、多媒体和备份能力都很强 |
| 只想记心情并看趋势 | Pixy | 情绪粒度与年度回顾最聚焦 |
| 绝对本地和整库加密 | Fenmark | 桌面全平台、零联网、AES-256-GCM |
| 手机和电脑统一访问 | Journiv / Nightlio | Web 客户端跨设备，但要求自托管 |
| AI 自动整理日常碎片 | Memex | 碎片捕获、自动卡片和知识关联最完整 |
| 数据可迁移、纯文本优先 | jrnl | 长期稳定、格式透明、可版本管理 |
| 传统桌面日记 | RedNotebook | 标签、搜索、模板和文档导出直接 |

## 对 StudyForge“生活”模块的产品启发

### 1. 把记录拆成“两步”，而不是一上来要求写作文

第一次交互只保留心情、精力、几个标签和一句备注；点“展开”再进入长文、照片、天气和地点。Pixy 适合参考快速结构化记录，StoryPad/Jotsy 适合参考展开后的表达空间。

### 2. 心情不能只存一个 Emoji

建议最小数据模型至少包含：

- 时间戳，而不是只存日期，允许一天多次记录；
- 心情等级与情绪名称；
- 精力或压力；
- 睡眠、运动、社交、工作等自定义因素；
- 自由文本、标签和是否私密；
- 对 AI/分享是否可见的独立权限。

这比“在日记下面加个表情选择器”更有后续分析价值。

### 3. 回顾必须成为产品的一半

值得借鉴的固定视图包括：

- 日历与当天记录；
- 连续记录/记录频率；
- 心情趋势和标签峰值；
- Year in Pixels；
- “那年今日”和重要记忆；
- 可解释的数据筛选，而不是不可追溯的 AI 总评。

### 4. 本地优先、同步、备份要分成三件事

- 本地优先：无网络也能完整记录；
- 同步：多设备实时一致；
- 备份：能恢复、能导出、有版本。

很多项目只做到本地存储，就容易被用户理解成“自动安全”。StudyForge 应明确显示最后备份时间和恢复演练入口。

### 5. AI 默认关闭，并做数据域授权

Memex 证明了“AI 帮人整理日常”很有吸引力，也暴露了核心边界：日记、心情、健康、人际和财务不应被一次授权全部送给模型。更适合 StudyForge 的做法是：

- 默认只做本地规则摘要；
- 用户按模块授权；
- AI 输出带引用，能回到具体日记；
- 可一键关闭、删除 AI 衍生内容；
- 提供“仅本地模型”选项；
- 不输出心理或医疗诊断。

## 推荐优先级

| 优先级 | 项目 | 用途 |
| --- | --- | --- |
| P0 | StoryPad、Jotsy、Pixy | 直接研究移动端记录与回顾体验 |
| P0 | Fenmark | 研究本地加密、零网络、备份和用户风险说明 |
| P1 | Journiv | 研究自托管多端结构、心情分析、提示词和导入导出 |
| P1 | Memex | 研究 AI 碎片捕获、自动卡片与可控数据边界 |
| P2 | jrnl、RedNotebook | 研究长期可迁移格式与传统桌面交互 |
| P2 | Nightlio | 研究极简自托管实现，但要考虑维护停滞风险 |

## 主要来源

- [Daily You 仓库](https://github.com/Demizo/Daily_You)、[v3.11.1 Release](https://github.com/Demizo/Daily_You/releases/tag/v3.11.1)、[加密需求 Issue #3](https://github.com/Demizo/Daily_You/issues/3)
- [StoryPad 仓库](https://github.com/theachoem/storypad)、[2.33.1 Release](https://github.com/theachoem/storypad/releases/tag/2.33.1)、[加密计划 Issue #568](https://github.com/theachoem/storypad/issues/568)
- [Jotsy 仓库](https://github.com/CikeSeven/jotsy)、[v1.5.1 Release](https://github.com/CikeSeven/jotsy/releases/tag/v1.5.1)
- [Journiv 仓库](https://github.com/journiv/journiv-app)、[Beta 26 Release](https://github.com/journiv/journiv-app/releases/tag/v0.1.0-beta.26)、[许可证](https://github.com/journiv/journiv-app/blob/main/LICENSE.md)
- [Pixy Mood Tracker 仓库](https://github.com/mrzmyr/pixy-mood-tracker-app)、[v1.120.0 Release](https://github.com/mrzmyr/pixy-mood-tracker-app/releases/tag/v1.120.0)
- [Fenmark / Mini Diarium 仓库](https://github.com/fjrevoredo/mini-diarium)、[v0.9.0 Release](https://github.com/fjrevoredo/mini-diarium/releases/tag/v0.9.0)、[已知问题与取舍](https://github.com/fjrevoredo/mini-diarium/blob/master/docs/KNOWN_ISSUES.md)
- [jrnl 仓库](https://github.com/jrnl-org/jrnl)、[v4.6 Release](https://github.com/jrnl-org/jrnl/releases/tag/v4.6)
- [RedNotebook 仓库](https://github.com/jendrikseipp/rednotebook)、[v2.43 Release](https://github.com/jendrikseipp/rednotebook/releases/tag/v2.43)
- [Nightlio 仓库](https://github.com/shirsakm/nightlio)、[本地多用户 Issue #8](https://github.com/shirsakm/nightlio/issues/8)、[Daylio 导入 Issue #48](https://github.com/shirsakm/nightlio/issues/48)
- [Memex 仓库](https://github.com/memex-lab/memex)、[v1.0.37 Release](https://github.com/memex-lab/memex/releases/tag/v1.0.37)
