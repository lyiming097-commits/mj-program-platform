# 采购任务管理后端接口

采购任务后端以 V2.3 原型为边界。Vue 默认调用真实业务接口，当前已接入链路及限制见 [前后端联调记录](frontend-backend-integration.md)。车间排单、报工交接和装配接口见 [车间 API](workshop-api.md)；采购结算、供应商往来读取和采购执行节点归档接口已接入真实后端，催办接口见 [任务系统 API](reminders-api.md)。

待发布权限契约为三级：`admin` 拥有全部业务、审批和设置；`supervisor` 拥有全部业务与审批；`purchaser` 拥有普通业务，无审批及设置。`access/me` 返回 `permissionsVersion: 3` 和 `capabilities.canApprove`，兼容 `reviewIntake` 反映真实审批能力。接单、各类采购合同、辅费先付后票、发票核验、付款受理/审批退回在端点及服务均独立校验，采购人员直接调用返回 403；付款登记、更正、作废、退款及撤回申请继续属于普通业务。详细授权和迁移见 [三级采购应用权限](two-level-permissions.md)。

2026-11-15 待发布供应商往来共享契约：查询忽略兼容参数 `ledgerId`，默认结算及合作约定不再必填账套；`summary.item.capabilities.sharedSupplierRelations=1` 标识共享后端。导入仍显式指定来源账套，历史查询和批次列表跨账套返回。字段、迁移及隔离验证见 [供应商往来共享](supplier-shared-20261115.md)。

## 运行与组织

内部需求支持逐行 `executionMode=product_flow|direct_purchase`、`entrySource=catalog|manual`，同单可混合产品和辅料，表头类型由服务端汇总为 `product_flow|direct_purchase|mixed`。含直接采购行的新建请求必须传 `submissionId`；旧整单请求保持兼容。审批分工、幂等及 `POST tasks/{id}/flow/direct-purchase` 见 [统一表单与明细分流](direct-purchase.md)。直接采购命令只接受辅料行；混合任务的产品正常办理 BOM、备料和装配，辅料服务端禁止产品操作。入库及可申请货款使用真实仓储回执。

Python 3.11、Django 5.2、DRF `>=3.16.0,<4`、PostgreSQL、psycopg、Gunicorn。产品档案物料和仓储只读同步各有专用管理命令 worker，不使用 Beat 或 Redis 业务队列；采购来源发布由仓储专用 worker 拉取。普通采购下推、内网来源及事实回流契约见 [采购与仓储协同接口](warehouse-collaboration-api.md)。根包保留原有平台接口、模型和 `0001`，业务模块统一归属 `procurement_management_api`，从 `0002` 扩展，`0003` 增加 PostgreSQL 组合外键、不可变内容触发器和配置锁记录。

模块职责：

| 模块 | 职责 |
| --- | --- |
| shared | Auth 到 DRF 的适配、严格输入、分页、错误、版本和快照导入编排 |
| access | 三级应用权限、Auth 人员和部门校验、对象范围 |
| catalogs | 外部基础资料快照，只读目录 |
| demands / tasks | 来源及明细、自动建任务、审批轮次、分工、来源修改与接收 |
| bom | 计算快照、分流校验、草稿复用与执行单保护 |
| purchases | 草稿、数量分配、合同版本、审批下单、到货跟进、退货 |
| inventory | 当前库存读取、占用与调拨计划、备库参数和确认 |
| production / warehouse | 最小生产草稿、外部生产状态及仓库回执 |
| workshops / assembly | 车间执行、任务日期计划、报工交接、装配单据、采购进度与仓储协同 |
| attachments / audit | 对象附件、下载授权、事务审计 |
| reminders | 单据授权内的人工催办、候选人员、办结、幂等命令与导出 |
| workbench | 事实读取投影、个人视图与工作区偏好 |

HTTP 层调用序列化器，再交给事务服务；查询、授权和业务变更分开。采购合同和 BOM 分流的服务继续按职责拆分，禁止跨 App 内部导入或直接访问其他数据库。



`POST bom-runs` 在 `liveInventory=true` 时接受 `planningScope=parts|production`，默认 `parts`。委外统一按我方供料展开，普通整件采购仍截断下级。`inventory` 增加 `planningScope`、全 BOM 净需求映射 `demands`；`rows[]` 包含委外件库存，并提供 `committedQuantity`、`reservedQuantity`、`extraCommittedQuantity`、`fixedStockQuantity`、`suggestedStockQuantity`、`suggestedOutsourceQuantity`、`sourceType`、`parentLineId`。`fixedStockQuantity` 表示历史已领用或在途、须保留的原库存计划，不能作为可重新分配的库存预算。

包含委外 BOM 的 `flow/preparation`（`action=parts|production`）须携带对应范围的 `inventorySignature`。服务端重新计算所选分支及上级库存抵扣；有效合同占用任务分配，不将回库另加一次。无加工缺口且无额外备库时仅保存库存计划，不要求供应商或日期。库存、BOM 或合同占用变化返回 409；历史子项超量返回 `MATERIAL_PLAN_EXCEEDED`，说明具体编码、已安排量及允许量，不自动改写历史。完整规则见 [委外供料与数量规则](outsourcing-supply.md)。

## 身份、范围与字段

当前工作树采用 [三级应用权限](two-level-permissions.md)：应用管理员 `admin` 拥有全部业务及设置权限，采购人员 `purchaser` 拥有全部业务权限但无设置权限。两级可办理所有业务单据，指定采购负责人、审批人等作为业务记录保留；设置、完整配置读取、账套维护、权限分配、工艺与工时维护仅应用管理员可访问。

API 前缀 `/api/procurement-management/`，沿用 Auth 令牌及同源写保护，不接受客户端伪造角色或代理。`access/me` 返回 `permissionsVersion=2` 和 `canUseBusiness`、`canManageSettings` 能力。Auth 的有效 `canUseSystemAdmin=true` 赋予 `admin`，代理按有效目标身份授权，实际操作者单独审计。普通账号须为在职启用人员；每种权限按部门、部门及下级、直接人员、排除人员计算，排除优先。组织不可用时拒绝访问。

全部业务读取、统计和导出共用两级权限范围；个人视图和个人偏好继续归当前用户。仓储来源事实只读；版本、账套一致性、库存、数量、归档和幂等约束不因权限收敛而放宽。合同审批实际人员使用 `reviewedByUserId`，`approverUserId` 保留指定人员；历史实际人员不推断。

## 通用契约

- JSON 字段为 camelCase；UUID、精确数量和金额以字符串传输，禁止用 JSON 浮点数提交金额或数量。
- 详情：`{ "ok": true, "item": { ... } }`。列表：`{ "ok": true, "items": [], "page": 1, "pageSize": 20, "total": 0, "totalPages": 1 }`。
- `pageSize` 默认 20，上限 100；业务列表支持 `ledgerId`。工作台支持 `ledgerId`、`q`，目录支持 `q`。
- 返回 `version` 为字符串。编辑和状态命令传 `expectedVersion`；409 后需重新读取并核对，不能自动换版本重试。创建新对象无需版本。
- 普通编辑不能写 `status`、审批结果或仓库数量；未知输入字段返回 400。
- 错误：`{ "ok": false, "code": "VERSION_CONFLICT", "error": "...", "detail": null }`。无权对象通常返回 404。应用权限不满足返回 403；指定人员作为业务记录保留，并校验其有效身份。
- 常见 409：`VERSION_CONFLICT`、`REVISION_CONFLICT`、`ORG_REVISION_CONFLICT`、`SOURCE_CHANGED`、`APPROVAL_INVALIDATED`、`CONTRACT_CHANGED`、`EXECUTION_LOCKED`、`RETURN_QUOTA_EXCEEDED`、`SNAPSHOT_CONFLICT`。
- 新接口使用下表地址，不带结尾 `/`。旧平台端点维持原格式。

所有输入字段、类型、默认值、枚举和必填约束见 [backend-api-inputs.json](backend-api-inputs.json)。这里的序列化器名称与源文件对应；字段内容校验之外仍会进行业务授权、外键、额度、状态和版本校验。

## 岗位与目录

| 方法与路径 | 输入 / 返回 |
| --- | --- |
| GET `access/me` | 有效用户、`isSystemAdmin` 白名单能力、岗位、组织版本、业务能力 |
| GET `access/rules` | 仅应用管理员；规则与 `revision` |
| PUT `access/rules` | `RuleSetSerializer`：`revision`、`orgRevision`、完整 `items` |
| GET `access/directory` | 仅应用管理员；Auth 部门树、在职员工及同一 `orgRevision` |
| GET `access/people` | 需要业务岗位；最小在职员工目录及有效业务岗位、部门选项和 `orgRevision` |
| GET `catalogs/{resource}`、`catalogs/{resource}/{id}` | 只读，分页；仅提供采购本地账套、系列、产品、物料、供应商及账套供应商目录 |
| GET `catalogs/items?q={keyword}&enabled=true&page=1&pageSize=20` | 物料远程候选，按编码、名称、规格及品牌搜索；`code`、`name`、`unit` 可作精确条件，OCR 仅在三项精确命中唯一记录时自动匹配 |
| GET `catalogs/items?ids={uuid,...}` | 按已选 ID 回填，一次最多 100 个；与 `enabled` 及既有读取权限叠加，不下载完整目录 |
| GET/POST `catalogs/ledgers/manage` | 应用管理员维护账套主数据；列表包含启用和停用账套，新增时使用 `subjectId` 从 Auth 主体目录校验并回填主体名称 |
| PATCH `catalogs/ledgers/manage/{id}` | 应用管理员编辑账套编号、绑定主体或启用状态；请求携带 `expectedVersion`，停用不删除历史业务数据 |
| GET `catalogs/company-subjects?q={keyword}` | 应用管理员搜索 Auth 公司主体；候选返回 `value`（主体 ID）、`label`（公司名称）、`description`（主体 ID）以及权威 `pinyin`、`pinyinInitials`，无其他公司资料。前端选择候选后提交 `subjectId`。 |

目录资源为 `ledgers`、`series`、`products`、`items`、`suppliers`、`supplier-profiles`。BOM 不属于采购本地目录；BOM 清单统一通过 `bom-management/products` 读取产品档案只读数据。除账套主数据维护接口外，其他基础资料仍只由显式导入写入。

权限只使用 `admin` 和 `purchaser`。范围：`employee`、`department`、`departmentSub`、`excludedEmployee`；每种权限排除优先。管理员配置和采购人员配置分别保存，均检查 `revision`、`orgRevision`，所有授权目标来自 Auth 权威组织快照。旧业务岗位提交校验失败。

`access/people` 返回 `employees[{userId,name,roles,pinyin,pinyinInitials}]` 和 `departments[{value,label}]`。负责人和审批人候选包括应用管理员、采购人员，服务端验证其有效员工及应用权限；指定人员不限制实际办理人。当前白名单有效用户返回 `admin`，不合成其他旧岗位。

## 需求、接单与来源修改

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| GET / POST `demands` | 查询来源 / `DemandInput` 原子创建来源、明细、任务和待审批轮次 |
| GET / PUT `demands/{id}` | 读取 / `DemandUpdate` 完整更新并重新进入审批 |
| GET `tasks`、`tasks/{id}` | 任务、来源签名、逐产品分工、历次审批与来源修改记录 |
| POST `tasks/{id}/review` | `ReviewInput`：`decision=approve|return`，核对 `sourceSignature` |
| POST `tasks/{id}/source-change` | `SourceChangeInput`：待接收任务申请来源修改 |
| POST `tasks/{id}/assignments` | `AssignmentsInput`：接收前调整分工，原审批失效并新建审批轮次 |
| POST `tasks/{id}/receive` | `ReceiveInput`：仅接收本人负责的产品，可用 `productIds` 选择本次产品，只确认原交期并选填备注，沿用审批整单负责人 |

## 采购执行节点详情

| 方法与路径 | 输入 / 返回 |
| --- | --- |
| GET `tasks/{id}/execution-detail?ledgerId={id}` | 返回兼容旧页面的十节点 `nodes`，以及按原型最终界面的 `taskFlow`（接单审批、任务接收、备料、装配、检验、入库、出库、辅费登记、发票、付款、归档）；缺少事实时返回 `null`、`待回传` 或空记录。前端在选择具体账套时必须带上该参数 |
| PUT `tasks/{id}/execution-operations/{operationId}` | `ExecutionOperationInput`：保存节点操作行状态、负责人、结果和说明；`expectedVersion` 使用操作行版本，冲突返回 409 |
| POST `tasks/{id}/node-records` | `NodeRecordInput`：保存节点备注、结果和附件关联；`expectedVersion` 使用任务版本 |
| POST `tasks/{id}/archive` | `ArchiveInput`：保存归档检查项、结论、归档状态及附件；`expectedVersion` 使用任务版本，已有归档记录可附带 `archiveVersion`；完成归档后记录及其附件不可再次修改 |
| POST `tasks/{id}/flow/technical` | `TechnicalInput`：按产品或既有历史执行项持久化图纸/BOM 技术标识，不改变实际 BOM、入库或完工事实 |
| POST `tasks/{id}/flow/preparation` | `PreparationInput`：登记库存调用、成品采购、零部件采购或车间生产，复用采购、BOM、库存和生产服务并执行数量、人员、版本校验 |
| GET `tasks/{id}/finished-inbound-options` | 校验当前任务办理权限，读取账套绑定公司和允许的目标仓库 |
| POST `tasks/{id}/flow/finished-inbound` | `FinishedInboundInput`：`action=stock`，登记已有实物但尚未入库的成品，必填 `warehouseId/unitCost`，零成本要求 `zeroCostConfirmed=true`；登记与仓储下推队列在同一事务保存，返回 `warehouseDispatch`。不读取或预留已有库存，不创建采购单，完成量以实际入库回执为准 |
| POST `tasks/{id}/flow/preparation-update` | `PreparationUpdateInput`：编辑已保存登记的日期、经办人、备注与可选完成确认；桌面成品入库登记不再提交 `completed`，省略时保留历史标记；数量和商业执行事实由原业务单办理，校验登记与任务双版本 |
| POST `tasks/{id}/flow/assembly` | `AssemblyInput`：按产品或既有历史执行项、已下发装配任务和车间版本登记真实分次交付；人员来自 Auth，不能超过剩余量 |
| POST `assembly/sheets/{id}/warehouse-dispatch` | `operationId/expectedVersion`：已下发且无车间执行历史的装配明细直接发布仓储生产来源；按实际入库回执推进装配，规则见 [装配直接下推](assembly-warehouse-dispatch.md) |
| POST `tasks/{id}/flow/assembly-wage` | `AssemblyWageInput`：按报工及任务双版本录入计时/计件工资；首录后 24 小时可修改，48 小时未录显示提醒；后续工资保存为审计投影，不覆盖不可变报工 |
| POST `tasks/{id}/flow/assembly-wage-change-request` | `AssemblyWageChangeRequestInput`：工资锁定后记录后台改动申请，必须说明原因 |
| POST `tasks/{id}/flow/assembly-inspection` | `AssemblyInspectionInput`：装配交付二级窗口检验合格/不合格，保留过程及人员；不合格扣除有效完成量，可返工后重新交付；主检验节点仍只读 |
| POST `tasks/{id}/flow/expense` | `TaskExpenseInput`：任务级费用新增/编辑与多采购单/任务分摊在一个事务中保存，校验账套、金额、发票/付款占用与版本 |
| POST `tasks/{id}/flow/expense-confirmation` | `ExpenseConfirmationInput`：确认辅费登记完成或重新登记 |
| POST `tasks/{id}/flow/no-external-purchase` | `NoExternalInput`：归档前条件性确认无外部采购 |

聚合接口只读取现有需求、BOM、采购、生产、仓库回执和结算事实，不生成演示金额、日期、单号或仓库结果。节点写入按三级应用权限、对象范围、账套和版本独立校验；生产、委外和装配作为 BOM、到货检验及采购入库节点的关联子区块返回。归档完成必须通过服务端计算的七项检查：产品出库、采购单及审批、仓库入库与质量（存在采购单时为仓库入库与退货）、采购辅助费用、货款与辅费发票、货款与辅费付款、退款与红字凭据。

`bom-runs` 的创建、详情及列表投影在 `lines[]` 中提供只读 `dispositionSourceKey`，与历史 `dispositions[].sourceKey` 对应，包含产品、既有执行项、BOM 位置、物料身份、编码及单位，不依赖本轮明细 ID。车间生产据此保留已有生产单及委外合同状态。`flow/preparation` 在 `action=production` 且所选需求和备库已安排、无新增库存计划时返回 `409 PREPARATION_UNCHANGED`，不追加执行登记或改写原合同；相同 `operationId` 重试仍返回原结果。自制数量调整沿用原有版本与执行锁定校验，委外只追加新缺口与新增备库。已有合同的供应商、单价和日期通过关联合同维护，不能用重新登记覆盖。

2026-11-05 已移除产品拆单：原拆单目录和保存接口均返回 404，删除 `SplitInput/SplitLine` 及拆单备注字段，迁移 `0042` 在已应用的 `0041` 之后移除字段。`taskFlow.products` 不再返回 `splitItems/splitMode/splitRemark/splitEditable/splitLockReason`。历史执行关联键仍用于隔离已有 BOM、采购、预留和装配事实；有旧子项时只通过 `executionTargets` 返回既有执行对象，无法新增、修改或删除子项，避免丢失历史业务关联。当前开发库无此类子项。

`taskFlow` 包含 `nodes/products/receiptSummary/preparations/records/assemblySheets/assemblyExecutions/materialExecutions/intakeReviews/closeout/archive/activity`。节点显示条件与操作能力由服务端给出；手工图纸/BOM 标识不覆盖真实 BOM 和仓库事实。`flow/*` 写入携带 `operationId` 与任务 `expectedVersion`；相同命令幂等重放，不同内容复用同一 ID 返回冲突。全部 11 个节点聊天通过 `node-records` 使用 `kind=chat`，兼容已有 `kind=note` 留言，附件关联真实节点记录；内部报工/工资/检验 kind 不允许普通接口伪造。`taskFlow.records` 仅返回上述两种主动留言，备料、装配等自动办理记录及其附件不混入聊天，仍保留原始业务记录与附件关联；关键业务操作通过 `activity` 展示。

备料在 `products[]`、其中的 `executionTargets[]` 和 `nodes[id=purchase]` 提供 `materialProgressPercent`（平均备料进度）及 `plannedKitPercent`（按最短缺物料计算的计划齐套率），均计入本地真实下发的生产数量；生产草稿和标准任务单编制不计入。桌面备料页及备料节点 `percent` 使用计划齐套，统一节点状态、时效和流程分类；普通采购及库存仍按实际到位计算；委外按正式库存覆盖以及已下单加工量与直接供料能力的较小值计算计划覆盖，实际齐套仍要求完整加工件到位。既有产品及执行对象的 `preparationPercent` 继续表示实际齐套率，备料节点另提供 `actualKitPercent`。装配报工仍校验实际到料、交接，不按计划齐套放行。各指标按最新已确认 BOM 的当前需求累计历史有效执行，未确认预览不替换基准；计算、封顶及跨轮身份规则见 [备料进度累计修复](preparation-progress.md)。

产品及旧执行子项增加 `assemblyRequirement`，按成品入库／采购、库存计划及零部件／生产路径计算实际装配需求。全单无需装配时，装配节点返回 `status=skipped/skipped=true/percent=0`，不返回计划或实际装配日期；跳过不会伪造备料、检验或入出库完成量。部分成品只扣减对应数量，已下发及历史装配事实保留；`assembly/targets`、制单额度和列表分类使用同一规则，见 [装配路径](assembly-supply-paths.md)。

`materialExecutions[]` 同时提供 BOM 物料快照 `itemCode/itemName/unit`、有效生产明细的计划数量 `productionQuantity`（包含额外备库，保留六位小数）及仅内部生产的完成量 `productionCompletedQuantity`，与 `productionOrderIds/productionLineIds/workshops` 一起用于备料正文的关联生产任务清单。已取消生产单不计入数量和关联 ID；多车间完成量继续取同一生产明细各车间的最小值，不能累加。委外回执保留在原 `completedQuantity` 汇总中，不计入内部生产完成量；下发状态与实际备料完成度分别展示。

`taskFlow.records` 按节点 ID 返回消息数组（包含空数组），键名保持原始标识，例如 `intake_approval`。仅包含 `kind=chat` 及无结构化业务结果的历史 `kind=note`，并要求存在非空白正文或已上传的聊天附件；响应不返回 `resultObject`，业务结果不会替代聊天正文。普通办理备注使用 `kind=operation-note`、原有 `canEdit` 权限及附件规则，保留在原详情相关记录中。`nodeId` 接受全部流程 ID，并保留旧十节点输入。节点能力 `canComment` 对应用管理员、采购主管、采购人员开放全部适用节点。发送和上传附件均由后端独立校验，三级均可补充业务附件，归档后消息及附件保持只读。`canComment` 不授予业务编辑权限，检验、入库、出库的 `canEdit` 仍为 false。所有节点记录及附件统一批量读取，避免逐节点、逐记录重复查询。

`activity` 是按记录时间倒序排列的关键业务事件列表，每项提供 `id/nodeId/text/by/time/timeLabel/documentNumber/result/action/source`。桌面“节点操作记录”仅显示 `nodeId` 与当前节点一致的行，数量按行实时计算；空列表不推断历史未发生过操作。聊天和技术标识审计不会进入此列表。仓储回执使用源 `asOf`，`timeLabel=事实时间`、`source=仓储`，数量为累计口径；付款操作使用 `registeredAt`，另在结果注明真实付款日期。结算事件遵守原有 `closeout.canView` 权限。具体来源和历史边界见[节点操作记录](node-operation-records.md)。

新建需求不需要额外“提交来源”操作。`kind=internal|stock|purchase`，销售来源支持快照导入及统一销售任务单填写接口。需求支持真实申请人、经办人、部门、采购类型、物料类型、意向供应商、指定采购人、模板和备注，以及逐产品定制要求。

销售来源统一由商务 App 的正式发布协议接入。采购本地填写、上传识别创建及销售快照导入已移除；三个旧接口返回404，通用需求及服务层不接受销售类型，管理员无例外。历史来源、附件、审计和既有业务办理保留。见[销售来源入口移除](retired-sales-creation-20261203.md)。

采购需求 `detailMode=remark` 时允许没有结构化行，但审批前必须补齐。退回修改必须填 `correctionNote`，历次审批意见保留。备库数量须为正整数且不超过一亿，要求入库日期不得早于当天；重复待落实物品需要显式确认。已接收来源不可编辑。

审批通过提交覆盖全部产品的 `assignments[{productId,purchaserUserId}]`；旧 `ownerUserId` 字段忽略，不再设置整单负责人。产品分工按真实系列 ID 校验同系列同一采购人，辅料逐明细分工。默认采购负责人只用于初次带入：未配置、人员失效或缺少采购权限时可在本次审批指定，有有效默认值时也可更改，不会修改公共分类分工。实际提交的每名负责人仍必须为 Auth 有效员工，具备应用管理员、采购主管或采购人员权限；缺少或停用产品系列、未完成分类同步仍阻断审批。退回修改只需填写原因。审批原子保存产品、系列及人员快照并审计，旧快照继续可读；版本、来源签名及有效身份审批权限保持校验。

接收使用 `productIds` 和可选 `note`。`productIds` 非空且不得重复，每项必须是本任务中尚未接收的产品；三级均可办理，省略时接收本任务全部未接收产品。每项确认交期由后端取产品 `requiredDate`，缺省时取任务 `requiredDeliveryDate`；两者均缺失返回 `409 RECEIPT_DELIVERY_DATE_REQUIRED`。接收时只能确认原交期，不能改期；`confirmedDeliveryDate` 不再必填，仅兼容旧客户端回传与本次所有产品原交期都相同的值，任何差异返回 `409 DELIVERY_DATE_CHANGE_REQUIRES_REVIEW`，不写入任何接收记录。不同交期的产品可省略该字段一起接收，后端逐项记录。指定采购人保留不变，`receivedByUserId` 记录实际有效操作者。仍校验应用权限、Auth 有效身份、整单负责人、审批签名、完整分工和任务版本；其他采购人员停用不阻断有效操作者办理。为兼容旧客户端，可回传相同 `ownerUserId`，变更则返回 `409 OWNER_CHANGE_REQUIRES_REVIEW`。

每项产品的 `assignments` 保存 `receivedAt/receivedByUserId/confirmedDeliveryDate/receivedNote`。任务 `receiptSummary` 返回 `total/received/pending/status/completedAt/myPendingProductIds/pendingProductIds`，其中 `status=pending|partial|received` 分别表示待接收、部分接收、已全部接收。任务业务状态依次为 `pending_receive → partially_received → running`；一次全部接收可直接进入 `running`。任务级 `receivedAt/receivedByUserId/receivedNote` 保留首次实际接收事实，`confirmedDeliveryDate` 取已接收产品最早确认交期；整单任务接收节点按已接收产品数量汇总，只有全部接收才完成，`completedAt` 为最后产品接收时间。各产品自己的确认交期独立保留，不改写原来源交期及节点计划基线。

三级均可为已接收产品备料、拆料、采购及装配；未接收产品在前后端阻断，返回 `409 PRODUCT_NOT_RECEIVED`。部分接收后不能整单退回来源或重新分工，整单归档须全部产品已接收，未完成时返回 `409 PRODUCTS_NOT_RECEIVED`。重复接收返回 `409 PRODUCT_ALREADY_RECEIVED`；没有待接收产品或选择为空时返回 `400 RECEIPT_PRODUCTS_REQUIRED`。所有接收记录、任务汇总、来源状态及审计在同一事务内更新；并发请求沿用版本冲突处理，409 后核对并重新加载，不自动覆盖。

任务详情的 `intakeSeries[{seriesId,seriesName,productIds,defaultPurchaserUserId,defaultPurchaserName,issues,warnings}]` 返回真实系列及分工建议。`issues` 仅包含仍阻断审批的系列资料问题；新增 `warnings` 是默认负责人缺失或无效时的填写提示，不阻断有效的人工分工。无效默认值返回空 `defaultPurchaserUserId/defaultPurchaserName`，不预选无效人员。该字段为兼容性增加，无模型或数据库迁移。当前正式后端未更新前仍会返回旧的默认负责人阻断，预览不能绕过旧后端提交。审批后的实际分工及历史快照继续按既有读取和接收接口使用，不因公共默认值变化而改写。三级均可查看任务及在首次接收前申请来源退回。实现和验收见[审批负责人填写与更换](intake-manual-purchaser-20261119.md)。

审批和接收都检查任务版本及来源签名，来源或分工变化使原审批失效；新快照的产品系列变化须重新审批。来源附件变更同样重新进入审批，已接收后补充资料应使用任务附件。迁移 `0032_require_owner_at_intake_approval` 兼容处理历史缺整单负责人的未接收任务；`0033_product_receipts` 将历史已接收任务的实际时间、操作者、交期和备注回填至产品分工，保留历史代收事实，不伪造产品负责人已亲自操作的记录。

## BOM 与分流

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| POST `bom-runs/preview` | `CalculateInput`，只预览，不保存 |
| GET / POST `bom-runs` | 查询 / 计算并持久化快照 |
| GET `bom-runs/{id}` | 计算行、提示、历史分流与相关草稿 |
| POST `bom-runs/{id}/confirm` | `ConfirmInput`，当前快照确认分流 |

零部件采购使用 `POST bom-runs`，在 `CalculateInput` 中传 `liveInventory=true` 和本次配套产品数 `planningQuantity`。服务端先授权，再实时读取仓储全部公司中各末级物料的完整库存，无需账套公司绑定，返回普通 BOM 数据和 `inventory={scope:"all-companies",signature,checkedAt,rows}`。每行包含 `lineId/itemId/dispositionSourceKey/quantity/warehouseAvailableQuantity/freeQuantity/ownPlannedQuantity/positions`：仓库可用量保留六位小数，可分配量按每个物理库存位置四位小数向下取值；自身旧计划单列，供重算时归还。来源明细、签名及迁移见 [全公司库存验收](global-inventory-acceptance.md)。

`POST tasks/{id}/flow/preparation` 的 `action=parts` 必须携带 `inventorySignature`，`items[].quantity` 仍为本次 BOM 需求量。后端再次读取仓储，以当前库存和全部采购账套的有效计划校验签名，按选中行顺序分配库存，同一物料共享预算，只把缺口及额外备库生成采购草稿；覆盖部分建立当前任务的库存使用计划。未读取实时库存返回 `409 LIVE_INVENTORY_REQUIRED`，库存或计划变化返回 `409 WAREHOUSE_STOCK_CHANGED`，要求用户刷新校对。未匹配物料、单位冲突、未确认的历史计划或读取失败会阻断，仓储明确返回的零库存可以计算。已成功命令可在仓储离线时幂等重放。历史登记更正接口不重新计算或创建采购。

计算输入为 `taskProductId` 及**任务**的 `expectedVersion`。确认输入的 `expectedVersion` 则来自 **BOM run**。相同来源、产品档案 BOM 和库存事实重复计算返回原快照；发生变化生成新快照。缺 BOM、物料映射失败或产品档案缓存过期时预览会返回阻断问题，确认前会再次读取产品档案并校验 revision、来源签名和缓存状态；缺 BOM 时不把产品本身伪装成拆料行。

`items` 每行包含 `runLineId`、`action`、`quantity`、`extraStockQuantity`、`note`。处理方式：`reserve|transfer|purchase|production|outsource|hold|exception`。库存占用传共享库存事实 ID `sourceSnapshotId`，或使用 `stockAllocations=[{snapshotId,quantity}]` 分配多个物理库存位置；调拨传 `sourceSnapshotId` 及明确的业务调出账套 `sourceLedgerId`。旧账套库存快照不能继续用于新增安排，须刷新选择。不得同时执行父项和子项，任务分流数量不能超过行需求，额外备库单独计量。

同来源同方式复用草稿；切换方式撤销旧的未提交计划、保留历史，切回可复用原草稿。已提交审批、下单或已有外部执行事实的单据禁止被重新分流覆盖，失败事务整体回滚。占用及调拨只生成采购侧计划，不修改仓储库存或标记仓库确认。

## 采购、合同与到货

### 到货与委外跟进集合

`POST purchase-followup/query`、`POST purchase-followup/filter-options`、`POST purchase-followup/export` 共用可选参数 `kind=all|purchase|outsource`，省略时保持 `all`。类型约束先应用于已授权订单，再计算列表、全局状态计数、分组、候选和完整导出；不会改变账套及有效身份授权范围。集合明细新增只读 `kind=purchase|outsource`。

启动接口和 `access/me` 的 `features.purchaseFollowupKinds=true` 表示支持类型分流，权限版本保持 `3`。桌面到货跟进传 `purchase`，委外跟进传 `outsource`；手机原综合到货页省略参数。旧后端缺少能力时，桌面不请求集合、候选或导出，明确提示需要配套后端。

分页、搜索、筛选、分组和排序继续沿用原参数；统计按明细项计算。委外页面仅展示七类已有状态，隐藏普通采购的验货及退货分类，不改变完成判定。委外 CSV 默认不含仓库验货栏，并使用委外合同、回库进度及计划回库文案。

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| GET / POST `purchases` | 查询 / `PurchaseInput` 新建草稿 |
| GET / PUT `purchases/{id}` | 读取 / `PurchaseUpdate` 完整更新草稿 |
| POST `purchases/{id}/allocations` | `AllocationsInput`，完整替换数量分配，支持多个已接收任务 |
| POST `purchases/{id}/generate-contract` | `{expectedVersion}`，保存不可变合同内容版本 |
| POST `purchases/{id}/submit` | `ContractCommand`：绑定 `contractId` 提交审批 |
| POST `purchases/{id}/review` | `ContractReview`：指定审批人通过或退回 |
| POST `purchases/{id}/order` | `ContractCommand`：指定采购人绑定已通过版本确认下单 |
| POST `purchases/{id}/followups` | `FollowupInput`：仅已下单订单的预计到货日期、延期原因和跟进备注 |

编辑既有行应保留 `lines[].id`，否则视作替换；已分配行须先解除关联才能删除。草稿允许尚未选择供方、人员或交期，提交时必须补齐。任务采购须关联已接收任务；任务分配与额外备库额度分别校验，累计分配不得超过采购量，跨单分配同一任务也受需求总额限制。

金额按数量乘单价一次四舍五入到分。采购数量、单价上限 `999999999`，合同金额上限 `999999999999.99`。草稿修改或数量分配变化清除当前生成版本；相同内容重复生成复用最新版本。提交、审批、下单都必须绑定当前版本。合同供方信息及条款在草稿保存时快照，不受后续目录导入改写；买方主体 ID 和名称由账套的 Auth 主体快照确定，不能由编辑请求覆盖。

采购只能填写预计日期、延期原因、跟进记录，延期必须给原因。到货、验收、异常和合格入库只读仓库快照。合同 PDF 继续由前端排版，后端通过合同对象附件保存和读取对应版本的文件。

`header` 新增原型普通合同字段：`signedDate`（空串或 ISO 日期字符串）、`priceTerms`、`quantityTerms`、`confidentialityTerms`、`buyerAgent`、`buyerApproval`、`supplierFax`、`supplierPhone`、`supplierAgent`。日期在输入校验后仍以字符串保存于 JSON 合同快照。系统模板合同继续使用前端 PDF 排版；`contractSource=supplier_upload` 的普通订货合同以各版本上传原件为正文，预览及下载通过权限校验后的附件接口读取。

供应商合同上传于 2026-11-20 退役：三个原上传／识别路由已删除，新版后端返回 404。通用采购及备料输入继续严格拒绝 `supplierContract`、原件 ID 和来源等非可写字段。`contractSource`、`supplierContractNumber`、`supplierContractOriginalId`、`supplierContractSnapshot` 及合同版本的 `source`／`originalAttachmentId` 继续用于历史读取、版本签名和原件保护；不删历史记录，也不自动转换历史合同来源。附件读取和既有审批、下单继续保留。详见[移除记录](remove-supplier-upload-20261120.md)。

## 退货

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| POST `purchases/{id}/returns` | `ReturnInput`；版本来自采购单，返回新退货申请 |
| GET `purchase-returns`、`purchase-returns/{id}` | 授权范围内的申请及处理记录 |
| POST `purchase-returns/{id}/cancel` | `{expectedVersion,note}`；仅未寄出、未处理申请可撤销 |
| POST `purchase-returns/{id}/logistics` | `ReturnLogistics`，物流寄回、供应商取回、自行送回 |
| POST `purchase-returns/{id}/resolutions` | `ReturnResult`，登记结果或关闭跟进 |

可申请额度：`max(0, min(已到货数量, 异常数量) − 未撤销申请数量)`。撤销释放额度，已完成仍占用原额度。事务锁定采购单和来源行，避免并发超额；数量、原因和当时仓库快照一起保存。

物流方式 `carrier|supplier_pickup|self_delivery`。结果 `refund|resend|exchange|repair|discount_accept`。非退款关闭需取得处理后的仓库合格入库回执；退款处理完成不代表财务到账，也不会自动生成付款、退款或财务扣减记录。

## 库存、生产与工作台

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| GET `inventory/warehouse-summary` | 全公司共享库存合计及公司／仓库来源、全部账套有效计划与可分配量；三级应用权限均可读，无需账套绑定 |
| GET `inventory/snapshots` | 保留的历史账套快照接口；当前库存页面和计算不再累加这些快照 |
| GET / POST `inventory/policies`，GET / PUT `inventory/policies/{id}` | 库存参数，输入 `PolicyInput` / `PolicyUpdate` |
| POST `inventory/policies/{id}/confirm-stock` | `StockInput`，原子生成备库需求及任务；相同事实、数量和日期重复确认复用原需求 |
| GET `inventory/reservations`、`inventory/transfers` | 采购侧占用、调拨计划，只读 |
| GET `production-tasks`、`production-tasks/{id}` | 分流草稿、生产快照、仓库入库事实；不提供排单或生产执行接口 |
| GET `workbench`、`workbench/progress` | 逐产品进度投影 |
| GET `workbench/workflow`、`workbench/plan` | 任务及关联采购事实 |
| GET `workbench/technical` | 产品定制要求等既有事实；无正式技术评估结论时 `assessment=null` |
| GET `workbench/summary`、`workbench/export` | 同范围统计 / CSV 导出 |
| POST `workbench/query` | 轻量分页工作台，`ListQueryInput`；流程节点按订单分页，进度视图按产品分页 |
| POST `workbench/filter-options` | 同一查询配置加 `field`、`optionQuery`、`optionPage`；按账套全部可见记录返回候选，每页 50 项 |
| POST `workbench/export` | 同一查询配置加有序 `columns`；流式 CSV 导出全部匹配产品，保留筛选与排序，转义表头及值中的公式前缀 |
| GET / POST `progress-views`，GET / PUT / DELETE `progress-views/{id}` | 当前用户的个人视图；更新及删除需版本 |
| GET `progress-views/configuration` | 原型 66 字段、20 预设配置 |
| GET / PUT `workbench/preferences` | 当前用户工作区配置；首次保存 `expectedVersion=0` |

仓储汇总提供合格现存、仓储锁定、待检及可分配基础量；停用公司、仓库、物料及仓储不可分配状态不参与抵扣。采购再扣除全部账套未释放的库存使用、调拨计划，计算每个物理位置的可分配量。已由仓储业务预留覆盖的计划不重复扣除。切换账套不改变全公司库存合计。安全库存统一来自仓储物料档案，汇总行的 `safetyQuantity` 为六位小数字符串，不按公司或采购账套累加；零库存物料仍返回阈值。采购在途、在产、目标库存和备库建议保持具体账套归属，全部账套视图不混加这些参数。生产草稿允许没有车间；完工状态来自显式生产快照，合格入库只来自仓库回执。

库存参数的 `safetyQuantity` 为只读字段，旧客户端传入的值被忽略。POST／PUT 重新读取仓储，校验目标库存不得低于当前仓储安全库存；读取失败不保存参数。GET 返回 `safetySource=warehouse-management`、`safetyAsOf` 及 `effectiveTargetQuantity`。仓储后续提高安全库存时，保留原采购目标配置，测算目标取两者较大值。未读取或无法准确匹配仓储阈值时返回空安全值和空建议，不使用采购历史安全值回退；公司选择只影响查看，安全阈值与全公司测算不变。迁移 `0040_warehouse_safety_threshold` 增加独立于库存位置的物料阈值缓存，历史采购安全字段仅保留存档，不再用于计算或维护。

后续节点尚无事实的字段返回 `null`，不伪造技术结论、付款、归档或完成状态。个人配置只保存视图，不授予任何对象或业务权限。

### 首页轻量查询

`POST workbench/query` 接收 `mode=workflow|progress`、`ledgerId`（`null` 表示全部可见账套）、`page`、`pageSize=20|50|100`（默认 20）、`workflowTab`、`q`、`filters`、`table`、`viewId`、`desktop` 和 `timeZone`。`table` 沿用用户偏好的 `customFields`、`views`、`labels`；视图支持 `rules`、`match=all|any`、`columnFilters`、`groups` 和 `sorts`。日期范围按浏览器提交的 IANA 时区解释，默认 `Asia/Shanghai`。

响应包含 `items`、`page`、`pageSize`、`total`、`totalPages`、`productTotal`、`summary`、`tabs`、`viewCounts` 和 `groupMeta`。流程节点的 `total` 是命中订单数，同单命中产品一起返回；进度视图的 `total` 是产品数。`summary`、节点分类及预设视图数量按账套全部可见记录计算；列表总数及分组数量按当前筛选计算。`groupMeta` 仅包含当前页涉及的分组，但每组计数包含筛选后的跨页完整数量。空结果返回第 1 页、0 条；越界页收敛到最后一页。排序末尾追加稳定 ID，避免同值排序翻页漂移。

`summary.purchasePending` 是当前账套内可见的待采购审批单数（`status=pending`）；全部账套时汇总全部可见采购单，同一采购单的多条物料／任务分配不重复计数。该数量独立于列表搜索、筛选和分页，用于桌面“采购审批”按钮徽标，不提前读取采购单全集；读取未完成或账套切换期间显示“—”，真实无待审批单时显示 `0`。提交、审批通过及退回后沿用列表刷新机制更新。手机按钮保持原有布局。后端回归见 `business_tests.test_workbench_pagination`，真实 API 浏览器回归见 `frontend/tests/purchase-approval-count.integration.test.mjs`。

候选接口忽略当前列表页与列表筛选，候选范围仍受身份及账套约束。空候选值返回 `value=""`、`label="未填写"`。导出复用完整查询，`columns` 指定显示列的顺序；分页参数不限制导出记录数。三个接口独立验证岗位与对象范围，沿用财务字段裁剪，不触发 BOM 预览、仓储同步或业务写入；旧 GET 工作台接口保持兼容。

`purchases`、`production-tasks`、`bom-runs` 列表补充 `taskId` 和 `taskProductId` 过滤，`purchases` 另支持 `lineId`。这些条件与既有可见范围叠加，详情关联资源按任务或产品查询，不依据前端缓存中的关联 ID 判断完整性。

首页只读取基础上下文、`settings/business?projection=context` 和当前列表页。紧凑设置响应保留生效设置、元数据及编辑能力，省略人员与物料目录；完整设置页仍用原接口。其他业务模块首次进入时显式加载其原有工作台资源，读取失败显示重试状态。手机通过轻量接口分批读取当前视图，库存办理继续使用真实仓储校验。

服务端中文数字排序使用 ICU，与原前端 `Intl.Collator("zh-CN", {numeric:true})` 语义一致。采购后端 Dockerfile 声明 `libicu-dev` 依赖；直接启动 Python 后端的环境也需要提供 ICU 共享库。无跨请求持久缓存、新业务表或本轮数据库迁移。性能与验收记录见 [首页性能](startup-performance.md)。

`workbench/preferences` 的 `configuration.table` 保存现有前端完整表格配置，可为 `null`，非空时必须为 JSON 对象，序列化长度上限 100000。`progress-views` 的显示列数及冻结列数上限使用当前字段目录长度（66），冻结数仍不得超过显示列数。

## 附件与审计

## 采购设置

设置由公共单例 `GlobalProcurementSettings` 唯一提供（schemaVersion=2），所有账套读取同一份有效配置，`false`、`0` 和显式空数组保留语义。完整设置读取和写入仅应用管理员可用，Auth 系统白名单按有效身份获得应用管理员能力；采购人员仅可通过 `projection=context` 读取业务运行所需配置。产品和 Auth 目录仍为只读。

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| GET `settings/global` | 无需选择账套，返回公共配置、版本、Auth 员工岗位、可维护账套及只读产品目录。 |
| PUT `settings/global` | `{expectedVersion, data}` 保存公共默认。版本变化返回 `409 SETTINGS_REVISION_CONFLICT`。 |
| GET `settings/ledgers/{ledgerId}` / PUT `settings/ledgers/{ledgerId}` | 旧账套设置接口统一返回 `410 SETTINGS_SCOPE_REMOVED`，不再接受或返回覆盖数据。 |
| GET `settings/business?ledgerId={id}` | 兼容业务读取，校验账套仍有效但忽略账套差异并返回公共配置；`ledgerId=all` 被拒绝。 |

`settings/global` 的 `catalog.items` 保留全部启用物料，增加只读布尔字段 `processEligible`，供“工艺与工时”的工艺对象目录使用。对象包括自制、委外、已有采购侧工艺配置、BOM/任务中的自制或委外需求、生产明细或装配目标所对应的物料；装配目标按编码与基本单位共同匹配。没有这些事实的直接采购件不进入工艺目录，已停用的工艺配置仍可维护。`GET settings/process-routes` 同样仅返回该范围，既有 `q`、`itemId` 和分页继续生效。单项 `GET/PUT settings/process-routes/{itemId}` 保留原有启用物料、岗位、版本及单位校验，不删除已有配置或生产快照。

公共设置包括需求/物料类型、费用/付款/发票字典、付款条款模板、供应商状态与匹配方式、默认明细模式与明细模板、产品系列采购负责人、节点工期、提醒、倒排、结算规则和采购仓库显示标签。真实仓库和库存来自仓储接口；到货/验收状态是只读固定定义。

未配置系列采购负责人会阻断接单审批并提示维护；旧 `ProductSeries.default_purchaser_user_id` 不再提供另一套默认规则。已审批人员分工保持快照，接收时仍验证人员及岗位有效。

字典停用/删除后保留历史回显，新输入需有效。需求与采购单保存明细模板快照，已有单据不随模板修改。新任务按自然日倒排采购目标日期，人工采购日期优先；任务执行轴在提交审批时以最早要求交期为归档截止日，从归档向接单审批倒排全部 11 个节点，包含付款、发票和辅费登记，冻结工期、交期及公共设置版本。`rulesSnapshot.scheduleEnd` 为 `archive`，`deliveryNodeDays` 包含整链工期；历史七节点快照升级时保留原工期，补入已有财务节点工期或当前公共默认值。晚开始或返工不顺延基线。`nodePlans` 的 `plannedStartDate` 与实际 `startedAt` 独立，未进入节点的 `startedAt` 为空；`taskFlow.nodes` 返回 `plannedStart`、`deadline` 和独立的 `actualStart`。独立采购单节点继续按真实进入日计时，不在读取时写入计划。计算、交期变化与旧计划转换见 [任务节点工期](task-flow-timing.md)。

任务、采购、费用、发票、付款及催办读取附带 `timeliness`；存在真实节点计划时附带 `nodePlans`。时效状态为 `none/normal/dueSoon/grace/overdue`：截止日前配置天数内为临期，截止后至宽限天数（含）为宽限，再之后为逾期。完成、取消和无期限事项不计入；仅用于站内标识和统计，不自动新建催办。付款队列 `due` 包含临期及宽限，`overdue` 按账套宽限计算；催办统计增加三种时效数量。

`GET catalogs/suppliers?match=exact&ledgerId=…&code=…&name=…&taxNumber=…` 返回 `matchStatus`（matched/unmatched/ambiguous）与候选 `items`。只使用公共配置中启用的精确字段，唯一且一致才自动回填。字段命中不同对象或多条时要求人工选择；启用状态依据当前账套合作档案的稳定状态标识，不依赖可改名的显示文字，不自动创建供应商。

迁移 `0025` 清理旧完整账套快照，迁移 `0027` 删除账套覆盖表并记录清理数量和摘要；当前公共配置作为唯一保留值。业务单据、物料、供应商、权限和历史审计保留。每次配置保存记录前后差异及代理身份。设置页面入口和验证见 [设置分层验收](settings-scopes-acceptance.md)。

## 采购结算

发票核验固定要求原件、票面金额全额分摊与正确用途：货款关联采购单，辅费关联费用单，混合票分别关联；没有“必须关联采购单”开关。`requireSupplierForInvoice` 在核验时检查账套供应商关联。关闭 `allowInvoicePartialMatch` 时，每个所选目标须一次匹配全部剩余可匹配金额；对同一目标的不同发票通过行锁共享额度。`allowExpenseMultipleAllocation` 表示“允许辅助费用分批分摊”。

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| GET `settlement/overview`、`settlement/purchases`、`settlement/purchases/{id}` | 账套内采购结算统计、可付额度、已付、申请中、退款余额及采购结算详情 |
| GET / PUT `settlement/purchases/{id}/policy` | 预付、质保、合格入库/合同到期口径；更新需 `expectedVersion`。普通约定由采购/财务/管理维护，`maturityBasis=contract` 仅财务/管理确认；保留原对象可见范围。 |
| GET / POST `settlement/expenses`、GET / PUT `settlement/expenses/{id}` | 辅助费用池与详情；金额、开票方、实际收款方和先付后票资料；创建/编辑使用 `ExpenseEditorInput`，可同时提交可选 `allocations`；单据与分摊同事务保存；进入付款流程后保护已占用字段 |
| POST `settlement/expenses/{id}/void` | 财务/管理作废未分摊、未付款费用，保留原因和版本 |
| POST `settlement/expenses/{id}/allocations` | `{operationId, expectedVersion, items:[{purchaseOrderId 或 taskId, amount}]}` 原子批量分摊，兼容旧单条字段，不能混用；同批目标不能重复、累计不超金额，任一失败全部回滚。关闭分批分摊时允许首次多目标提交，拒绝后续追加；重复 operationId 重放成功结果。 |
| POST `settlement/expenses/{id}/invoices` | `ExpenseInvoicesInput`：`{operationId,expectedVersion,items:[{invoiceId,expectedVersion,amount}]}` 从已有发票库关联辅费；每张发票与父辅费分别携带版本，`amount="0.00"` 解除该张关联。保留其他采购单/辅费的关联及原件；更改后重新核验，同批全部成功或回滚。 |
| GET / POST `settlement/invoices`、GET / PUT `settlement/invoices/{id}` | 进项发票登记/补录和详情；可同时提交可选 `allocations`，与票面同事务保存；有效票号在账套内防重，允许编辑时修改会回到待核验；已用于付款时票面和分摊锁定，原件可通过附件接口补充 |
| POST `settlement/invoices/{id}/void` | 财务/管理作废未被付款证据使用的发票，保留核验历史 |
| POST `settlement/invoices/{id}/allocations` | 将发票金额分配到采购单或辅助费用 |
| POST `settlement/invoices/{id}/review` | 财务核验或退回；核验前必须存在真实原件 |
| GET / POST `settlement/requests` | 付款申请、货款/辅费/独立款项及明细；提交后进入待核对队列；`queue` 支持 `mine|due|overdue|invoice|returned` |
| GET `settlement/requests/{id}` | 单笔付款申请、已付/剩余、逐行发票证据与原件、实际流水和真实处理历史；仍独立验证岗位及对象范围 |
| POST `settlement/requests/{id}/invoices` | `ProvideInvoiceInput`：`{operationId,expectedVersion,invoiceUsages:[{invoiceAllocationId,requestLineNo,amount}]}`；申请人或财务/管理补足货款或辅费发票证据；可追加同一分摊的可用余额，每行补后金额须完整覆盖申请行，超额/不足全部回滚，旧证据记录保留 |
| POST `settlement/requests/batch` | `RequestBatchInput`：`{operationId,ledgerId,requests:[RequestInput]}`，货款与辅费联合申请；每项保留独立收款资料、金额和发票证据，同账套、同事务，任一失败全部回滚 |
| POST `settlement/requests/{id}/transition` | `withdraw`、`accept`、`return`；退回须填写原因 |
| POST `settlement/requests/{id}/transactions` | 登记已发生的分次付款，不调用银行接口 |
| POST `settlement/transactions/{id}/correct` | 作废旧流水并创建替代流水，保留更正原因 |
| GET / POST `settlement/drafts`、GET / PUT `settlement/drafts/{id}` | 独立款项草稿；草稿不进入待办、不占用采购额度，保存内容含独立款项明细 |
| POST `settlement/drafts/{id}/action` | `action=submit|cancel`；提交时以草稿快照创建 `non_order` 付款申请，取消保留草稿历史 |
| GET / POST `settlement/batches`、GET `settlement/batches/{id}` | 将同账套待核对申请组合为批次，批次不改变单笔申请状态 |
| POST `settlement/adjustments/{id}/red-invoice` | `RedInvoiceInput`：`{operationId,expectedVersion,reference}`，财务/管理补充红字或折让凭据，校验可见性、归档锁与版本并记录真实人员及审计 |
| POST `settlement/adjustments`、`settlement/refunds` | 退货扣减/折让/约定抵扣及供应商实际退款到账 |

所有结算写接口携带 `operationId`，服务器按账套锁和命令表幂等处理；更新既有记录时同时携带 `expectedVersion`，省略版本只兼容早期创建/处理客户端。金额使用十进制字符串；申请、发票证据、实际流水和退款余额由服务器重新计算，409 版本冲突不自动重试。已核验发票必须有完整分摊和真实原件；补充原件会使核验失效。已用于付款的票面和分摊锁定，仍可通过附件接口补充原件，保留已有文件、分摊、付款占用及核验记录；重新核验后才可继续办理要求发票齐全的付款。付款申请支持 `invoiceUsages` 按申请行占用发票证据，实际付款分次登记但不重复消耗。结算附件新增对象类型 `invoice|expense|payment|adjustment|refund`，沿用采购专用存储和对象授权。

工作台读取补充 `files`、有可读来源编号的 `allocations`、发票 `materialStatus`、分摊 `availableEvidence`、辅费 `paid/reserved/available/invoiceComplete` 和申请 `remainingAmount/invoiceMissing/invoiceComplete`。资料状态与财务核验分开；金额及核验事实由服务端产生。任务节点使用精简投影，避免为了结算工作台额外读取所有原件及来源详情。付款 `mine` 队列对财务/管理为待核对，对普通采购为本人的活动申请；`invoice` 只返回已逾期且证据未足额的有效申请。桌面 CSV 导出使用当前账套及筛选后的授权台账，复用 App 的转义和下载工具。

采购单结算详情补充只读 `lines`，按 `lineNo` 排序，包含实际采购物料编码、名称、规格、数量、单位、单价与金额；用于发票关联前的“查看采购单 / 物料”，沿用同一详情接口的对象授权，不增加业务写操作。

结算验收补充规则（2026-11-11）：

- 质保金未设置释放日期时继续保留；累计可付上限取合格入库与预付额度的较高值，并受扣减后应付减质保金约束，不再从部分到货金额重复扣除质保金。退货扣减后的合格金额按剩余应付比例折算。
- 受理、登记付款会再次检查当前可付额度、合同版本、核验状态和原件；到货减少或扣减增加导致超额时阻断办理。桌面分期尾款记录外购入库单编号，并要求付款依据附件上传完成后受理；历史申请兼容原快照。
- 未用于付款的已核验发票允许编辑，更改后回到待核验，原核验记录保留；已用于付款的票面和分摊保持锁定，补充原件仍使用 `POST attachments`，携带发票当前 `expectedVersion`，上传成功递增版本并转为待核验，旧文件及记录保留。待核验期间也不能新增或更改已用发票分摊；已作废或关联已归档任务的发票不能上传。开票日期不得晚于今天，税率为 `0/1/3/6/9/13`；新付款申请的期望日期不得早于今天。
- 辅费读模型增加 `paymentLocked`、`identityLocked`。关联发票/付款后金额和开票方锁定，进入有效付款申请后类别、收款方、资料模式及分摊锁定；仍可补充费用说明。分摊未变时保留原分摊 ID。改变先付后票审批资料需重新批准，单纯补备注不清除批准。
- 选择已有辅费发票时，所有当前有效关联均须提交对应发票版本；解除关联使用零金额，不能通过漏传覆盖他人的并发更改。同一开票方、账套、用途、剩余额度与已用证据锁均由服务端校验。
- 近期到期为今天至未来三天（含边界），逾期为今天之前；已退回的发票不计入逾期待补票队列的有效证据。相同账套内扣减依据及退款银行凭证防重。
- 写接口先进入账套命令事务，再读取并锁定当前对象；幂等重放先于版本校验。PostgreSQL 自动提交模式及两个并发命令已单独验证。

结算输入字段补充约定：

- `RequestInput.lines` 为申请逐行快照数组，每行至少包含 `amount`；货款行使用 `purchaseOrderId` 和可选 `contractVersionId`，辅费行使用 `expenseId` 和可选 `expenseAllocationId`，独立款项行使用 `subject`。所有行金额之和必须等于 `amount`。
- `RequestInput.invoiceUsages` 为发票证据数组，每项使用 `invoiceAllocationId`（兼容读取 `allocationId`）、`requestLineNo`（兼容读取 `lineNo`）和十进制字符串 `amount`。证据只能引用已核验发票分摊，不能超过该分摊剩余额度或申请行金额。
- `RequestInput.resubmissionOf` 只能引用当前用户或管理人员有权重提的 `returned`/`withdrawn` 申请；重提创建新申请并保留旧申请，不覆盖原记录；读取字段为 `resubmissionOfId`。
- `BatchInput` 使用 `ledgerId`、非空 `requestIds` 和可选 `note`；所有申请必须同账套、当前状态为 `pool` 且在调用者对象范围内。批次只组织申请，不合并收款人或银行交易。
- `ExpenseInvoiceLaterReviewInput` 使用 `approved` 和可选 `reason`，仅财务/管理岗位可调用；批准前必须有补票日期和责任人，费用条款变化后需重新审批。
- `CorrectionInput` 使用 `replacesTransactionId`、`correctionReason`、新的付款金额/日期/方式/凭证号及可选 `lines`；服务端先作废旧流水，再原子创建替代流水，旧流水及替代链永久保留。
- `DraftInput` 的 `lines` 每行必须有 `subject` 与十进制字符串 `amount`，合计等于草稿金额；`DraftActionInput.action=submit` 才创建付款申请，`cancel` 只结束草稿生命周期。

| 方法与路径 | 输入 / 行为 |
| --- | --- |
| GET `attachments?objectType=...&objectId=...` | 与对象相同授权范围，分页 |
| POST `attachments` | multipart：`objectType`、`objectId`、目标对象的 `expectedVersion`、`file` |
| GET `attachments/{id}` | 授权后下载，强制附件响应、禁止类型嗅探 |
| GET `audit?objectType=...&objectId=...` | 对象授权范围内的操作历史 |

对象类型 `demand|task|purchase|contract|return|production|bomRun|invoice|expense|payment|adjustment|refund|task-node-record|task-archive`。合同 PDF 使用 `objectType=contract` 和合同版本 UUID；节点记录和归档附件分别使用节点记录 UUID、归档 UUID。默认附件上限 50 MiB，可用 `PROCUREMENT_ATTACHMENT_MAX_BYTES` 调整；内容保存于 `PROCUREMENT_MEDIA_ROOT`（默认 `/app/media`），清单已声明专用持久卷，不开放公开 media 路由。数据库失败时清理本次文件；文件名、大小、SHA-256 与对象链接保存于同一事务。

保留健康检查、会话、员工组织候选、应用管理员权限原接口。迁移和业务表升级不会重建两张旧权限表。


## 同公司、同供应商合并采购

已移除既有采购单的整单合并能力及候选、预览、提交接口。备料参数 `purchaseOrderMode` 仍供按供应商生成采购单使用；既有 `merged` 原单、来源快照及执行保护继续保留，见[按供应商制单与历史合单兼容](purchase-merge.md)。

## 供应商往来概览与历史导入

`supplier-relations/` 的概览、订单、商品和流水支持独立历史档案；新增模板下载、XLSX／CSV预检、确认导入、批次详情／撤销及当前供应商CSV导出。接口字段、日期及授权口径、迁移0058和验证见 [往来概览与历史导入](supplier-overview-alignment.md)。

供应商往来现已全部账套共用，实际业务单据保留原账套。待发布迁移 `0077` 扩展共享供货物料及四位含税参考价：关系列表新增关联状态，详情提供原始来源，创建／更新支持参考价，待关联项可按同单位选择正式物料。推荐接口保留 `unitPrice` 并返回 `priceSource`，共享价优先、账套历史价回退，零价有效。能力 `sharedSupplyReferencePrices=1` 控制旧后端预览写入保护。完整字段、维护命令、导入／撤销约束见 [共享物料与参考价](supplier-materials-shared-20261115.md)，输入契约见 `backend-api-inputs.json` 中的 `SupplyQuery`、`SupplyCreate`、`SupplyPatch`、`SupplyResolve`。
