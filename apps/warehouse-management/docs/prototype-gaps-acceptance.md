# 原型剩余缺口验收（2026-10-20）

> 历史阶段记录，包含收货对齐后的 58 项完整浏览器结果。当前版本请查看[打印完善与工程收尾验收](printing-engineering-acceptance.md)，原始验证记录继续保留。

本记录的验收基准是旧版 `迈杰仓库出入库管理系统.html` 的最终生效逻辑，历史原型保存在原型子仓库提交 `cc3c327` 中。当前开发基准已改为 [迈杰仓库出入库管理系统(姚总)-融合版.html](../../../prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html)，旧版文件已删除；下列结果记录旧版验收，不代表已对融合版重新验收。真实 Auth、PostgreSQL、六页导航、全部公司业务只读以及 7px 间距、圆角、焦点规范继续保留。

## 实现与验证清单

| 原型入口 | 启用条件 | 实现结果 | 自动化证据 |
| --- | --- | --- | --- |
| 调拨实际出库记录 | 已确认发出 | 同类型真实 ID 投影；待发出前不出现，运输、到达、接收后始终同一条；兼容旧关联出库并去重 | `movement-gaps.test.js`、`prototype-gaps.spec.js` |
| 采购退货查询与导出 | 已加载真实记录 | 单号/来源、供应商、物料、类型、状态、日期全部参与筛选；草稿查询、倒置日期错误、重置；分组逐物料及可读 CSV | `movement-gaps.test.js`、`latest-quality-returns.spec.js` |
| 采购退货关联详情 | 原单可查 | 采购、收货及关联出库均可打开；子详情关闭恢复退货上下文 | `PurchaseReturnRecords.vue`、浏览器回归 |
| 单位与小数合计 | 单据有明细 | 以整数缩放保存六位小数计算，按单位分别累计；登记/需求与实际记账区分，空单位标注 | `movement-gaps.test.js`、`dashboard-printing.test.js` |
| 来源与实际表格 | 具体公司字段或汇总默认字段 | 共用列定义、跨行单据信息、物料分列、兼容组合字段；保留公司字段显隐、自定义与顺序 | `dashboard-printing.test.js`、`warehouse-trace.test.js` |
| 单据组排序 | 列表已加载 | 字段、方向、默认恢复和表头排序；自然单号、阶段、空值末尾，列表与 CSV 同序 | `movement-gaps.test.js`、`pages.spec.js` |
| 采购来源办理 | 有效来源及剩余量、具体公司 | 订单详情、登记/继续收货、入库记录、退货记录；直接使用已选来源，复用原业务校验 | `entries.spec.js`、`latest-receiving.spec.js` |
| 出库来源办理 | 有效来源、具体公司 | 销售、生产领料、调拨、其他出库分别使用领域办理；未保存页签/关闭保护，关联详情返回草稿和焦点 | `entries.spec.js`、`latest-outbound.spec.js` |
| 采购处理进度 | 真实收货/质检/退货依据 | 分别展示合格入库、下推采购、实际退回、仓库已处理；部分下推与分批退回按真实行汇总；旧流程不伪造过程 | `test_receiving_workflow.py` |
| 五类单据打印 | 具体公司、有效会话、当前版本 | 独立预览、显式发起、可重试登记、持久化次数与处理事件；没有真实值的审批或签字保持空缺 | `test_document_printing.py`、`dashboard-printing.test.js`、`latest-receiving.spec.js`、`latest-outbound.spec.js`、`latest-quality-returns.spec.js`、`prototype-gaps.spec.js` |
| 总览看板编辑 | 当前公司管理员 | 新增、编辑、启停、排序、删除；总览实际使用配置，内置指标取服务端统计，集合版本与公司隔离 | `test_configuration.py`、`dashboard-printing.test.js`、`prototype-gaps.spec.js` |

## 生产入库与来源资格收尾

| 原型入口 | 启用条件 | 实现结果 | 自动化证据 |
| --- | --- | --- | --- |
| 生产入库逐行位置 | 当前公司有效物料、仓库及库位，数量为正且不超过剩余量 | 按物料默认仓库初始化，失效时回退当前公司有效仓库；无有效库位保留空值并说明原因；表头批量赋值后逐行独立修改，只提交勾选行的真实位置 ID | `receiving-alignment.test.js`、`test_production_receipt.py`、`receiving-alignment.spec.js` |
| 来源办理资格 | 采购/委外有效、已审批且未关闭；生产有效下达且未结案；均有剩余额度 | 共用 `canWork`、`disabledReason`；来源列表、抽屉、采购/委外/生产表单及批量选择保持一致；受限来源仍可查看历史，全部公司只读 | `receiving-alignment.test.js`、`receiving-alignment.spec.js` |
| 生产入库进度 | 服务端已入库、待办理及剩余数量 | 六位小数精确比较；全部实际入库才显示已完成，有待上架则显示待完成入库；无待上架的部分记账显示部分入库；剩余为零不能代替实际完成 | `receiving-alignment.test.js`、`warehouse-runtime-actions.test.js`、`receiving-alignment.spec.js` |
| 多位置分单及关联办理 | 所选行全部有效 | 登记只占用额度，按位置原子分单；任一行无效不产生单据、批次或事件；关联单据逐单上架后记账，重试不重复登记或增加库存 | `test_production_receipt.py`、`receiving-alignment.spec.js` |
| 成功登记后刷新失败 | 写入成功、仓库列表读取失败 | 保留表单、逐行位置及原幂等键，明确提示重新加载；不打开尚未加载的详情，重试返回相同入库单 | `warehouse-runtime-actions.test.js`、`receiving-alignment.spec.js` |
| 长单号与宽表抽屉 | 1440×960、1024×768 | 正文网格限制列宽，物料及进度表各自横向滚动，不撑宽正文；关联详情关闭后返回原来源记录页签 | `receiving-alignment.spec.js` |

本轮没有新增业务端点、模型字段或迁移。`productionReceiving.js` 管理逐行初始化与提交校验，`receivingEligibility.js` 管理来源资格，`receivingProgress.js` 适配服务端进度；页面不修改库存或来源数组。生产数量保留十进制文本，不通过浮点数判断完成状态。

新增验收来源通过 `seed_warehouse_workflow_case --company mj --case-id UUID --receiving-alignment` 默认预览，显式 `--apply` 才追加；重复运行不覆盖已有办理结果。详见 README。`test_acceptance.py` 验证预览、重复初始化及不提前写入库存。

交付应包含工作树中的新增文件：上述三个领域工具、`acceptance/receiving_case.py`、对应 Node/浏览器测试，以及既有分组表格、来源办理内容、采购进度、看板、精确数量工具、打印动作、后端打印/读取投影和 `operations.0010` 迁移等依赖。不能只打包已跟踪文件的差异；本轮不自动提交或打包。

## 数据与迁移

- 迁移前已执行关系/余额审计：`relationshipErrors=0`、`balanceErrors=0`。
- 升级前备份：`.runtime/backups/prototype-gaps-before-20261020.dump`，已验证 `pg_restore --list` 可读取。
- 备份恢复到独立审计库 `warehouse_prototype_audit_gaps_20261020`；应用 `warehouse_operations.0010` 后、浏览器业务写入前，运行 `compare_warehouse_history`，54 张业务表历史字段比较结果 `historyDifferences=0`。未覆盖用户数据或配置，未重置迁移。
- 测试写入只使用 `warehouse-acceptance` 标识的记录、来源及公司；单元测试在独立 PostgreSQL 测试库运行。
- 最终业务回归后再次执行 `audit_warehouse_companies`：`relationshipErrors=0`、`balanceErrors=0`。看板增删改及排序专项使用独立验收公司，新增的验收数据保留在本地开发库。

## 检查记录

- 独立 PostgreSQL 后端：192 项通过，无跳过，包括生产多位置登记与上架、整批回滚、来源条件、验收初始化，以及五资源打印、同键重试、跨单据冲突、并发、业务版本/库存不变、历史打印基数、配置权限/隔离及列表查询回归。
- Node：79 项通过。DBML 54 表全字段及公司约束检查通过，`makemigrations --check --dry-run` 无差异，`migrate --check` 确认没有待应用迁移。
- `appctl.py check --skip-secrets`：20 个 App 通过；未检查 Secret 内容。
- 前端构建通过；Vite 提示主包及 XLSX 包大于 500KB，以及来源/退货抽屉的动态导入与静态导入同时存在，不影响构建结果。
- 浏览器最终完整运行：`npm --prefix apps/warehouse-management/frontend run test:e2e -- --max-failures=1`，58 项全部通过，耗时 27.2 分钟，单工作进程、无重试、无强制点击。包含六页两种尺寸、来源办理、真实库存记账、刷新持久化、未保存保护、全部公司只读、权限、打印、CSV/XLS/XLSX 导入及失败保留草稿；本次结果来自同一整轮，不拼接定向复验结果。
- 本轮新增的逐行位置、来源资格共 4 项浏览器测试在两种尺寸下全部通过；其中包含成功写入后刷新失败的故障注入、保留表单及同键重试验证。先前运行发现的刷新等待及复合测试累计超时已修复，最终完整报告覆盖这些用例。
- 新增缺口专项 6 项在 1440×960、1024×768 下均通过，包括抽屉记录表头升降序、调拨发出/接收去重、关联详情返回、真实 CSV、预览不计数、显式打印计数、阻止窗口不计数及独立公司看板维护。
- 仓储范围 `git diff --check` 通过。源码和依赖修改均限制在仓储 App，未修改原型、共享组件、其他 App 或部署配置。

## 刷新等待修复

实际办理回归发现，成功后的列表刷新会逐单读取处理记录、打印次数、上架与采购退货汇总。真实开发库选取相同 20 张入库单，修复前序列化执行 196 次查询、约 0.381 秒；批量预取并共用已加载事实后执行 9 次查询、约 0.067 秒。此测量仅说明本机样本，不是生产性能承诺。

`test_workflow_read_models.py` 在隔离 PostgreSQL 库构造多单多行及超过 100 条打印事件，验证列表与详情内容、顺序一致，打印次数不受事件展示上限影响，查询次数不会按单据数增长。修改仅涉及读取投影，不改变记账、业务版本或公司授权。

本轮整轮回归发现，业务表单与父页面各自刷新公司快照时串行等待，创建响应已经返回但详情仍可能超过单次断言等待时间。本机一张其他出库验收单创建耗时约 138ms，两次刷新后约 9 秒才显示详情；现改为并行刷新独立工作区，同次操作、同公司的资源读取共用请求，所有刷新结束后才解除忙碌状态。请求只在当前操作内复用，不跨公司或后续刷新保存。Node 定向测试覆盖公司隔离、后续刷新重新请求、任一刷新失败时仍等待另一刷新，最终明确返回“业务成功但刷新失败”，不重做记账。浏览器故障注入验证刷新失败时保留生产入库表单及逐行位置，重试沿用原幂等键和内容、返回相同单据，不提前打开未加载的详情。CSV、XLS、XLSX 导入拆成独立测试，每种格式保留预览不写库、确认写入及刷新持久化断言，单次操作和断言仍为 10 秒。

浏览器通过本地 Gateway `http://127.0.0.1:18081`，真实会话及 Chromium 串行执行，不使用强制点击。两种尺寸为 1440×960、1024×768。最终 58 项完整通过报告位于 [browser-report](../.runtime/browser-report/index.html)。布局用例按尺寸拆分，并为每个页面增加独立测试步骤；各格式导入独立测试，单次操作及断言仍为 10 秒。此前定向复验仅作排查辅助，最终结论以本次完整报告为准。

| 截图 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 调拨实际记录与表格 | [查看](../.runtime/browser/gaps-transfer-table-1440.png) | [查看](../.runtime/browser/gaps-transfer-table-1024.png) |
| 调拨详情与打印次数 | [查看](../.runtime/browser/gaps-transfer-drawer-1440.png) | [查看](../.runtime/browser/gaps-transfer-drawer-1024.png) |
| 调拨打印预览（独立窗口） | [查看](../.runtime/browser/gaps-transfer-print-1440.png) | [查看](../.runtime/browser/gaps-transfer-print-1024.png) |
| 退货组合查询与表格 | [查看](../.runtime/browser/gaps-return-table-1440.png) | [查看](../.runtime/browser/gaps-return-table-1024.png) |
| 看板编辑 | [查看](../.runtime/browser/gaps-dashboard-1440.png) | [查看](../.runtime/browser/gaps-dashboard-1024.png) |
| 生产入库逐行位置 | [查看](../.runtime/browser/receiving-destinations-1440.png) | [查看](../.runtime/browser/receiving-destinations-1024.png) |
| 待上架进度与抽屉宽表 | [查看](../.runtime/browser/receiving-pending-1440.png) | [查看](../.runtime/browser/receiving-pending-1024.png) |
| 全部上架后刷新完成 | [查看](../.runtime/browser/receiving-alignment-1440.png) | [查看](../.runtime/browser/receiving-alignment-1024.png) |
| 来源资格限制 | [查看](../.runtime/browser/receiving-eligibility-1440.png) | [查看](../.runtime/browser/receiving-eligibility-1024.png) |

生产入库刷新失败保留草稿及重试的故障注入截图：[查看](../.runtime/browser/receiving-refresh-failure.png)。该测试主动返回一次仓库列表 503，不代表实际服务故障。

六页完整截图另存于 `.runtime/screenshots/{overview,inbound,outbound,inventory,operations,settings}-{1440,1024}.png`。这些运行证据及数据库备份位于忽略目录，不属于应用源码或部署产物。

实体打印机、纸张输出和用户在系统打印对话框的最终选择不在自动验收范围；系统打印取消仍按“发起”计数。未执行生产部署。
