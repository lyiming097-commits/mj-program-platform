# 车间执行与装配 API

更新：2026-11-23。独立任务下发表单及其专用接口已删除，正式接口退役须等待采购配套发布。用户接口前缀 `/api/procurement-management/`，沿用 Auth、有效身份、三级采购业务权限、账套写入约束和 `{ok,error,code,detail}` 错误格式；代理按被代理身份判断。

采购不再提供车间排单、APS、计划日期编辑或顺序调整。生产／装配任务单编制、保存、Excel 导出、任务单内单组与整单手工下达、报工、交接、领料、仓储及历史读取保留。独立生产排单 App 与既有进度回传契约不在本次调整范围。

## 保留的查询

| GET 路径 | 用途 |
| --- | --- |
| `workshops/board` | 任务进度的共用分页读取及历史字段兼容；新导航占位不调用 |
| `workshops/tasks/{id}` | 工序、报工、交接、附件、领料、齐料、仓储及历史计划；符合条件时返回 `canConvert/conversion/conversionBlockedReason`，供执行详情办理历史工艺转换 |
| `workshops/configurations` | 按账套读取车间基础配置及装配小组 |
| `workshops/production-sheet-candidates` | 指定采购任务／物料范围的编制候选 |
| `workshops/production-sheets[/{id}]` | 生产任务单列表及详情 |
| `workshops/production-sheets/{id}/export` | 标准生产任务单 Excel |
| `workshops/production-sheets/{id}/issue-context` | 单据范围内的待下达来源、版本、工艺及领料 |
| `assembly/targets` | 装配产品及可办理额度、齐料原因 |
| `assembly/sheets[/{id}]` | 装配任务单列表及详情 |
| `assembly/sheets/{id}/export` | 标准装配任务单 Excel |

现有任务响应的 `planDetails/plannedStart/estimatedFinish/scheduleState/orderScheduleState/orderEstimatedFinish/statistics` 等兼容字段继续返回原有历史事实；页面不再展示排单状态、整单排产或依赖计划的预计完工提示。未记录的真实时间返回空，不以历史计划代替实际完成时间。

## 保留的命令

| POST 路径 | 业务约束 |
| --- | --- |
| `workshops/configurations` | `ledgerId/operationId` 显式初始化；不自动初始化业务账套 |
| `workshops/configurations/{id}` | 基础参数及装配小组；已引用的小组不能删除，可停用 |
| `workshops/production-sheets[/{id}]` | 编制或保存任务单，草稿不产生实际执行或仓储事实 |
| `workshops/production-sheets/{id}/issue` | 分组手工下达，单据和来源分别校验版本，任一失败整批回滚 |
| `workshops/tasks/{id}/convert-routing` | 历史整条执行链的受控工艺转换，已有报工、交接、领料、仓储引用等情况继续阻止 |
| `workshops/tasks/{id}/feeding-plan` | 现有领料明细确认；属于材料归属，非排单计划 |
| `workshops/tasks/{id}/reports` | 分批报工，保持前道完成量、实领材料及齐料约束，不要求排单日期 |
| `workshops/tasks/{id}/handoffs` | 合格交接或返工，保留原数量和轮次规则 |
| `assembly/sheets[/{id}]` | 新建或修改装配草稿 |
| `assembly/sheets/{id}/dispatch` | 手工下达装配并建立执行任务 |
| `assembly/sheets/{id}/warehouse-dispatch` | 已下达且符合条件的明细直接发布仓储生产入库来源 |
| `workshops/tasks/{id}/warehouse-requests` | 发布末车间仓储生产来源 |
| `workshops/warehouse-requests/{id}/receipt` | 兼容旧版有效回执人工关联 |

命令继续带 `operationId` 和适用的 `expectedVersion`。账套锁、事务、同命令幂等、撤权后重新授权检查及真实业务审计保留。数量、工时和金额仍使用十进制字符串。工艺由手工下达时显式确认，不恢复已退役的采购制造配置接口。

车间初始化和基础配置由生产任务单办理窗口进入；装配节点的任务单区也提供入口，可维护装配小组。历史工艺转换位于执行任务详情，不依赖已删除的计划弹窗。

## 退役接口

以下路径在本版后端中不再注册，登录后的管理员、采购主管及采购人员调用均返回 `404`：

- `workshops/sources`、`workshops/sources/{id}/issue-context`、`workshops/sources/{id}/issue`。独立任务下发的来源列表、上下文、单笔命令已移除；单据下达复用的工艺、领料、事务和执行服务保留，见[移除记录](remove-independent-production-issue-20261123.md)。
- 全部 `workshops/aps/` 路径，包括任务、甘特、产能、资源、调配、方案、发布、还原及异常。
- `workshops/orders`、`workshops/export`。
- `workshops/configurations/{id}/reorder`。
- `workshops/tasks/{id}/schedule-context`、`workshops/tasks/{id}/plan`。

`/procurement-management/workshop-scheduling/` 通过同源嵌入展示独立生产排程的任务列表及甘特，采购原排单接口不恢复，旧采购排单参数不再打开历史业务弹窗。历史模型、表、审计与已发布迁移保留，详见[移除记录](remove-workshop-scheduling-20261120.md)。
