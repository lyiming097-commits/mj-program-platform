# 全类型批量入库验收

本轮覆盖用户批准的五类批量入库。修改限于仓储 App，继续使用真实 Gateway、Auth、API 和 PostgreSQL。全部公司只读，每批限同一公司、同一种类型；各阶段独立提交，无批量任务表或迁移，无批量出库扩展。

## 入口、条件与结果

| 入口 | 启用条件 | 实际结果与测试 |
| --- | --- | --- |
| 采购来源 → 批量收货 | 有效、批准、未关闭且有可收额度 | 逐单逐物料填写六位小数数量、批次、仓库、库位；按来源和位置分单，生成待质检，不增加库存。`all-inbound-batches.spec.js`、`test_batch_operations.py` |
| 生产来源 → 批量完工登记 | 有效下达、未结案且有剩余额度 | 多任务多位置生成待上架记录；登记占用计划额度，不提前入库。`all-inbound-batches.spec.js`、`test_all_inbound_batches.py` |
| 委外来源 → 批量收货 | 有效、批准、未关闭且有剩余额度 | 真实委外来源登记为待上架；逐行位置不被表头覆盖。测试同上 |
| 全部／其他入库 → 选择退料 → 批量登记退料 | 已实际出库的生产领料行，含待上架占用后仍有可退数量 | 使用真实原出库行 ID，保留原批次；按原领料单和位置分单。候选仅当前页，分页需处理草稿保护。测试同上 |
| 全部／其他入库 → 选择其他 → 批量创建其他入库 | 具体启用公司、有效物料及位置 | 添加独立单据组，每组多明细，创建草稿；后续到货核验、分配、确认。测试同上 |
| 实际记录 → 到货核验 | 同类型未记账且服务端允许核验 | 逐单核实实收和批次；不增加库存。前后端新批量测试 |
| 采购实际记录 → 质检 | 新流程待检、未记账且没有退货依据 | 实收只读，逐项合格／不合格与原因，逐单确认；不合格不进入上架数量。新浏览器测试、旧批量质检测试 |
| 实际记录 → 上架分配 | 已完成该类型所需核验／质检，有正数可入库量 | 逐单人员、逐行有效库位，保存上架签名；仍不增加库存。新批量测试 |
| 实际记录 → 确认入库 | 当前记录、来源和上架签名有效 | 重校公司、版本、来源、位置及数量；仅此步骤增加库存和流水。多单写入同余额准确累计；重复提交不重复记账。新批量测试与 PostgreSQL 并发测试 |

选择受当前页限制。切换公司、类型、阶段、查询和分页清空选择，刷新剔除失效项。来源失效、未批准、未下达、关闭、额度不足、位置不完整和阶段不符均保留具体原因，禁选不会被批量入口绕过。

退料候选提供原领料物料代码查询；点击查询后才应用，查询、重置和翻页经过草稿保护并清空本批选择，不依赖原领料出现在第一页。采购退货关联流程按原物料、批次和仓库读取真实可用余额，不再因详情尚未加载库存缓存而误判为无库存；候选加载失败保留表单并提供重试。

## 事务与重试

- 请求上限为 200 个输入单据组、合计 2000 行；目标分单超过 200 张也整批拒绝。前端预检和服务端最终校验均保留。
- 复用 `application/batch_inbound/` 的请求校验、来源登记和阶段执行；单据、来源与库存仍由已有领域服务处理。任一项失败回滚单据、批次、占用、分配、事件及流水。
- 批次及单项各有 UUID，内容签名记录在既有事件字段。重放先查成功命令，再判断版本／状态；同键变更成员、公司、阶段或内容会冲突。来源登记保留原登记令牌用于分单重放。
- 网络结果不明时锁定草稿和已提交快照，并阻止关闭、公司切换及路由离开，重试使用相同内容、版本和所有令牌。业务明确失败后可编辑并生成新令牌。成功但刷新失败保持成功结果，只读重新加载不重发写入。
- 数量与成本输入保持字符串；业务数量以整数缩放到六位小数校验和汇总，不让 Vue 的数字输入自动转换破坏精度。浏览器用 `9007199254.000001` 输入、失焦和重渲染验证保真，再改回微量验收数量提交，不向开发库写入巨大虚假库存。
- 采购、来源登记、核验、分配及确认分别提交。批量结果按单位展示登记量和可入库／已记账量，可打开真实子详情，再返回原批量结果；未保存、busy、Escape 和焦点保护沿用现有交互。

## 验证方式

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_all_inbound_batch \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
node apps/warehouse-management/scripts/run_browser_regression.mjs
```

浏览器套件串行通过 Gateway，在 1440×960、1024×768 使用真实点击；源码快照避免热更新干扰，各轮日志、HTML 报告和失败证据独立保留。完整回归状态必须为 `passed` 才计为通过，定向通过不替代整轮。

本轮新后端用例位于 `test_all_inbound_batches.py`、`test_batch_inbound_limits.py`；覆盖五类登记、多位置分单、源版本、批次与额度、共享余额、阶段版本冲突、目标数量上限、整批回滚、重放及本地验收预览不写入。并发用例验证同批确认重试仅记一次及不同批次竞争同一来源额度仅成功一批。`test_single_and_batch_putaway_share_lock_order_and_replay` 还在独立 PostgreSQL 复现并修正单笔／批量锁顺序死锁：所有批次和单项命令先按固定顺序加锁，再锁公司、来源或单据，单笔与批量重放只登记一次上架事件。前端业务用例位于 `all-inbound-batches.test.js`，与既有 `batch-operations.test.js` 配合覆盖精确数量、逐行位置、类型与阶段、确认、禁用、尺寸限制及冻结重试。

## 执行结果

验收日期：2026-10-26。

- 本轮完整 PostgreSQL 回归 **316/316 通过**（独立 `test_warehouse_all_inbound_batch`，125.967 秒）；包含权限行锁与新增单笔／批量并发用例，无跳过。
- 最后一次独立 PostgreSQL 定向复验 **24/24 通过**（`test_all_inbound_batches`、`test_batch_inbound_limits`、`test_batch_operations`，13.869 秒），数据库为 `test_warehouse_inbound_delivery_20261026`，完成后按 Django 测试流程销毁，与开发数据隔离。浏览器写入结束后的开发库关系及余额审计仍为 **0 / 0**。
- 最后一次前端检查 **235/235 通过**，生产构建通过。构建仍报告既有 SheetJS 大分块提示，不影响构建结果。
- 批量闭环及关联流程的定向浏览器回归 **16/16 通过**（4.1 分钟）：`all-inbound-batches.spec.js`、`batch-operations.spec.js`、`latest-quality-returns.spec.js`、`receiving-alignment.spec.js`。真实 Gateway/API、1440×960 与 1024×768 均已执行；报告为 `../.runtime/browser-full-2026-10-26T04-19-37-804Z/report/index.html`，状态文件为同名 `.json`，`state: passed`。
- 最终输入框与选择器样式的五类专项复验 **4/4 通过**（1.9 分钟）；报告为 `../.runtime/browser-full-2026-10-26T04-24-03-987Z/report/index.html`，源码快照与结束时前端指纹一致。该轮截图已选存到下方证据目录，数量与批次输入没有被表格挤成窄框，横向滚动保留在明细内部。
- 迁移差异检查无变更；DBML 的 55 张仓储表、具体字段和公司约束一致；开发库只读审计的 `relationshipErrors`、`balanceErrors` 均为 **0**。
- 平台检查通过 21 个 manifest；仓储范围 `git diff --check` 通过。
- 首轮完整浏览器回归 **237 通过、38 失败，共 275 项**（32.1 分钟），状态为 `failed`。五类新批量闭环的两个尺寸用例均通过，但不能将此作为整轮通过。该轮使用启动时的源码快照，报告保存在 `../.runtime/browser-full-2026-10-26T03-31-20-383Z/report/index.html`，原始日志为同名 `.log`。
- 复验排除了环境和断言干扰：12:10:09 后端因 `operations/urls.py` 变更自动重载，Gateway 两个请求被连接重置并返回 502；另有测试把其他并行验收数据新增误算作本单库存变化，以及来源记录页签带数量后定位不匹配。库存断言现限定本单批次，页签定位兼容真实记录数量；修正后的上述流程已包含在 16 项通过用例中，不使用强制点击。

完整浏览器回归尚未取得整轮通过。首轮另有总览布局与待办、库存表头及分页计数、加载与焦点、设置及导出等失败；部分涉及同工作区的其他改动，不能据本轮批量流程定向通过宣布全部已修复。完整失败清单和截图保留在上述报告中。工作区存在其他浏览器写入时应先等其完成，再串行执行复验，避免热重载和共享开发库写入干扰。

最后一次检查还修正了禁用原因静态审计的误报：提示组件的字面量 `reason="文案"` 与动态 `:reason` 均为合法接口。审计现同时识别两种写法，仍拒绝缺失或空白字面量原因；没有修改并行开发的出库业务实现。

## 留存截图

以下截图来自最终 4 项通过的源码快照，只含明确标记的本地验收数据。完整日志和 HTML 报告位于本机 `.runtime/`，不作为源码交付打包；选存图片位于仓储文档目录，可随本轮修改交付。

| 场景 | 尺寸 | 证据 |
| --- | --- | --- |
| 采购逐单确认及逐行位置 | 1440×960 | [批量采购登记](evidence/all-inbound-batches/all-inbound-purchase-registration-1440.png) |
| 生产多任务、多位置登记 | 1440×960 | [批量生产登记](evidence/all-inbound-batches/all-inbound-production-registration-1440.png) |
| 委外来源登记 | 1440×960 | [批量委外登记](evidence/all-inbound-batches/all-inbound-outsourced-registration-1440.png) |
| 原领料查询与退料登记 | 1440×960 | [批量退料登记](evidence/all-inbound-batches/all-inbound-return-registration-1440.png) |
| 人工独立单据组 | 1440×960 / 1024×768 | [宽屏](evidence/all-inbound-batches/all-inbound-other-registration-1440.png) / [紧凑桌面](evidence/all-inbound-batches/all-inbound-other-registration-1024.png) |
| 生产确认入库结果及按单位数量 | 1024×768 | [批量生产记账结果](evidence/all-inbound-batches/all-inbound-production-post-1024.png) |
| 退料确认入库结果及原单关联 | 1440×960 | [批量退料记账结果](evidence/all-inbound-batches/all-inbound-return-post-1440.png) |

本轮浏览器仅操作显式初始化的 `AC-BATCH-<UUID>` 来源、库存和带验收标记的单据。历史业务数据不清理，不创建或修改 Auth 用户。实体扫描枪、打印机与纸张输出不属于本次批量流程验收。
