# 采购来源撤回保护

新增 `POST /api/internal/production-scheduling/v1/source-status` 与 `source-withdraw`。服务身份及 Auth 在线校验沿用生产对接协议，不接受浏览器直接持业务用户身份调用。

两接口需要 `operationId/sourceApp/externalId/sourceRevision/sourceSignature`，其中 `sourceApp` 仅允许 `procurement-management`。`source-status` 只读，返回 `status/canWithdraw/fingerprint/snapshot`，快照含来源、产品、绑定、历史版本及后续引用清单。

`source-withdraw` 另需 `expectedFingerprint/reason/actor`。持现有 APS 互斥锁和工作区锁重新核验来源；任何已有批次、BOM、任务单、生产或装配记录、执行及后续引用均拒绝。成功将来源设为 `cancelled`，递增来源及绑定版本，保留历史并记录审计和幂等回执。不新增表或迁移。

来源已取消或归档后，来源同步、工艺条件刷新及批次下达在旧成功请求幂等回放之前检查并拒绝，返回 `SOURCE_WITHDRAWN`。撤回操作本身仍可用原操作号重试得到原回执；内容变化返回 `IDEMPOTENCY_CONFLICT`。通用生产办理继续复用 `require_mutable`。

此次整批来源撤回及采购草稿恢复由采购维护命令协调，详见 [操作说明](../../procurement-management/docs/production-demand-withdrawal-20261124.md)。生产端仅操作自身数据库，没有跨库引用或内部业务源码导入。生产端撤回成功、采购本地恢复失败时保持已撤回状态，由原操作续办，不自动重新开放来源。

2026-11-24 已正式发布后端及 worker `source-withdraw-20261124-010928`，前端保持原镜像。隔离 PostgreSQL 19 项通过，Django 与迁移一致性检查通过，无新增迁移；正式两服务健康。

正式来源 `demand:ea12b3e6-600b-481f-8ecd-55229724b936` 核验无后续业务引用后，已按操作号 `df789be1-d29c-5ac9-8121-a5aba4ae1a1d` 撤回为 `cancelled`，采购侧相应 44 张已恢复草稿、冲突 0 张。原来源、绑定、来源版本和投递历史保留；原成功来源请求的正式重放确认返回 `SOURCE_WITHDRAWN`，没有重新下达。镜像及生产端数据库备份、清单和回执位于 `backups/apps/procurement-management/withdraw-demand-20261124-010928/`，已核实指定新盘及备份可读。撤回后必须持续保留来源保护，不能单独退回未实现保护的旧镜像。
