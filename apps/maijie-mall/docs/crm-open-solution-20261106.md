# CRM 点击新建方案

`POST /api/maijie-mall/integrations/crm/opportunities/{CRM商机ID}/open-solution`

无请求参数。使用当前登录/代理身份，要求商城 `solution.edit` 权限，并通过 CRM 单条商机详情接口重新验证该对象的可见性。没有商城项目时复用正式 CRM 同步规则补建；已有审核方案优先打开，否则复用本人未保存的 V0 方案，没有时新建。不得读取他人私有 V0。历史商机无现有方案时不允许新建。

成功返回商城标准 `success/data/message`，`data` 包含 `projectDetailUrl`、`opportunityId`、`solutionId`、`created`；新建返回 201，复用返回 200。使用与 CRM 同步相同的本地锁和 PostgreSQL 事务咨询锁，串行处理并发点击。失败回滚项目和方案写入；创建记入商城操作审计。只有点击时调用，不在金额/产品查询或页面渲染中创建。

桌面 CRM 原“暂无方案”按钮恢复可点击，新建后仍在门户商城应用页签中打开。已有项目但尚无方案的入口使用同一流程；已有具体方案地址继续直接打开。
