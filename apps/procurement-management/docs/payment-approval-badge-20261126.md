# 付款审批待办数量徽标（2026-11-26）

> 发布更新：本专项已随 `all-pending-20261126-054105` 配套正式上线；后文“未发布／旧后端待更新”保留为开发阶段记录。当前状态及验证边界见[正式发布记录](deployment-all-pending-20261126-054105.md)。

“申请付款”右上角的“付款审批”按钮现显示当前有效身份待审批的付款申请总数。保留原入口和审批权限，使用 App 已有 `pm-badge` 外观，预留两位数字宽度，完整显示实际数量；无待审批时显示 `0`，首次读取和读取失败时显示 `—`，失败提示引导使用原刷新按钮重试。按钮的可访问名称仍为“付款审批”，数量通过关联说明和实时区域提供。

数量复用现有 `GET /settlement/v3/requests?queue=approval` 的 `total`，不使用当前页明细条数，也不使用所有人员的主管审核总数。后端既有队列限定 `status=supervisor` 和 `supervisor_user_id=ctx.user_id`，权限、账套和代理身份继续由既有上下文处理。

统计范围与原审批按钮跳转一致：按当前账套、月份及入口保留的搜索／日期条件读取，清除列表表头筛选和状态，固定读取第一页、每页 20 条以取得总数。表头筛选、分页和详情操作不额外重拉徽标；进入付款、切换统计范围、身份／代理变化、显式刷新和办理保存后更新。首次直接进入审批队列时，主列表与徽标复用相同在途响应；无新增轮询。计数独立加载，失败不阻止当前列表浏览。

切换账套、身份、权限、工作区或就绪状态会清空旧计数，过期响应和组件卸载后的响应均不回写；普通采购人员不显示原审批入口，也不发起计数读取。没有新增业务 API、后端代码、权限或数据库结构变更，保留所有原有待发布工作。

验证完成：

- 7 项徽标浏览器检查通过，覆盖 1440、1024、768px、137 条总数与单页明细区别、零数量、加载、失败重试、原队列跳转、深链在途复用、月份／表头／分页、账套、代理、撤权和就绪变化，以及隔离审批保存后的徽标更新。
- 22 项既有结算视口浏览器回归通过，覆盖七类主列表在三种宽度的加载、空态、少量／长列表、刷新、失败重试、批量栏、高度变化及门户详情；保留此前填满剩余视口的修复。
- 9 项结算与三级权限相关单元检查通过。
- 显式指定 `server.env.docker`、使用统一 `frontend-release.py build` 入口的隔离源码构建通过；冻结的 975 份构建输入在 10:30:04（北京时间）与工作树核对一致。此后员工垫付及付款表单的并行修改涉及工作区、结算样式及相关组件，已核对不覆盖徽标和列表视口规则，并完整保留；该隔离构建的验证范围为冻结快照。保留既有大分块提示，没有改动分包或超时配置。
- 保留上述并行修改后，在最新工作树再次执行 7 项徽标浏览器检查，全部通过，日志为同一证据目录 `badge-current-worktree.log`。

模拟审批写入仅由隔离 Playwright API 路由接收，没有向生产提交测试操作。截图已人工核对；这不替代真实授权会话的用户验收。

源码初始备份、隔离构建输入、产物、日志、截图及验证摘要保存于新盘 `backups/apps/procurement-management/payment-approval-badge-20261126-022527/`，写入前确认底层为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

证据：[徽标浏览器](../../../backups/apps/procurement-management/payment-approval-badge-20261126-022527/evidence/badge-browser.log)、[列表视口回归](../../../backups/apps/procurement-management/payment-approval-badge-20261126-022527/evidence/viewport-browser.log)、[单元](../../../backups/apps/procurement-management/payment-approval-badge-20261126-022527/evidence/unit.log)、[生产配置构建](../../../backups/apps/procurement-management/payment-approval-badge-20261126-022527/evidence/build.log)、[源码与预览核验](../../../backups/apps/procurement-management/payment-approval-badge-20261126-022527/evidence/verification.json)。截图为同目录 `approval-badge-1440.png`、`approval-badge-1024.png` 和 `approval-badge-768.png`。

[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 已提供新徽标和计数模块，健康检查通过；匿名入口及模块仍返回 401，原登录、生产 API 和业务审计保持。本次没有切换正式镜像或页面。

无新增技术债务、临时业务妥协或待修复项。待办为用户确认预览后统一发布采购待发布更改，优先级 P1；既有技术债务和构建体积提示保持原优先级。
