# 商城提议统计接口

以下接口使用现有平台登录鉴权。读取与 Excel 要求 `requirement.view` 并沿用需求对象可见范围；删除统计只允许 Auth 校验返回 `canUseSystemAdmin: true` 的当前有效用户。App 管理角色、代理实际操作者的系统白名单身份都不授予删除统计权限。

## 明细与汇总

`GET /api/dev-management/requirements/mall-statistics`

支持重复多选 `submitterId`、`handlerId`、`reviewResult`、`currentStage`，以及 `submittedFrom`、`submittedTo`、`handledFrom`、`handledTo`、`page`、`pageSize`。同字段取并集，不同字段取交集；日期以北京时间包含首尾日期。审核结果仅接受“待审核、通过、驳回”，非法筛选返回 400。

返回现有 `items`、分页字段、`summary`、`submitters`、`filterOptions`。图表汇总及候选不随明细筛选或分页缩减，但使用相同权限、审核结果和统计排除规则。`summary` 每项的 `count` 为总数，`approvedCount` 为当前轮通过数，按员工 ID 汇总。

可选 `includeFilterCounts=true` 附加 `filterCounts`，包含 `submitterId`、`handlerId`、`reviewResult`、`currentStage` 四个维度。每项为 `{total, values}`：`total` 为保留其他筛选、忽略该维度选择后的全部有权结果数，`values` 按原选项值索引，未出现的值为零；不受分页影响。当前条件共同匹配的总数仍使用原 `total`。时间范围计入其他筛选；图表、导出及候选范围保持不变。省略参数时响应兼容原接口，聚合查询数量不随人员或选项数量增长。通用约定见 [筛选数量接口](filter-counts-api.md)。

统计行新增只读布尔值 `isDeleted`。商城硬件需求、已转软件需求及软删除需求均可出现；同一逻辑需求仅计一次。软删除后继续使用原阶段与审核快照，统计详情无需访问已删除需求的业务详情接口。待审核无历史也纳入；当前轮审核结果不明确的记录继续排除。内容等快照缺失沿用真实缺失说明。

## Excel

`GET /api/dev-management/requirements/mall-statistics/export`

使用相同筛选、权限、统计口径及排序，忽略分页参数，返回全部匹配结果。文件为 `.xlsx`，固定九列；已删除需求在“当前需求阶段”末尾追加“（已删除）”。不导出操作列或图表，空结果只含表头。下载响应禁止缓存，非法筛选或超过 Excel 格式限制返回 400。

## 单独删除统计

`DELETE /api/dev-management/requirements/mall-statistics/{id}`

`id` 为统计行 ID（原商城需求的硬件锚点 ID，转换为软件后仍保持不变），不接收请求体。成功返回：

```json
{"ok": true, "id": 123, "excluded": true}
```

仅将商城来源记录标记为统计排除，需求本体、关联关系、软删除状态及原审核历史不变。排除后不会进入明细、分页总数、图表总数／通过数、人员及其他筛选候选或 Excel；后续编辑、重审、重新提交及软硬件转换都不取消排除。

| 状态 | 含义 |
| --- | --- |
| 200 | 排除成功；已排除记录重复请求同样成功 |
| 401 | 未通过平台登录鉴权 |
| 403 | 当前有效用户不在系统白名单（包括撤权后的重复请求） |
| 404 | ID 不存在或不是商城来源需求 |

保存 `statistics_excluded_at`、`statistics_excluded_by_user_id` 和 `requirement / exclude_statistics` 审计时锁定来源记录并使用同一事务；重复或并发请求不重复审计，审计失败全部回滚。不提供恢复接口，不改变原有需求删除入口。

结构迁移 `0071_mall_statistics_exclusion` 的新字段初始为空。历史已删除需求及既有测试记录默认纳入统计，不在迁移中自动排除任何记录。
