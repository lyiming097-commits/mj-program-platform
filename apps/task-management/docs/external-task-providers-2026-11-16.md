# 外来任务 Provider 接入规范（协议 1）

本文说明 2026-11-16 的任务管理后端基础实现。其他应用保留自己的业务任务、业务状态、人员分配和授权；任务管理通过正式 API 保存必要的展示缓存，并让用户沿用工作计划、任务池和归档的位置管理能力。

后端基础及迁移 0077 已于北京时间 2026-11-16 11:35:41 随 `workbench-20261116-v1` 正式发布，见 [发布记录](workbench-release-2026-11-16.md)。当次发布没有新增前端接入管理、专用外来任务编辑面板或 Portal 跳转入口，也未注册生产来源。已有前端权限字段不会因此开放原生任务编辑。接入一个真实业务系统还需要该系统实现本文的五个端点、完成双方联调，再按平台流程安排发布。

2026-12-01 源码补齐、未正式发布：任务端已有进入页面后的分页同步、30秒刷新、旧授权续租、来源专用字段编辑／命令与待核对回执恢复；桌面 Portal 已支持不透明定位标识的转发和目标回执。开发管理项目任务的真实适配器与页面定位已完成，两个真实后端的隔离HTTP联调通过，见[来源适配说明](../../dev-management/docs/task-workbench-provider-2026-12-01.md)。下面历史边界以这一补充及[本轮实施与验收](task-meeting-implementation-2026-12-01.md)为准。源码已配置可信内部来源，当前没有启用生产来源。

## 1. 身份、数据归属与存储

| 内容 | 权威与实现 |
| --- | --- |
| 业务任务 | 来源应用是权威；任务管理不跨应用导入业务代码、不直连来源数据库。 |
| 来源唯一身份 | `(appId, sourceTaskId)`；来源协议中 `sourceTaskId` 的字段名为 `id`。同一应用的 ID 必须稳定且不可复用给另一项业务。 |
| 本地任务身份 | 继续使用原有 `TaskItem` 整数主键，对外按原 API 返回字符串 `taskId`；不把全部本地任务主键改成 `appId + id`。 |
| `TaskItem.record_origin` | 原生任务为 `local`，来源缓存为 `external`，现有记录默认 `local`。外来记录不能通过普通任务写接口改成原生任务。 |
| `ExternalTaskBinding` | 一对一关联本地 `TaskItem`，唯一约束为 `app_id + external_id`；记录来源内容版本、状态、指纹、删除标记及来源时间。不同用户看到同一来源任务时复用同一缓存记录。 |
| `ExternalTaskAccess` | 按 `binding + user_id + actor_id` 唯一保存查看权、字段/操作能力、授权版本、对应任务版本和到期时间；不共享不同主体的授权。 |
| `ExternalTaskSyncState` | 按 `app_id + user_id + actor_id` 保存增量游标及本地同步版本；该版本也用于校验响应是否仍有效，防止并发旧响应覆盖游标，或在来源拒绝后恢复旧授权。 |
| `ExternalTaskOperation` | 固定 UUID 操作收据，保存请求指纹、身份、预期来源版本、命令及 `pending/succeeded/rejected` 状态；`result_version` 固定记录该操作成功确认时收到的来源版本，可为空。 |

模型迁移为 `0077_external_task_foundation`，依赖 `0076_personal_archive`，现已应用到生产。它新增来源标记与四张表，不回填历史来源任务、不重排原任务位置。

启用真实来源并生成外来数据后，不能直接切回不识别 `record_origin` 的旧代码，也不能简单反向执行迁移：旧代码可能按原生任务处理缓存并丢失来源权限保护，反迁移会丢掉映射、授权和操作收据。届时回退必须单独制定停接入、数据保全和继续保护外来记录的方案。本次只发布基础，没有启用真实来源或执行生产回退。

来源同步只覆盖标题、创建人、负责人、业务开始/预计完成日期、流程状态和实际结束时间等来源字段。它不覆盖本地标签、任务周期、父子关系、排序、日期位置或本体/引用身份。来源协议没有 `layout`、`parentId`、本地周期或标签写入字段，额外传入这些字段不会获得控制布局的能力。

本地标签和任务周期在数据归属上保留给任务管理，但本轮没有新增外来任务的本地标签或周期编辑接口、前端入口。外来任务的原生内容编辑整体禁止，专用来源命令也只接受本文明确列出的来源字段；不能将“同步不覆盖本地字段”理解成现阶段已有完整的本地编辑功能。

原有本地快照记录外来父节点时，父节点展示标题统一使用固定文本“外来任务”；兼容任务父关系查询也不提取外来任务标题。不能把来源授权控制的内容复制进另一人仅凭本地任务权限就能查看的历史记录。位置关系的保留不等于可以永久保留其来源标题。

首次发现任务可以建立缓存，但不自动把它摆进某日、全部计划或备忘录。有效授权下，由本人负责且未结束的任务可按已有任务池规则成为候选；安排到日期仍是用户通过已有布局流程执行的独立动作。业务日期变化也不自动创建或移动日期位置。

## 2. 可信来源配置与统一认证

任务后端启动时从环境变量 `TASK_EXTERNAL_PROVIDERS_FILE` 指向的 UTF-8 JSON 文件读取配置。未配置时来源列表为空。文件必须是以 `appId` 为键的对象，由服务器运维管理；浏览器不能提交或修改 `baseUrl`，本次实现没有配置管理 API。

以下仅为同平台可信来源的配置形状，域名与应用 ID 都是示例，不是已部署服务：

```json
{
  "example-business": {
    "name": "示例业务系统",
    "enabled": true,
    "baseUrl": "https://example-business.platform.example/api/example-business/task-provider",
    "allowHttp": false
  }
}
```

`appId` 匹配 `[a-z][a-z0-9-]{0,49}`，最长 50 字符。`name` 是展示名；`enabled` 默认启用。`baseUrl` 必须有合法主机，不能包含用户名、密码、查询参数或 fragment；默认只接受 HTTPS。受信的同平台容器网络确需 HTTP 时，运维可显式配置 `allowHttp: true`，不能把它作为接入任意外网的开关。

任务后端只向配置地址末尾的 `sync`、`lookup`、`commands`、`operations`、`locate` 发起 POST，请求携带当前平台 `Authorization: Bearer <token>`。不跟随重定向、不使用环境代理，单次网络超时为 8 秒，响应正文最多 2 MiB。配置地址会接收用户平台凭据，必须是受信且使用同一 Auth 体系的服务；不能让用户填写任意 URL。

Provider 应挂在来源应用的普通业务 API 路径，例如上述 `/api/example-business/task-provider`。当前传输只转发用户 Bearer，不附带来源内部服务凭据，不能将这组接口放到要求内部服务密钥的 `/api/internal/` 路径下，也不能为接入而取消该路径既有的服务鉴权要求。

来源端通过现有平台认证中间件，使用来源服务自己的内部鉴权凭据调用 Auth `POST /api/internal/auth/introspect`，独立验证收到的用户 Bearer，再按来源应用的业务权限重新校验当前用户和任务。来源到 Auth 的内部服务认证与任务管理到来源的用户 Bearer 认证是两个步骤。具体服务鉴权头、Secret 和身份字段遵守[Auth 内部接口说明](../../../ai写代码前必读/auth内部接口说明.md)，不得从本文复制凭据或把 Secret 写进接入文档。

来源端必须把 Auth 返回的有效 `userId` 和实际操作者 `actorUserId` 对照请求体的 `userId/actorId`；无独立 actor 时按本人处理。请求体身份只用于一致性核对与审计，不能代替认证。代理时按被代理人的业务权处理，不能继承操作者的管理权限。

任务管理的管理员、来源树管理员、创建人、负责人、本地引用位置或本地部门授权，都不能绕过来源授权。代看另一个人的个人工作也不会借用那个人的外来任务租约；真正的 Auth 代理会话按自己的 `userId + actorId` 向来源获取授权。

## 3. 所有来源端点的公共信封

五个端点都使用 `Content-Type: application/json`，请求和成功响应必须包含下列字段，并原样匹配此次经认证的上下文：

| 字段 | 必填 | 约束 |
| --- | --- | --- |
| `protocolVersion` | 是 | 整数 `1`，不能是字符串或布尔值。 |
| `appId` | 是 | 当前配置的来源应用 ID。 |
| `userId` | 是 | 当前有效 Auth 用户。 |
| `actorId` | 是 | 当前实际操作者。 |

后续完整示例包含该信封；标明“在公共信封中增加”的片段需与这四个字段合并。响应身份或协议不匹配时整次调用失败，不写入缓存。来源端返回 HTTP 401/403 时，任务管理会使该应用、该 `userId + actorId` 的所有既有查看租约立即过期，同时提高其本地同步版本（响应有效性 generation）；不会撤销其他用户的授权。调用开始时记录的版本必须仍有效，较早发出的慢成功响应不能覆盖较新的拒绝结果、恢复旧租约；需要重新向来源查询。

来源端的其他非成功 HTTP 状态目前统一映射为来源暂不可用。业务命令的确定拒绝应返回成功 HTTP 状态和 `state: "rejected"` 的标准回执，以便双方持久化明确结果，不能只返回不受识别的自定义错误 JSON。

## 4. 任务内容与能力结构

### 4.1 `upsert`：完整来源快照

```json
{
  "kind": "upsert",
  "id": "work-item-42",
  "version": 12,
  "title": "复核合同交付日期",
  "status": "processing",
  "statusLabel": "执行中",
  "creator": { "userId": "user-a", "name": "发起人示例" },
  "assignee": { "userId": "user-b", "name": "负责人示例" },
  "startDate": "2026-11-16",
  "dueDate": "2026-11-20",
  "endedAt": null,
  "pendingAction": "",
  "createdAt": "2026-11-16T01:00:00Z",
  "updatedAt": "2026-11-16T02:00:00Z",
  "access": {
    "version": 31,
    "ttlSeconds": 120,
    "canView": true,
    "editableFields": ["title", "assignee", "startDate", "dueDate"],
    "actions": ["complete", "terminate"],
    "canLocate": true
  }
}
```

| 字段 | 必填/缺省 | 约束与含义 |
| --- | --- | --- |
| `kind` | 缺省 `upsert` | 只接受 `upsert/deleted/revoked`。 |
| `id` | 必填 | 非空字符串，最长 191 字符；按不透明 ID 使用，不按数字转换。 |
| `version` | 必填 | 该来源任务的正整数内容版本，最大 `2^53-1`。 |
| `title` | 必填 | 非空字符串，最长 2000 字符；按文本处理。 |
| `status` | 必填 | `not_started/processing/pending_confirmation/completed/terminated`。 |
| `statusLabel` | 缺省空串 | 来源状态展示说明，最长 128 字符，不用于判断状态或权限。 |
| `assignee` | 必填，可为 `null` | 当前单一负责人；人员对象必须仅有 `userId`、`name` 两个字段。 |
| `creator` | 可省略/`null` | 来源实际创建人；人员对象规则同负责人。 |
| 人员 `userId/name` | 人员对象存在时必填 | `userId` 非空、最长 64；`name` 可为空、最长 255。姓名仅展示，权限使用 ID。 |
| `startDate/dueDate` | 可省略/`null` | 严格 `YYYY-MM-DD`；`dueDate` 对应任务端的要求完成日期，同时存在时开始日期不能晚于要求日期。协议1没有独立的负责人预计完成日期。 |
| `endedAt` | 条件必填 | `completed/terminated` 必须有带时区时间；其他状态必须省略或为 `null`。 |
| `endedAtUnknown` | 可选布尔值 | 仅历史终态确实缺少结束时间时允许显式 `true`，此时 `endedAt` 必须为 `null`；不能用当前同步时间补造完成日期。缺省或false仍执行上行的严格校验。 |
| `pendingAction` | 条件必填 | 待确认时为 `complete/terminate`；其他状态必须省略或为空串。 |
| `createdAt/updatedAt` | 可省略/`null` | 带时区的来源时间；不能传无时区时间。 |
| `access` | 必填 | 此次用户/操作者的授权，结构见下表。 |

字符串不能包含控制字符或无效 Unicode 代理字符。日期不接受空字符串；要清空请传 `null`。任务快照是完整替换语义，不能只返回本次变化的字段：省略可选字段会按缺省值处理。

| `access` 字段 | 必填/缺省 | 约束 |
| --- | --- | --- |
| `version` | 必填 | 正整数授权版本，最大 `2^53-1`；下文简称 `accessVersion`，线上字段名仍是 `access.version`。 |
| `ttlSeconds` | 必填 | 整数 0～300，以任务管理实际接收时间计算租约到期。0 表示不建立可用的缓存查看窗口。 |
| `canView` | 必填 | `upsert` 必须为 `true`；撤权事件必须为 `false`。 |
| `editableFields` | 缺省 `[]` | 只允许 `title/assignee/startDate/dueDate`，精确字段授权。 |
| `actions` | 缺省 `[]` | 只允许 `complete/reopen/terminate`。 |
| `canLocate` | 缺省 `false` | 布尔值。 |

### 4.2 来源版本与授权版本

`version` 是同一 `(appId, id)` 全局单调递增的来源内容版本，不能按用户分别生成。所有获准查看的人在同一版本必须得到相同的来源字段；人员快照、状态说明、来源时间也是内容的一部分。用户专属的能力只放在 `access` 中，不参与共享内容指纹。

较旧内容版本不会覆盖较新缓存。同一内容版本返回不同规范化内容会得到 `409 EXTERNAL_VERSION_REUSED`，整页事务回滚。来源确有内容变化必须增加版本；删除和恢复同样必须增加。不可用时间戳猜测版本，也不可把本地 `TaskItem.version` 当作来源版本。

`access.version` 按来源任务及当前 `userId + actorId` 单调递增，绑定 `canView` 和规范化能力集合。同一授权版本若改变上述任一项，得到 `409 EXTERNAL_ACCESS_VERSION_REUSED`。撤权、再次授权或能力变化必须增加授权版本；只改变来源任务内容且权限相同时，可沿用原授权版本。

同一能力可沿用原授权版本续租，`ttlSeconds` 可以改变；对应的 `task_version` 单独记录本次授权快照关联的来源内容版本，同授权版本的迟到响应不会降低已记录的 `task_version`。较旧的授权版本不更新授权、不续租。其他主体同步到更高内容版本后，已有查看租约在到期前仍可用于查看共享缓存，但其能力仅在授权对应的任务版本等于当前来源版本时暴露；新操作之前还会向来源重新查询权限。

### 4.3 `deleted`：来源明确删除墓碑

```json
{ "kind": "deleted", "id": "work-item-42", "version": 13 }
```

墓碑是该来源任务的全局业务事实，只有来源确认任务已删除才可返回。它隐藏本地内容但保留缓存映射和已有位置，不把引用或用户整理的布局物理删除。后续更高版本 `upsert` 可恢复内容，查看仍需有效授权。

某人无权查看不能伪装成 `deleted`。同步页没出现某个 ID、分页结束、查询超时或来源不可用，都不表示来源删除。

### 4.4 `revoked`：只撤销此次主体的访问

```json
{
  "kind": "revoked",
  "id": "work-item-42",
  "access": {
    "version": 32,
    "ttlSeconds": 0,
    "canView": false,
    "editableFields": [],
    "actions": [],
    "canLocate": false
  }
}
```

撤权事件不要求也不更新内容 `version`，不影响其他用户的授权和全局删除状态。不可读事件不能携带可编辑、可操作或可定位能力。对于不存在或不能向当前人披露的 ID，`lookup` 仍应给出明确的逐项不可访问结果，避免用省略返回条目表达权限变化。

## 5. 来源端五个 POST 端点

所有地址均相对受信 `baseUrl`，路径固定，不加浏览器提供的目的地址。

### 5.1 `POST /sync`

任务后端发送：

```json
{
  "protocolVersion": 1,
  "appId": "example-business",
  "userId": "user-b",
  "actorId": "user-b",
  "cursor": "",
  "limit": 200
}
```

来源返回：

```json
{
  "protocolVersion": 1,
  "appId": "example-business",
  "userId": "user-b",
  "actorId": "user-b",
  "items": [],
  "nextCursor": "opaque-cursor-20261116-1",
  "hasMore": false
}
```

`items` 必须是数组，最多 200 项，每项是第 4 节完整快照、删除墓碑或撤权事件；同页不能有重复 ID。`nextCursor` 必须是字符串，最长 4096，可为空。`hasMore` 必须是布尔值；为 `true` 时 `nextCursor` 必须不同于本次请求的 `cursor`。

首次或显式 reset 从空游标开始。游标属于当前应用、用户和操作者；来源必须验证其归属，不能让用户替换游标读取其他人的增量。来源应将内容变化、授权变化和续租所需的快照纳入同步策略，确保未变化的活跃任务也能在短租约到期前续租；单纯只返回内容变更不能保证长期可读，也可由客户端按需发起 `lookup` 续租。

每次任务端同步只取一页，不在请求里无限追页。调用方看到 `hasMore: true` 再调用同一任务端同步 API，游标由后端保存。整页先校验再原子应用，同时更新游标；任何条目冲突都不部分落库。并发同步版本冲突返回 `EXTERNAL_SYNC_CONFLICT`，重读后再次同步，不能用旧响应覆盖新游标。reset 只重启来源游标，不清缓存、不批量撤权，也不重排位置。

### 5.2 `POST /lookup`

在公共请求信封中增加：

```json
{ "ids": ["work-item-42", "work-item-43"] }
```

响应在公共响应信封中增加 `items`。每次 1～100 个 ID，任务端会去重；来源必须对每个请求 ID 恰好返回一项，不得少返回或额外返回。无权/已删除分别使用 `revoked/deleted`；不能用空数组掩盖缺失。任务端校验整批 ID 集合后才写入。该调用用于主动查询、租约刷新，以及新操作、定位之前的再次授权。查自己已提交操作的最小回执使用独立收据身份校验，不以当前内容可见性作为前提。

### 5.3 `POST /commands`

完整请求示例：

```json
{
  "protocolVersion": 1,
  "appId": "example-business",
  "userId": "user-b",
  "actorId": "user-b",
  "operationId": "4b7f85b8-2760-4aad-b705-42e143914ba8",
  "id": "work-item-42",
  "expectedVersion": 12,
  "command": {
    "action": "update",
    "fields": { "dueDate": "2026-11-21" }
  }
}
```

`operationId` 为此用户意图生成一次的固定 UUID；重发、查询和超时恢复都使用它。`expectedVersion` 为正整数来源版本。字段编辑使用 `action: "update"` 加非空 `fields`，只允许 `title/assignee/startDate/dueDate`，值规则与快照一致；完成、重启、终止分别是 `{ "action": "complete" }`、`{ "action": "reopen" }`、`{ "action": "terminate" }`，不能附带 `fields`。不能提交其他顶层命令字段。

来源必须先校验平台身份和操作收据归属，再查询同一 UUID 是否已有原结果：已处理的相同请求返回原结果，不重新执行；新执行的请求在自己的事务中再次检查当前业务权限、字段能力、版本和状态转换，并持久化操作编号及最终结果。任务端提前拿到的能力只是执行前的提示和门禁，不能取代源端最终校验。不同任务、身份、版本或命令占用同一 UUID 时必须拒绝，不能产生第二次业务变更。

待处理回执：

```json
{
  "protocolVersion": 1,
  "appId": "example-business",
  "userId": "user-b",
  "actorId": "user-b",
  "operationId": "4b7f85b8-2760-4aad-b705-42e143914ba8",
  "id": "work-item-42",
  "state": "pending",
  "code": ""
}
```

`state` 只接受 `pending/succeeded/rejected`。`code` 是可选、最长 64 字符的结果码，缺省空串。成功时必须增加 `item`，ID 与目标一致：仍有查看权时返回第 4 节完整 `upsert`；因成功改派等操作失去查看权时返回 `revoked`；来源明确删除时返回 `deleted`。`upsert/deleted` 的内容版本不得低于 `expectedVersion`。实际产生内容变化时应返回更高来源版本；合法无变化成功可保持同一版本和相同内容。

成功与撤权可以同时发生。例如来源完成改派后返回以下 `item`，外层仍为 `state: "succeeded"`：

```json
{
  "kind": "revoked",
  "id": "work-item-42",
  "access": { "version": 32, "ttlSeconds": 0, "canView": false }
}
```

来源必须向原 `userId + actorId` 保留查询自己那笔操作最小结果的能力；这不等于继续授予任务查看权。撤权/删除回执不能附带不可读标题、人员或其他内容。客户端操作回执的 `sourceVersion` 固定取该操作成功确认时 `item.version`，不取绑定记录后来同步到的全局最新版本；`pending/rejected`，以及成功但只返回 `revoked` 而没有内容版本时为 `null`。因此失权后反复查询旧收据，不会看到他人后续更新带来的版本变化。

被拒绝时返回 `state: "rejected"` 和稳定业务 `code`，例如 `SOURCE_VERSION_CONFLICT`；它是确定结果，不代表网络错误。`pending` 或 `rejected` 不更新缓存的业务字段。业务结果待确认时不得在本地先改成完成或展示已保存。

### 5.4 `POST /operations`

在公共请求信封中增加：

```json
{
  "operationId": "4b7f85b8-2760-4aad-b705-42e143914ba8",
  "id": "work-item-42"
}
```

响应与 `/commands` 回执结构完全一致。来源必须根据同一操作账本查询，不能根据当前任务状态猜测某个请求是否执行；也不能因任务现在已经完成，就把任意操作编号判成成功。

任务端会先持久化 `pending` 收据，再发出 `/commands`。网络断开、超时或不合规响应都可能发生在源端已经提交之后；此时保留原 UUID 查询 `/operations`，或以完全相同 UUID、预期版本和命令重试 `/commands`。禁止为了“重试”生成新 UUID、偷偷换成新版本或自动覆盖冲突。来源尚未收到原请求时也应有确定的处理策略，允许同 UUID 安全重发，不能无限挂起且永远无法恢复。

来源确认账本中不存在此请求时返回 `state: "pending", code: "OPERATION_NOT_FOUND"`，仍须准确回传原操作号和任务ID。任务端先验证回执，再从持久化收据取原UUID、原版本和原命令，补发一次；刷新页面后同样可恢复。普通 `pending` 仅查询，不补发；已确认的终态不重发。来源仍须在每次补发时重新授权并按UUID幂等执行。符合协议但超过来源业务字段上限等确定失败，须持久化 `rejected` 收据，不能用HTTP错误冒充结果不明。

任务端已确认的 `succeeded/rejected` 是终态，后续重复命令在验证原请求指纹后直接返回本地收据，查询接口则校验同一 `userId + actorId`；不先调用 `lookup`，也不要求仍有任务查看权。未决查询直接请求来源 `/operations`；同 UUID 的未决命令重试直接重发原命令，由来源先查询账本并决定结果，不能要求先取得已因原操作丢失的内容查看权。返回客户端仅有操作编号、状态、结果码、本地任务 ID 和该操作确认的来源版本或 `null`，不附任务内容，终态版本不随其他同步变化。

新的用户意图在重新读取并确认后使用新 UUID。双方不应随意清空操作账本，否则会失去跨网络重试的幂等保证。

### 5.5 `POST /locate`

在公共请求信封中增加 `{ "id": "work-item-42" }`。响应示例：

```json
{
  "protocolVersion": 1,
  "appId": "example-business",
  "userId": "user-b",
  "actorId": "user-b",
  "id": "work-item-42",
  "locateId": "contract-review:42"
}
```

必须匹配目标 `id`，`locateId` 是非空、最长 512 字符的不透明定位标识。任务后端只返回 `appId + locateId`，不返回或执行来源提供的任意 URL、HTML、脚本。2026-12-01 已在源码补齐任务端和桌面Portal转发，目标来源页面仍须解析该标识、再次校验查看权并回执；见第9.1节。

## 6. 任务管理对客户端提供的 API

以下路径前缀均为 `/api/task-management`。所有接口沿用原平台登录和写请求保护，用户与操作者从认证中间件获取；客户端不传 `userId/actorId` 代选身份。

| 方法与路径 | 请求 | 成功结果（均包含 `ok: true`） |
| --- | --- | --- |
| `GET /external-task-sources` | 无请求体 | `protocolVersion: 1`、启用来源的 `sources: [{appId,name,syncedAt}]`；列出来源不等于授予任务权限。 |
| `POST /external-task-sources/{appId}/sync` | `{}` 或 `{"reset":true}`，只允许此布尔字段 | `items: [{sourceTaskId,taskId}]`、`hasMore`、本地同步 `version`。这是同步映射结果，不能把它当作可读内容列表。 |
| `POST /external-task-sources/{appId}/lookup` | `{"ids":["来源ID"]}` | 当前有效可读映射 `items: [{sourceTaskId,taskId}]`；撤权、删除和立即过期项不返回可读映射。 |
| `POST /external-task-sources/{appId}/renew` | `{}` 或 `{"after":"0"}` | 本次身份已发现任务的授权续查；每页至多100个，返回 `hasMore/nextAfter`。包含过期租约，仍由来源重新判断权限；不读取其他用户／操作者的ID。 |
| `GET /external-task-sources/{appId}/tasks?after=0` | `after` 为非负本地任务 ID，小于 `2^63` | 最多 100 个已授权缓存任务、`hasMore`、`nextAfter`；继续分页使用返回的 `nextAfter`。 |
| `POST /external-tasks/{taskId}/commands` | 必须且只包含 `operationId/expectedVersion/command` | `operationId/state/code/taskId/sourceVersion`；`sourceVersion` 是该操作固定结果版本，无已确认版本时为 `null`。 |
| `POST /external-task-operations/{operationId}/refresh` | `{}` | 同上；仅能查询同一 `userId + actorId` 的收据。 |
| `GET /external-tasks/{taskId}/operations` | 无请求体 | 当前用户／操作者的待核对收据 `items`，最多100个，不附带任务内容。用于关闭详情再打开后的恢复；改派失权后也仅能查询自己的最小操作结果。 |
| `POST /external-tasks/{taskId}/locate` | `{}` | `appId/locateId`。 |

任务序列化包含 `recordOrigin: "external"` 及 `external` 元数据：`appId/sourceTaskId/sourceName/sourceVersion/status/statusLabel/syncedAt/accessExpiresAt/capabilities/sourceCreatedAt/sourceUpdatedAt`。`external.status` 保存来源五态，来源 `not_started` 在本地兼容流程列存为 `processing`，消费者应使用明确的来源状态元数据理解来源语义。来源创建时间不等于缓存记录首次落库时间。

`GET` 缓存任务不发起来源网络请求，也不会续租；租约到期即隐藏内容或保持既有位置的不可读占位。来源停用后同样不可读取，不能以管理员权、旧来源字段或本地持久缓存兜底放行。普通任务详情、搜索和工作区的实时内容读取必须经过该来源权限门禁；已经获准保存的个人永久快照按第7节的独立规则读取。

字段编辑和状态操作必须调用专用 `/external-tasks/{taskId}/commands`。普通 `/tasks/{taskId}` 更新、原生完成/终止/重启、全局删除、权限配置或直接改库，不是外来任务的备用写通道。可读引用的位置整理仍按本地目标位置和布局版本授权；它不修改来源业务任务，也不增加任何人查看来源内容的权利。

普通 `TaskTreeNode` 中的失效外来引用，可由有本地结构管理权限的人单个或批量移除，以清理已无法访问的占位。日期/合集也通过 `todo_node_actions` 的 `remove` 支持清理当前用户已经保存的失效外来引用：在锁定的个人布局内核对位置存在、未隐藏且不是本体，继续保留布局版本、身份和结构检查。只有被明确选中的真实引用可使用该例外，不能据此操作任意来源任务或自动入口。

上述移除只清理当前有权管理的引用位置，不恢复内容读取、复制或移动权限，不删除来源业务本体。审计使用脱敏内容，不把失权任务的旧标题复制进本地历史；读取布局时也须遮蔽失权外来祖先在旧布局中的标题，不能因携带父路径泄露内容。

## 7. 操作时序、缓存失败和归档

一次新命令的时序是：解析固定 UUID 与命令 → 向来源 `lookup` 刷新任务和授权 → 检查可见性、能力与 `expectedVersion` → 事务内保存 `pending` 收据 → 事务外调用来源 `commands` → 校验回执 → 事务内应用成功快照并保存收据。网络调用不持有工作区数据库锁。

定位与新命令都先执行来源 `lookup`；即使本地租约尚未到期，也要重新核验。已提交操作的回执按原 `userId + actorId` 授权：改派后失去内容可见性仍可查询自己操作的最小结果，不能凭其他人的操作编号查询，更不能附带已经不可读的任务内容。缓存暂时失败不延长租约，不回写乐观业务状态，也不清理用户位置。

完成归档沿用后续已实现的永久快照规则：首次同步已经完成的历史任务只建立缓存，不补历史归档；已见过的非完成任务接受更高版本并真正变成 `completed` 时，调用现有完成归档钩子。只为本次已核验来源授权的创建人／负责人保存快照，同人去重；已有收录（含回收站）不重复、不移动。待确认和终止不触发自动完成收录；原任务重启、修改或删除不改首次快照及独立附件。

快照与实时缓存权限不同：本人已经获准保存的快照可按个人归档权限保留查看，不再依赖来源的实时租约；主管代看和操作者代理不能据此读取他人的外部快照。不能把某个用户的来源租约用于替其他人保存。没有 GET 扫描历史完成任务补写归档的流程。这段取代本文早期“实时引用”的说明。

常见任务端错误：

| HTTP / 错误码 | 含义与处理 |
| --- | --- |
| `401 USER_REQUIRED` | 登录或 Bearer 不可用，走现有登录恢复。 |
| `403 EXTERNAL_ACCESS_DENIED` | 来源 HTTP 401/403 拒绝当前身份，该来源的当前身份租约已过期，同步 generation 已提升，旧响应不能恢复授权。 |
| `403 EXTERNAL_ACTION_FORBIDDEN` | 来源当前能力不允许命令或字段；不能改走原生接口。 |
| `403 EXTERNAL_LOCATE_FORBIDDEN` | 无定位能力或能力对应的内容版本已过期。 |
| `404 TASK_NOT_FOUND` | 无本地外来映射、已删除或无当前可见权；不暴露更多任务信息。 |
| `409 EXTERNAL_VERSION_CONFLICT` | 新命令的预期来源版本过期；刷新、核对后由用户决定新的操作。 |
| `409 EXTERNAL_VERSION_REUSED` | 同一来源内容版本复用了不同内容，需修复来源版本生成。 |
| `409 EXTERNAL_ACCESS_VERSION_REUSED` | 相同授权版本改变了查看权或能力集合。 |
| `409 EXTERNAL_OPERATION_REUSED` | 同一 UUID 对应不同请求；恢复原请求，不能复用该 UUID 发新命令。 |
| `409 EXTERNAL_SYNC_CONFLICT` | 另一轮同步已更新游标，或来源拒绝已使本次响应失效；重新获取来源结果。 |
| `502 EXTERNAL_CONTRACT_INVALID` | 来源信封、快照、分页或回执不符合契约；不应用不合规响应。 |
| `503 EXTERNAL_RESULT_UNKNOWN` | 网络调用结果未确认，命令要保留原 UUID 查询/重试。 |
| `503 EXTERNAL_SOURCE_UNAVAILABLE` | 来源非认证 HTTP 错误；不推断命令失败或删除任务。未接入/停用的来源也使用此码，HTTP 为 404。 |
| `503 EXTERNAL_SOURCE_CONFIG` | 受信配置中的地址不合法，由运维修正。 |

## 8. 概念调用示例

以下使用不可解析的示例域名和占位 token，仅说明接口形状；开发联调使用隔离环境和正常平台登录。不要将真实 token 写入文档、日志、命令历史或版本库。

```bash
curl --request POST \
  'https://task-management.platform.example/api/task-management/external-task-sources/example-business/sync' \
  --header 'Authorization: Bearer <平台会话TOKEN>' \
  --header 'Content-Type: application/json' \
  --data '{}'

curl --request POST \
  'https://task-management.platform.example/api/task-management/external-tasks/123/commands' \
  --header 'Authorization: Bearer <平台会话TOKEN>' \
  --header 'Content-Type: application/json' \
  --data '{"operationId":"4b7f85b8-2760-4aad-b705-42e143914ba8","expectedVersion":12,"command":{"action":"update","fields":{"dueDate":"2026-11-21"}}}'

curl --request POST \
  'https://task-management.platform.example/api/task-management/external-task-operations/4b7f85b8-2760-4aad-b705-42e143914ba8/refresh' \
  --header 'Authorization: Bearer <平台会话TOKEN>' \
  --header 'Content-Type: application/json' \
  --data '{}'
```

示例 `123` 是同步/查询返回的本地 `taskId`，不是来源 `work-item-42`。`12` 是 `external.sourceVersion`，不是工作区 revision、布局版本或本地 `TaskItem.version`。

## 9. 接入验收与当前边界

来源接入前至少覆盖这些情形：同 ID 重复同步不重复建任务、同来源版本不同内容整页拒绝、分页/游标并发、来源 403 后迟到响应不能恢复授权、各主体授权隔离、代理身份核对、到期隐藏、单人撤权与全局删除区分、管理员不能绕过、旧内容不覆盖新内容、能力随版本失效、来源操作再次鉴权、固定 UUID 成功/拒绝/待处理、提交后网络超时恢复、回执目标不符、改派失权后最小回执、终态回执版本不随全局内容更新、外来父节点标题不写入可独立读取的本地历史、普通节点及日期/合集失效引用移除但无读写/复制/移动扩权、失权祖先旧布局标题遮蔽、布局保留、首次历史完成不归档与后续完成转变归档、来源停用和定位返回不透明 ID。

验证分阶段进行，以下结果不能合并描述成“最终版本重新通过全量”：

| 阶段 | 结果与范围 |
| --- | --- |
| 隔离 PostgreSQL 完整迁移 | 迁移至 `0077_external_task_foundation` 通过；日志 `/tmp/task-external-migrate-20261116.log`。没有对生产数据库执行迁移。 |
| 最后窄范围安全补丁前的 PostgreSQL 全量 | 1069 项通过，334.750 秒；含原生任务回归和当时的外来任务测试。日志 `/tmp/task-external-full-postgres-20261116.log`。 |
| 后续 PostgreSQL 专项 | 48 项通过，包含 45 项单元/集成及 3 项真实并发；此后仍补充窄范围安全修复。 |
| 后续 PostgreSQL 定向回归 | 184 项通过，46.877 秒；之后又补充失权外来祖先旧布局标题遮蔽。日志 `/tmp/task-external-final-postgres-20261116.log`。 |
| 最后读取权限补丁后的 PostgreSQL 回归 | 115 项通过，33.540 秒；覆盖外来协议、真实并发、失效引用移除、个人工作及主管代看、工作区查询、加载与主树。真实 GET 确认失权标题不会返回，可读子项保留，读取不修改原布局。日志 `/tmp/task-external-final-read-postgres-20261116.log`。 |
| 最终 Django 检查 | `manage.py check` 无问题；`makemigrations --check --dry-run` 无模型与迁移差异。 |
| 本文静态检查 | 12 个 JSON 示例可解析，10 个本地引用目标存在，差异格式检查通过。 |

以上为隔离环境的代码和数据库验证，没有注册真实生产来源、进行生产 Provider 联调或正式部署。各阶段测试存在重叠，不累计作为独立用例总数；最后补丁完成了对应范围回归，没有重新运行全量。

2026-12-01 任务端新增如下能力，尚未正式部署：

- 登录验证完成后按来源独立分页同步；页面可见时每30秒及重新回到页面时刷新。同步后分页调用 `renew`，即使增量为空也能重新核验已发现任务的权限。一个来源失败不阻塞其他来源；退出或更换身份后丢弃旧结果。后台无人打开时不做全员轮询。
- 详情中的“来源系统操作”只开放当前租约允许的 `complete/terminate/reopen` 和字段修改。字段仅发送变化的 `title/assignee/startDate/dueDate`；负责人复用本应用可用人员目录，来源仍必须核验目标人员能否接收，协议1不支持部门负责人。编辑有未保存保护，不改写本地任务字段接口。
- 来源确认成功才刷新业务状态。未确认结果保留同一操作 UUID，提供“核对结果”；关闭后再打开读取自己待核对的收据。来源明确拒绝与版本冲突保留错误，不显示假成功。
- 首次同步得到的任务会刷新任务池；已建立节点的位置仍保留。停止来源后刷新实时缓存的可见性。客户端按钮按租约过期禁用，实际请求由服务端再次鉴权；实时撤权经轮询／下次请求生效，不声称有即时推送。

开发管理项目任务适配器和隔离试点已完成，仍无webhook、来源注册UI或生产试点。协议1没有新接收／预计日期／延期审批／部门负责人／向来源登记进度的完整契约，这些能力不能套用本地工作流。来源数据量较大时，接入方需利用游标和按需查询控制请求量；同步单页上限200项（开发管理主动限制为50项）、查询／续租每页100项、缓存列表每页100项及最长300秒租约仍是边界。

### 9.1 桌面首页定位协议

1. 任务端调用 `locate` 得到 `appId + locateId`，向父页面发送 `mj.task.locate.open`，携带随机 `requestId`。不接受任意URL。
2. Portal 只信任实际挂载的同源任务 iframe，检查目标为启用且同源的注册应用，复用其标签页；需要替换旧标签时沿用未保存确认。手机端和任务系统独立打开时不使用桌面 iframe 定位。
3. Portal 向目标 iframe 发送 `{type:"mj.task.locate", requestId, appId, locateId}`。为兼容页面加载，每300毫秒重发同一个请求；目标必须按 `requestId` 去重，不能重复执行路由或重复提示未保存。
4. 目标独立检查登录、业务查看权、未保存内容和定位结果，定位成功后回复 `{type:"mj.task.locate.result", requestId, ok:true}`；失败回复 `ok:false` 及可展示的 `message`。双方校验 `origin` 和 `event.source`，不能只检查消息字段。
5. Portal 只把目标的最终回执转给任务端，打开标签页本身不表示成功。14秒未回应返回超时；取消时发送 `mj.task.locate.cancel`，目标应取消尚未完成的定位。任务端卸载也取消请求，不让延迟结果跳转。

当前 Portal 端、任务端及开发管理真实目标页面已完成上述处理。开发管理只接受 `project-task:<ID>`，通过现有任务／项目详情接口重新鉴权后打开任务详情；正在编辑时拒绝覆盖。其他目标应用仍须实施第3～5步。开发管理隔离HTTP和浏览器验证不代表生产已发布或其他系统自动接通。

实现入口：

- [协议校验](../backend/task_management_api/external_task_contract.py)：来源快照、能力、命令和字段边界。
- [受信来源传输](../backend/task_management_api/external_task_provider.py)：配置、认证转发、响应信封、超时及大小限制。
- [同步与操作服务](../backend/task_management_api/external_tasks.py)：映射、租约、游标、版本、回执、归档与定位。
- [客户端 API](../backend/task_management_api/external_task_views.py) 与 [URL](../backend/task_management_api/urls.py)。
- [模型](../backend/task_management_api/models.py) 与 [0077 迁移](../backend/task_management_api/migrations/0077_external_task_foundation.py)。
- [完成归档既有规则](cycle-filter-and-archive-workflow-2026-11-13.md)、[工作计划手工收录](manual-work-plan-intake-2026-11-12.md)。
