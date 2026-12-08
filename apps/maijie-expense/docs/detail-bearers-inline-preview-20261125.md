# 费用明细详情承担人单行预览

2026-11-25，申报与审核桌面的费用明细详情中，费用承担人改为同一行显示，姓名之间用“、”分隔。统一预览已更新，未正式发布。

共用 `ExpenseBearersSummary` 的单行显示模式，申报详情由 `ExpenseItemBearersField` 传入，审核可编辑／只读详情由 `ExpenseApprovalFinanceFields` 复用。已有金额随姓名保留；较长名单在框内省略，悬停标题保留全部人员和金额。项目承担人同样使用单行显示。原编辑入口、表格分行、承担人编辑弹窗和手机布局保持。

预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。

## 验证

显式 `server.env.docker` 标准隔离构建通过。1440／1024 下申报、审核、只读及项目费用共 8 个浏览器场景通过，检查姓名与金额同一行、较长名单省略且悬停完整、无页面横向溢出，以及申报／审核编辑弹窗可正常打开与取消。390px 手机回归通过，截图已核对。

全部业务 API 和会话使用模拟数据，没有生产业务写入。构建候选与最终修改组件逐字节一致，统一预览 HTTP 200 并返回单行实现；没有发布前端或后端。

证据：`backups/apps/maijie-expense/detail-bearers-inline-preview-20261125-121202/`，含 before、source、dist、preview.patch、构建日志、浏览器脚本／截图／结果和 verification.json。备份写入前确认 `/dev/sda` XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`；保留已有工作树改动。
