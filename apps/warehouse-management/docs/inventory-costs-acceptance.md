# 库存成本必填与零成本确认验收

验收日期：2026-11-02。范围为仓储 App 的真实 API、PostgreSQL 和 Gateway 浏览器操作；不包含生产部署或历史成本更正。

## 生效规则与入口

| 入口 | 成本来源与填写要求 | 零成本确认时点 | 库存影响 |
| --- | --- | --- | --- |
| 采购收货，单笔及批量 | 来源明确单价可预填；缺失时必须补填本次库存单位成本 | 登记及最终合格品入库分别确认 | 登记、质检和分配位置不增库；确认入库才增库 |
| 生产完工、委外入库，单笔及批量 | 展示来源；没有实际成本时留空必填，不套用计划价格或历史其他批次成本 | 登记及最终入库分别确认 | 登记为待上架；完成入库才增库 |
| 其他入库，单笔、批量及总览快捷入口 | 每条选中明细必须填写；新明细默认空白 | 保存登记及最终入库分别确认 | 草稿不增库；完成入库才增库 |
| 生产退料，单笔及批量 | 只读继承真实原出库批次成本 | 登记及最终入库分别确认 | 不借退料重估批次 |
| 调拨接收，单笔及批量 | 只读继承来源批次成本；保留既有跨公司调拨规则 | 实际接收增库时确认 | 发出扣来源，接收加目标；其他阶段不改数量 |
| 库存调整 | 只读继承当前批次成本 | 仅正向零成本调整确认 | 负向调整、锁定、解锁不触发零成本确认 |
| 盘点确认 | 只读继承被盘点库存批次成本 | 仅本次盘盈的零成本行确认 | 盘亏不触发零成本确认 |
| 期初 CSV / XLSX 导入及手工预览 | 正库存行必须有成本列和非空值；数量为 0 的行可不填成本 | 预览标记零成本；最终正向导入确认 | 缺失成本为行级错误；整批确认原子记账 |

所有可录入成本均非负、最多四位小数。`0`、`0.0000` 是明确零值；空白、缺失和 `null` 不是零值。最小正值 `0.0001` 不触发零成本确认。来源单价、计划单价、辅助数量与实际库存成本保持独立。

## 确认与接口约束

- 每次提交最多一个确认框，与原有操作确认合并；集中展示公司、单据、物料、批次、数量及金额为零的说明，按钮为“确认按零成本办理”。
- 取消不发业务写请求，保留输入。确认绑定当前公司、明细、数量、成本及版本；内容变化后需重新确认。不存在全局“始终允许零成本”选项。
- `zeroCostConfirmed` 仅接受 JSON 布尔值；字符串、数字、`null` 均拒绝。空成本返回 `COST_REQUIRED`；未确认零成本返回 `ZERO_COST_CONFIRMATION_REQUIRED`，附带 `details.lines`。
- 服务端根据真实来源、原单和批次重新计算，公共记账服务再次检查正向零成本变动。客户端不能通过提供另一成本值改变继承成本。
- 成本及确认结果进入新命令幂等内容。网络结果不明时原样重试原请求和令牌；已成功登记不重复创建，已成功入库不重复生成流水。任一行失败整批回滚。
- 新零成本增库流水的 `zeroCostConfirmed` 为 `true`；正成本、出库及仅锁定变动均为 `false`。登记确认记入既有处理事件，操作者及时间沿用现有审计字段。

实现入口：[服务端成本校验](../backend/warehouse_management_api/application/inventory_costs.py)、[公共记账服务](../backend/warehouse_management_api/inventory/posting.py)、[前端成本与确认](../frontend/src/data/inventoryCosts.js)、[成本控件](../frontend/src/components/common/WarehouseUnitCost.vue)、[单据字段目录](document-fields.md#库存单位成本与零成本确认)。

## 增量迁移与历史核对

本地迁移前备份：`.runtime/backups/before-cost-confirmation-20261102.dump`。备份及审计数据库只保留在本地，不进入交付包。

| 迁移 | 作用 |
| --- | --- |
| `warehouse_inventory.0006_ledger_zero_cost_confirmation` | 流水增加 `zero_cost_confirmed`，默认 `false`，不回填历史确认 |
| `warehouse_source_documents.0014_preserve_missing_source_price` | 采购及委外来源单价允许缺失，区分未来导入的 `null` 与明确零值，不修改已有价格 |

已将迁移前备份恢复到独立审计库 `warehouse_cost_migration_audit_20261102`，在浏览器验收写入前逐条比对既有记录原字段的 ID 和摘要：`historicalMismatchedTables=[]`，`balanceLedgerDifferences=0`。原始证据为 `.runtime/backups/cost-audit-historical-20261102.json`。

只读核对脚本：[audit_inventory_costs.py](../scripts/audit_inventory_costs.py)。它排除本次新增布尔字段，比对原字段，不重估、不修复、不重新记账。浏览器验收只追加明确标记的验收记录，并按测试约定操作 `AC-` 验收库存；这些业务写入后的余额变化不能误判为迁移改写。

杭州宝诺智能科技有限公司既有 89 件库存保留原批次成本 0，因此对应金额仍为 0。本轮没有改写这批库存或补造历史确认。历史未完成的零成本单据继续增库时执行新确认；已成功历史命令重放不补确认。

## 自动化验证

| 检查 | 结果与证据 |
| --- | --- |
| 独立 PostgreSQL 全部后端测试 | 430 项通过；`/tmp/warehouse-cost-backend-final.log` |
| 统计查询调整后专项复验 | 12 项通过；`/tmp/warehouse-cost-statistics-final.log` |
| 成本与继承成本最终复验 | 独立 PostgreSQL 16 项通过；`/tmp/warehouse-cost-targeted-final.log` |
| 前端测试 | 343 项通过；`/tmp/warehouse-cost-frontend-handoff.log`；包含手工期初库存原预览重试及公司变化中止测试 |
| 前端生产构建 | 通过；`/tmp/warehouse-cost-build-handoff.log`；保留既有约 500 kB 的 XLSX 分块提示 |
| 迁移检查 | `makemigrations --check --dry-run` 无待生成迁移 |
| DBML | 62 张仓储业务表的字段、公司归属及唯一约束检查通过 |
| 平台检查 | `appctl.py check --skip-secrets` 通过，21 个 manifest；本项跳过 Secret 文件检查 |
| 仓储差异空白检查 | `git diff --check -- apps/warehouse-management` 通过 |
| 历史与库存一致性 | 迁移前后历史原字段一致；验收写入结束后再次只读核对，余额与流水汇总差异为 0；`.runtime/backups/cost-audit-handoff-20261102.log` |

新增后端覆盖见 [成本必填与确认测试](../backend/warehouse_management_api/tests/test_inventory_cost_confirmation.py)、[继承成本测试](../backend/warehouse_management_api/tests/test_inherited_inventory_costs.py)，前端覆盖见 [成本工具测试](../frontend/tests/inventory-costs.test.js)。包括缺失、`null`、空白、负值、非法值、超四位精度、明确零、最小正值、来源价格不被修改、批量混合成本及原子回滚、独立登记/记账确认、期初行级错误、退料、同/跨公司调拨、盘盈/盘亏、调整、锁定与严格布尔值。

本地复验命令：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_cost_rules \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput --keepdb
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
node apps/warehouse-management/scripts/run_browser_regression.mjs
```

## 浏览器证据

新增 [inventory-costs.spec.js](../frontend/tests/browser/inventory-costs.spec.js) 经真实 Gateway/API，在 `1440×960`、`1024×768` 检查成本必填、超精度禁用、零成本登记、取消保留输入、修改后重新确认、登记结果不明的原请求重试、登记不增库、最终入库独立确认、流水确认标记、刷新持久化及无整页横向溢出。不使用强制点击。

环境恢复后的定向回归中，成本专项 2 项、弹窗布局 2 项、期初 CSV/XLS/XLSX 和设置 5 项、其他出入库及调拨批量操作 4 项通过。另 2 项旧批量质检用例尝试点击未填写不合格原因、未逐单核对时的禁用按钮；已改为验证按钮禁用及没有写入，保留实际业务限制。修正后的 1024 尺寸用例在后续整轮中通过，1440 尺寸在收货请求等待阶段超时，尚待复验。

当前成本确认截图：[1440×960](evidence/inventory-costs/zero-confirm-1440.png)、[1024×768](evidence/inventory-costs/zero-confirm-1024.png)。上述定向报告：`.runtime/browser-full-2026-11-02T09-31-00-069Z/report/index.html`。

完整 356 项回归未通过验收。在北京时间 2026-11-02 17:37 至 17:49 的执行中，12 项通过、10 项失败、1 项中断、333 项未执行，退出码 130。报告为 `.runtime/browser-full-2026-11-02T09-37-49-197Z/report/index.html`，原始状态及日志为同名 `.json`、`.log`。这一轮的前端快照哈希为 `532c0702b6037ed479a5df6a7a606dca66de57e4b11abe029c84c00597d6ff18`；运行期间工作树继续有其他修改，报告只证明该快照的实际执行结果。

已确认的环境阻塞：Auth PostgreSQL 报 `FATAL: sorry, too many clients already`，导致 `/api/auth/session/validate`、`/api/internal/auth/introspect` 返回 500，开发登录和仓储页面初始化受影响；只读检查时有 98 个空闲连接。另有仓储容器重启和 502。为避免继续在不可用身份服务上生成无效结果，停止了这一轮；没有修改 Auth、重启共享服务或清理连接及业务数据。

以下失败不能统一归为环境问题：1440 尺寸采购批量收货和其他入库提交等待响应超时，Gateway 记录客户端取消为 499，页面仍显示办理中；公司切换用例在今日入库分页中未找到目标记录。这些用例需在 Auth 恢复且服务稳定后定向复验；随后仍需重新完成一次整轮回归。前述定向通过不能替代整轮验收，未执行的 333 项保持未验证。

实体打印机、纸张输出及生产部署未验证；浏览器打印回归不代表实体打印验收。
