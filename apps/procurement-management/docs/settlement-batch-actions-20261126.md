# 批量申请付款按钮位置调整（2026-11-26）

> 发布更新：本专项已随 `all-pending-20261126-054105` 配套正式上线；后文“未发布／旧后端待更新”保留为开发阶段记录。当前状态及验证边界见[正式发布记录](deployment-all-pending-20261126-054105.md)。

申请付款的“待申请”列表中，已将“批量申请付款”移至“新增申请”右侧，与统计月份共用原有操作区及间距。移除表格底部整条“已选 N 项 · 可申请余额 ¥金额”说明及其汇总表达式，并清理只用于该说明的加粗样式。

继续复用原勾选、禁用原因和 `batchPayment`：未勾选时禁用，勾选后启用，翻页和筛选后清空选择，同账套校验与原付款制单流程保持。发票待补列表仍使用公共选择栏，故保留其基础样式。无后端、API、权限或数据库变更，保留已有未发布工作。

验证完成：7 项相关单元检查、4 项选定构建产物浏览器回归通过；其余14项未选择运行，不计入本次通过数。浏览器覆盖768／1024／1440px，确认批量按钮位于新增按钮右侧、垂直对齐、未裁切，底部说明已消失，勾选和翻页后的禁用状态正确；同时回归原型主界面、隔离辅费实际付款制单／主管／财务办理及财务权限。

显式指定 `server.env.docker` 的隔离源码统一构建通过，954 份构建输入与完成时工作树一致，`git diff --check` 通过。统一预览健康，实际预览进程已提供新模块，未再包含“可申请余额”说明。所有业务写入验证使用隔离 PostgreSQL，没有在生产创建测试单。

证据：[验证摘要](evidence/settlement-batch-actions-20261126/verification.json)、[浏览器日志](evidence/settlement-batch-actions-20261126/browser.log)、[构建日志](evidence/settlement-batch-actions-20261126/build.log)、[单元日志](evidence/settlement-batch-actions-20261126/unit.log)；布局截图为同目录 `batch-payment-actions-768.png`、`batch-payment-actions-1024.png`、`batch-payment-actions-1440.png`。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 已更新，尚未正式发布，待用户确认后沿用既定发布流程。无新增技术债务、临时业务妥协或待修复项；既有公共大分块提示保持，真实生产授权会话验收范围沿用现有记录。
