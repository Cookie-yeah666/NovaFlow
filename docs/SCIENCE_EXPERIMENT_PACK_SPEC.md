# StudyForge 实验包与模板生态规范

日期：2026-12-02

## 1. 生态角色

- 系统内置实验：只读，作为课程基础目录。
- 成员私人实验包：导入后仅提交者可见。
- 公开实验包：成员提交，管理员审核通过后进入公共目录。
- 私人模板：用户自己的常用报告模板。
- 公开模板：成员提交、审核通过后在公开模板库共享。

## 2. 实验包格式

实验包使用受校验 JSON，当前 `schema_version` 为 `1`。示例见
`static/science-experiment-pack.example.json`，机器可校验 Schema 见
`static/science-experiment-pack.schema.json`。

实验编号放在 `source_meta.code`，例如普朗克常数实验为 `0102003`。课程、院系、来源也属于 `source_meta`。

必需字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema_version` | integer | 固定为 `1` |
| `slug` | string | 小写字母、数字、连字符组成的稳定标识 |
| `title` | string | 实验名称 |
| `summary` | string | 不超过 5000 字的实验摘要 |
| `principles_markdown` | string | 实验原理，允许 KaTeX 分隔符 |
| `formulas` | array | 公式、标签与变量说明 |
| `discussion` | array | `question` 与简短 `answer` |
| `data_requirements` | string[] | 开始实验前必须准备的数据 |
| `safety_notes` | string[] | 安全与设备注意事项 |

建议字段：

- `aliases`：常见全名、缩写、错写和旧课程名。
- `keywords`：搜索关键词。
- `category`：例如“近代物理实验”。
- `discipline`：例如“大学物理”。
- `diagrams`：由 `kind`、`title`、`caption` 和内联 SVG 组成。
- `source_meta`：课程大纲编号、来源、学校等。

禁止内容：

- `<script>`、`<iframe>`、`<foreignObject>`、事件处理器和 `javascript:` URL。
- 外部可执行脚本、任意 HTML 表单和内嵌样式导入。
- 超出服务端长度与压缩包限制的内容。

## 3. 审核流程

```text
成员导入私人实验包
→ 提交公开审核
→ 管理员队列
→ 可选 AI 预审/规则校验
→ 管理员通过或退回并填写原因
→ 通过后进入公共实验目录
```

内容更新会使已公开实验重新进入审核，避免审核通过后静默替换内容。

实验包和模板共用管理员审核后台。审核界面在桌面、平板和手机端使用同一份状态数据，可按待审核、已通过和已退回统计。AI 仅提供风险清单，不能直接发布内容。

当前管理员 API：

- `GET /api/v1/science/catalog/moderation/pending`
- `GET /api/v1/science/catalog/moderation/stats`
- `POST /api/v1/science/catalog/{experiment_id}/review`

本地单机首版将第一个本地账号作为引导审核员；公开部署应显式使用 `admin` 角色。可通过 `STUDYFORGE_SCIENCE_MODERATION_BOOTSTRAP_FIRST_USER=false` 关闭这一引导规则。

模板审核 API：

- `GET /api/v1/science/templates/moderation/pending`
- `GET /api/v1/science/templates/moderation/stats`
- `POST /api/v1/science/templates/{template_id}/ai-review`
- `POST /api/v1/science/templates/{template_id}/review`

## 4. 模板生态

模板源文件支持 DOCX、DOC 和 PDF。成员上传后先进入“我的常用模板”，再主动提交公开。

公开模板状态：

- `private`：仅提交者可见。
- `pending`：等待审核。
- `approved`：进入公开模板库。
- `rejected`：退回私人模板，提交者能看到原因。

模板必须保留原始文件。公开审核不会修改模板，只会记录结构化识别结果、保真级别和审核信息。

## 5. 治理建议

- 首批以学校课程实验包为种子，不先开放任意富文本网页。
- 每个实验包必须带稳定 slug、版本、来源和课程编号。
- 公开审核优先检查内容完整性、公式可读性、数据要求、安全提示和来源可信度。
- AI 预审只给风险清单，不能直接决定公开状态。
- 公开模板优先收录单位明确、占位符完整、保真级别高的模板。
- 后续可增加版本 diff、举报、下载量、收藏量和院系审核员，但首轮不引入公开评论和脚本插件执行。
