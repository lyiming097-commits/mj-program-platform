# 采购与仓储协同接口

日期：2026-10-28。普通采购需真实合同审批通过、确认下单、显式下推选中行；委外在审批通过并确认下单的同一事务内发布全部合同明细。发布不产生库存。仓储独立数据库保存收货、质检、入库和退货事实，通过后台任务回传。

## 用户下推

`POST /api/procurement-management/purchases/warehouse-dispatches` 使用原有登录、同源写入保护、采购写权限、指定采购人及对象范围。批次限定一个账套，最多 200 单、每单 2000 行；任一失败整批回滚。

```json
{
  "key": "UUID",
  "items": [{
    "orderId": "真实采购单 UUID",
    "expectedVersion": "当前采购单版本",
    "contractId": "已确认下单合同 UUID",
    "lineIds": ["选中明细 UUID"]
  }]
}
```

成功返回 `ok` 和 `items[{orderId,publicationId,status}]`。同一操作者、幂等键及内容返回原结果；内容变更返回 `IDEMPOTENCY_CONFLICT`。客户端必须冻结重试内容，不得重新生成键盲目重发。只发布选中行；后续发布其他行合并已发布范围，不重建原行或改写合同履约版本。

真实资格必须同时满足：账套有效、采购状态已下单、生成合同与下单合同一致、合同签名仍匹配、指定审批人已真实批准该版本。演示状态或前端缓存不能作为审批依据。

## 内网接口

前缀 `/api/internal/warehouse-collaboration/`，仅在采购后台服务网络使用，公网 Gateway 不暴露该路径。员工 Cookie 不构成服务身份。调用方提交 `X-Internal-Service: warehouse-management-backend` 及 `X-Internal-Auth-Secret`，采购向 Auth 验证服务名称和 App。不得在前端保存或传递此 Secret。

| 方法及相对路径 | 契约 |
| --- | --- |
| GET `ledgers` | `items[{id,code,name,enabled}]`，用于明确绑定采购账套 UUID |
| GET `sources` | `ledgerId`、`updatedSince`、固定 `syncUntil`、`cursor`、`limit=1..500`；默认 200 |
| GET `sources/{orderId}` | 办理前读取最新资格；未发布返回 404 |
| GET `production-sources[/{taskId}]` | 末车间生产来源及最新真实交接额度，见 [生产来源契约](workshop-production-bridge.md) |
| POST `feedback` | 接收 `ack`、`receipt`、`return`、`production_ack`、`production_fact` 的不可变版本事实 |

来源返回 `id`（采购单 UUID）、`ledgerId`、`kind=purchase|outsource`、`number`、`contractId`、`contractVersion`、`publicationVersion`、`active`、`disabledReason`、供应商和经办审批快照，以及 `lines[{id,itemId,code,name,specification,unit,quantity,unitPrice,amount}]`。不返回未选中行。

`contractVersion` 是履约依据，`publicationVersion` 是发布范围版本，两者不能互换。跟进备注、回执或追加其他行的下推不得使原收货失效。分页响应含 `syncUntil`、`nextCursor`；游标签名固定账套与时间窗口。只有显式 `active=false` 表示失效，分页缺行、空页及读取失败均不能解释为删除。

## 累计事实

```json
{
  "kind": "receipt",
  "key": "采购明细 UUID",
  "revision": 1,
  "payload": {
    "ledgerId": "采购账套 UUID",
    "companyId": "仓储公司字符串 ID",
    "orderId": "采购单 UUID",
    "orderLineId": "采购明细 UUID",
    "asOf": "2026-10-28T08:00:00+00:00",
    "registeredQuantity": "5.123456",
    "receivedQuantity": "5.123456",
    "inspectedQuantity": "5.123456",
    "acceptedQuantity": "4.123456",
    "rejectedQuantity": "1.000000",
    "postedQuantity": "0.000000",
    "returnedPostedQuantity": "0.000000",
    "returnedUnpostedQuantity": "0.000000",
    "documents": []
  }
}
```

所有数量为非负十进制字符串，至多六位小数；数据库 `numeric(22,6)` 保留原采购整数范围，合同数量和单价精度不变。`documents` 包含真实仓储单号、单据及明细 ID、状态、批次、仓库、库位、业务日期和经办快照。

- `registered` 是累计登记，`received` 是实收；采购 `accepted + rejected = inspected <= received <= registered`。
- `posted` 仅来自已记账单据，不能将质检合格或待上架替代实际入库。
- 实际退回分别记录已入库和未入库数量；净合格库存事实为 `posted - returnedPosted`。补货生成新的收货事实，不将同一累计版本反复求和。
- 委外 `inspectionApplicable=false`，已检、合格、不合格及未入库不合格退回数量全部为零；实际入库仍按委外单据计算。
- `ack` 的键是采购单 UUID，保存 `ready|blocked`、原因及仓储公司归属。先确认来源归属，再接收业务事实。

去重身份是来源服务（固定仓储）、事实类型、稳定键及版本。同版本同内容返回 `replayed`，异内容返回 `SNAPSHOT_CONFLICT`，较旧版本返回 `ignoredOlder`，不得覆盖最新事实。服务调用审计使用服务身份，单据经办与采购下推仍保存真实有效用户及代理操作者。

## 退货与财务边界

`kind=return` 的键为仓储退货行 ID。payload 保存原采购及行、收货及行、退货及行、关联出库 ID，`returnType=未入库不合格|入库后退货`、六位小数 `quantity`、状态及原因。只有已下推或已退回的事实能首次创建采购申请；草稿不得创建供应商跟进。每条退货行唯一关联一个采购 `ReturnRequest`。

两类退货分别使用质检不合格额度和实际入库额度，不能共用异常量判断。已接通采购不允许从采购重复申请、撤销仓储依据或修改数量。未接通订单保留原申请方式。

采购继续通过既有 `POST purchase-returns/{id}/logistics` 和 `POST purchase-returns/{id}/resolutions` 保存物流与供应商处理结果。仓储实际退回不表示供应商收货，不自动完成采购跟进，不生成退款或结算。退款仍使用采购结算原有接口和权限。

## 运行与验证

仓储绑定、后台任务、重试及本地运行命令见仓储 App 的 `docs/procurement-collaboration.md`。普通员工不能使用内网端点或维护公司绑定；选全部账套/全部公司不能发起业务写入。采购来源接入与反向只读同步共用事实版本，不能用手工快照覆盖已接通订单回执。

定向测试：`manage.py test procurement_management_api.business_tests.test_warehouse_collaboration --settings=mj_backend.test_settings --noinput`，必须使用隔离 PostgreSQL。完整测试及实机阻塞记录见仓储 `docs/procurement-collaboration-acceptance.md`。
