# 跨公司调拨（2026-10-28）

2026-11-02 全局物料升级后，跨公司两侧沿用同一物料 ID，用户无需选择目标公司物料副本。下文业务规则及接口已同步；10 月 28 日的历史验收记录和截图保留当时事实。本次迁移及验证见 [全局物料档案](global-materials.md)。

## 业务约定

支持同公司跨仓库及跨公司跨仓库。沿用六阶段、现有 App 权限、整单接收和全部公司业务只读，不产生公司间购销、结算、单位换算或新物料。

单据 `companyId` 始终为调出公司；调入公司从目标仓库推导。双方查看同一真实 ID，汇总仅显示一次。公司选择属于业务范围，不增加按公司授权。创建后两侧公司、仓库及明细映射不可修改。

| 操作 | 办理方 | 库存变化 |
| --- | --- | --- |
| 创建／删除待审核单 | 调出公司 | 无 |
| 待审核 → 待备货 | 调出公司 | 无 |
| 待备货 → 待发出 | 调出公司 | 无，不预占库存 |
| 待发出 → 运输中 | 调出公司 | 扣来源可用库存 |
| 运输中 → 待接收确认 | 调入公司 | 无 |
| 待接收确认 → 已完成 | 调入公司 | 整单增加目标库存 |
| 查看／扫码／导出 | 双方及全部公司 | 无 |
| 打印登记 | 双方具体公司 | 无；全部公司只允许预览 |

同公司沿用原物料和批次；跨公司也沿用同一全局物料 ID，不再选择目标物料副本。目标公司的仓库及库位候选单独请求、缓存并丢弃过期响应，不混入当前公司的位置集合。来源物料必须在用。

跨公司接收生成独立批次 `TRANSFER-{调拨ID}-{明细ID}`，保存于 `toLotId`，不与目标公司已有同号来源批次合并；原始收货日期、单位成本沿用来源批次。若独立批次号已被占用，返回 `TARGET_BATCH_CONFLICT`，整单回滚，禁止合并。每条来源扣减和目标增加流水关联同一调拨明细，公司由实际仓库及批次确定。

任一参与公司停用、目标物料停用、位置不适用均拒绝新办理。发出前重新检查来源状态、数量和锁定量。请求使用现有版本与幂等令牌，数量保持六位小数；失败没有部分写入。重复接收不重复建批次、余额或流水。其他业务的单公司一致性规则保持严格。

## 接口

路径仍为 `/api/warehouse-management/operations/transfers`。同公司旧创建请求可以省略目标公司；跨公司须明确提供 `toCompanyId`。所有明细从 `sourceBalanceId` 确定全局物料；兼容字段 `toMaterialId` 可省略，提供时必须等于来源物料 ID：

```json
{
  "companyId": "1",
  "toCompanyId": "2",
  "fromWarehouseId": "10",
  "toWarehouseId": "20",
  "key": "d83cd1a5-627a-4d55-82bb-79acf68839a6",
  "lines": [{
    "sourceBalanceId": "100",
    "toLocationId": "201",
    "quantity": "3.000001"
  }]
}
```

`approve`、`prepare`、`dispatch`、`arrive`、`receive` 继续接收具体 `companyId`、`version`、UUID `key`。动作中的公司是办理方：接收必须传调入公司，不能沿用响应的调出 `companyId`。错误侧返回 `TRANSFER_SIDE_MISMATCH`；缺失或 `all` 拒绝写入。

响应补充 `fromCompanyId/Code/Name`、`toCompanyId/Code/Name`、`crossCompany`；明细包含 `toMaterialId/Code/Name`、`toSpecification`、`toUnit`、`toLotId`、`toBatchNo` 及双方库位。`availableActions`、`disabledReason` 随当前公司范围返回，错误侧保留禁用按钮及切换公司说明。`record-print` 允许任一参与公司，不改变业务版本、状态、库存或流水。

批量沿用 `operations/outbound-batches/{stage}`。顶层为办理公司，创建行增加上述目标字段；仍限 200 单、2000 行，同公司／类型／阶段，允许多个对方公司。全部参与公司按稳定 ID 顺序加锁，任一单失败整批回滚。见 [批量契约](outbound-batches.md)。

## 查询、记账方向与展示

- 调拨列表、详情、来源、扫码在任一参与公司可见；无关公司查询详情返回 404。筛选候选来自当前范围的真实单据，可选择对方仓库、来源及目标物料，按 ID 定位。
- 发出后，出库实际记录仅属于调出方，同一记录接收后不会再创建；历史关联出库单去重。
- 跨公司接收后，调入方实际入库使用 `transfer-in:{ID}`，直接投影原调拨单，不生成额外入库业务单。同公司接收保留原内部调拨展示兼容口径。
- 待办在未发出阶段归调出方待出库，在运输及待接收阶段归调入方待入库；今日统计与趋势按相应方向统计，数量按单位累计。
- 明细 CSV、调拨详情和横向打印模板显示双方公司、位置、同一全局物料及目标批次。全部公司预览的打印按钮保持禁用并说明原因；预览不登记次数。
- 新建固定当前公司为调出方。更换调入公司须通过未保存确认，清空失效的目标仓库及库位，保留来源物料与数量；公司／身份切换和旧请求保护继续有效。

## 增量迁移与历史核对

`warehouse_operations.0019_cross_company_transfers` 先增加可空目标字段，检查历史来源／仓库／库位／批次关系，再回填旧行目标物料及批次为来源，最后将目标物料设为必填。不改历史 ID、状态、时间、数量、金额、事件或流水，不重新记账。关系异常立即中止。

本地执行前已备份开发库：`.runtime/backups/before-cross-company-transfers-20261028.dump`。恢复到独立审计库 `warehouse_prototype_audit_cross_company_20261028_01` 核对后应用迁移。迁移前后均通过 `audit_warehouse_companies`，余额与流水差异、关系异常为零。`compare_warehouse_history` 业务历史差异为零。

备份 SHA-256：`f4b41c5736552ce58641282e74b2677f870b31b6b4d5d5f57050c5ca12dad7df`。原始 [迁移前审计](evidence/cross-company-transfers/2026-10-28/migration-before.txt)、[迁移后审计](evidence/cross-company-transfers/2026-10-28/migration-after.txt) 和 [历史逐表核对](evidence/cross-company-transfers/2026-10-28/migration-history.txt) 已归档。

采购同步运行期间，连接 1 的 `checkpoint`、`last_success_at`、`updated_at` 发生正常变化，使用显式 `--ignore-connection-heartbeats` 单独报告；不忽略任何业务、库存或来源字段。审计时临时暂停的采购 worker 已恢复。该历史对比在追加浏览器验收数据之前完成，不能将后续已标识的业务测试写入当作迁移差异。

本地审计文件（忽略目录内，不含数据库密码）：

- `.runtime/backups/cross-company-before-audit-20261028.json`
- `.runtime/backups/cross-company-after-audit-20261028.json`
- `.runtime/backups/cross-company-history-20261028.json`

复核命令：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py audit_warehouse_companies
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py makemigrations --check --dry-run
```

应用迁移前审计旧结构时使用 `audit_warehouse_companies --applied-schema`，避免新代码查询尚未存在的字段；正式迁移后使用完整当前模型审计。

## 验收证据

跨公司专项使用显式标记的 `warehouse-acceptance:cross-transfer:*` 数据追加验证；兼容回归使用各套件已有的验收标记，不覆盖用户业务数据，不创建或修改 Auth 用户。浏览器通过 Gateway 和真实会话办理，未使用强制点击。

最终回归后已将验收会话写入的公司偏好恢复为备份中的原值；所有追加的验收业务记录继续保留。采购同步 worker 正常运行。

| 检查 | 结果与证据 |
| --- | --- |
| 前端全量测试 | [277／277 通过](evidence/cross-company-transfers/2026-10-28/frontend-tests.txt)，无跳过；包含目标候选隔离、过期身份、逐行 ID、办理侧、双向投影、待办方向及 CSV |
| 前端构建 | [通过](evidence/cross-company-transfers/2026-10-28/frontend-build.txt)，保留已有 SheetJS 500kB 分块提示 |
| PostgreSQL 后端全量 | [401／401 通过](evidence/cross-company-transfers/2026-10-28/backend-tests.txt)，独立 `test_warehouse_cross_company_20261028`，运行后自动销毁 |
| 最终锁集合定向复验 | [36／36 通过](evidence/cross-company-transfers/2026-10-28/backend-targeted.txt)，另一个独立 PostgreSQL 库；覆盖双向并发、同令牌并发接收及四类批量出库 |
| 最终浏览器整轮 | [22／22 通过](evidence/cross-company-transfers/2026-10-28/browser-results.txt)，约 4.4 分钟，1440×960、1024×768；跨公司单笔与批量 4 项、既有批量出库 8 项、公司切换 4 项、待办 6 项 |
| 迁移一致性 | `0019` 已应用；`makemigrations --check --dry-run` 无变化；迁移前后业务历史差异为 0 |
| 验收后库存核对 | [关系与余额／流水异常均为 0](evidence/cross-company-transfers/2026-10-28/delivery-audit.txt)，包含本轮追加的真实跨公司记账数据 |
| DBML | 61 张业务及采购协同表、所有实体字段、公司外键和作用域唯一约束检查通过 |
| 平台与范围 | `appctl.py check --skip-secrets` 校验 21 个 App；仓储范围 `git diff --check` 通过；修改仅在仓储目录 |

| 入口与启用条件 | 实际结果 | 自动验证 |
| --- | --- | --- |
| 具体公司 → 发起调拨 | 可选另一公司、仓库及逐行物料；单位不同拒绝选择，未保存切换可取消并保留原数量 | `cross-company-transfers.spec.js` 单笔两尺寸；`cross-company-transfers.test.js` |
| 调出公司 → 审核／备货／发出 | 前两步无库存变化，发出仅扣来源；调入方操作禁用并提示切换 | 单笔浏览器；`test_cross_company_transfers.py` |
| 调入公司 → 到达／接收 | 到达不记账，接收只增目标，成本及原收货日期保留，刷新仍可追溯同一单据 | 单笔浏览器；PostgreSQL 服务及并发测试 |
| 批量调拨 → 一个办理公司与阶段 | 同批可选不同目标公司；调入方分别批量到达及接收，错误任一单整批回滚 | 批量浏览器两尺寸；PostgreSQL 批量测试 |
| 双方调拨列表、待办、实际记录 | 列表显示双方公司和映射；待办物料名称按方向展示；出库只归调出、接收入库只归调入，真实 ID 去重 | PostgreSQL 查询、前端投影及待办测试；浏览器刷新和入库列表 |
| 调入方 → 扫码／导出／打印 | 原单条码定位调拨详情；UTF-8 BOM CSV 包含双方及目标物料；打印发起次数持久化，版本和库存不变 | 单笔浏览器及后端打印幂等测试 |
| 全部公司 → 单据预览 | 可查看、导出与预览；打印登记及业务办理禁用；无关具体公司详情返回 404 | 单笔浏览器及后端公司范围测试 |
| 公司停用、位置无效、物料单位不符、批次冲突 | 返回明确原因，无部分库存、批次或事件写入 | PostgreSQL 映射、停用、冲突、事务和幂等测试 |

跨公司单笔及批量用例均真实写入 API 并核对 PostgreSQL 事实。兼容回归包含显式注入的库存不足 409、刷新 503 和响应中断，日志中这些预期错误不代表回归失败。待办 6 项从真实只读记录派生测试响应，验证分页、失败与旧请求保护；数据库查询与统计由 PostgreSQL 测试独立覆盖。本轮没有重新运行其余全部浏览器文件。

| 场景截图 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 新建逐行映射 | [查看](evidence/cross-company-transfers/2026-10-28/mapping-1440.png) | [查看](evidence/cross-company-transfers/2026-10-28/mapping-1024.png) |
| 接收后详情与目标批次 | [查看](evidence/cross-company-transfers/2026-10-28/received-1440.png) | [查看](evidence/cross-company-transfers/2026-10-28/received-1024.png) |
| 调入方实际入库记录 | [查看](evidence/cross-company-transfers/2026-10-28/inbound-1440.png) | [查看](evidence/cross-company-transfers/2026-10-28/inbound-1024.png) |
| 多个目标公司的批量映射 | [查看](evidence/cross-company-transfers/2026-10-28/batch-mapping-1440.png) | [查看](evidence/cross-company-transfers/2026-10-28/batch-mapping-1024.png) |

定向命令：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  cross-company-transfers.spec.js outbound-batches.spec.js companies.spec.js overview-pending.spec.js
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_cross_company_20261028 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

实体打印机、纸张输出及扫描枪硬件未验证；浏览器打印发起登记和手工输入条码不代表硬件验收。只涉及本地开发环境，未部署生产。
