# 采购与生产排程内部协议 v1

本协议属于两个 App 各自的后端，不供浏览器携带服务凭据直接调用。采购保存需求和仓储归属；生产排程保存工艺、冻结执行任务、排程和办理事实。两端没有跨库查询或业务源码导入。

## 服务身份与通用约定

- 使用 `POST`、JSON、`X-Internal-Service` 和 `X-Internal-Auth-Secret`。每次请求在线调用 Auth 的 `/api/internal/auth/service/validate`，核验调用方名称及 App ID。服务校验失败直接拒绝，不使用旧授权缓存。
- 生产排程只接受采购 backend、production-worker、warehouse-worker；采购只接受生产排程 backend、production-worker。具体身份见两端 `production_bridge/transport.py`。
- 用户权限仍在备料确认和实际生产办理入口检查；生产排程白名单没有因服务接入而放开。审计同时保留有效用户和代理操作者。
- 成功响应为 `{ "ok": true, "item": { ... } }`；失败沿用 App 的 `code`、`error`、`detail` 和 HTTP 状态。
- 数量使用十进制字符串，最多六位小数；日期使用 `YYYY-MM-DD`。任务、批次和操作 ID 使用 UUID。不能用浮点数累计额度。
- `operationId` 为命令身份。相同操作号和相同内容返回原结果；相同操作号改内容返回 `IDEMPOTENCY_CONFLICT`。来源签名是规范化 JSON 的内容摘要，用来校验内容一致性，服务身份由 Auth 校验。

## 生产排程接收接口

前缀：`/api/internal/production-scheduling/v1/`。

| 路径 | 用途 | 主要返回字段 |
| --- | --- | --- |
| `source-context` | 同步采购确认后的来源和物料需求，取得本 App 的工艺及默认下达配置 | `routes`、`defaults`、`assemblyGroups` |
| `release-conditions` | 按当前工艺重新检查路线、单位、领料段及必填配置 | 同上；`canIssue=false` 不代表任务已经下达 |
| `batches` | 原子建立批次、X 单据、SCRW 明细、冻结工序及执行关联 | `batchId`、`taskIds`、`sheets` |
| `batch-status` | 投递超时后按批次查询真实接收状态和撤销所需版本 | `batchId`、`status`、`version`、`taskVersions`、`taskIds` |
| `materials` | 按版本更新整批有效材料及仓储事实，更新风险，保留原计划 | `batchId`、`revision`；旧版返回 `ignored=true` |
| `cancel-prepare` | 核对批次和任务版本，冻结未开工执行 | 批次状态、版本、任务版本 |
| `cancel-finalize` | 仓储确认撤销后完成取消 | 同上 |
| `cancel-abort` | 撤回未完成的撤销申请，恢复原执行 | 同上 |

### 来源信封

`source-context`、`release-conditions`、`batches` 共用：

```json
{
  "operationId": "UUID",
  "sourceApp": "procurement-management",
  "externalId": "产品ID:拆分标识",
  "sourceRevision": 1,
  "sourceSignature": "规范化来源内容摘要",
  "payload": {}
}
```

来源 `payload` 包含：

| 字段 | 含义 |
| --- | --- |
| `ledgerId/taskId/productId/splitKey` | 采购来源及仓储归属；不创建独立生产账套 |
| `orderNumber/contractName/product` | 订单、合同、产品快照；产品包含 `code/name/model/unit/quantity` |
| `productDueDate` | 产品负责人接收时确认的产品交期 |
| `compilerUserId/compilerName` | 备料确认人 |
| `taskType/purposes` | 已确认的任务类型和用途 |
| `outputs[]` | `sourceLineId/kind/item/quantity/levelPath/inputs[]` |
| `inputs[]` | `runLineId/quantity/item`，对应确认 BOM 的冻结用料 |

路线结果以 `sourceLineId` 关联来源，包含 `routeVersion`、`steps`、`feeding`、`canIssue`。工时缺失允许接收，自动排程和发布继续执行现有未计量及产能规则。采购确认保存路线版本与工序摘要；路线变更后须重新确认。

新版本来源不能删掉已下达需求、减少到已下达量以下或更换冻结物料、单位和用料。已核验的历史来源及路线版本单独保存，允许迟到投递引用其原冻结版本；旧来源不能覆盖最新事实。

### 批次载荷

`batches.payload` 包含 `batchId/documentDate/sheets/lines`。其信封仍引用此前已核验的来源版本和来源摘要。

- `sheets` 按车间编码保存 `number/leaderUserId/leaderName/groupId`。单号为 X 编号；装配必须有有效小组。
- `lines[]` 包含 `sourceLineId/kind/quantity/productionNumber/route/materialReadyDate/materials/executions`。`productionNumber` 为 SCRW 编号。
- `executions[]` 包含 `id/workshop/segment/positions`。重复经过同一车间时建立不同工序段；同批工序一次性接收。
- `materials[]` 包含 `runLineId/item/quantity/claims/taskId/feedingLineId/routePosition`。`claims` 记录库存或正式采购分配的数量和预计日期；领料归属指向具体执行段。
- `materialReadyDate` 与来源 `productDueDate` 分别保存。前者限制自动排程的最早开始日期，后者计算产品交期风险。

接收端重新验证来源需求上限、材料完整性、冻结累计尾差、领料 ID 唯一性以及实际工序段归属。单据、明细和执行关联在同一事务完成；失败不留下半张任务单。

### 材料事实与撤销

`materials` 请求为 `operationId/batchId/revision/facts`；`facts` 以执行任务 ID 为键，完整覆盖整批。主要字段：`sourceActive/required/readyQuantity/state/reasons/materialReadyDate`，装配可带 `assemblyKitQuantity`，仓储回执带 `warehouseRequests[]`。

相同材料版本必须内容一致，旧版本忽略。办理入口读取失败或事实不完整时拒绝报工／交接。材料延期更新警示，不自动挪动已有计划。

`cancel-prepare` 携带 `expectedVersion/taskVersions/reason/actor`；`cancel-finalize` 携带原 `cancellationOperationId/materialProof`；`cancel-abort` 携带原撤销操作号、原因及操作者。已开工、实际领料、交接或入库均不能直接撤销；迟到的旧 finalize 不能覆盖已恢复的执行。

## 采购接收接口

前缀：`/api/internal/procurement-management/production/v1/`。

| 路径 | 请求字段 | 行为 |
| --- | --- | --- |
| `progress` | `operationId/batchId/taskId/revision/quantity/completedQuantity/handedQuantity/operationTotals/cycle/status/plan/actor` | 按版本保存只读执行投影，保留工序轮次；同批按工序链计算产出，批间累计 |
| `materials/read` | `operationId/batchId` | 在线取得采购及仓储事实，完整校验预留归属、版本及修订，返回 `batchId/revision/facts` |
| `warehouse-command` | `operationId/batchId/taskId/actor` | 为末道已交接任务创建持久仓储协作；重试相同操作号可查询原结果 |

`materials/read` 的网络读取在数据库事务外，取得事实后在账套锁内重新检查有效仓储命令、owner 集合和版本。出现并发预留或旧事实时不提交办理依据。

`warehouse-command` 返回的是待仓储协作状态，不等于实物入库。采购继续通过原仓储协议发布稳定任务及领料行 ID；生产排程通过材料版本回传取得真实协作状态和单据。只有仓储完成正式入库，才更新已入库数量。

## 浏览器使用的业务接口

- `POST /api/procurement-management/tasks/<taskId>/production-release-options`：产品已由负责人接收后，读取路线、配置、阻断原因和已投递批次；查询不会覆盖已确认的备料配置。
- 原备料命令增加 `productionRelease`：`confirmed/taskType/purposes/headers/routes/feeding`。仍使用原操作号、版本及未保存保护；读取配置不等于确认下达。
- `POST /api/procurement-management/tasks/<taskId>/production-release-batches/<batchId>/cancel` 与 `/resume`：携带 `operationId/expectedVersion/reason`。撤销失败或结果未知继续占用额度，只有确定取消才释放。
- 生产排程继续使用任务单列表、详情、甘特、方案及办理接口；不要求浏览器调用采购业务 API。

## 可靠性与错误处理

业务事务只保存本 App 的 intent、outbox、单据和事实，不在业务事务内等另一 App 的网络。后台执行 `sync_production_bridge --watch`，默认每五秒一轮；投递使用 90 秒租约、指数退避（最多 300 秒）和单轮预算。接收方 inbox 在业务范围锁内去重。工作进程重启后续传已有记录。

`pending` 投递及正在撤销的数量仍计入已分配额度。网络超时应查询／重试原操作号，不能新建操作号重新下达。明确拒绝的撤销保留原任务、原额度和失败原因。

常见阻断包括 `PRODUCT_DUE_REQUIRED`、`FEEDING_ASSIGNMENT_REQUIRED`、`ISSUE_DEFAULTS_REQUIRED`、`ASSEMBLY_GROUP_REQUIRED`、`RELEASE_COVERAGE_CHANGED`、`MATERIAL_NOT_READY`、`PROGRESS_SYNC_PENDING`、`VERSION_CONFLICT`、`EXECUTION_LOCKED`。服务不可用返回 503，协议无效返回 4xx／502，不伪造办理成功。

安装、初始化、验收边界及候选镜像见[交付报告](production-bridge-verification-20261119.md)。
