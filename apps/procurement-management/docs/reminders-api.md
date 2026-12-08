# 采购任务系统接口

2026-10-28。V2.3 原型中的 App 内人工催办，真实模式使用 `ReminderTask`；预览模式继续使用本地原型。不会导入浏览器历史催办，不发送外部通知。

所有路径以 `/api/procurement-management` 为前缀，沿用 Auth 身份、同源写入保护、camelCase、`{ok,item}` 和 `{ok,items,page,pageSize,total,totalPages}`。模型与组合外键见迁移 `0019_reminder_tasks`。本次只在隔离数据库执行迁移。

| 方法与路径 | 契约 |
| --- | --- |
| `GET /reminders` | `ledgerId` 可省略表示所有可见账套；`scope=received/sent/mine/all` 默认 mine；`status=open/done/all` 默认 open；`node`、`person`、`q`、`taskId`、`purchaseOrderId`、`page`、`pageSize` |
| `GET /reminders/summary` | 当前账套和单据权限内的 `open`（本人相关未办结）、`received`（催我的未办结）、`sent`（我催的未办结）、`done`（本人相关已办结）；不受列表筛选影响 |
| `GET /reminders/options` | 必须提供 `taskId` 或 `purchaseOrderId` 之一；返回固定节点、有效接收人、`orgRevision`、交期与 `canCreate` |
| `GET /reminders/{id}` | 详情、姓名快照、附件元数据、版本和服务端计算的 `capabilities.complete/continue/viewOrder` |
| `POST /reminders` | 创建：`ledgerId`、`operationId`（UUID）、一种关联 ID、`nodeKey`、`recipientUserId`、`content`、可空 `dueDate` |
| `POST /reminders/{id}/complete` | `ledgerId`、`operationId`、`expectedVersion`、可选 `note`；返回当前详情 |
| `GET /reminders/export` | 和列表相同筛选，导出全部匹配结果，忽略分页；UTF-8 BOM CSV，转义公式单元格 |

列表额外返回 `filters.nodes`、`filters.people` 和 `scopeCounts`。人员候选含名称、稳定用户 ID 和目录拼音；节点筛选值带 `task:` / `purchase:` 前缀以区分同名节点。`person` 同时匹配发起人或接收人。

`scopeCounts` 包含 `received`、`sent`、`mine`、`all` 四个整数，用于桌面范围 Tab 数量徽标。统计沿用列表的可见单据、账套、状态、节点、人员、搜索及关联单据筛选，忽略当前 `scope` 和分页；当前范围的数量与列表 `total` 使用相同口径。自己催自己的记录在 `mine` 中只计一次；各范围可能包含同一记录，数量不能相加。无匹配记录时返回 0，读取中或失败时前端显示“—”，不会把未知数量显示为 0。现有 `/reminders/summary` 的固定个人统计口径保持兼容，手机继续使用。

采购任务节点：接单审批、任务接收、备料、装配、检验、入库、客户发货、辅费登记、发票、付款、归档。采购合同节点：采购需求、BOM拆料、采购合同、订单审批、到货检验、采购入库、采购付款、进项发票、辅费登记、归档。合同关联 ID 为 `PurchaseOrder.id`，禁止使用采购明细行 ID。

创建支持 JSON。包含附件时提交 multipart：`payload` 是上述对象的 JSON 文本，`files` 为可重复文件字段。正文与附件至少有一项，仅附件时正文显示“见附件”。期限可不填；填写时不能超过采购任务确认交期（缺省使用要求交期）或合同计划到货日期。创建失败会回滚催办、附件元数据、幂等记录和审计，并清理本次文件。

附件通过现有 `GET /attachments?objectType=reminder&objectId={id}` 读取，`GET /attachments/{fileId}` 下载。催办创建后不提供独立附件修改。操作记录通过现有 `GET /audit?objectType=reminder&objectId={id}` 查询。

发起人、接收人均须在职、有采购业务岗位且能查看关联单据。每次提交重新校验人员与单据范围；指定接收人不会扩大单据访问权限。“全部任务”仍只包含用户有权查看的催办。仅接收人或 `manager` 业务岗位可办结，普通应用管理员不因此获得业务办理权；平台既有系统白名单业务授权保持原规则。

全部账套只读，写入必须指定单个有效账套。数据库保证两种关联互斥，并在 PostgreSQL 通过组合外键保证催办、单据和命令同账套。代理以有效用户授权，审计保存有效用户、实际操作者和代理标记。详情、统计、导出、附件与审计均校验原单据权限。

创建和办结命令按账套与 `operationId` 幂等：相同身份、操作者、内容和文件重放不重复写入；不同内容复用键返回 `409 IDEMPOTENCY_CONFLICT`。办结携带打开表单时的版本，过期版本或重复办结返回 409，不自动替换版本重试。继续催办创建新记录并保留原记录。

创建和办结均记录催办及关联单据操作历史，但不修改关联采购、生产、仓储和结算进度，也不递增关联单据业务版本。本轮不提供催办编辑、删除、撤销、重开、外部通知或普通节点聊天接口。

真实工作台位于 `/procurement-management/task-system/`。URL 保存 scope、status、node、person、q、page、关联单据和 record；桌面范围数量随列表返回，手机个人统计独立读取。节点按需读取催办；局部失败不阻塞采购工作台。账套、身份和数据版本变化会刷新读取，旧响应不会覆盖新状态。表单沿用共享离开保护，失败保留草稿与文件。

验证入口：后端 `business_tests.test_reminders`、`business_tests.test_reminder_concurrency`；前端 `reminders.test.js`、`reminder-resource.test.js` 和 `reminders.integration.test.mjs`。浏览器使用临时数据库和临时上传目录；并发与数据库约束使用隔离 PostgreSQL。具体结果及截图见 [任务系统验收记录](reminders-acceptance.md)。
