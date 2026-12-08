# 显式快照导入

本轮外部业务数据只由管理命令导入，销售、产品、生产和仓储的真实业务 API 联调尚未进行。员工、部门和我司主体仍从 Auth 权威目录读取；不导入本地伪员工，不自动加载原型样例或浏览器状态。BOM 主数据由产品档案提供，采购快照导入不再接受 `bom` 类型。

## 命令与事务

在采购后端配置的 Auth 服务凭据和独立数据库环境中运行：

```bash
python manage.py import_procurement_snapshots snapshots.json --actor-user-id REAL_AUTH_USER_ID
python manage.py import_procurement_snapshots snapshots.json --actor-user-id REAL_AUTH_USER_ID --apply
```

首条命令使用相同业务校验和事务执行预览，最后整体回滚，不持久化业务、版本或审计。预览的临时 `objectId` 不能当作正式对象引用。只有 `--apply` 才写入。操作者必须是 Auth 在职、启用的真实管理岗位员工，应用管理员身份本身不能代替业务岗位。

一次文件是 1–5000 个 envelope 的数组，按数组顺序解析依赖，任一条失败整批回滚。导入锁记录由迁移建立；并发导入串行核对版本。每条成功导入保留不可变原始快照和业务审计。没有计划任务或自动同步。

```json
[
  {
    "kind": "item",
    "key": "10000000-0000-4000-8000-000000000006",
    "revision": 1,
    "payload": {
      "id": "10000000-0000-4000-8000-000000000006",
      "code": "ITEM-CODE",
      "name": "物品名称快照",
      "unit": "件",
      "kind": "finished",
      "defaultSupply": "buy"
    }
  }
]
```

版本为 1 至 `9223372036854775807` 的单调整数，可用十进制字符串传入。相同 `kind+key+revision`、相同 JSON 内容返回 `replayed`；同版本异内容报 409 `SNAPSHOT_CONFLICT`。未见过的旧版本返回 `ignoredOlder`，不覆盖当前事实。JSON 内容签名按字段名排序，数字字符串及数组顺序有业务意义，不自动改写。

## 种类与稳定身份

完整字段与输入校验见 [backend-api-inputs.json](backend-api-inputs.json) 中的 `import:*`；关联 ID 必须已经存在于本批前面或当前采购库中。

| kind | key | 业务对象及要求 |
| --- | --- | --- |
| `ledger` | `payload.id` | 账套及 Auth `subjectId`；名称实时向 Auth 查询后快照，客户端不能伪造主体名称 |
| `supplier` | `payload.id` | 供应商引用、代码和联系快照 |
| `supplierProfile` | `payload.id` | 账套内供应商引用及默认结算快照 |
| `series` | `payload.id` | 产品系列；默认采购人必须是有采购岗位的真实员工 |
| `product` | `payload.id` | 产品库名称及系列 |
| `item` | `payload.id` | 编码、单位、分类、供给方式及产品引用 |
| `sales` | `payload.id` | 外部销售单快照，同时创建来源、任务及审批轮次；人员 ID 向 Auth 校验 |
| `inventory` | 下述库存 key | 指定账套、物品、来源及仓库的累计库存快照 |
| `production` | `payload.id` | 已有本地分流生产草稿的 UUID；生产状态及逐行累计完工量 |
| `warehouse` | 下述仓库 key | 采购到货、生产合格入库或成品出库的累计事实 |

库存 key 是 `inventory:` 加 SHA-256。哈希输入为以下 JSON，键排序、无多余空格、UTF-8、中文不转义，所有值都是字符串：

```json
{"itemId":"物品UUID","ledgerId":"账套UUID","sourceApp":"warehouse-management","warehouseExternalId":"仓库外部ID"}
```

仓库 key：采购到货使用 `orderLineId`；生产入库使用 `production:` 加 `productionLineId`；成品出库使用 `task:` 加 `taskId`。同一目标的新仓库版本不能切换权威 `sourceApp`，也不能倒退快照时间。

基础资料通常依次导入：账套、供应商、账套供应商、产品系列、产品、物品、库存、销售来源。产品档案 BOM 通过内部目录接口按 `kingdeeCode` 读取，不写入采购数据库。销售快照更新未接收来源时使原审批失效并新建轮次；已接收来源拒绝覆盖，留待正式外部变更流程联调。正式单据必须用服务端返回的 UUID 继续关联，不能按名称匹配。

示例文件 [snapshot-import.example.json](snapshot-import.example.json) 仅说明字段和依赖顺序，**不是种子数据**。须替换主体 ID、员工 ID、外部业务 ID、日期和业务内容后才能自行预览；系统不会自动执行该文件。

## 库存口径

`qualifiedOnHand` 已排除待检，可用量为 `max(0, qualifiedOnHand-reservedQuantity)`，不再减 `pendingInspectionQuantity`。每个来源仓库只取最新累计版本，历史版本保留但不相加。不同来源仓库应使用真实、稳定身份，不能将同一份物理库存重复映射为多个来源。

采购侧的占用和调拨仅为计划，单独展示；不回写库存，也不自动生成仓库确认。调拨计划的 `ledgerId` 是调出账套，`targetLedgerId` 是调入账套，需求及分流属于调入账套。PostgreSQL 组合外键对此单独约束。

## 生产与仓库事实

生产快照完整覆盖已有任务行，输入 `status=issued|running|paused|completed|cancelled`、`workshopId`、`asOf` 和 `lines[{lineId,completedQuantity}]`。它只能提供生产进度，不能写合格入库量。车间 ID 仅作外部身份，不创建排单、报工或车间配置模块。

仓库 `payload.kind`：

- `purchase_receipt`（默认）：传唯一 `orderLineId`，来源采购必须已下单。
- `production_receipt`：传唯一 `productionLineId`，已有外部生产执行事实；合格量不能超过生产完工量。
- `finished_issue`：传唯一 `taskId`，任务已接收；完整成品出库事实决定财务岗位是否可见该任务。

所有仓库快照带 `ledgerId`、`sourceApp`、`externalId`、`receivedQuantity`、`inspectedQuantity`、`qualifiedQuantity`、`abnormalQuantity`、`status` 和 `asOf`。均为累计数量，数量用字符串。满足 `0 ≤ qualified ≤ inspected ≤ received`、`0 ≤ abnormal ≤ received`。成品出库的 `receivedQuantity` 表示该任务累计完成出库数量；仅 `status=completed` 且覆盖任务产品需求时产生交付标记。采购到货不冒充任务交付。

采购回执格式：

```json
{
  "kind": "warehouse",
  "key": "REPLACE_WITH_PURCHASE_LINE_UUID",
  "revision": 1,
  "payload": {
    "ledgerId": "REPLACE_WITH_LEDGER_UUID",
    "kind": "purchase_receipt",
    "orderLineId": "REPLACE_WITH_PURCHASE_LINE_UUID",
    "sourceApp": "warehouse-management",
    "externalId": "warehouse-receipt-id",
    "receivedQuantity": "10",
    "inspectedQuantity": "10",
    "qualifiedQuantity": "6",
    "abnormalQuantity": "4",
    "status": "partial",
    "asOf": "2026-10-23T00:00:00Z"
  }
}
```

源系统修正累计事实时使用更高版本；历史快照不修改。更正可能令当前可退额度降为零，但不会释放已完成退货的原占用。退款处理、应付扣减和真实资金到账不由导入命令创建。

## 本地车间接入后的生产与仓库限制

`progressAuthority=local` 的来源生产单不再接受外部生产进度快照，返回 409 `LOCAL_EXECUTION_AUTHORITY`，防止覆盖本地报工。原 `external` 来源仍按既有时间与版本规则导入。

生产入库仓库快照继续使用 `kind=production_receipt`、`productionLineId` 和稳定 key `production:<生产行 UUID>`；只读完工量由本地车间事实投影，合格入库不得超完工。协同请求关联回执时另校验当前有效版本、同账套、同生产行和 `sourceApp=warehouse-management`。跨 App 自动发送与装配成品入库回执待正式接口联调。
