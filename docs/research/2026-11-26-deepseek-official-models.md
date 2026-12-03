# DeepSeek 官方 API 模型名称核验（2026-11-26）

## 结论

截至 2026-11-26，DeepSeek 官方 API 定价页列出的当前模型 ID 是：

- `deepseek-flash`
- `deepseek-v4-pro`

`deepseek-flash` 支持视觉/图片输入；`deepseek-v4-pro` 的支持表中明确标注不支持 Vision。

当前官方定价页不再列出 `deepseek-chat` 和 `deepseek-reasoner`。这两个名称是 DeepSeek 旧阶段常见的 API 模型 ID，但不能作为当前版本的默认值继续硬编码。

## 模型 ID 与展示名称的区别

- `deepseek-flash`、`deepseek-v4-pro`：发送给 OpenAI 兼容接口 `model` 字段的 API 模型 ID。
- `DeepSeek-V4.1-Flash-1017`、`DeepSeek-V4-Pro-0813`：官方文档在这些 API ID 背后标注的具体模型版本名称。
- “DeepSeek Flash”“DeepSeek V4 Pro”：界面上方便人阅读的供应商/模型展示名称，不应当直接代替 API ID。

## 旧名称兼容

官方定价页脚注说明：`deepseek-v4-flash` 和 `deepseek-v4-flash-vision-exp` 仍可被接受，但对应旧模型已经退役；请求会改由 `DeepSeek-V4.1-Flash-1017` 服务，并按 Flash 价格计费。

## API 地址

- OpenAI 兼容 Base URL：`https://api.deepseek.com`
- Anthropic 格式 Base URL：`https://api.deepseek.com/anthropic`
- API Key 管理页面：`https://platform.deepseek.com/api_keys`

## 来源

1. DeepSeek API Docs — Models & Pricing：  
   https://api-docs.deepseek.com/quick_start/pricing
2. DeepSeek API Docs — List Models：  
   https://api-docs.deepseek.com/api/list-models
3. DeepSeek Platform — API Keys：  
   https://platform.deepseek.com/api_keys

