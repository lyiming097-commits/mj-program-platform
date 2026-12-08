# 合同操作位置调整（2026-11-30）

状态：统一前端预览，未正式部署。

合同录入查看态中，可单独修改合同编号的人员在“合同信息”标题右侧保存编号；合同编号右侧提供预览入口。编号未修改时保存禁用，空编号仍报必填错误，Enter 保存及 Esc 恢复原编号继续生效。完整编辑态继续使用原底部保存流程。

标准合同必填完整后显示合同预览。导出入口移入 PDF 预览窗口右上角，直接下载当前显示的 PDF，避免重新生成另一份文件。非标合同、权限和保存接口均沿用既有规则。

用户询问的“预订单”来自 `OrderExecutionPanel.vue` 的订单履约卡片：后端 `SalesOrderRecord.lifecycle` 默认 `preorder`，由 `services/order_execution.py` 映射为“预订单”；`api/order_execution.py` 的确认操作需要已签主合同才改为 `confirmed`。“订单确认”核验仅设置资料锁定，因此两个状态可以并存。本轮仅查明来源，没有变更该业务规则或状态数据。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=portal>。

验证证据：`.codex-artifacts/contract-action-placement-20261130-095607/`。候选使用上轮已验证隔离源码，只叠加当前组件；构建显式使用 `server.env.docker`。浏览器验证使用隔离 Mock，覆盖 1440×900、1024×768 的按钮位置、合同必填、非标合同入口隐藏、编号保存和 Esc 恢复、PDF 使用当前编号、导出下载当前预览文件。工作区保存、后端阶段权限回归与 manifest 检查结果见该目录验证记录。

编辑前备份：`backups/apps/production-order-new/contract-action-placement-20261130-095607/`，写入前已确认 `/dev/sda` 指定 XFS 挂载。未向生产写入测试业务数据。
