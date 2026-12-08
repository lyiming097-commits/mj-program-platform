# 材料保障只读查询 v1

2026-11-24。链路：生产排程公开 API → 采购内部 API → 仓储官方 API。各 App 只访问自己的数据库；浏览器只调用生产排程。

## 公开入口

- `GET /api/production-scheduling/workshops/tasks/{executionTaskId}/material-availability`
- `GET /api/production-scheduling/workshops/aps/production-sheets/{production|assembly}/{sheetId}/material-availability?lineId={localSheetLineId}`

沿用有效登录、`canUseSystemAdmin` 白名单与对象可见范围。登录失效 401、非白名单 403、对象或明细不属于可见单据 404。拒绝额外物料、公司、来源等浏览器参数。来单的公开 `lineId` 是生产库本地行 ID，服务端转换为采购来源行 ID。

返回 `{ok:true,item:{state,asOf,items}}`。`state` 为 `ready`、`unlinked` 或 `not_required`。历史任务没有可核验的冻结用料时为 `unlinked`，不推断零需求。明细详情同时带独立的 `materialRequirements`，供网络失败时保留冻结需求。

每条 `items`：

| 字段 | 口径 |
| --- | --- |
| `key` | 单据详情使用冻结 `runLineId`，配置执行前后保持不变；执行详情使用 `feedingLineId` |
| `code/name/unit/requiredQuantity` | 已下达冻结用料；需求为六位十进制字符串，不重算当前 BOM |
| `taskId/feedingLineId/routePosition/workshopName` | 实际耗用执行任务、领料明细与工序归属；未配置时可空 |
| `companies` | 仓储全部公司逐公司可分配库存，含 `companyId/companyCode/companyName/companyStatus/allocatable/availableQuantity`；已匹配材料无库存的公司返回 `0.000000` |
| `sourceCompanyId` | 由有效采购账套仓储映射解析，供标记“任务所属” |
| `reservedQuantity` | 本任务、领料行明确绑定且仍有效的剩余占用；转运中、其他任务及共享未分配占用不计入 |
| `consumedQuantity` | 按真实执行任务及领料行关联的已过账出库数量；不将预留消费记录再次相加 |
| `sharedReservedQuantity` | 同来源尚未明确分配到任务的有效预留，只作待分配提示 |
| `shortageQuantity` | `max(requiredQuantity-consumedQuantity-reservedQuantity,0)`；公共库存、其他公司库存、采购在途、共享待分配均不扣减 |
| `state/reason` | `verified`、`unassigned`、`unmatched`、`unit_mismatch`、`version_mismatch`、`inconsistent`；无法核验的任务数量及缺口返回 `null` |
| `asOf` | 本行仓储事实读取时间 |

`null` 在界面显示“待核对”，不得转换为零。库存未匹配或单位冲突时不展示误导性的可用量。材料、单位、重复出现的公共库存均不混合汇总。

## 采购内部入口

`POST /api/internal/procurement-management/production/v1/materials/availability`

仅限既有生产排程服务调用方，经 Auth 内部服务验证。两种来源：

```json
{"operationId":"UUID","batchId":"UUID","taskIds":["执行任务UUID"]}
```

或：

```json
{"operationId":"UUID","dispatchId":"UUID","sheetLineId":"采购来源行UUID","sourceSignature":"冻结签名"}
```

执行模式兼容单个 `taskId`；`taskIds` 最多 200 个且必须属于同批。来单允许尚未配置执行任务，不登记执行、不同步用料。只接受有效冻结、下发、关联和采购来源；撤回、错版本或查询期间来源变化返回 409。

采购在短暂只读一致性事务中准备冻结需求、领料行及预留身份，退出事务后联网；之后重新读取来源指纹，防止撤回或登记变化。每 200 条目标完整分块；返回 `observations` 记录各块读取时间、范围签名和事实版本，不宣称跨 HTTP 分块是一个仓储快照。

## 仓储官方入口

`POST /api/internal/warehouse-management/v1/procurement/production-materials/query`

仅限既有采购后端与仓储 worker 服务身份；不增加生产排程直接访问仓储的服务权限。正式 Auth 校验后执行查询。

```json
{
  "materialCodes":["M001"],
  "scope":{"ledgerId":"采购账套UUID","taskId":"采购订单任务UUID"},
  "targets":[{
    "key":"冻结行或领料行稳定ID","code":"M001","unit":"件",
    "ownerKey":"bom:来源标识","ownerId":"仓储预留ID","ownerVersion":1,
    "sourceSignature":"冻结用料对应签名","taskId":"执行任务UUID","feedingLineId":"领料明细UUID"
  }]
}
```

每批 1—200 个材料编码、最多 200 条唯一目标。公司及允许仓库由 `scope.ledgerId` 的有效仓储连接解析，不接受调用方指定任意公司。范围缺失或映射停用时仍可返回各公司库存参考，但任务保障数量未知。

在同一个 PostgreSQL `REPEATABLE READ, READ ONLY` 事务中批量读取公司、库存、预留及领料关联和已过账出库事实。复用仓储 `available_expression()`，停用公司、仓库、库位及物料不提供可分配数量。历史签名必须可追溯至同一真实 owner 的已确认历史版本；关联歧义不计为零或有效保障。

返回 `{ok:true,item:{asOf,scope:"all-companies",sourceCompanyId,scopeState,scopeSignature,factVersion,materials,facts}}`。版本为所读内容及范围的签名。不会创建读取快照、事件、同步命令、业务版本或预留。

## 兼容及上线

- 不修改现有 `materials/read` 办理链路；只读结果不进入报工、交接或实领资格计算。
- 新入口与详情字段为增量扩展，无模型迁移；手机不挂载材料表，也不发起新库存请求。
- 旧生产后端 404/405、或旧采购/仓储尚无查询入口时，显示“材料库存查询接口尚未就绪”。其他错误保留冻结需求，联网数量未知；权限失效立即清空。
- 建议配套发布顺序：仓储后端 → 采购后端 → 生产排程后端及前端。现有写入协议保持兼容，可按相反顺序回退本轮新增入口，无数据回填或事实撤销步骤。
- 正式发布需用户另行确认，随后执行新盘备份和健康/上线核验；本次仅候选。
