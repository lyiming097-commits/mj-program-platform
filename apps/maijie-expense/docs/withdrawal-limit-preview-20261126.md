# 后续审批通过后限制前序撤回（2026-11-26）

状态：实现及隔离验证完成，尚未正式发布。统一前端预览连接生产 API，当前线上和统一预览仍执行原撤回规则；需发布配套后端后生效。

## 规则与实现

- 当前提交轮次中，只要后续审批节点存在仍有效的“通过”记录，前序审批人便不能撤回自己的审批。后续会签节点已有部分人员通过时同样限制。
- 详情返回的 `withdrawTargets` / `canWithdraw` 与撤回写接口共用同一资格判断；前端现有入口直接使用这些字段，本次无需修改前端运行代码。
- 同节点会签人仍可撤回本人有效签字；同一人审批多个节点时，只能撤回其尚无后续有效审批的节点。后续审批已失效、退回重审或属于旧提交轮次时，不以历史记录阻止撤回。
- 管理员或代理操作不能绕过该限制。申请人撤回草稿的独立权限保持原规则。
- 旧页面或审批并发导致版本／轮次／节点变化时返回 409；使用最新版本直接指定已禁止的撤回目标时返回 403。锁、幂等、审计、已付款保护沿用原实现。

范围：`backend/maijie_expense_api/withdrawals.py`、对应后端测试及 `frontend/scripts/withdrawals.browser.mjs`；没有数据库迁移、前端运行代码或平台配置变更。

## 验证结果

- 基于当前生产后端镜像 `mj_program/maijie-expense-backend:bearer-totals-20261126-013813`，仅覆盖撤回实现和测试两个文件，构建候选镜像 `mj_program/maijie-expense-backend:withdrawal-limit-preview-20261126-020332`。
- 隔离 PostgreSQL 专项 47 项全部通过：撤回、退回、已阅失效、审批／撤回并发、代理及管理员、旧轮次、会签、幂等及版本冲突。
- 使用现有正式前端产物及 mock API 完成 1440／1024／390 浏览器回归，验证前序撤回按钮和目标消失、最新可撤回节点保留，以及理由、失败重试、忙碌和未保存保护、键盘及遮罩行为。桌面和手机截图已人工核对。
- 扩展候选测试 111 项中 108 项通过；同一组模块在原生产镜像运行 109 项，106 项通过。两者失败名称完全一致，均为既有金额用例将报销金额改为 106 或 999 元，却保留 18.50 元承担分摊，触发现有金额相等校验：
  - `ExpenseWorkflowTests.test_non_deductible_special_invoice_can_be_submitted_and_listed`
  - `ExpenseWorkflowTests.test_serialized_items_expose_persisted_invoice_tax_fields`
  - `FlowIntegrityTests.test_subsidy_amount_is_entered_independently_of_legacy_route_and_rate`
- 对单据 `BX2026111277F6C5` 做 PostgreSQL 只读事务核验：当前节点为财务复审；生产原函数仍返回部门审批撤回目标，候选函数返回空列表。未调用生产写接口，未替换线上代码或重启服务。
- `git diff --check` 通过。

## 证据与发布边界

证据目录：`backups/apps/maijie-expense/withdrawal-limit-preview-20261126-020332/`，底层已核验为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

保留修改前文件、候选镜像构建资料、专项／扩展／原生产镜像测试日志、最终浏览器日志与截图、真实单据只读对照、改动补丁及哈希。`browser/withdraw-failure.png` 是修正测试选择器前的失败截图，最终结果以 `browser.log` 和 `browser/downstream-approved-*.png` 为准。

本次未发布。后续正式发布仅需上线后端撤回规则，按平台规范另做生产备份、健康及运行源码验证；保留工作区其他修改，不直接部署整个工作树。
