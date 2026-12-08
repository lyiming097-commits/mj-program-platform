# 最新原型升级验收

> 历史阶段记录，保留当时的实现与原始验证结果。当前版本请查看[打印完善与工程收尾验收](printing-engineering-acceptance.md)。

本记录的验收基准是旧版 `迈杰仓库出入库管理系统.html` 的最终生效界面和业务逻辑，历史原型保存在原型子仓库提交 `cc3c327` 中。当前开发基准已改为 [迈杰仓库出入库管理系统(姚总)-融合版.html](../../../prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html)，旧版文件已删除；下列结果记录旧版验收，不代表已对融合版重新验收。六页沿用真实 Auth、API、PostgreSQL、平台视觉、7px 间距、圆角和焦点规范。

## 原型入口与验证矩阵

| 原型入口 | 启用条件 | 实际结果 | 测试证据 |
| --- | --- | --- | --- |
| 六页导航、旧地址、刷新与历史 | 有效会话 | 入库/出库独立，旧地址保留公司参数；无双栏分隔条 | `latest-prototype.spec.js`、`pages.spec.js` |
| 公司切换、汇总只读 | 公司有效、无 dirty/busy | 旧响应不能覆盖新公司；汇总只允许查看、查询、扫码和导出；公司管理和权限为管理员全局例外 | `companies.spec.js`、`warehouse-companies.test.js`、`test_aggregate_readonly.py` |
| 来源单逐物料展示、查询、排序、字段显示、CSV | 真实来源已加载 | 来源信息跨行；实际记录为子视图；查询点击后才应用；CSV 保留归属 | `movementSources.test.js`、`pages.spec.js`、`entries.spec.js` |
| 采购收货、生产完工、委外登记 | 有效来源及剩余量、有效仓库/库位 | 待质检或待上架，不直接增加库存；不同作业位置分单 | `test_receiving_workflow.py`、`latest-receiving.spec.js`、`movements.spec.js` |
| 批量收货及质检 | 具体公司、有效选择 | 整批原子提交；实收等于合格加不合格；失败保留输入 | `test_receiving_workflow.py`、`latest-quality-returns.spec.js` |
| 合格品分配与入库 | 已质检、有合格量、有效库位 | 仅合格量记账；未处理数量占来源额度；不重复入库 | `test_receiving_workflow.py`、`latest-receiving.spec.js` |
| 未入库不合格品退货 | 有原收货及剩余不合格量 | 下推不扣库、不释放额度；确认实际退回才释放补货额度 | `test_receiving_workflow.py`、`latest-receiving.spec.js` |
| 入库后退货、打印、导出 | 原单已入库、原批次可用量足够 | 创建和下推不扣库；实际退回写一次出库流水；打印/CSV 可追溯公司和原单 | `test_receiving_workflow.py`、`latest-quality-returns.spec.js` |
| 销售下推、审核、备货、实出 | 有效下推、审批通过、同版本、可用库存足够 | 仓库不修改需求；备货逐行保存库存位置；只有实出扣库 | `test_preparation_workflows.py`、`latest-outbound.spec.js` |
| 生产投料、备货、实领、待补领、打印 | 已下达有效任务、合法库存批次 | 草稿和备货不扣库；仅实领记账；保留未领原因及剩余需求 | `test_preparation_workflows.py`、`test_requisitions.py`、`latest-outbound.spec.js` |
| 生产退料 | 本任务真实实领记录、有未退数量 | 原批次退料待上架；任务 ID 和出库 ID 相同也不串单 | `test_receiving_workflow.py`、`movementSources.test.js` |
| 委外实际耗用 | 原委外收货已入库、有效用料来源 | 人工实填数量扣库，关联原收货；超量、版本变化及变更内容重用键拒绝 | `test_outsourced_consumption.py`、`movements.spec.js` |
| 其他入库、其他出库 | 具体公司、有效主数据/库存 | 保存来源、经办及说明；核验/分配/审核后办理记账 | `movements.spec.js`、`entry-workflows.spec.js` |
| 调拨六阶段 | 同公司不同仓库、合法库存和目标库位 | 发出扣来源、接收加目标，其余步骤仅记录事件；旧流程兼容 | `test_transfers.py`、`latest-outbound.spec.js`、`operations.spec.js` |
| 总览金额、库龄、今日明细及快捷入口 | 服务端业务日、真实公司范围 | 内嵌分析；今日单据可下钻；快捷入口为其他入库、其他出库、发起调拨 | `entries.spec.js`、`entry-workflows.spec.js` |
| 库存仓库金额卡片、分类、查询摘要 | 已加载真实库存、按公司启用字段 | 真实 ID 切换台账；金额卡片不受其他查询条件影响；辅助摘要默认收起 | `warehouse-inventory.test.js`、`pages.spec.js` |
| 库存流水、期间查询、原单下钻与导出 | 已加载真实库存；汇总可查看和导出 | 按完整库存维度读取全部分页；通过类型与行 ID 追溯原单；关闭原单返回库存并恢复焦点；日期错误保留输入，切换范围丢弃旧响应 | `warehouse-trace.test.js`、`inventory-trace.spec.js` |
| 销售逐行库存位置展示 | 下推行已备货；允许同公司不同仓库 | 列表、详情、仓库筛选及 CSV 使用各行实际库存仓库，不错误套用单头仓库 | `warehouse-trace.test.js`、`test_workflow_integrity.py` |
| 库存调整、锁定、库龄处置、扫码、条码打印和 CSV | 具体公司且满足业务条件；扫码/导出汇总可用 | 刷新后持久化；扫码不记账；未知码保留输入 | `operations.spec.js`、`entry-workflows.spec.js`、`entries.spec.js` |
| 盘点开始、实盘、完成确认 | 合法范围、实盘完整、先保存再确认 | 账面快照、差异及处理记录可追溯；输入与离开保护保留 | `operations.spec.js`、`entry-workflows.spec.js`、后端盘点测试 |
| 公司与主数据、条码规则维护 | 管理员；除公司管理外要求具体公司 | 新增、编辑、启停、删除；引用保护和版本冲突保留；使用真实 ID | `companies.spec.js`、`settings-controls.spec.js`、`settings-failures.spec.js` |
| 字段、看板、参数及恢复默认 | 管理员、具体公司及当前版本 | 排序/显隐联动页面；配置按公司独立，辅助摘要默认收起 | `settings-controls.spec.js`、`warehouse-settings.test.js` |
| CSV/XLS/XLSX 期初导入、清空预览 | 管理员、具体公司/仓库、合法数据 | 预览不记账，确认才写库；清空只丢弃预览；错误保留输入 | `settings.spec.js`、`settings-failures.spec.js`、`entries.spec.js` |
| 重复提交、刷新失败、过期响应、未保存离开 | 业务表单/抽屉已打开 | 失败保留表单；成功但刷新失败要求重载；Escape、Tab、焦点归还保留 | `warehouse-runtime-actions.test.js`、`pages.spec.js`、`companies.spec.js` |
| 登录、续期、代理及权限 | 使用现有 Auth 用户 | 普通身份不获得管理员能力，公司选择不扩展权限 | `auth.spec.js`、PostgreSQL 权限与行锁测试 |

## 数据与迁移证据

- 迁移前备份：`.runtime/backups/latest-prototype-before-20261019.dump`、`.runtime/backups/latest-prototype-before-outbound-20261019.dump`；原审计记录 `.runtime/backups/latest-prototype-before-20261019.audit.json`。
- 备份隔离恢复到 `warehouse_prototype_audit_20261019`。增量迁移完成、浏览器业务写入前，`compare_warehouse_history --baseline-database warehouse_prototype_audit_20261019` 检查原字段和记录，`historyDifferences = 0`。未清库、重置迁移或重新记账历史单据。
- 历史单据保留 ID、数量、金额、事件和流水，`workflowVersion = 1` 标识旧流程，不伪造历史质检；新流程使用版本 2。
- 54 张业务表与 DBML 字段、公司外键及公司内唯一性一致；没有待生成迁移。`audit_warehouse_companies` 检查关联异常及余额/流水差异均为 0。
- 审计允许销售待备货行暂未选择库存；已备货或已记账行仍严格检查库存维度及下推行关联。
- 浏览器仅写入 `warehouse-acceptance:` 标识的来源、库存或独立验收记录。测试会合法改变这些记录；业务操作后的原备份差异不能当作迁移差异。验收数据保留。

## 运行与结果

2026-10-19：独立 PostgreSQL 测试 **180/180** 通过，无跳过；最终 Node 测试 **59/59** 通过；前端构建、迁移一致性、DBML、`appctl.py check --skip-secrets` 和仓储范围 `git diff --check` 通过。

浏览器全量 42 项中，41 项通过，采购退货用例因选择框缺少明确标签而失败；补齐标签后，对采购退货、批量质检、销售、生产领料、调拨、盘点、库存操作以及新增的流水下钻执行 **9/9** 定向回归，全部通过。现有 43 个用例均有通过记录；上述结果来自两次执行，不表示最终版本重新全量运行了 43 项。库存流水新增回归在两种桌面尺寸验证查询错误保留、CSV、原单下钻与焦点归还。

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e
npm --prefix apps/warehouse-management/frontend run test:e2e -- tests/browser/inventory-trace.spec.js tests/browser/latest-quality-returns.spec.js tests/browser/operations.spec.js tests/browser/latest-outbound.spec.js
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 mj_warehouse_management_backend /entrypoint.sh python manage.py test warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 mj_warehouse_management_backend /entrypoint.sh python manage.py makemigrations --check --dry-run
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 mj_warehouse_management_backend /entrypoint.sh python manage.py audit_warehouse_companies
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

浏览器通过本地 Gateway、真实会话和 Chromium 串行执行，不使用强制点击。六页在 1440×960、1024×768 下检查。报告在 `.runtime/browser-report/index.html`，失败上下文在 `.runtime/browser-results/`。六页截图在 `.runtime/screenshots/{overview,inbound,outbound,inventory,operations,settings}-{1440,1024}.png`；流程截图在 `.runtime/browser/latest-{receiving,sales,production}.png`。

本轮只持久化并办理仓储内部来源快照与下推，不连接上游自动同步。打印验证覆盖独立打印视图与登记，不覆盖实体打印机。未部署生产。构建仍提示主包与本地 XLSX 包超过 500kB，不影响构建通过。

## 提交前复验（2026-10-20）

- 独立 PostgreSQL 测试 **180/180** 通过，无跳过；临时测试库由测试运行器自动删除。未在开发库执行迁移、恢复或历史对账，上一节的迁移备份与历史差异仍为 2026-10-19 的证据。
- Node 单元测试 **59/59**、前端构建、Django 系统检查、迁移漂移检查和 54 张业务表的 DBML 校验通过。
- `appctl.py check --skip-secrets` 检查 20 个 App 通过，未校验 Secret；仓储全部 165 个待提交路径通过临时索引的空白检查，包含新增文件。
- 全平台遮罩静态扫描仍命中任务管理既有的 `apps/task-management/frontend/src/components/MindMapNode.vue:1332`，仓储范围未报告问题；本次未修改任务管理。

浏览器完整串行执行 **43 项，40 项通过、3 项失败**，耗时 18.8 分钟。生产领料失败在保存后等待按钮恢复，另两项是双尺寸导航及生产收货与委外耗用组合用例触及 60 秒整例时限。生产领料独立复跑通过，追踪显示保存、备货及实领请求均成功，操作后的分页刷新约需 7 秒；收货组合用例仅放宽整例时限后通过，实际耗时约 70 秒。

随后仅调整测试：按两种桌面尺寸拆分导航，按生产和委外来源拆分收货流程，将生产备货保存后的按钮等待从默认 10 秒调整为 20 秒，保留库存、业务状态、汇总只读及布局断言。拆分后的 **5 项定向回归全部通过**，耗时 3.1 分钟：

```bash
npm --prefix apps/warehouse-management/frontend run test:e2e -- tests/browser/latest-prototype.spec.js tests/browser/latest-outbound.spec.js tests/browser/movements.spec.js --grep 'six-page source navigation|production preparation|registration waits for putaway' --reporter=line
```

拆分后共有 45 项浏览器测试，未重新完整运行全部 45 项；上述完整执行与定向复验分别记录，不合并描述为一次全量通过。完整执行报告保留在 `.runtime/browser-report/index.html`，本次定向结果见终端输出及 `/tmp/git-organize-20261020-IfWfJh/final-browser/`，不提交运行时产物。

根目录原型 HTML 按用户要求保留给独立原型仓库，本次不纳入提交。只创建本地中文提交，未推送或部署。
