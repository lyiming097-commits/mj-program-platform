# 售前独立任务接口与隔离数据库

> 本文记录 11 月 3 日首次隔离开发。11 月 5 日已按授权完成后端正式迁移与更新，并补齐人员工作量、附件及表头；最新状态见 [任务与工作量预览](presales-tasks-preview-2026-11-05.md)。下文未发布等描述保留为当时的验证记录。

## 本轮交付

按任务管理截图实现后端，使用已有三份模型定义，补齐迁移、业务接口和测试。桌面「任务管理」已接入这些接口，并完成隔离浏览器测试。统一前端预览仍访问生产 API，因此不会自动访问本轮隔离库；生产接口未发布时，页面提示任务服务尚未就绪并提供重试，不显示虚构任务或统计。

| 截图中的功能 | 后端实现 |
| --- | --- |
| 任务台账 | 新建、分页查询、详情、修改、软删除 |
| 关键词搜索 | 匹配任务标题、任务编号、项目名称、执行人姓名 |
| 筛选 | 项目、任务进度、优先级、执行人；同时支持分类及紧急程度 |
| 台账列 | 任务、项目、分类、优先级、执行人、计划开始/截止、归属周、进度、实际工时、审核结果 |
| 工时 | 当前有效登录人员登记、本人作废、有效记录求和、防重复提交 |
| 审核 | 提交、指定审核人通过/退回、提交人撤回，保存每次提交快照和意见历史 |
| CSV | 导出同一授权范围及筛选下的全量任务，支持中文 Excel，防公式注入 |
| 汇总卡片 | 任务总数、已完成数、完成率、有效实际工时 |
| 统计表 | 各组任务数、已完成、进行中、待审核、完成率和实际工时 |
| 周期 | 月度四周、指定月份、季度、年度 |
| 分组 | 周、任务负责人、方案负责人、业务员、项目、项目性质、任务分类、优先级、紧急程度、任务进度 |

截图中的“需求调研、空间设计、技术方案、渲染、投标支持”已加入任务分类。模型已有的方案设计、深化设计、平面设计等分类继续保留。截图姓名和业务样例未写入数据库。

## 桌面前端与预览

- 入口：迈杰服务2 → 售前服务 → 任务管理（`/after-sales-2/presales/?tab=tasks`）。任务组件按需加载，手机仍使用原项目页面，手机首次打开不请求任务接口。
- 台账：关键词、项目/进度/优先级/负责人筛选、分页、宽表内部横向滚动、CSV 导出。筛选、周期、统计维度和分页使用独立的 `task*` URL 参数，保留项目列表与项目统计的 URL 状态。
- 任务详情复用平台抽屉：新建、查看、修改、软删除，以及开始、暂停、继续、取消、重新打开和完成/提交审核。项目创建后不可修改；人员来自已有员工目录，保留姓名、ID、全拼和首字母搜索。
- 工时按当前有效身份登记/作废本人记录，失败保留输入和请求编号；重复提交沿用同一 `requestKey`。审核只向指定审核人显示通过/退回，原提交人可撤回，展示姓名快照、意见历史和提交快照。审核响应补充模型已有的 `submittedName`、`decidedName`，无新迁移。
- 统计支持月度四周、月份、季度、年度和十种维度。全期统计不受台账分页限制，台账不受统计周期限制；错误和空结果分别展示。
- 修改/工时/审核草稿覆盖抽屉关闭、页面导航、内容页签、浏览器返回与刷新保护；保存中禁止离开。桌面窗口缩窄时保留已打开的草稿抽屉，不增加手机任务入口。409 保留输入并冻结写入，确认放弃后重新读取，不自动覆盖他人版本。成功写入后的详情读取失败只重读，不重复写入。

统一预览入口：`https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2`，使用原平台登录后进入上述任务页。仅选择工作区前端；保留生产 API、原业务权限和审计。本轮没有正式部署前端或后端，也没有给生产库执行任务表迁移。当前预览可以检查页面和不可用状态，完整数据操作尚待后端正式发布；本轮完整流程验证使用隔离浏览器模拟接口和独立 PostgreSQL 后端测试。

本轮前端代码：`frontend/src/presalesTasksApi.js`、`components/PresalesTaskWorkspace.vue`、`components/PresalesTaskDrawer.vue` 和 `presales-tasks.css`，由已有 `PresalesWorkspace.vue` 挂载。任务组件样式均限定在新任务页面与抽屉内。

## 隔离环境

- PostgreSQL 容器：`mj_after_sales_2_postgres`。
- 本轮专用数据库：`after_sales_2_presales_dev_20261103`，与正式库为不同数据库，共享 PostgreSQL 实例。
- 表：`presales_tasks`（34 字段）、`presales_work_logs`（17 字段）、`presales_task_reviews`（22 字段）。
- 迁移：`0032_independent_presales_tasks`，已在隔离库执行；继承应用已有迁移基线。
- 专用库三张业务表初始化为空。测试使用 Django 临时测试库 `test_after_sales_2_presales_dev_20261103`，测试结束销毁。
- 正式库 `after_sales_2_db` 和原测试库 `test_after_sales_2_db` 未执行本轮迁移；本轮未发布服务。

仓库根目录使用以下命令。包装脚本固定隔离库名称，通过容器信息读取当前数据库地址，凭据仅在子进程环境中传递。

```bash
/usr/bin/python3 apps/after-sales-2/scripts/presales-isolated.py check
/usr/bin/python3 apps/after-sales-2/scripts/presales-isolated.py showmigrations after_sales_2_api
/usr/bin/python3 apps/after-sales-2/scripts/presales-isolated.py migrate --noinput
/usr/bin/python3 apps/after-sales-2/scripts/presales-isolated.py test after_sales_2_api.test_independent_presales_tasks --noinput
```

这些命令用于管理和测试隔离库，不启动公开 HTTP 服务。接口已注册到工作区后端路由，生产 API 尚未发布这些接口。

## 提交与本机备份（2026-11-03）

提交前再次查询确认：三张表仅存在于专用库 `after_sales_2_presales_dev_20261103`，字段数分别为 34、17、22，当前业务记录均为 0；0032 迁移记录存在，正式库 `after_sales_2_db` 没有这三张表。数据库容器的数据目录 `/var/lib/postgresql/data` 挂载命名持久卷 `mj_program_after_sales_2_postgres_data`，不依赖容器可写层。

本机备份目录：`.local/backups/after-sales-2-presales/20261103T103451Z/`（不加入 Git）。

- `after_sales_2_presales_dev_20261103.dump`：隔离库的完整 PostgreSQL custom 备份，含结构、数据和迁移记录。SHA-256：`1cb10f59c41c4ee27d2dd9183376e9933c29233b73521add1d4ed437c746a60f`，校验信息另存 `SHA256SUMS`、`backup.json`。
- 已将该文件实际恢复至新建临时数据库，复核三张表、字段数量和 0032 迁移记录后删除临时库。结果保存在 `restore-verification.txt`，原隔离库未改动。
- 按用户要求，只提交迈杰服务2任务代码，共享依赖暂不提交。所需的 7 个 `packages/platform-ui/src` 文件完整快照保存为 `shared-ui-dependencies.tar.gz`；`shared-ui-dependencies.json` 保存各文件哈希和原基线，已跟踪文件差异另存 `shared-ui-tracked-changes.patch`。
- 共享文件为 `PlatformSelect.vue`、`PlatformDatePicker.vue`、`PlatformTableFilterMenu.vue`、`picker-dom.js`、`PlatformSearchSelect.vue`、`PlatformDetailDrawer.vue` 和 `index.js`。当前工作区使用这些依赖通过前端测试和构建；从单独任务提交检出时，仍需恢复该快照或等待对应共享组件提交后再构建。

Git 中的 0032 迁移可在新的隔离环境重建表结构；实际数据需使用数据库备份恢复。恢复只面向新建的隔离库，不覆盖生产库。以上是同机备份与持久化确认，不代表异地备份或正式发布。

## 授权、并发和审计

沿用迈杰服务2管理端业务角色及有效用户的 CRM 项目范围；三类现有管理角色可维护其授权范围内的售前任务。任务指派本身不授予模块权限，微信渠道无法使用这些管理端接口。所有详情、写入、选项、统计和导出均检查项目可见范围。

新指派的执行人、审核人通过 Auth 正式组织接口验证，并保存服务器取得的姓名快照。工时贡献人来自当前有效身份，客户端不能指定其他贡献人。代理操作同时记录有效用户及实际操作者。

修改、删除、状态流转、登记/作废工时都要求任务的 `expectedRevision`。缺失、类型不正确或版本过期返回 409；冲突后应重新读取并核对，不自动替换版本重试。同项目写入取得项目行锁，随后取得任务行锁，避免子任务与完成操作互相竞态。工时登记有独立幂等规则。

业务操作写入现有项目事件表，包括任务 ID、编号、版本、状态及操作人员。审核另保留提交快照、审核意见和决定时间。

## 接口

统一前缀为 `/api/after-sales-2/presales/tasks`，沿用现有登录和同源写入中间件。

| 方法 | 相对地址 | 功能 |
| --- | --- | --- |
| GET | 空 | 分页任务列表 |
| POST | 空 | 创建任务 |
| GET | `/options` | 授权项目、已有任务执行人、状态/分类/优先级等选项 |
| GET | `/statistics` | 周期与多维统计 |
| GET | `/export` | CSV 导出 |
| GET | `/{taskId}` | 详情，含工时、审核历史、完成快照 |
| PATCH | `/{taskId}` | 修改任务 |
| DELETE | `/{taskId}` | 软删除任务 |
| POST | `/{taskId}/transition` | 状态与审核操作 |
| GET | `/{taskId}/work-logs` | 工时历史，含作废记录 |
| POST | `/{taskId}/work-logs` | 登记工时 |
| DELETE | `/{taskId}/work-logs/{logId}` | 作废本人工时 |

人员选取继续使用已有 `GET /api/after-sales-2/employees/directory`。

### 列表和筛选

查询参数：

| 参数 | 说明 |
| --- | --- |
| `page` / `pageSize` | 默认 1 / 20，单页最多 100 |
| `search` | 任务/项目/执行人关键词 |
| `projectId` | 所属售前项目 ID |
| `status` | `not_started / in_progress / pending_review / completed / paused / cancelled` |
| `priority` | `critical / urgent / normal / low` |
| `assigneeUserId` | 执行人稳定用户 ID |
| `category` | 中文分类值，取自 options |
| `urgency` | `一般 / 紧急 / 非常紧急` |

响应为 `{ok, total, page, pageSize, items}`。每条包含模型业务字段、`revision`、`projectName`、`actualHours`、`weekKey/weekLabel`、`statusLabel`、`priorityLabel`、`reviewStatusLabel`、`currentReviewId`。工时以十进制字符串返回。

### 创建和修改

示例中的 ID 需换成隔离环境真实项目及 Auth 有效人员。

```json
{
  "projectId": 123,
  "title": "总体空间概念方案",
  "description": "整理功能分区与空间方案",
  "category": "空间设计",
  "priority": "critical",
  "urgency": "紧急",
  "assigneeUserId": "有效钉钉用户ID",
  "requiresReview": true,
  "reviewerUserId": "有效审核人ID",
  "plannedStartDate": "2026-11-04",
  "plannedEndDate": "2026-11-08"
}
```

创建返回 201 和 `{ok, item}`。任务编号、初始状态、版本、工时、审计和实际完成时间均由服务器生成。

PATCH 使用相同可写字段，并提供 `expectedRevision`。计划日期支持 `null`，结束日期不得早于开始日期。可以选填 `parentId`、`nodeId`、`roundId`；父任务和节点须属于同一项目，轮次须确实存在于指定节点，父子任务不可循环。任务创建后不能改项目。

需要审核时必须指定审核人。待审核、已完成、已取消任务不可直接改写；先撤回审核或重新打开。已完成/取消的项目下任务也不可继续修改。有未删除子任务时不能删除父任务。删除使用 JSON 请求体 `{"expectedRevision": 1}`，保留历史记录。

### 状态和审核操作

```json
{"expectedRevision": 1, "action": "start"}
```

| action | 起始状态 / 结果 |
| --- | --- |
| `start` | 未开始 → 进行中；记录实际开始 |
| `pause` | 进行中 → 已暂停 |
| `resume` | 已暂停 → 进行中 |
| `cancel` | 未开始/进行中/已暂停 → 已取消 |
| `reopen` | 已完成/已取消 → 进行中；保留审核历史，清除当前完成状态；祖先任务须已打开 |
| `submit` | 进行中 → 待审核；无需审核时直接完成 |
| `complete` | 无需审核的进行中任务 → 已完成 |
| `approve` | 指定审核人：待审核 → 已完成 |
| `reject` | 指定审核人：待审核 → 进行中，必须填写 `opinion` |
| `withdraw` | 原提交人：待审核 → 进行中 |

存在未完成且未取消的子任务时，父任务不能提交完成。提交时冻结任务快照和有效工时；待审核期间禁止改任务和工时；重新提交创建新的审核轮次，保留原意见。只有本次提交指定的审核人能批准或退回，管理员也不绕过指定审核人。

### 工时

```json
{
  "expectedRevision": 2,
  "workDate": "2026-11-04",
  "hours": "2.50",
  "note": "完成空间分区与初稿",
  "requestKey": "客户端生成的唯一请求编号"
}
```

工作日期使用 `YYYY-MM-DD`；单条工时须大于 0、不超过 24，最多两位小数。当前模型只限制单条工时，不限制跨任务全天累计。

同一任务、同一创建人、同一 requestKey、相同内容重试返回原记录（`replayed: true`），即使原 expectedRevision 已过期也不重复记账；同一 key 用于不同内容返回 409。首次登记返回 201 和 `taskRevision`，作废也返回新任务版本。作废保留原记录，后续汇总排除作废工时；更正采用先作废再登记。待审核、已完成和已取消状态禁止增减工时。

### 统计口径

示例：

```text
GET /api/after-sales-2/presales/tasks/statistics?period=four_weeks&year=2026&month=11&groupBy=week
```

- `period`：`four_weeks`、`month`、`quarter`、`year`；季度使用 `quarter=1..4`。
- `groupBy`：`week / assignee / solution / sales / project / nature / category / priority / urgency / status`。
- 支持与台账相同的搜索和筛选，统计取完整匹配范围，不受台账分页影响。
- 截图未给出详细口径，本轮按**计划开始日期**归属周期及周；月内第 1 周为 1–7 日、第 2 周 8–14 日、第 3 周 15–21 日、第 4 周 22 日至月末。
- 没有计划开始日期的任务仍在台账中；`unplannedCount` 单列其数量，不随意归入某个月份。
- 完成率 = 已完成数 / 任务总数 × 100，返回百分数，保留一位小数。
- 实际工时是周期内所选任务的**全部有效工时累计**，不是按工时发生日期重新截取；与台账 actualHours 口径一致。
- 业务员取现有项目 owner；方案负责人取售前立项 projectLeads.solution；项目性质按现有 CRM 快照或本地 projectInfo 读取。
- 多性质/历史多人方案负责人会使同一任务进入多个分组；总计去重，各组求和可能大于总计。
- 已软删除的任务及不可见/已删除项目全部排除。未开始、暂停、取消任务仍计入任务总数，除非通过 status 筛选排除。
- 返回 `summary`、`groups`、`dateBasis`、统计区间及 `unplannedCount`；区间结束日期为不包含的边界。

### 常用错误

| HTTP / code | 含义 |
| --- | --- |
| 400 `INVALID_JSON / INVALID_REQUEST / INVALID_FIELDS` | 请求或字段不正确 |
| 403 `APP_ACCESS_DENIED` | 缺少管理端模块权限或认证渠道不匹配 |
| 403 `BUSINESS_PERMISSION_REQUIRED` | 非指定审核人、非本人作废工时等 |
| 404 `TASK_NOT_FOUND / PROJECT_NOT_FOUND` | 不存在或不在授权范围 |
| 409 `REVISION_CONFLICT` | 版本缺失或过期 |
| 409 `IDEMPOTENCY_CONFLICT` | 同一个请求编号对应不同工时内容 |
| 409 `TASK_LOCKED / INVALID_TRANSITION` | 当前状态禁止该操作 |
| 409 `PARENT_TASK_LOCKED / TASK_CHILDREN_INCOMPLETE / TASK_HAS_CHILDREN` | 父子任务状态限制 |
| 503 `AUTH_ORG_UNAVAILABLE` | 组织目录不可用，不使用客户端姓名兜底授权 |

## 验证记录

- 隔离 PostgreSQL 已执行 0032，实际查询确认三张表及字段数量。
- PostgreSQL 专项 28 项全部通过，覆盖真实迁移、任务/工时/审核、有效身份与代理、真实 CRM 查询范围、快照、幂等、统计、CSV、输入边界，以及三项真实双线程并发测试；测试库清理成功。
- Django check 和 makemigrations --check --dry-run 通过；本轮文件 diff 空白检查通过。
- 原有售前排期、统计、权限和轮次专项合并回归中，有一项既存失败：test_all_selected_executors_get_tasks_and_removal_updates_every_consumer。该测试期待售前项目出现在结算关联列表，而 settlement_finance.related_projects 明确排除售前。已在临时源码副本移除本轮模型导入、路由和 0032 后复现相同失败；保留原有结算业务规则。
- 前端构建通过。`frontend/tests/presalesTasks.browser.test.mjs` 的 8 项浏览器测试通过，覆盖台账/筛选/分页/统计/导出、新建/编辑/流转/删除、工时/作废/失败重试、指定审核人、冲突保留输入、导航/返回/缩窄保护、保存中保护、写入成功但重读失败、过期搜索响应、404、1024 宽度无页面横向溢出及手机入口回归。
- 原有 `presalesStatistics.browser.test.mjs` 的 3 项测试与 `previewConnection.browser.test.mjs` 的 HTTP/HTTPS 预览连接测试通过；遮罩静态检查和共享遮罩 8 个浏览器场景通过。
- 截图位于仓库 `.codex-artifacts/presales-tasks/`：`ledger-desktop.png`、`ledger-1024.png`、`review-drawer.png`，使用明确的隔离测试数据，未写入业务数据库。
- 测试使用隔离数据与模拟 Auth/CRM 身份；未对真实生产账号执行业务写入。本轮不包含正式 API 的任务全流程验收或正式上线验收。
