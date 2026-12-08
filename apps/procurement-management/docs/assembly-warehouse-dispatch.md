# 装配单直接下推生产入库

采购任务详情 → 装配 → 已下发装配任务单 → **下推仓库**。桌面入口沿用装配单权限：主管、采购人或经办人；采购人仍受任务负责范围限制。手机保留原有页面入口。装配单下发前的备料齐套、工艺及领料归属校验保持。

## 下推命令与来源

`POST /api/procurement-management/assembly/sheets/{id}/warehouse-dispatch`

```json
{"operationId":"UUID", "expectedVersion":2}
```

返回 `item` 为装配单详情，包含 `warehouseDispatch`：可下推明细数、禁用原因，以及逐行稳定来源 ID、收货依据、同步状态、失败原因、累计登记/收货/实际入库数量。网络失败保留原命令 ID 重试；相同 ID 的不同内容返回冲突。重放成功命令不再读取远端绑定。

每个装配明细复用下发时建立的真实生产任务 UUID，通过 `WarehouseCollaboration` 发布。公司取账套的既有仓储绑定，物料取明确编码、基本单位及管理员维护的映射。未下发、停用、归档、映射缺失、版本或额度冲突拒绝写入。一次请求中新发布的来源整批事务提交，不会留下部分下推。

已有报工、交接或旧生产来源的明细保留原模式；尚未发布且无执行历史的明细才采用直接模式。来源一旦发布，仓储拒绝切换收货依据。直接模式拒绝同一明细后续报工和交接，不伪造车间完成量、交接记录或检验事实。

## 收货额度与进度

| 来源模式 | 收货额度 | 装配完成量 |
| --- | --- | --- |
| `workshop_handoff`，旧来源默认值 | 下达量与真实合格交接量的较小值 | 既有真实报工量 |
| `assembly_issued` | 已下发装配明细数量 | 该来源回执的累计 `postedQuantity` |

内部生产来源增加 `receiptBasis`、`receivableQuantity`；`qualifiedQuantity` 继续表示真实合格交接量。仓储产出行 `receipt_limit_quantity` 独立保存直接模式额度，空值回退至原 `qualified_output_quantity` 规则。收货与领料同步均保留正确额度，已入库和待上架数量共同占用可收货量。

下推仅创建生产来源。仓储打开对应来源，通过现有“登记完工”填写实际数量与存放位置，生成待上架生产入库单；上架过账后才增加库存。下发、下推、登记待上架均不增加装配完成量。

回执按来源 UUID、账套、公司和历史执行项校验。采购仅使用对应装配明细的实际入库量，统一装配汇总、产品/列表进度、节点完成时间和逾期计算；不将产品总入库量重复分摊到其他装配单。检验继续使用现有真实仓储及检验事实。

## 迁移与验收

- 采购迁移 `0061_assembly_receipt_basis`：旧协同记录默认保持车间交接模式。
- 仓储迁移 `warehouse_source_documents.0018_assembly_receipt_limit`：新增可空额度及数量约束；不修改历史入库与库存流水。
- `python3 apps/procurement-management/scripts/verify_workshop_bridge.py --assembly`：两个 App 分别使用临时 PostgreSQL 测试库，仅交换公开 JSON，验证直接收货、4＋6 分批过账、进度与幂等。
- 不带 `--assembly` 运行同一脚本回归原车间交接链路。测试完成后 Django 删除两个测试库。
- 后端定向测试为采购 `test_assembly_warehouse`、仓储 `test_assembly_receipts`；浏览器测试为 `frontend/tests/assembly-warehouse.browser.test.mjs`，使用隔离 mock API，截图保存在 `.runtime/screenshots/assembly-warehouse/`。

仅应用本地开发迁移，不部署；不转换历史执行链、不创建开发业务验收单据。
