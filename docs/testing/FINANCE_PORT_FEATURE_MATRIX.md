# Actual 原生重建功能矩阵

> 核对日期：2026-12-05  
> 设计：`docs/superpowers/specs/2026-12-04-life-finance-actual-port-design.md`  
> 实现状态是证据状态，不以页面入口是否存在代替真实持久化。

| 功能域 | 功能 | 状态 | 证据 |
|---|---|---|---|
| 账本 | 多账本创建、切换、删除 | 已实现 | `tests/test_finance_resources_api.py`、`static/features/life/finance/index.js` |
| 账本 | 信封/追踪预算类型字段 | 已实现 | `finance_budgets.budget_type`、`tests/test_finance_store.py` |
| old data | 旧收支和月预算迁移 | 已实现 | `tests/test_finance_migration.py` |
| old data | 迁移幂等和失败回滚 | 已实现 | `tests/test_finance_migration.py` |
| 账户 | 多类型账户、预算内外、关闭 | 已实现 | `finance_accounts`、`tests/test_finance_resources_api.py` |
| 账户 | 多账户类型、余额汇总 | 已实现 | `FinanceService.list_accounts`、overview browser test |
| 账户 | 账户组 | 已实现 | 创建/列表、预算结构 UI |
| 账户 | 删除账户时迁移交易 | 已实现 | `tests/test_finance_resources_api.py` |
| 会计 | 复式式成对转账 | 已实现 | `tests/test_finance_transactions_api.py` |
| 会计 | 对账锁定/解锁 | 已实现 | `tests/test_finance_transactions_api.py` |
| 预算 | 分类/分类组 | 已实现 | resource API、budget browser test |
| 预算 | 月度分类分配与活动计算 | 已实现 | `tests/test_finance_budget_api.py` |
| 预算 | 信封预算可用金额 | 已实现 | `tests/test_finance_budget_engine.py` |
| 预算 | 追踪预算差额 | 后端已实现 | `compute_tracking_month` |
| 预算 | 分类结转自动计算 | 部分 | 表与公式已存在；自动生成结转任务尚未实现 |
| 预算 | 信用卡负债覆盖 | 部分 | 纯函数已实现；尚未接入消费/还款 UI 流程 |
| 交易 | 新增、编辑、删除 | 已实现 | transaction API tests |
| 交易 | 拆分 | 已实现 | model/API tests |
| 交易 | 标签 | 已实现 | transaction and query tests |
| 交易 | 搜索、筛选、分页 | 已实现 | `tests/test_finance_transaction_queries.py` |
| 交易 | 批量更新/删除 | 已实现 | `tests/test_finance_transaction_queries.py` |
| 交易 | 重复合并 | 已实现 | `tests/test_finance_transaction_queries.py` |
| 交易 | 转账历史自动识别 | 待实现 | 当前支持成对转账，历史智能配对未做 |
| 收款方 | 创建、编辑、删除 | 已实现 | resource API |
| 收款方 | 合并和地点地图 | 待实现 | 需要独立交互 |
| 自动化 | 规则条件与动作 | 已实现 | `tests/test_finance_automation.py` |
| 自动化 | 新建交易即时执行规则 | 已实现 | `tests/test_finance_automation.py` |
| 自动化 | 规则测试预览 | 已实现 | `/rules/{id}/test` |
| 自动化 | 规则更新、排序、批量重放 | 部分 | 创建/删除/即时执行已实现 |
| 定时交易 | 周期日期、CRUD、发布 | 已实现 | `tests/test_finance_automation.py` |
| 定时交易 | 即将到期通知 | 待实现 | 尚无推送调度器 |
| 导入 | CSV（UTF-8/UTF-16/BOM） | 已实现 | `tests/test_finance_importers.py` |
| 导入 | OFX/QFX | 已实现 | `tests/test_finance_importers.py` |
| 导入 | QIF | 已实现 | `tests/test_finance_importers.py` |
| 导入 | 预览和外部 ID 去重 | 已实现 | `tests/test_finance_import_api.py` |
| 导入 | Actual/YNAB 备份迁移 | 待实现 | 需要逐版本格式映射 |
| 备份 | 全量 JSON 备份/恢复 | 已实现 | `tests/test_finance_backup.py` |
| 导出 | 交易 CSV 与公式注入防护 | 已实现 | `tests/test_finance_backup.py` |
| 报表 | 现金流、支出分组、净值 | 已实现 | `tests/test_finance_reports.py` |
| 报表 | 保存报表定义 | 已实现 | `tests/test_finance_reports.py` |
| 报表 | 自定义报表编辑器 | 部分 | API 保存配置，前端尚无完整拖拽编辑器 |
| 实验报表 | Sankey、Monte Carlo、预测 | 待实现 | 当前仅基础报表 |
| 银行 | 五家 provider 归一化适配器 | 部分 | `tests/test_finance_bank_sync.py` |
| 银行 | 真实 token 配置和 live sync | 待实现 | 依赖真实服务商凭据及安全存储接入 |
| 同步 | 交易聚合 payload | 已实现 | `tests/test_finance_sync.py` |
| 同步 | revision 冲突检测 | 已实现 | `tests/test_finance_sync.py` |
| 同步 | 全部财务资源的推送/拉取编排 | 部分 | 交易写入已 enqueue；预算/规则等尚需统一编排 |
| UI | 概览、预算、账户、交易、自动化、报表、工具 | 已实现 | finance browser tests |
| UI | 390px 响应式 | 已实现 | finance overview browser test |
| UI | 拆分/对账/批量编辑器 | 部分 | API 已实现，复杂弹窗交互尚未覆盖 |
| UI | 实验功能开关 | 待实现 | 数据字段存在，偏好 UI 未完成 |

## 当前结论

原生记账的核心路径已经可运行，并通过 80 个 finance 自动化测试和真实浏览器验收。
“完整 Actual 功能面”仍有上表列出的高级/外部能力未完成，主要是结转自动化、
信用卡完整流程、Actual/YNAB 迁移、高级报表、通知、live bank sync、完整同步编排
和部分高级编辑 UI。不能把当前版本宣称为所有功能均已 100% 等价。
