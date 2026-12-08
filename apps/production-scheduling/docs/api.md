# 接口与独立模型

所有业务接口前缀 `/api/production-scheduling/`。使用平台会话／Bearer、同源写入保护及正式服务端 Auth 校验；查询、配置、导出、附件和办理均统一检查当前有效身份 `canUseSystemAdmin === true`。401 为登录失效，403 为缺少白名单资格，权限服务失败返回错误，不能复用旧授权。代理按目标身份能力判断。

健康接口 `/api/health/live`、`/api/health/ready` 及 App 下对应 health 仅作存活／数据库健康检查，不返回业务数据。

## 基础与配置

| 方法／路径 | 内容 |
| --- | --- |
| GET `bootstrap` | `session、access、workspace、preferences、integrations`（`ledgers` 暂留单行兼容值），不返回完整业务目录 |
| PUT `preferences` | `expectedVersion`；旧 `defaultLedgerId` 仅接收后丢弃，不参与查询 |
| GET/POST `ledgers` | 已退役，鉴权后返回 410 `LEDGER_PARTITION_RETIRED` |
| POST `ledgers/{id}` | 已退役，鉴权后返回 410 `LEDGER_PARTITION_RETIRED` |
| GET `access/people` | 实时有效组织目录及 `orgRevision`，仅办理人员选择所需时读取 |
| GET/POST `items` | 独立工艺物料目录；创建物料不会生成任务或库存 |
| GET `settings/process-routes` | 分页工艺物料候选 |
| GET/PUT `settings/process-routes/{itemId}` | 路线、工时及版本；首次保存版本 0 |
| GET/POST `permissions`、GET `permissions/directory` | 共享组织权限维护；不扩大白名单准入范围 |

## 车间与办理

| 方法／路径 | 内容 |
| --- | --- |
| GET/POST `workshops/configurations` | 查询／统一初始化四类车间与工序模板，POST 仅需 `operationId`；旧 `ledgerId` 忽略 |
| POST `workshops/configurations/{id}` | 车间办理参数与装配小组，版本校验 |
| POST `workshops/configurations/{id}/reorder` | 保留未选任务的全局排序位置 |
| GET `workshops/orders`、`board`、`export` | 原有排单分组、任务查询及 CSV 导出 |
| GET `workshops/sources`、`sources/{id}/issue-context` | 本地生产来源及下达工艺上下文 |
| POST `workshops/sources/{id}/issue` | 冻结实际路线及工时，校验用料事实与归属 |
| GET `workshops/tasks/{id}`、`tasks/{id}/schedule-context` | 按需详情、计划上下文 |
| POST `workshops/tasks/{id}/plan` | 原排单即时改期，触发 APS 基线版本变更 |
| POST `workshops/tasks/{id}/reports`、`handoffs` | 分批报工、交接及返工；历史事实不回退 |
| POST `workshops/tasks/{id}/feeding-plan`、`convert-routing` | 本地冻结用料归属、未执行历史路线转换 |
| GET/POST `workshops/production-sheets` | 生产任务单分页查询／草稿保存 |
| GET/POST `workshops/production-sheets/{id}` | 任务单详情／修改 |
| GET `workshops/production-sheet-candidates` | 按来源与车间查询候选；旧账套查询参数忽略 |
| GET `workshops/production-sheets/{id}/export`、`issue-context` | Excel 模板导出、下发上下文 |
| POST `workshops/production-sheets/{id}/issue` | 任务单成组下发 |
| GET `assembly/targets` | 本地产品及装配额度、齐料依据 |
| GET/POST `assembly/sheets`、`sheets/{id}` | 装配任务单分页、草稿保存和详情 |
| POST `assembly/sheets/{id}/dispatch` | 校验显式齐料和直接用料后下发 |
| GET `assembly/sheets/{id}/export` | 装配任务单 Excel 导出 |

任务单保存的 `ledgerId` 可省略，由 `taskId` 确定内部归属；旧客户端若显式提供不匹配的归属仍会被拒绝，任务与生产行绑定检查保留。

数量使用十进制字符串，最多六位小数；工资与工时金额字段沿用现有四位契约。业务写入沿用 `operationId` 和 `expectedVersion`，相同命令可重放，不同载荷不能复用操作 ID。路线下发另带 `routeSignature`，配置变化后需重新确认。原有 `procurementTaskId` 等兼容字段指向本 App `ProductionSource`，不能使用采购 ID 访问采购数据。

## APS

| 方法／路径（`workshops/aps/` 下） | 内容 |
| --- | --- |
| GET `context` | 共享实体资源、车间办理参考配置及超载发布能力（`ledgers` 返回空数组） |
| POST `tasks/query` | 执行任务分页、全局统计、草案投影与分组数量，20／50／100 |
| POST `production-sheets/query` | 已下达生产任务单和装配任务单分页，20／50／100 张 |
| GET `production-sheets/{kind}/{id}` | 按单查看标准表头、明细和实际执行任务，可指定 `planId` |
| POST `gantt/query` | 可视日期窗、待排池、草案覆盖和分页 |
| POST `gantt/calendar/query` | 单车间周历，完整每日计数及每日至多 5 条预览（本轮候选） |
| POST `gantt/pool/query` | 独立待排池；默认每页 20 条，支持续载及优先级／交期排序 |
| POST `capacity/query`、`exceptions/query` | 全部共享占用／筛选占用、风险及人工异常 |
| POST `resources/{id}` | 维护人数、每日工时、工作日历与确认状态 |
| GET/POST `calendars` | 每日覆盖、调整记录及可用人时 |
| GET/POST `transfers`、POST `transfers/{id}` | 借调分页、新增、修改或撤销 |
| POST `transfers/preview` | 只读影响预览，不改变可用产能 |
| GET/POST `plans`、GET/POST `plans/{id}` | 方案查询、新建空草案及保存已有草案 |
| POST `plans/{id}/auto`、`publish` | 自动排程（当前停用）、人工方案发布 |
| POST `exceptions`、`exceptions/{id}` | 异常登记、负责人、记录及关闭原因 |

查询参数使用 `workshop、q、state、page、pageSize、start、end、planId`；旧 `ledgerIds` 接收但不再分区，方案保存统一使用空范围。甘特包含钣金、木工、装配和电子车间。全部生产任务共同占用产能，筛选不释放其他任务占用。发布与原排单改期、报工共用本 App 事务、互斥和固定锁顺序；409 保留草案。人工发布不执行产能、工时、前后道、齐料日或交期检查，也不要求主管审批或风险原因。日期非法、空方案、越权、已开工／完成／锁定任务以及版本冲突继续阻止写入。

任务单查询接受执行任务列表的筛选和排序字段。默认 `sequence` 意为下达时间倒序，日期相同按单据 ID 排序。搜索匹配单号、合同、订单或任一明细的生产任务单号、货品编码和品名。返回 `items、page、pageSize、total、totalPages、groupMeta`。每项包含 `kind`（`production` 或 `assembly`）、单头、排程与执行汇总及 `source`（`sourceApp、externalId、sourceRevision`）。`locked` 额外支持 `partial`，`risk` 额外支持 `execution`。

按单详情返回 `lines`，每条明细带 `executions`。单据查询与详情使用 `planId` 投影当前草案。明细进度按完成行数汇总，数量和单位按明细显示。缺工时的剩余人时返回空值。

任务单及总任务只提供查看和甘特定位，定位不创建草案或加入任务。桌面仅在甘特任务属性或拖动确认表单逐任务加入／调整；保存仍使用 `POST plans/{id}`，携带 `operationId、expectedVersion` 及完整现有条目，只替换当前执行任务，其他条目保持不变。新建方案提交空 `items`；已发布方案不可编辑。

2026-11-27 候选移除 `POST master-tasks/include-preview`、`production-sheets/include-preview`、`plans/{id}/include` 和 `plans/{id}/restore`，以上路径返回 404，不能转入其他写入分支。整单、总任务、批量加入及复制／历史恢复不再提供。已有方案、条目、发布历史及审计数据保留，无数据库迁移；正式服务在本轮配套发布后移除这些路径。

电子车间随基础车间建立，工序来自自定义目录。自动排程继续停用；人工方案无需确认产能、补齐工时或主管风险审批即可发布。实际领料、报工、交接仍使用原办理约束。

### 甘特增量查询（2026-11-20，已正式发布）

`gantt/query` 新增可选 `includePool`，默认 `true` 保留旧页面行为；新页面传 `false`，`pool.items` 返回空数组，`pool.total` 仍返回符合条件的数量。时间轴、独立待排池及产能查询均返回 `planVersion`（未选择方案时为 `null`）。前端按方案版本及请求序号隔离响应，版本不一致时暂停编辑并提示刷新。

`gantt/pool/query` 接收已有查询字段及 `poolSort`（默认 `priority_due`，可选 `due`）。只返回未完整排程且未开工任务，响应为 `items、total、page、pageSize、totalPages、planVersion`。默认排序为优先级降序、产品交期升序、原顺序、ID；交期为空排最后。待排池不受时间窗限制，车间、搜索、排程及生产状态与时间轴共用；已下达但缺工时任务仍可显示和人工排程。

甘特和待排池任务批量增加：

| 字段 | 内容 |
| --- | --- |
| `sheetRefs[]` | 真实已下达单据关联：`id、kind、number、lineId、productionNumber`；数组渲染，不以名称、相同 SCRW 编号猜测关联 |
| `taskNumber` | 原执行任务的生产来源编号；历史任务无单据关联时明确展示 |
| `materialReadyDate` | 原任务事实中的预计齐料日，区别于产品交期 `due` |
| `dependencies[]` | 真实直接前／后道：`id、relation、name、workshop、workshopName、start、end`；日期反映当前草案 |

`capacity/query` 每个车间日期项增加 `isWorkingDay、calendarSource`（`base`／`override`）、`hasTransfer`。总占用仍覆盖统一工作区完整范围，`selected` 才随当前筛选变化；翻页或开关属性面板不改变总占用。`GET plans` 增加可选 `q` 名称搜索。

无模型迁移，不改变执行任务的唯一生产单据归属约束。数组接口及界面可展示多引用，但本轮不增加把一个执行任务重复归属于多张制造单的写入能力。验证、截图、兼容及后续事项见[甘特交付报告](gantt-ui-20261120.md)。

## 附件与未启用适配

- GET `attachments?objectType=workshop_task&objectId={id}` 查询附件，POST `attachments` 使用 multipart `objectType、objectId、file` 上传，GET `attachments/{id}` 下载；每个文件最多 25 MB。独立卷、随机存储键、SHA-256、下载鉴权和上传审计。
- 预留 POST `integrations/sources`、`integrations/receipts`，仅校验信封和回执数量顺序，始终返回 409 `INTEGRATION_NOT_CONFIGURED`。字段：`operationId、sourceApp、externalId、sourceRevision、ledgerId、sourceSignature、payload`；回执增加 `receivedQuantity、inspectedQuantity、qualifiedQuantity`。
- `workshops/tasks/{id}/warehouse-requests`、`workshops/warehouse-requests/{id}/receipt`、`assembly/sheets/{id}/warehouse-dispatch` 保留兼容路径，但未配置适配器时不能创建成功回执或仓储协同成功记录。
- 本轮没有开放服务间任务接入权限、后台同步 worker 或仓储发布，不把上述预留端点视为已接通。

本地模型仅保留车间所需的来源、产品、冻结材料需求／处置、生产行、实领与身份映射事实、执行及 APS 记录；没有采购合同、供应商、结算或采购库存集合业务。

## 任务列表增强（2026-11-17，候选）

`tasks/query` 保留原查询参数，增加以下可选字段。`state` 旧链接兼容，新页面分别使用两类状态。

| 字段 | 取值／规则 |
| --- | --- |
| `scheduleState` | 空、`none` 未排程、`partial` 日期不完整、`full` 已排程 |
| `executionState` | 空、`pending` 未开工、`running` 生产中、`done` 已完成；依据当前轮次真实报工 |
| `priority`、`locked` | 空或 `0/1/2`；空或 `true/false` 字符串 |
| `dueStart`、`dueEnd` | 可选 ISO 日期，包含边界；非法范围返回 400 |
| `risk` | 空、`any`、`overdue`、`delivery`、`hours`、`material`、`shortage` |
| `metric` | 空、`unscheduled`、`running`、`risk`；快捷统计筛选 |
| `sort` | `sequence`（默认）、`due`、`-due`、`priority`（高到低）、`hours`、`-hours`；空值末尾，任务 ID 最终稳定排序 |
| `group` | 空或 `order`；保持任务分页，跨页分组标注完整数量和本页数量 |

返回原分页字段，并增加 `metrics={total,unscheduled,running,risk}`（应用普通筛选、忽略 `metric` 和分页）、`groupMeta=[{id,total,pageCount}]`、`planId`。无记录也返回零统计。草案覆盖后再计算状态、风险、筛选和排序。行增加 `completedQuantity、effectivePlan、inDraft、draftChanged、draftChanges、riskDetails、canSchedule、scheduleBlockedReason`，数量仍为十进制字符串。

`material` 代表仓储事实不完整／已变化或装配齐料待核对；`shortage` 只用于有效实领事实确认的不足。列表预警不替代真实报工的材料校验。草案内新增的锁定可在发布前编辑；已生效锁定及真实执行限制保持。

`gantt/query` 增加 `focusTaskId`：在授权范围内按 ID 定位跨页任务，待排池可包含位于前 20 条之外的指定任务；返回 `focusedTaskId、focusMissing`，无可画日期的已完成任务另返回 `focusedTask` 供属性栏展示。前端用任务日期设置时间窗，不再用名称搜索代替定位。

桌面 URL 增加 `apsSchedule、apsExecution、apsPriority、apsLocked、apsDueStart、apsDueEnd、apsRisk、apsMetric、apsSort、apsGroup、apsColumns、apsFocus`。列显示只影响展示，不重置查询或页码。任务专用筛选不隐式限制其他视图。刷新保留相同列表节点和滚动，旧响应继续按请求序号隔离。


## 单车间周历查询（2026-11-20，已正式发布）

`POST /api/production-scheduling/workshops/aps/gantt/calendar/query` 接收既有甘特查询字段；`workshop` 必填且不可为空，取 `sheet / wood / assembly / electronics`。`start / end` 包含首尾日期，范围为 1 至 366 天。草案、搜索、独立排程／生产状态、风险等条件与现有查询一致。

返回 `start、end、total、planVersion、days、items、focusedTaskId、focusedTask、focusMissing`。

- `total` 为该车间时间窗内去重执行任务数，不是每日数量之和。
- `days[] = {date, total, taskIds}`：包括无任务日期，`total` 为当天完整数量，`taskIds` 至多 5 个。按优先级降序、交期升序（空值末尾）、原顺序、ID 稳定排序；定位任务优先保留在覆盖日期的预览中。
- `items` 为所有日预览 ID 的去重详情，沿用真实单据、材料及前后道摘要。跨日任务每天出现，但只加载一次详情。
- `focusedTask` 可包含未排、窗外或其他车间的真实授权任务，不计入当前车间 `total / days / items`；旧定位链接可据此切换目标车间及日期。不可见或不符其他筛选条件时返回 `focusMissing=true`。
- 使用只读一致性事务，一次准备候选事实，一次批量准备预览和定位详情，无逐日／逐任务查询；无新增模型迁移。

日内完整列表复用 `gantt/query`，传 `start=end=当天、includePool=false、focusTaskId=null、group=""、sort="calendar"`，并使用自己的 `page / pageSize`（20／50／100）。新增排序 `calendar` 为优先级降序、交期升序、原顺序、ID，其他排序默认行为不变。主周历不再按全局任务页码截断。

桌面 URL 增加 `apsCalendarView=week|fortnight|month|custom`、`apsCalendarDate=YYYY-MM-DD`。周从周一开始；双周连续 14 天；自然月补齐首尾周。`custom` 使用 `apsStart / apsEnd`。没有新视图参数的旧 `apsStart / apsEnd / apsZoom` 链接按原精确范围恢复；`apsZoom=day/week/month` 分别为原 7／14／30 天，不转成自然月。新范围或视图切换清理旧 `apsZoom`，保留业务筛选、方案和既有导航参数。

待排池、共享产能及全部写入接口兼容。车间是查看条件，发布仍使用整个方案的原有范围、权限、版本及幂等规则。周历前后端已配套正式发布；旧后端兼容提示仍保留，不走候选后端路由、不降级授权。


## 自动排程暂时停用（2026-11-20，已正式发布）

`GET workshops/aps/context` 新增 `scheduling={automaticEnabled,automaticDisabledReason}`。服务配置 `APS_AUTO_SCHEDULING_ENABLED` 默认 `false`；缺少新字段的旧上下文，桌面前端也默认关闭自动入口。

`POST plans/{id}/auto` 在当前策略下返回 HTTP **409**、`code=APS_AUTO_SCHEDULING_DISABLED`；补排、指定任务重排和旧成功 operationId 重放均拒绝，不写草案或投递记录。业务鉴权优先，未授权仍为 401／403。保留接口和算法，后续补齐资料、验收后才能受控恢复。

手工保存、拖动确认、甘特逐任务加入及发布继续使用现有写入接口。自动排程停用策略保持不变。负荷响应保留数值字段和 `confirmed`，仅已确认资源参与 `overloaded` 判断；客户端结合 `confirmed` 展示可用产能和工作日。

### 移除排程校验（2026-11-27，候选）

`POST plans/{id}/validate` 已移除并返回 404。甘特宽／窄工具栏和方案操作栏不再提供校验，历史校验结果不再渲染。`POST plans/{id}/publish` 接收原 `operationId、expectedVersion、reason`；`reason` 默认为空，选填，不需要主管审批。

发布不再计算共享负荷或执行产能确认、无工作日、超载、缺工时、前后道、预计齐料日、交期等综合检查。非空方案、日期完整及合法、方案范围、任务访问／执行归属、已开工／完成／锁定、基线和版本冲突、幂等及事务互斥继续生效。实际领料、报工和交接约束未调整。

新保存和发布方案的 `validation` 为 `{}`，新发布响应 `requiresOverride=false`。上下文 `canOverride=false` 仅保留旧字段契约，不代表审批能力。历史 `validation、overrideReason、history` 和已持久化命令回执不修改；已授权的历史幂等重放不再执行专用审批。移除了自动算法收尾对综合校验的调用，算法仍受既有停用策略阻止。无数据库迁移。

统一预览连接正式 API，配套后端尚未发布时，实际发布仍受正式旧规则约束；不会模拟成功或绕过正式服务。完整链路在隔离环境验收。



## 自制物料目录与本地工艺单位（候选）

新增 `/settings/process-materials` 分页／稳定标识详情／单位确认及 `/settings/process-material-sync` 状态／异步触发；原工艺编辑接口兼容。产品档案仅经官方服务 API 读取，缺单位、来源退出及冲突独立管理，不修改冻结执行事实。完整请求参数、状态、同步互斥、兼容迁移及发布边界见[物料同步接口与交付](process-material-sync-20261124.md)。
