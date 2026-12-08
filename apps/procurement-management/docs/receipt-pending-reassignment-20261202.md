# 待接收产品改派

已于 2026-12-03 09:22:18（北京时间）随 `all-pending-20261203-090152` 正式发布。见[上线记录](deployment-all-pending-20261203-090152.md)。

采购桌面在「待接收」沿用接收弹窗。勾选的产品按负责人是否变化分为接收和改派两组，提交前显示两组数量。改派后产品进入新负责人的待接收列表，新负责人接收时才记录接收人和时间并开放备料。保存失败保留勾选、负责人和备注，保存成功刷新列表和统计，关闭当前用户已无权查看的详情。

`POST /api/procurement-management/tasks/{id}/receive` 以 `productIds` 指定实际接收，以 `reassignments` 指定改派。仅改派时传 `productIds: []`，每条改派使用 `productId` 和 `purchaserUserId`。两组在同一事务内办理，校验任务版本、审批来源、当前有效用户及新负责人资格。代理操作按有效用户授权，审计保留实际操作人。改派保留原审批快照、来源签名和历史接收事实。

仅改派写入 `receipt_reassigned` 审计。实际接收写入产品接收事实和 `receive` 审计，商务按实际接收数量上报部分接收或全部接收。旧请求仍可按原分工接收，试图通过 `assignments` 改人时返回 `RECEIPT_REASSIGNMENT_REQUIRED`。

## 验证与发布

- 78 项隔离 PostgreSQL 回归通过，覆盖原负责人越权、资格校验、未接收时备料拦截、混合提交回滚、版本冲突、并发改派、代理审计和商务回执。
- 463 项前端单元、5 项桌面浏览器场景通过。浏览器使用隔离 PostgreSQL 和统一构建产物，覆盖 768、1024、1440px、两位负责人的列表交接、详情自动关闭、失败保留输入和旧后端兼容。
- Django 检查、迁移一致性检查和显式指定 `server.env.docker` 的统一构建通过。本次无需数据库迁移。扩展回归中，既有「回退至 0001」测试被不可逆的 `0073_shared_supplier_relations` 拦截。
- 统一预览使用正式登录和 API。正式后端已随 `all-pending-20261203-090152` 提供 `features.receiptPendingReassignment` 并启用改派。新流程写入验收使用隔离数据。已配套正式发布，无新增技术债务。[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)
