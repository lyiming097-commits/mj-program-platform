# 车间生产来源与仓储协同

2026-11-09。采购与仓储使用独立数据库，通过既有服务认证和 JSON 契约交换事实。既有普通采购、委外和成品入库链路保留。

2026-11-10 增加 `purpose=feeding` 的独立投料来源，覆盖钣金、木工与装配，和本页完工入库来源共用真实任务 UUID。两类快照、同步游标及办理资格独立；完整字段、批次分摊和旧备料单转换见 [生产领料接入](production-feeding.md)。

## 发布与身份

`POST /api/procurement-management/workshops/tasks/{taskId}/warehouse-requests` 使用真实用户、业务岗位、账套和任务版本。绑定读取在业务事务之外完成；事务内再次校验末车间、有效下达、采购物料。重放原幂等请求不再次访问远端。

必须存在已启用的仓储公司与采购账套一对一绑定，以及既有物料映射。不能根据名称猜公司或新建临时物料。中间车间阻断并提示交接后车间。

每个末车间任务使用任务 UUID 作为稳定 `id`，来源单号 `SC-{taskUuidHex}`。重复下推、刷新、超时重试保留原协同记录和仓储生产任务。旧的未发送协同请求可在明确绑定后补齐快照；已有历史入库回执的请求阻止重复发布，保留人工核对入口。

## 内部接口

前缀 `/api/internal/warehouse-collaboration/`，复用 `warehouse-management-backend` 服务身份及 Auth 验证。

| 方法和路径 | 返回 |
| --- | --- |
| GET `production-sources` | `ledgerId/syncUntil/cursor/limit`；带 `items/syncUntil/nextCursor` 的固定窗口全量分页 |
| GET `production-sources/{taskId}` | 办理前核对最新来源及真实额度，未发布或旧请求未补齐返回 404 |
| POST `feedback` | 沿用既有反馈入口，新增 `production_ack/production_fact` |

来源字段：`id/ledgerId/companyId/number/orderNumber/workshopId/workshopName/taskDate/dueDate/active/disabledReason/revision/publicationVersion/quantity/qualifiedQuantity/item/splitKey/publishedAt`。

2026-11-12 增加 `receiptBasis/receivableQuantity`，支持已下发装配任务单直接下推生产入库，入口、额度和进度契约见 [装配直接下推](assembly-warehouse-dispatch.md)。旧来源缺少这两个字段时继续按真实交接量办理。

`item` 为冻结的 `itemId/code/name/unit/specification`。`revision=1` 表示履约身份不变；`publicationVersion` 是最新执行版本，不使已登记收货单失效。数量、物料、来源身份不可替换；失效来源保留 tombstone，失效内容不覆盖已绑定身份基准。

仓储 worker 使用独立 `production_cursor/production_window_until/production_last_success_at/production_error`，与合同扫描共用连接租约。每次一页、60 秒核对；重试和配置变化重置生产核对时间。来源阻断在既有对接设置中显示，不增加导航。

## 额度与事实

`receiptBasis=workshop_handoff` 的可收货累计上限是 `min(下达数量, 真实合格交接量)`；`assembly_issued` 使用已下发装配明细的独立 `receivableQuantity`。可登记数量扣除已入库和在途占用。旧车间模式未交接时只能查看来源；直接装配模式无需报工和交接。两者均使用仓储原有生产来源、收货、分配上架及实际入库服务，`qualifiedQuantity` 始终保留真实交接语义。

```json
{
  "kind":"production_fact",
  "key":"末车间任务 UUID",
  "revision":1,
  "payload":{
    "taskId":"末车间任务 UUID",
    "ledgerId":"采购账套 UUID",
    "companyId":"仓储公司 ID",
    "splitKey":"",
    "registeredQuantity":"4.000000",
    "receivedQuantity":"4.000000",
    "postedQuantity":"4.000000",
    "asOf":"2026-11-09T08:00:00+00:00",
    "documents":[]
  }
}
```

`production_ack` 使用相同身份，payload 含 `status=ready|blocked/error/productionTaskId`。`production_fact` 必须满足 `posted ≤ received ≤ registered ≤ 当前来源收货额度`，并附时区时间。数量与回执记录同事务写 outbox，采购 inbox 按类型、稳定键、版本去重，较旧事实忽略、同版本异内容阻断，累计值不重复相加。常规同步不会把计划或交接当作已入库。

装配生产来源和已有成品入库下推共用产品额度；已发布生产量占用可下推成品额度，已下推成品量也占用装配生产发布额度。采购将装配事实聚合到原有成品入库投影，不重复累计。

## 隔离联调

运行 `python3 apps/procurement-management/scripts/verify_workshop_bridge.py`。脚本分别在两个开发后端容器启动 Django 独立 PostgreSQL 测试库，两个进程只交换 JSON，各自只导入本 App 模型；测试结束由 Django 删除测试库。仅替换远端 Auth 认证与测试夹具的绑定响应，采购来源/反馈视图、仓储业务服务、inbox/outbox 和库存记账使用真实代码。

已验证：提前下推来源唯一；交接量为零阻止收货；4＋6 分批实际入库；收货/入库响应重试不重复；回执逐版本重放后采购累计仍为 10，来源仍为一个。此联调不代替真实 Auth 服务凭据和公网路由验收；内部接口继续限制在服务网络。
