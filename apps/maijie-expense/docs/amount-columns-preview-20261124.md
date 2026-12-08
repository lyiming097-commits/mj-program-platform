# 报销金额与发票金额列预览（2026-11-24）

桌面申报、审核费用明细及单条费用详情统一为：报销金额 → 发票金额 → 不含税价 → 抵扣税额 → 价税合计。

- 报销金额读取 `item.amount`，申报可直接填写，审核沿用单项确认保存和既有权限。
- 发票金额读取原票 `item.invoiceAmount`，不会使用 `approvalAmounts.invoiceAmount`。新增位置只读；原有票据信息维护入口保留。无需发票显示“—”，原票空值显示“未填写”，零值显示 `¥0.00`。
- 原三项核算字段保持原有语义、编辑及校验。修改报销金额不会覆盖原票或核算价税合计；修改申报价税合计时原有报销金额同步行为保留。
- 保留前一任务的费用类型独立分类规则及手机布局、入口和交互。

## 验证

78 项相关前端检查通过：`expenseItemTable.test.js`、`applicationAmounts.test.js`、`expenseTables.test.js`、`ExpenseApplicationPage.test.js`。

基于显式指定 `server.env.docker` 的隔离源码标准构建验证，9 个浏览器场景通过：

- `application-amounts.browser.mjs`：1440、1024 桌面及 390 手机、旧后端兼容保护，共 4 个场景；包含列顺序、表头与行列数量、输入边界、详情与表格同步、部分报销、原票保留、失败重试、保存重开和零值。
- `amount-columns.browser.mjs`：1440 审核编辑、1024 无票审核、1440 审核只读、1024 无票申报，共 4 个场景；核对报销 80、原票 106、核算价税合计 110 分别显示，并验证表格及详情的单项保存载荷。
- 390 手机审核单独复核通过，保留原有表格字段，不增加桌面核算列。初轮自动化定位移动端表头失败，修正测试定位后通过；未为此修改手机产品代码。

浏览器请求全部使用隔离 mock，验证前端交互和保存请求载荷，未写入生产数据。测试中发现的工作区并行摘要修改已保留；最终构建包含当前源码，相关金额列实现与热预览源码一致。

## 预览与证据

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。保留原登录及业务权限，本次未正式部署。

备份与证据：`backups/apps/maijie-expense/amount-columns-20261124-012456/`，位于 `/dev/sda` 的指定 XFS 新盘。包含修改前后源码、任务增量、隔离构建源码、构建日志、最终 78 项检查日志、浏览器日志和截图。正式前端、后端及生产数据库均未发布或修改。

主要证据：`unit-final.log`、`build-final.log`、`application-browser-final.log`、`columns-browser-final2.log`、`mobile-browser-final.log`。其中 `columns-browser-final2.log` 的 4 个桌面场景通过，末尾保留修正前的手机定位失败；手机通过结果另存于 `mobile-browser-final.log`。结构化汇总见 `verification.json`。
