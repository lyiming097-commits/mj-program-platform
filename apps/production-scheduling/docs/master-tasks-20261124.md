# 总任务与分任务：实施及接口

状态：已于 2026-11-24 配套正式发布并回填可核验历史，见[发布记录](master-tasks-release-20261124.md)。以下为实现契约；生产未写测试任务。

## 层级及数量口径

订单＋产品总任务 → 车间／批次任务单 → 明细执行任务 → 冻结工序。总任务四元组 `sourceApp + sourceLedgerId + sourceOrderId + sourceProductId` 唯一，内部 UUID 稳定，X／SCRW 保留原用途。关联一张多产品任务单时不拆原单，一个执行任务只归属一个总任务，甘特和产能仍复用原执行记录。

采购确认备料在原事务保存持久同步标记；采购 worker 生成版本化需求 outbox，生产接收写 inbox、总任务及需求修订，不生成执行或库存。显式下发、来单接收、执行准备和历史批次补关联继续使用原流程。任务单先到时建立来源 UUID 桩，总需求未知，完成率不显示。

- 内部需求复用采购 `target_requirement` 和 `production_requirements`，成品直接采购／库存及整机委外排除；部件采购、委外仍参与材料保障。
- 按来源需求逐项比较有效接收数量；工序链不重复计下达。待投递、撤回未知额度保留在采购 claim／batch，单独显示投递状态。
- 成品完成依据必须由来源明确标记最终成品需求，且成品编码、单位一致。统计链内当前返工轮次全部有效交接的最小数量，按输出身份去重，跨批累计；报工完成不直接代替合格交接。
- 最终需求未配置、数量不能从历史部件单位核验、来源尚未同步时，成品完成量／比例显示待核对，不猜测产品数量。
- 入库只采用最终输出的正式仓储 `postedQuantity`。没有可核验事实或数字异常为 null；公共库存、预留及采购在途不替代入库，也不从总任务累计公共材料库存。
- 草案仅投影计划；生产和入库来自正式事实。按车间、X／SCRW 搜索命中时仍汇总总任务完整关联范围。未下达、未配置及缺工时使剩余人时保持未知。

## 内部协议

沿用现有 Auth 服务校验、限定调用方及 production bridge worker；用户端白名单不变。没有跨 App 源码或数据库引用。

`POST /api/internal/production-scheduling/v1/master-tasks` 仅允许采购服务。请求示例：

```json
{
  "operationId": "UUID",
  "sourceApp": "procurement-management",
  "sourceLedgerId": "UUID",
  "sourceOrderId": "UUID",
  "sourceProductId": "UUID",
  "sourceRevision": 1,
  "sourceSignature": "规范化 payload 的 SHA-256",
  "actor": {"userId": "备料确认人"},
  "payload": {
    "orderNumber": "来源订单编号",
    "contractName": "合同",
    "product": {"code": "产品编码", "name": "产品名称", "model": "", "unit": "件"},
    "requiredQuantity": "10.000000",
    "productDueDate": "2026-12-01",
    "confirmedAt": "2026-11-24T00:00:00+00:00",
    "active": true,
    "withdrawn": false,
    "owner": {"userId": "负责人", "name": "负责人姓名"},
    "deliveryState": null,
    "blockers": [],
    "demands": [{"key": "production:来源明细UUID", "kind": "production", "splitKey": "", "quantity": "10.000000", "item": {"code": "产品编码", "name": "产品名称", "unit": "件"}, "finalOutput": true}]
  }
}
```

需求量允许 null，表示可信历史来源暂不能核验内部成品数量；需求明细保留六位小数。装配需求 key 为 `assembly:<splitKey>`。响应 `item: {id, sourceRevision}`；旧版本返回 `ignoredOlder`；同版本不同内容、操作号复用或试图覆盖已接收冻结需求返回 409。撤回 tombstone 不允许历史或新版本自动复活。总任务撤回不能绕过原任务撤回／事实核验流程。

`POST /api/internal/procurement-management/production/v1/master-progress` 仅允许生产服务。载荷包含来源 UUID 四元组、`masterTaskId、revision、signature、progress、operationId`。progress 包含独立的成品完成／入库量、下达／排程／生产状态、计划、人时、车间项数、风险及 `sourceRevision`，未知数量为 null。采购以 `ProductionMasterSource.progress` 保存只读投影，订单执行详情 `taskFlow.products[].productionMaster` 批量返回，含 `progressPending、pendingSync、syncError`，不增加人工完成量入口。

两端 operationId 使用稳定 UUID5；收件去重、旧版本忽略、同版本冲突拒绝。网络在业务事务外发生，后台重试和查结果沿用原投递链；已排队额度不能因超时释放。报工、交接、返工、计划、材料更新标记关联总任务待汇总，公平轮询作兜底；进度摘要不变时不新增版本。

## 用户查询与页面

前缀 `/api/production-scheduling/workshops/aps/`：

| 方法 | 路径 | 返回 |
| --- | --- | --- |
| POST | `master-tasks/query` | `items、total、page、pageSize、totalPages、groupMeta` |
| GET | `master-tasks/{UUID}?planId=&page=1&pageSize=20` | 总任务汇总、来源需求、分页关联任务单及最近 50 个来源修订 |
| POST | `master-tasks/include-preview` | 去重的现有执行任务预览，沿用可排条件和跳过原因 |

列表沿用 SheetQuery：搜索、车间、交期范围、排程／生产状态、风险、优先级、锁定、排序、订单分组；每页 20／50／100。新增 `risk=source`，从总任务切回任务单或定位甘特时清除此专属条件。默认按首次有效确认时间倒序、UUID 稳定排序。

include-preview 接收 `masterTaskIds`、可选 `taskIds` 和 `planId`，每次最多 100 个执行任务；超限返回 `APS_SHEET_TASK_LIMIT`，可从子任务单缩小范围。仅预览不创建或发布计划。

甘特 calendar/query、gantt/query、pool/query 及 capacity/query 增加可选 `masterTaskId`，仅限制查看范围；真实总占用不减少。查询在同一只读一致性事务内进行数据库筛选分页，详细事实仅批量准备本页。

URL 默认总任务；`apsTaskMode=sheet` 保留原列表；`apsMaster` 打开总任务，`apsMasterPage／apsMasterSize` 保存子单分页，`apsMasterScope` 定位关联甘特。原 apsSheet／apsSheetKind 详情链接继续有效。嵌套抽屉返回保留 DOM、分页、滚动和焦点；每区独立加载、失败重试、身份隔离，手机仍走原入口。

## 验证与交付

见[验证与上线准备](master-tasks-verification-20261124.md)和[正式发布及历史回填](master-tasks-release-20261124.md)。统一预览： https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling 。预览连接正式 API，新增后端现已就绪。仍保留旧环境接口未安装时的“后端待发布”提示和任务单兼容入口；隔离链路验收与正式只读／投递核验分别记录。
