# 仓储事实读取与同步

此功能经仓储正式内部 API 读取事实，浏览器继续只调用采购 API。不修改仓储单据、不记账、不新增采购下单或财务办理动作。仓储已有采购来源发布与回传机制继续使用。

2026-11-05 起，库存与备库、BOM、合并库存及零部件采购统一使用独立的全公司汇总接口，不再要求账套绑定。接口契约、共享数据、迁移和验证见 [全公司库存](global-inventory-acceptance.md)。下文的 `inventory`、账套绑定及同步保留用于历史单据协同，页面刷新不再先等待单据同步。

2026-11-18 待发布：最多 200 个目标编码使用既有 GET；201–5,000 个使用同路径 POST JSON 读取，每页 500 条、始终携带同一完整目标集。只在首个 POST 明确返回 `405` 时改为旧 GET 的一份完整快照，鉴权失败、超时、坏响应及后续分页失败直接拒绝。超过 5,000 个仍读取一份完整快照并仅保留目标，容量边界已记录 PM-PERF-011。逐页核对快照、签名、时间和公司目录，禁止拼接不同时间的库存。`bom-runs` 的计算请求另可传 `projection: "workbench"`（默认 `full`），只减少响应投影；存储、签名及原完整详情接口保持不变。前端仅在 `features.partsCalculationProjection` 为真时发送新投影。详见[实施、实测与发布限制](parts-load-optimization-20261118.md)。

2026-11-16 零部件采购性能候选：`inventory-summary` 按正式接口支持的每页 500 条读取，其余资源保持 200 条；最多 200 个物料编码时仍按需查询，更多物料继续完整读取同一份不可变快照、逐页校验并仅保留目标记录，不拼接不同时间的分批库存。最终业务提交仍持锁核验最新本地事实及仓储签名，分页中断不返回部分结果。候选尚未发布，细节见[性能优化说明](parts-performance-20261116.md)。

## 仓储内部 API

前缀 `/api/internal/warehouse-management/v1/procurement/`，端点不带尾斜杠：

| GET | 返回内容 | 可选过滤 |
| --- | --- | --- |
| `bindings` | 有效账套/公司、允许仓库、物料身份及来源行 | 无 |
| `inventory` | 物料 × 允许仓库的合格现存、仓储锁定、待检 | `materialId`、`warehouseId` |
| `receipts` | 采购、委外及生产来源行的累计收货、质检、记账及退回数量 | `sourceLineId`、`sourceDocumentId` |
| `issues` | 销售来源逐产品行的已记账出库量 | 同上 |
| `returns` | 采购退货明细、原收货、类型、数量及办理状态 | 同上 |

上述旧接口的请求必须携带 `ledgerId`。分页参数 `limit` 默认 200、范围 1–500；后续页携带 `cursor`，保留原账套和过滤参数。仓库过滤必须处于有效绑定范围。账套、公司或允许仓库无效时拒绝读取，不返回空库存作为降级。独立的全公司 `inventory-summary` 不接受 `ledgerId`。

请求使用 `X-Internal-Service`、`X-Internal-Auth-Secret` 和 `X-Request-Id`。仓储将凭据交给 Auth 的 `POST /api/internal/auth/service/validate` 校验，并核对返回的 `serviceName`、`appId=procurement-management`。用户 Cookie 不产生服务授权。

平台当前清单为一个 App 注册一个内部服务身份，`additionalServices` 给该 App 的 worker 挂载同一凭据。因此采购 backend 和新 warehouse worker 均以已注册的 `procurement-management-backend` 身份调用。仓储白名单另预留 `procurement-management-warehouse-worker` 名称，但它仅在 Auth 确实注册该身份并通过校验时有效；不使用未注册名称代替平台身份。

响应示意：

```json
{
  "ok": true,
  "scopeSignature": "绑定范围签名",
  "snapshotId": "本轮读取快照UUID",
  "asOf": "2026-10-28T08:00:00+00:00",
  "nextCursor": null,
  "items": [{
    "kind": "inventory",
    "key": "inventory:17:30:1",
    "revision": 2,
    "payload": {
      "ledgerId": "账套UUID",
      "companyId": "17",
      "materialId": "30",
      "itemId": "采购物料UUID",
      "code": "M-001",
      "unit": "件",
      "warehouseId": "1",
      "warehouseName": "原料仓",
      "qualifiedOnHand": "1.123456",
      "reservedQuantity": "0.000001",
      "pendingInspectionQuantity": "0.123456",
      "asOf": "2026-10-28T08:00:00+00:00"
    }
  }]
}
```

首个请求固定本资源的完整读取快照，按稳定 `key` 排序分页。游标有效期十分钟；过期或绑定变更必须重新完整核对。每轮都读完整绑定范围，而非依赖来源父单据的更新时间，所以质检、上架、退货等子记录变化不会遗漏。

版本只在业务内容签名变化时增加；`payload.asOf` 为该版本的事实观察时间，重复读取不会推进它。已发布采购行和退货直接复用既有 outbox 的身份、版本和原始 payload；库存、历史来源及生产/出库使用 `ProcurementReadFact` 的持久版本。`source` 是额外的来源关联信息，不改写回传 payload。

GET 仅读取业务事实，允许维护版本及分页元数据。读取产生的 outbox 版本标为 `exported`，不加入回传队列；真正的业务事件可将相同版本转为 `pending`。因此历史映射预览不会发起采购回传或办理业务。过期分页快照自动清理，事实版本保留。

已发布采购的历史收货或退货若涉及当前允许范围外的仓库，读取返回 `409 WAREHOUSE_SCOPE_INVALID`，要求核对仓库绑定。不会输出范围外明细、改写既有回传版本或将历史收货改为零；采购保留上次完整同步的事实。历史非发布来源仅返回当前允许仓库内的事实。

## 采购同步 API

- `POST /api/procurement-management/warehouse-sync`，请求 `{"ledgerId":"具体账套UUID"}`，返回 `202` 和 `item.id`。已有活跃任务时返回同一个任务，人工请求仍单独审计。
- `GET /api/procurement-management/warehouse-sync/{id}` 返回 `status`、`successCount`、`unchangedCount`、`failureCount`、`skippedCount`、`unboundRecords`、`errors` 及时间。`skippedCount` 只统计经校验、没有采购关联及历史同步事实的全零库存目录记录；这些记录仍完整保留在全公司库存快照中，不计为同步成功、重复应用或失败。
- `GET /api/procurement-management/warehouse-sync` 只读返回可见账套各自最近的任务，支持 `ledgerId`；正常加载页面时用于展示后台同步失败/部分成功提示，不触发同步。
- 状态：`queued → running → succeeded/partial`；读取失败进入 `retry_wait`，60 秒后重试，最多三次后为 `failed`。
- 管理者、采购岗位沿用现有读取范围；其他岗位须能看到该账套中的任务或采购单。受限岗位的同步报告隐藏远端记录身份和具体错误，避免泄露不可见单据。

每个账套通过数据库唯一约束和带租约的任务保证同一时间只有一个同步任务。worker 每秒检查请求，每 60 秒安排定时同步；最多四个不同任务并发执行。过期租约可续接，原执行者失去租约后不能提交。

分页先进入 `WarehouseSyncPage`，全部资源读取完成且再次核对绑定范围后才更新业务事实。网络失败保留旧事实及已暂存分页，重试从断点继续；快照过期或范围变更清除暂存并重新读取。每条事实在独立保存点中应用，未绑定/校验失败进入报告，其他记录继续，状态为 `partial`。缺失记录不被当作零，库存归零由仓储明确返回。

2026-11-15 修复（待确认发布）：旧账套同步不再把未关联的全零目录全部报告为失败。跳过前校验身份、范围、带时区的时间、单位和全部数量，三个基础数量字段必须存在，可用量及业务预留量提供时也必须为零；不会建立采购物料、写入收件箱或覆盖原事实。已有稳定 UUID／显式映射的零库存照常应用；有仓储业务来源引用、曾同步过的记录、非零库存、无效数据和收发退单据继续严格校验。全部业务记录失败时页面显示“未完成”，确有成功或重复事实时才显示“部分完成”。库存页不请求账套同步报告，其准备、刷新和失败状态由库存快照接口独立提供。完整说明见 [零库存同步告警修复](warehouse-sync-zero-catalog-20261115.md)。

服务写入以 `service:procurement-warehouse-sync` 或既有仓储回执服务身份审计。人工触发另保留有效用户、操作者及代理信息，不构造采购管理员身份。

## 业务口径与精度

- 旧 `inventory` 接口的可用库存按合格现存减仓储锁定读取；新 `inventory-summary` 返回仓储权威可分配量，纳入业务预留及库存状态限制。待检另列，采购全部账套占用／调拨计划统一扣除，已由仓储预留覆盖的计划不重复扣减。
- 采购回执保存登记、实收、已检、合格、不合格、已记账、入库后实际退回、未入库实际退回八个累计量；当前入库净量为已记账减入库后实际退回。待上架可由合格减已记账查看。
- 委外回执未提供质检时，质检量为零、`inspectionApplicable=false`；不生成检验合格结论。
- 生产来源关联采购生产行；装配成品来源关联任务产品。只更新仓储事实和合格入库数量，不改车间完工/交接数量。装配来源使用仓储生产来源行，由稳定产品 UUID 或显式映射关联。
- 出库按产品和单位独立累计。所有产品各自达到需求才写入任务交付时间；撤销后重新判定，不能用一个产品超量抵另一个产品缺量。
- 兼容的旧任务汇总出库快照仅能判定单产品任务交付；多产品任务保留汇总依据，等待逐产品事实。已接通逐产品出库后拒绝用旧汇总快照覆盖。
- 退货保留原收货及实际退回状态，采购侧生成/关联待处理退货依据，不据此确认供应商办结、应付扣减、退款或付款。
- 已导出的退货撤销、作废或退回待下推时，继续返回明确的新版本依据；未曾下推的新草稿不创建采购跟进申请。
- 外部数量、库存快照、仓储回执、生产合格入库及 BOM 库存缓存保留六位小数；JSON 使用十进制字符串。采购价格、金额、分流及其他业务数量规则保持原样。BOM 可安排库存按四位小数向下取值，禁止向上占用；原始六位库存仍完整展示。前端仓储加减及显示使用独立的六位整数工具。

同身份同版本同内容直接复用；同版本内容不同报告 `SNAPSHOT_CONFLICT`；旧版本不覆盖新版本。拉取和回传使用同一个收件箱，因此不会重复累计。

允许仓库移出范围后，采购库存快照退出当前视图；仓库重新纳入范围时，可复用仍为最新版本的原快照，不重复落库，也不因内容未变化而遗漏库存。

## 零部件采购实时计算

零部件采购表单打开、手动“刷新库存”及确认保存时直接通过全公司 `inventory-summary` 读取，独立于 60 秒账套单据后台同步，无需公司绑定。按物料编码批量查询并完整读取同一快照的全部分页，超过单次编码上限时读取完整快照后筛选。网络请求在库存写锁前完成；只有完整成功后才校验并原子应用共享事实，不修改旧单据同步结果。

采购数量为 `max(0, BOM需求 − 可分配库存) + 额外备库量`。可分配库存取每个物理位置 `max(0, 仓储 allocatableQuantity − 全部采购账套有效占用/调拨计划)` 并向下保留四位小数；已由仓储预留覆盖的计划不重复扣减。同一物料的选中明细共享库存预算。当前选中行尚未执行的旧计划可替换，其他行、其他任务及其他账套的计划继续扣除。库存覆盖部分建立关联共享事实的本地计划，缺口及额外备库生成采购草稿；无缺口且无额外备库不生成采购单。既有已执行单据禁止覆盖，已释放／取消历史保留。

保存前对授权范围、实时仓储版本及全部账套计划签名重新核对；任一变化返回冲突，用户保留草稿并刷新校对后再保存。仓储不可用、物料编码／单位未匹配、历史映射冲突或有效历史计划身份未确认时阻断，不读取旧快照作为降级。仓储明确返回的零库存可以计算，不存在的物料不能视为零。已成功提交的幂等重试及已保存登记的备注/附件更正不要求重新读取。

这些计划防止全部采购账套重复安排同一库存，不代表仓储硬锁定。仓储可在读取后继续变动，最终领料及出入库仍以仓储实际办理为准；库存计划不增加采购到货或备料完成进度。浏览器不直连仓储，服务凭据沿用现有契约；单据协同继续保留原账套与仓库绑定。

## 历史映射

示例：[warehouse-bindings.example.json](warehouse-bindings.example.json)。示例 UUID 仅说明格式，必须替换为核对后的真实身份。

映射类型：`material → Item`、`purchase_line → PurchaseOrderLine`、`production_line → ProductionLine`、`assembly_product/finished_product → TaskProduct`、`return_line → ReturnRequest`。生产来源只能选择生产行或装配产品其中一种目标。`return_line` 用于关联已有采购退货申请；原收货的采购行关联仍须存在。

来源外部 ID 使用返回 `key`，物料使用 `materialId`。同文件可同时提供物料及明细映射。命令读取远端有效范围，核对账套、公司、单位、物料和本地目标；不按名称或单号猜测，也不覆盖已有稳定 UUID/冲突映射。无 UUID 的历史行保留远端数字身份。

有稳定来源 UUID 时，可从同账套的本地采购行、生产行或任务产品确定物料，再校验仓储物料编码及单位；不按编码搜索物料，也不自动写入历史映射。已有显式物料绑定优先，若与来源目标不一致则报告冲突，保留旧事实。

```bash
# 在采购 backend 的既有运行环境中执行；默认只预览，不保存映射
python manage.py import_warehouse_bindings /path/warehouse-bindings.json
# 核对输出后，显式应用；相同映射重复执行为幂等
python manage.py import_warehouse_bindings /path/warehouse-bindings.json --apply

# 单次完整核对一个账套，或省略 ledger-id 核对所有启用账套
python manage.py sync_warehouse --ledger-id LEDGER_UUID
# 持续运行，按清单配置服务凭据与数据库
python manage.py sync_warehouse --watch
# 重试已失败任务并复用暂存分页；过期游标会重新完整读取
python manage.py sync_warehouse --retry RUN_UUID
```

运行需要先应用采购 `0017–0018` 及仓储 `warehouse_procurement.0002` 迁移和此前协同依赖。清单新增 `procurement-management-warehouse-worker`，声明服务网络、数据库/Django/内部服务 Secret 挂载及心跳健康检查；`RUN_MIGRATIONS=0`，不由 worker 执行迁移。

`WAREHOUSE_PROCUREMENT_URL` 默认指向服务网络中的仓储内部接口，`WAREHOUSE_TIMEOUT_SECONDS` 默认 5。凭据通过平台标准 `AUTH_SERVICE_INTROSPECTION_SECRET_FILE` 挂载。内部接口无需添加公开网关路由。

全公司库存升级已应用开发库迁移，并在 `127.0.0.1:18081` 核对真实仓储返回；未部署，也未导入模拟验收业务数据。隔离验证与真实联调分别记录在 [全公司库存验收](global-inventory-acceptance.md)。
