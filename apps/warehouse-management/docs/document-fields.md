# 仓储管理单据字段总目录

本目录说明仓储管理当前真实 API、数据库模型、前端字段展示和财务字段矩阵中的单据字段。它是开发、测试、接口联调和业务验收的字段参考，不是运行时字段配置文件，也不改变页面、接口或数据库行为。

## 使用范围与字段来源

本目录覆盖仓储管理的来源单据、入库、出库、生产领料、调拨、盘点、采购退货、库存调整和期初导入记录。公司、物料、仓库、库位、条码等主数据不作为单据章节，但会在关联字段中说明。

字段来源按以下优先级解释：

1. 后端 Serializer 和 API action 是接口字段名称、类型和返回结构的准则。
2. Django Model 是数据库字段、外键、快照和持久化关系的准则。
3. 前端 `finance/screenshotFields.js` 维护完整字段注册；`finance/descriptions.js` 选择表单可录入字段，`finance/detailFields.js` 选择只读详情补充字段；公司字段配置控制适用字段的标签、显隐和顺序。三者不混用，CSV 和打印沿用既有契约。
4. [`docs/excel-fields/matrix.md`](excel-fields/matrix.md) 是《仓库业务模块.xlsx》“仓库财务-模块”36 张截图的字段证据。其他入库重点对应图片 22–25。
5. 仓储原型只决定页面布局和操作顺序，不作为真实数据来源。

接口字段统一使用 camelCase；数据库字段使用 snake_case。ID 在接口中以字符串传输，数量最多保留六位小数，金额通常保留两位小数，单价通常保留四位小数。

## 字段来源标记

| 标记 | 含义 |
| --- | --- |
| 用户录入 | 草稿或业务办理时由操作人填写 |
| 来源快照 | 从采购、生产、委外、销售或下推来源复制并冻结的事实 |
| 主数据关联 | 通过真实 ID 关联公司、物料、仓库、库位、批次或库存余额 |
| 库存实时事实 | 从余额、批次或不可变库存流水读取或计算 |
| 状态事件 | 从审核、办理、记账、打印或其他事件记录读取 |
| 服务端计算 | 服务端根据明细、额度、流水或关联单据计算 |
| 系统控制 | ID、版本、幂等令牌、更新时间等技术字段 |

“只读”表示当前接口和页面不允许直接编辑；“草稿可编辑”只适用于对应单据仍处于允许修改的状态。空值显示“未提供”，不自动从其他行或其他来源补值。

## 手工表单可录入的扩展字段

以下规则同时适用于单笔、批量及通用操作弹窗。基本信息中的日期、负责人、仓库、往来方、来源说明、物料、数量、批次和库位沿用各业务原有要求；本节列出的扩展字段均保持原有选填规则。

| 表单 | 单据级扩展字段 | 明细级扩展字段 |
| --- | --- | --- |
| 其他入库 | 部门 `departmentName`、业务员 `salespersonName`、验收 `acceptorName`、保管 `custodianName` | 辅助单位 `auxiliaryUnit`、计划单价 `plannedUnitPrice`、计划价金额 `plannedAmount`、计划模式 `planningMode`、明细备注 `lineNote` |
| 其他出库 | 用途 `purpose`、部门 `departmentName`、业务员 `salespersonName`、发料 `issuerName`、领料人 `receiverName` | 工程项目 `projectName`、辅助属性 `auxiliaryAttribute`、计划模式 `planningMode`、明细备注 `lineNote` |
| 调拨 | 部门 `departmentName`、业务员 `salespersonName`、验收 `acceptorName`、保管 `custodianName` | 辅助属性 `auxiliaryAttribute`、辅助单位 `auxiliaryUnit`、换算率 `conversionRate`、辅助数量 `auxiliaryQuantity`、计划单价 `plannedUnitPrice`、计划价金额 `plannedAmount`、明细备注 `lineNote` |

字段依据为 [Excel 字段矩阵](excel-fields/matrix.md)图片 22–23、26、29；取消类型、源单类型和摘要的手填入口是明确的表单精简约定。`sourceDocumentTypeName`、`documentCategory`、`summary` 以及未列入对应表单的成本对象、产品信息、计划跟踪号等不再提供手填入口。字段注册、API 和来源同步仍保留这些字段；详情按下节适用规则显示，CSV 和打印保持既有字段结构。移除输入框不会触发数据修改；本地开发库的显式清理例外见[快照精简验收](snapshot-fields-acceptance.md#开发库旧字段清理)。

批量其他出库的 `receiverName` 仅在各单据基本信息中填写一次，扩展区不重复显示；批量预填对各单据赋值后仍允许分别修改。调拨不显示领料人及其批量预填入口。单据备注 `note` 与逐行备注 `lineNote` 独立保存；负责人 `ownerName` 与业务员 `salespersonName` 具有独立含义。辅助计量和计划价格仅为快照，不执行单位换算，也不参与库存成本计算。采购、生产、委外等来源驱动表单不开放这些来源快照的手工改写。

前端可录入字段由 [`editableDescriptionFields`](../frontend/src/data/finance/descriptions.js) 按业务类型选择；完整快照与请求序列化继续使用独立的 `descriptionFields` / `descriptionPayload`，不要用表单显隐规则删减来源或 API 字段。

## 只读详情的补充字段

[`snapshotDetailFields`](../frontend/src/data/finance/detailFields.js) 是详情专用选择规则。基本信息与物料明细优先，“来源与业务字段快照”只显示剩余适用信息；无剩余字段时隐藏整个区块。不按显示值去重，空值继续显示“未提供”，`0` 与“否”正常保留。物料代码在补充表中作为明细定位列保留。

| 单据 | 适用补充字段 | 排除或去重规则 |
| --- | --- | --- |
| 其他入库 | 上节其他入库扩展字段、本系统制单及记账信息 | 不展示来源审核、来源打印、摘要、用途、产品或成本对象；明细已显示库存单位成本，基本信息已显示打印发起次数，不再重复 |
| 其他出库 | 其他出库扩展字段、本系统制单、仓库审核及记账信息 | 不套用其他入库验收／保管或通用来源审核字段；基本信息已渲染的领料人通过调用参数排除 |
| 调拨 | 调拨扩展字段、制单、真实仓库审核及记账人／成本事实 | 发出、接收在基本信息及流程区展示；不添加含义不明确的通用记账标志，不显示来源审核、领料或计划模式 |
| 采购 | 采购来源字段；实际入库另保留冻结来源价格与本次库存记账事实 | 源单视图没有实际单据的记账或仓库审核字段；来源状态已包含审批结果时不重复审核标志；采购经办作为负责人展示时不再重复 |
| 生产入库／生产领料 | 分别使用产成品来源／投料来源集合 | 入库不混入投料用量；累计、待办理、剩余额度已在主表展示时不重复；没有仓储审核步骤时不添加仓库审核字段 |
| 委外入库／实际耗用 | 分别使用订单产出／投料耗用集合 | 委外入库排除子项类型、单位用量、需求、计划发料、损耗及报废等投料专属字段；投料子表保留对应信息 |
| 销售 | 销售来源字段与实际出库的仓库审核、库存记账事实 | 来源审核和仓库审核含义独立；来源打印与本系统打印发起次数含义独立，基本信息已有后者时仅去掉后者的重复展示 |
| 退料入库 | 原领料行继承的描述／价格快照与本次入库事实 | 不套用其他入库全集，不展示原投料的待领额度、用量或需求字段；原单关联由详情保留 |
| 采购退货关联出库 | 本系统制单与库存处理事实 | 原采购、原收货及退货关联由详情保留，不套用手工其他出库的用途或来源审核字段 |
| 未知类型 | 实际单据仅公共制单信息；未知源单无扩展集合 | 不回退到全部扩展字段；公共信息也已展示时隐藏快照区 |

[`FinanceSnapshotDetails`](../frontend/src/components/movements/FinanceSnapshotDetails.vue) 接收 `displayedHeaderKeys` 和 `displayedLineKeys`，调用方只传实际已渲染的字段。公司自定义别名按底层 `sourceKey` 去重：已有基本字段优先，否则取排序最前的启用别名。配置可以改名、隐藏或排序适用字段，但不能使其他单据类型的字段重新出现。来源详情投影也使用同一选择规则。

负责人和业务员、来源审核和仓库审核、来源价格和库存成本具有不同含义，即使当前值相同也不合并。历史旧流程的缺失信息仍为“未提供”，不补造审批、质检、退货或记账过程。

## 库存单位成本与零成本确认

库存金额使用实际批次成本：`在库基本数量 × InventoryLot.unit_cost`，金额显示两位小数。来源单价、含税价、计划单价和计划金额分别保存，不因仓储补填成本而改写，也不执行辅助单位换算。

| 字段键 | 数据库字段 | 显示名称 | 层级/类型 | 来源 | 必填与编辑 | 页面用途/限制 |
| --- | --- | --- | --- | --- | --- | --- |
| `unitCost` | `InventoryLot.unit_cost`，通过入库明细 `lot_id` 关联 | 库存单位成本 | 登记明细/四位小数 | 用户录入或来源快照 | 新增采购、生产、委外、其他入库明细必须明确提供；来源已有明确价格时可预填，未提供保持空白 | 表单、详情、记账；允许 0，拒绝缺失、null、空白、负数、非法值和超四位小数 |
| `unitCost` | 原出库明细/库存余额的 `lot_id → unit_cost` | 继承库存单位成本 | 退料、调拨接收、调整、盘点明细/四位小数 | 库存实时事实 | 只读；从原批次继承，禁止本次重估 | 正向零成本增库仍须确认；负向、锁定和解锁不需要零成本确认 |
| `unitCost` | `InitialStockImportRow.unit_cost` | 期初库存单位成本 | 导入行/四位小数 | 用户录入 | 正库存行必须提供成本列和非空单元格 | 缺失产生行级错误；明确零值可预览，确认增库前再次确认 |
| `unitPrice` | `PurchaseOrderLine.unit_price` / `OutsourcedOrderLine.unit_price` | 来源单价 | 来源明细/可空四位小数 | 来源快照 | 仓储只读；未提供为 null，明确 0 为零值 | 可用于登记成本预填；本次补填库存成本不会修改来源价格 |
| `sourceUnitPrice` | `InboundOrderLine.source_unit_price` | 来源价格快照 | 入库明细/可空四位小数 | 来源快照 | 只读，可为空 | 来源追溯，与 `unitCost` 独立保存 |
| `zeroCostConfirmed` | 无独立单据列；进入命令签名，登记使用既有事件留痕 | 本次零成本确认 | 请求/严格布尔 | 用户录入、系统控制 | 零成本登记和最终零成本增库分别确认 | 仅接受 JSON true/false；绑定本次公司、明细、数量、成本和版本；不持久化为全局选项 |
| `zeroCostConfirmed` | `InventoryLedgerEntry.zero_cost_confirmed` | 零成本增库已确认 | 流水/布尔 | 状态事件 | 响应只读，默认 false | 仅新发生且已确认的正向零成本流水为 true；操作者和时间沿用流水字段，历史不补造 |

单笔和批量只显示一个合并确认框，列出本次零成本的公司、单据、物料、批次和数量，按钮为“确认按零成本办理”。取消不提交并保留草稿；相关输入变化后必须重新确认。采购登记、生产登记等保存操作不等于已记账，登记时的确认不能授权后续上架增库。后端重新读取实际来源及批次成本，返回 `COST_REQUIRED` 或带 `details.lines` 的 `ZERO_COST_CONFIRMATION_REQUIRED`；任一明细失败整批回滚。

已成功命令按原内容、令牌及确认结果重试，不重复记账；历史已成功命令不补确认，历史未完成零成本单据后续增库遵循新规则。历史库存、批次成本及流水金额保持原样。

实现入口：[成本校验](../backend/warehouse_management_api/application/inventory_costs.py)、[公共记账](../backend/warehouse_management_api/inventory/posting.py)、[前端成本与确认](../frontend/src/data/inventoryCosts.js)。

## 单据与状态总览

| 单据 | API/模型 | 主要类型 | 主要状态或阶段 | 库存影响 |
| --- | --- | --- | --- | --- |
| 采购订单 | `source-documents/purchase-orders` / `PurchaseOrder` | 采购来源 | 来源审核、收货进度、质检、退货进度 | 来源本身不记库存 |
| 生产任务单 | `source-documents/production-tasks` / `ProductionTask` | 生产入库、生产领料来源 | 下达、执行、结案、入库/投料进度 | 来源本身不记库存 |
| 委外订单 | `source-documents/outsourced-orders` / `OutsourcedOrder` | 委外入库、委外耗用来源 | 审核、执行、关闭、入库/耗用进度 | 来源本身不记库存 |
| 销售申请 | `source-documents/sales-requests` / `SalesRequest` | 销售出库来源 | 审批、下推、仓库审核、备货、出库 | 来源本身不扣库存 |
| 销售下推 | `source-documents/sales-requests/{id}` 的 `deliveryPushes` / `SalesDeliveryPush` | 销售出库依据 | 下推版本、明细数量 | 确认出库时扣库存 |
| 入库单 | `operations/inbound` / `InboundOrder` | 采购、生产、委外、退料、其他入库 | 草稿、待质检、待上架、待退货、已完成 | 确认入库时增加库存 |
| 出库单 | `operations/outbound` / `OutboundOrder` | 销售、生产领料、调拨关联、其他出库、采购退货 | 待审核、待出库、待拣货、已出库、已完成 | 确认出库时扣库存 |
| 生产领料单 | `operations/requisitions` / `ProductionRequisition` | 生产投料 | 草稿、待实领、待补领、已出库 | 确认实领时扣库存 |
| 调拨单 | `operations/transfers` / `TransferOrder` | 同公司或跨公司调拨 | 待审核、待备货、待发出、运输中、待接收确认、已完成 | 发出扣来源，接收增加目标 |
| 盘点单 | `operations/counts` / `InventoryCount` | 库存盘点 | 待开始、盘点中、已完成 | 差异确认生成调整记账 |
| 采购退货单 | `operations/purchase-returns` / `PurchaseReturn` | 未入库不合格、入库后退货 | 待下推、已下推、已退回 | 入库后退货的关联出库扣库存 |
| 库存调整 | `inventory/adjustments` / `InventoryAdjustment` | 数量调整、盘点差异 | 草稿、已记账 | 记账时调整余额并生成流水 |
| 期初导入 | `inventory/initial-imports` / `InitialStockImport` | CSV/XLS/XLSX 期初库存 | 预览、已导入、错误 | 确认导入时建立期初库存事实 |

## 来源单据

来源单据是仓库办理的业务依据。来源数据是只读快照；仓库不能通过仓储页面修改采购、生产、委外或销售来源的原始业务字段。

### 采购订单

#### 单据头字段

| 字段键 | 数据库字段 | 显示名称 | 层级/类型 | 来源 | 必填与编辑 | 页面用途/限制 |
| --- | --- | --- | --- | --- | --- | --- |
| `companyId` | `company_id` | 公司 | 单据头/ID | 主数据关联 | 只读 | 公司范围和归属校验 |
| `id` | `id` | 采购订单 ID | 系统/ID | 系统控制 | 只读 | 真实定位，不用单号代替 |
| `documentNo` | `document_no` | 采购订单号 | 单据头/文本 | 来源快照 | 只读 | 列表、详情、导出、来源追溯 |
| `taskNo` | `task_no` | 任务号 | 单据头/文本 | 来源快照 | 只读 | 采购与生产协同定位 |
| `supplierExternalId` | `supplier_external_id` | 供应商 ID | 单据头/ID | 来源快照 | 只读 | 往来方追溯 |
| `supplierName` | `supplier_name` | 供应商 | 单据头/文本 | 来源快照 | 只读 | 查询、详情、打印 |
| `orderDate` | `order_date` | 订单日期 | 单据头/日期 | 来源快照 | 只读 | 查询、排序、导出 |
| `dueDate` | `due_date` | 交期 | 单据头/日期 | 来源快照 | 只读 | 详情和进度 |
| `sourceApprovalFlag` | `source_approval_flag` | 来源审核标志 | 单据头/布尔 | 来源快照 | 只读 | 收货准入；不是仓库审核 |
| `sourceClosedFlag` | `source_closed_flag` | 来源关闭标志 | 单据头/布尔 | 来源快照 | 只读 | 关闭后禁止新增收货 |
| `sourceValid` | `source_valid` | 来源有效 | 单据头/布尔 | 服务端计算 | 只读 | 资格判断和历史查看 |
| `revision` | `revision` | 来源版本 | 系统/字符串 | 系统控制 | 只读 | 收货提交时版本校验 |
| `businessDomain` | `business_domain` | 业务域 | 单据头/文本 | 来源快照 | 只读 | 筛选和展示 |
| `departmentId` | `department_id` | 部门 | 单据头/ID | 来源快照 | 只读 | 查询和详情 |
| `ownerUserId` | `owner_user_id` | 负责人 ID | 单据头/ID | 来源快照 | 只读 | 详情和权限上下文 |
| `createdById`/`createdByName` | `created_by_id`/`created_by_name` | 来源制单人 | 单据头/身份 | 来源快照 | 只读 | 审计信息 |
| `createdAt`/`updatedAt` | `created_at`/`updated_at` | 创建/更新时间 | 系统/时间 | 系统控制 | 只读 | 详情、版本和缓存 |
| `version` | `updated_at` | 当前版本 | 系统/时间字符串 | 系统控制 | 只读 | 并发提交校验 |

#### 明细字段

| 字段键 | 显示名称 | 层级/类型 | 来源 | 业务说明 |
| --- | --- | --- | --- | --- |
| `id`/`purchaseOrderId` | 明细 ID/采购订单 ID | 明细/ID | 系统控制 | 关联真实明细，不按名称定位 |
| `lineNo` | 行号 | 明细/整数 | 来源快照 | 显示和稳定排序 |
| `sourceLineId` | 来源行号 | 明细/文本 | 来源快照 | 上游来源追溯 |
| `materialId`/`materialCode`/`materialName` | 物料 ID/编码/名称 | 明细/ID+文本 | 主数据及来源快照 | 物料来自全局档案；来源单和仓库必须属于当前公司 |
| `specification`/`unit` | 规格/基本单位 | 明细/文本 | 来源快照 | 不从第一行套用单位 |
| `orderedQuantity`/`requestedQuantity` | 订单量/需求量 | 明细/六位小数 | 来源快照 | 只读来源额度 |
| `receivedQuantity`/`pendingQuantity`/`remainingQuantity` | 已收/待办理/剩余可收 | 计算/六位小数 | 服务端计算 | 占用额度和实际流水分别计算 |
| `unitPrice`/`taxInclusiveUnitPrice`/`priceTaxTotal` | 单价/含税单价/价税合计 | 明细/金额 | 来源快照 | 仓库只读，不参与库存单位换算 |
| `progress` | 办理进度 | 计算/对象 | 服务端计算 | 列表、抽屉和批量资格共同使用 |

### 生产任务、委外订单、销售申请和销售下推

这些来源单据共用公司、真实 ID、单号、日期、负责人、来源有效性、审核/关闭标志、版本、创建/更新时间和明细结构。差异字段如下：

| 单据 | 单据特有字段 | 明细/关联字段 | 办理用途 |
| --- | --- | --- | --- |
| 生产任务 | `taskNo`、`productionTaskId`、`releasedDate`、`releasedByName`、`closedDate`、`closedByName`、`sourceExecutionStatus`、`sourceRequisitionStatus` | 生产输出行、投料行、`productCode`、`productName`、`productSpecification`、`requiredQuantity`、`plannedIssueQuantity`、`lossQuantity` | 生产完工入库、生产领料和待补领判断 |
| 委外订单 | `documentNo`、`supplierName`、`orderDate`、`dueDate`、`outsourcedType`、`sourceExecutionStatus` | 委外物料行、委外投料行、`orderedQuantity`、`unitPrice`、`feedingLines` | 委外收货、委外耗用和采购处理进度 |
| 销售申请 | `requestNo`、`salesOrderNo`、`customerExternalId`、`customerName`、`applicantUserId`、`applicantName`、`requestDate`、`currentApprovalStatus`、`currentApproval`、`revision` | `requestedQuantity`、销售申请明细、下推记录 | 仓库只接收真实审批和下推结果 |
| 销售下推 | `pushId`、`pushNo`、`pushedAt`、`salesRequestId`、`sourceRevision` | `sourceLineId`、下推数量、发货明细 | 生成待审核销售出库，不直接扣库存 |

生产和委外来源还返回 `feedingLines` 或输出明细；销售申请还返回 `deliveryPushes` 和当前审批记录。采购、生产、委外和销售来源的 `lines`、`progress`、输出行、投料行和审批对象均属于嵌套字段，字段语义分别沿用本节的明细、进度和审批定义。所有来源明细的数量均为服务端事实，不允许前端估算剩余量。

## 入库单据

### 入库单公共字段

采购、生产、委外、退料和其他入库最终都返回 `InboundOrder`。公共单据头字段如下：

| 字段键 | 数据库字段 | 来源 | 必填/可编辑 | 说明 |
| --- | --- | --- | --- | --- |
| `companyId`、`id`、`documentNo` | `company_id`、`id`、`document_no` | 系统/主数据 | 只读 | 公司和真实单据定位 |
| `inboundType` | `inbound_type` | 用户录入或来源快照 | 创建时确定 | 采购、生产、委外、退料、其他入库 |
| `sourceDisplay`、`sourceDocumentId` | `source_display`、`source_document_id` | 来源快照或用户录入 | 来源单只读；其他入库可选 | 其他入库只是说明文字，不是来源外键 |
| `sourceValid` | `source_valid` | 服务端计算 | 只读 | 失效来源禁止新增办理 |
| `purchaseOrderId`、`productionTaskId`、`outsourcedOrderId` | 对应外键 | 主数据关联 | 只读 | 仅来源型入库填写 |
| `taskNo`、`partyExternalId`、`partyName` | 对应字段 | 来源快照或用户录入 | 其他入库可录入往来方 | 供应商、车间或人工说明 |
| `warehouseId`、`defaultLocationId` | 对应外键 | 主数据关联 | 创建/办理时必须有效 | 仓库和库位必须同公司 |
| `totalQuantity`、`itemCount` | `total_quantity`、`item_count` | 服务端计算 | 只读 | 数量按基本单位分别汇总 |
| `status`、`documentDate`、`ownerUserId`、`ownerName`、`priority`、`note` | 对应字段 | 用户录入/状态事件 | 草稿阶段可编辑 | 业务日期、负责人和备注 |
| `arrivalVerified`、`arrivalNote` | 对应字段 | 状态事件/用户录入 | 到货核验阶段 | 核验不增加库存 |
| `qualityChecked`、`qualityCheckedBy`、`qualityCheckedAt`、`qualityNote` | 对应字段 | 状态事件 | 采购质检阶段 | 合格和不合格数量在明细中记录 |
| `stockPosted`、`purchasePosted`、`postedAt` | 对应字段/计算 | 库存流水 | 只读 | 只有实际入库才改变库存 |
| `manualReceipt` | `manual_receipt` | 服务端计算 | 只读 | 其他入库为真 |
| `sourceApprovalFlag`、`sourceApprovedById`、`sourceApprovedByName`、`sourceApprovedAt` | 来源快照 | 来源快照 | 只读 | 表示上游审批，不等于仓储审核 |
| `custodianUserId`、`custodianName` | 对应字段 | 用户录入/来源快照 | 办理时可填写 | 保管或收货责任人 |
| `receiptToken`、`workflowVersion`、`version` | 对应字段 | 系统控制 | 只读 | 幂等、历史流程兼容和并发校验 |
| `businessDomain`、`departmentId`、`createdById`、`createdByName`、`createdAt`、`updatedAt` | 对应字段 | 来源快照/系统控制 | 只读 | 审计、筛选和版本 |
| `purchaseHandling`、`consumptionOrderIds`、`putawayAssignment`、`events` | 计算/关联 | 服务端计算/状态事件 | 只读 | 采购处理、关联单、上架分配和操作历史 |

### 入库明细字段

| 字段键 | 显示名称 | 来源 | 业务限制 |
| --- | --- | --- | --- |
| `id`、`inboundOrderId`、`lineNo` | 明细 ID、入库单 ID、行号 | 系统控制 | 真实 ID 定位 |
| `materialId`、`materialCode`、`materialName`、`specification`、`unit` | 物料信息 | 主数据/来源快照 | 物料必须在全局档案中启用；仓库及库位按公司校验 |
| `lotId`、`batchNo`、`barcode` | 批次和条码 | 库存批次/服务端生成 | 批次成本必须一致；条码不自动记账 |
| `locationId` | 库位 | 主数据关联 | 必须属于所选仓库且可用 |
| `registeredQuantity`、`actualQuantity` | 登记量、实收量 | 用户录入/办理事实 | 数量为正，不能超过来源额度 |
| `acceptedQuantity`、`rejectedQuantity`、`qualityNote` | 合格量、不合格量、质检说明 | 质检事件 | 合格量与不合格量之和必须等于实收量 |
| `sourceLineId`、`purchaseOrderLineId`、`productionOutputLineId`、`outsourcedOrderLineId`、`originalIssueLineId` | 来源行关联 | 来源关联 | 退料必须关联真实领料行 |
| `sourceUnitPrice`、`sourceAmount` | 来源单价、来源金额 | 来源快照 | 只读，不等同库存成本 |
| `createdAt`、`updatedAt`、`version` | 明细时间和版本 | 系统控制 | 并发校验 |

### 入库类型差异

| 类型 | 创建入口 | 关键字段 | 主要办理阶段 | 记账规则 |
| --- | --- | --- | --- | --- |
| 采购入库 | 采购订单收货 | 采购订单/来源行、实收、合格、不合格 | 收货 → 质检 → 上架 → 入库 | 仅合格品确认入库时增加库存 |
| 生产入库 | 生产任务输出 | 任务、输出行、逐行仓库/库位 | 登记 → 待上架 → 入库 | 登记和上架分配不记账 |
| 委外入库 | 委外订单 | 委外订单行、供应商、批次 | 登记 → 待上架 → 入库 | 完成入库才增加库存 |
| 退料入库 | 原生产领料记录 | `originalIssueLineId`、原领料行、实际退料量 | 创建 → 上架 → 入库 | 按原领料关联入库，不允许文本伪造来源 |
| 其他入库 | 独立手工单 | 往来方、单据备注、物料、批次、成本、库位及适用扩展字段 | 草稿 → 核验 → 上架 → 入库 | 不要求真实来源；确认入库才增加库存 |

## 出库单据

### 出库单公共字段

| 字段键 | 数据库字段 | 来源 | 说明 |
| --- | --- | --- | --- |
| `companyId`、`id`、`documentNo` | 对应字段 | 系统/主数据 | 公司和真实单据定位 |
| `outboundType` | `outbound_type` | 来源或用户录入 | 销售、生产领料、调拨、其他出库、采购退货等 |
| `sourceDisplay`、`sourceDocumentId`、`sourceValid` | 对应字段 | 来源快照/服务端计算 | 其他出库可使用说明文字，不代表真实来源关联 |
| `productionRequisitionId`、`productionTaskId`、`salesRequestId`、`salesApprovalId`、`transferOrderId` | 对应外键 | 来源关联 | 用于真实追溯和办理资格 |
| `salesDeliveryPushId`、`salesDeliveryPushNo`、`salesOrderNo` | 下推关联字段 | 销售下推 | 销售出库必须来自真实下推 |
| `taskNo`、`targetExternalId`、`targetName` | 对应字段 | 来源快照/用户录入 | 车间、客户或其他去向 |
| `receiverUserId`、`receiverName` | 对应字段 | 用户录入/来源快照 | 领料或领用人 |
| `warehouseId`、`locationSummary` | 对应字段 | 主数据/计算 | 出库位置摘要；明细保存真实余额、批次和库位 |
| `totalQuantity`、`itemCount`、`status`、`documentDate`、`ownerUserId`、`ownerName`、`priority`、`note` | 对应字段 | 用户录入/服务端计算 | 数量、状态、日期、负责人和备注 |
| `prepared`、`preparedBy`、`preparedAt` | 对应字段 | 状态事件 | 备货不扣库存 |
| `stockPosted`、`receiptToken` | 对应字段 | 库存流水/系统控制 | 确认出库时扣库存并幂等 |
| `sourceApprovalFlag`、`sourceApprovedById`、`sourceApprovedByName`、`sourceApprovedAt` | 来源快照 | 来源快照 | 上游审批依据 |
| `salesMethod`、`departmentName`、`businessDomain`、`departmentId` | 业务快照 | 来源快照 | 销售方式、部门和业务归属 |
| `createdById`、`createdByName`、`createdAt`、`updatedAt`、`version`、`events` | 审计/系统 | 系统控制和事件 | 只读 |

### 出库明细字段

| 字段键 | 显示名称 | 来源 | 业务限制 |
| --- | --- | --- | --- |
| `id`、`outboundOrderId`、`lineNo` | 明细 ID、出库单 ID、行号 | 系统控制 | 真实 ID 定位 |
| `materialId`、`materialCode`、`materialName`、`specification`、`unit` | 物料信息 | 库存/来源快照 | 全局物料 ID 必须与库存余额和来源一致，库存/来源公司必须一致 |
| `balanceId`、`lotId`、`batchNo`、`locationId`、`warehouseId`、`barcode` | 库存位置 | 库存实时事实 | 锁定量、可用量和批次成本重新校验 |
| `quantity`、`availableReturnQuantity` | 出库量、可退量 | 用户录入/服务端计算 | 六位小数；不得超可用或可退额度 |
| `sourceLineId`、`salesDeliveryPushLineId`、`productionFeedingLineId`、`productionRequisitionLineId`、`salesRequestLineId`、`transferOrderLineId` | 来源行关联 | 来源关联 | 追溯和来源进度 |
| `sourceUnitPrice`、`sourceAmount` | 来源单价、金额 | 来源快照 | 只读 |
| `projectExternalId`、`projectName` | 工程项目 | 来源快照 | 生产/销售等业务描述 |
| `createdAt`、`updatedAt`、`version` | 时间和版本 | 系统控制 | 并发校验 |

### 出库类型差异

| 类型 | 主要字段 | 状态与库存影响 |
| --- | --- | --- |
| 销售出库 | 销售申请、下推编号、销售审批、客户、销售方式 | 待审核 → 待出库 → 备货 → 已出库；仅确认出库扣库存 |
| 生产领料 | 生产任务、领料单、投料行、备货量、实领量、未领原因 | 草稿 → 待实领 → 待补领/已出库；仅实领确认扣库存 |
| 调拨 | 调出/调入公司、调出/调入仓库、同一全局物料、来源批次 | 发出扣来源；接收增加目标；跨公司接收生成目标公司独立批次 |
| 其他出库 | 去向、领用人、用途、物料和库存位置 | 待审核 → 待拣货 → 已出库；审核和备货不扣库存 |
| 采购退货关联出库 | 采购退货单、原入库、供应商、可退余额 | 退货确认生成关联出库并扣可用库存 |

## 生产领料、调拨和盘点

### 生产领料单

单据头字段为 `companyId`、`id`、`requisitionNo`、`productionTaskId`、`status`、`revision`、`sourceRevision`、`warehouseId`、`requisitionDate`、`departmentId`、`departmentName`、`receiverUserId`、`receiverName`、`ownerUserId`、`ownerName`、`note`、`sourceApprovalFlag`、`sourceApprovedById`、`sourceApprovedByName`、`sourceApprovedAt`、`outboundOrderId`、`createdById`、`createdByName`、`createdAt`、`updatedAt`、`version`、`preparedAt`、`preparedBy`、`lines` 和 `events`。

明细字段为 `id`、`requisitionId`、`lineNo`、`feedingLineId`、`sourceLineId`、`balanceId`、`requestedQuantity`、`preparedQuantity`、`actualIssuedQuantity`、`unissuedReason`、`createdAt`、`updatedAt` 和 `version`。需求量来自生产投料来源，备货量来自草稿，实领量来自实际回填，未领原因由操作人填写；只有确认实领生成出库流水。

### 调拨单

| 字段组 | 字段键 | 来源/限制 |
| --- | --- | --- |
| 归属与编号 | `companyId`、`fromCompanyId`、`toCompanyId`、`id`、`documentNo`、`workflowVersion` | 调出公司归属；跨公司时明确目标公司 |
| 位置 | `fromWarehouseId`、`fromWarehouseName`、`toWarehouseId`、`toWarehouseName` | 仓库必须有效；跨公司接收位置由目标公司选择 |
| 数量与状态 | `transferType`、`totalQuantity`、`itemCount`、`status`、`plannedDate`、`dispatched`、`received` | 服务端计算；状态阶段不重复记账 |
| 责任与说明 | `ownerUserId`、`ownerName`、`custodianUserId`、`custodianName`、`note`、`businessDomain`、`departmentId` | 用户录入或来源快照 |
| 审计 | `sourceApprovalFlag`、`sourceApprovedById`、`sourceApprovedByName`、`sourceApprovedAt`、`sourcePrintCount`、`createdById`、`createdByName`、`createdAt`、`updatedAt`、`version` | 只读 |
| 明细 | `materialId`、`materialCode`、`materialName`、`sourceBalanceId`、`sourceLotId`、`sourceBatchNo`、`sourceLocationId`、`quantity`、`toMaterialId`、`toLocationId`、`targetBatchNo`、`sourceUnitCost`、`targetUnitCost` | 同公司沿用物料和批次；跨公司沿用同一全局物料 ID，接收生成目标公司独立批次 |
| 事件 | `id`、`transferOrderId`、`eventType`、`fromStatus`、`toStatus`、`occurredAt`、`actorUserId`、`actorName`、`text`、`effectiveUserId`、`effectiveUserName` | 审核、备货、发出、到达、接收历史 |

### 盘点单

单据头字段为 `companyId`、`id`、`documentNo`、`warehouseId`、`scopeDescription`、`plannedDate`、`status`、`ownerUserId`、`ownerName`、`differenceQuantity`、`note`、`businessDomain`、`departmentId`、`createdById`、`createdByName`、`createdAt`、`updatedAt`、`version`、`lines` 和 `events`。

明细字段包括 `id`、`countId`、`lineNo`、`balanceId`、`materialId`、`lotId`、`warehouseId`、`locationId`、`bookQuantity`、`actualQuantity`、`differenceQuantity`、`lineStatus`、`note`、`createdAt`、`updatedAt` 和 `version`。实盘数量保存后，差异确认生成库存调整，不直接改写账面数量。

## 采购退货、库存调整和期初导入

### 采购退货单

| 字段键 | 显示名称 | 来源 | 业务限制 |
| --- | --- | --- | --- |
| `id`、`documentNo` | 退货单 ID/单号 | 系统控制 | 公司内唯一 |
| `inboundId`、`inboundNo` | 原入库 ID/单号 | 真实关联 | 不允许仅凭文本指定原入库 |
| `purchaseOrderId`、`purchaseOrderNo` | 原采购订单 | 真实关联 | 退货追溯和补货额度 |
| `outboundId`、`outboundNo` | 关联出库 | 服务端生成 | 入库后退货才有 |
| `supplierName` | 供应商 | 来源快照 | 只读 |
| `returnType` | 退货类型 | 用户选择 | `未入库不合格` 或 `入库后退货` |
| `documentDate`、`ownerName`、`totalQuantity`、`status`、`note` | 日期、负责人、数量、状态、备注 | 用户录入/服务端计算 | 下推和实际退回分阶段 |
| `version`、`lines`、`events` | 版本、明细、事件 | 系统控制/状态事件 | 幂等和追溯 |

退货明细为 `id`、`inboundLineId`、`balanceId`、`materialId`、`materialCode`、`materialName`、`specification`、`unit` 和 `quantity`。退货事件至少记录 `id`、`occurredAt`、`actorName`、`effectiveUserName` 和 `text`。

### 库存调整记录

单据头字段：`companyId`、`id`、`documentNo`、`sourceType`、`sourceCountId`、`adjustmentDate`、`status`、`reason`、`ownerUserId`、`ownerName`、`postedAt`、`createdById`、`createdByName`、`createdAt`、`updatedAt`、`version` 和 `lines`。

明细字段：`id`、`adjustmentId`、`lineNo`、`balanceId`、`materialId`、`lotId`、`warehouseId`、`locationId`、`materialCode`、`materialName`、`specification`、`unit`、`warehouseName`、`locationCode`、`batchNo`、`quantityDelta`、`quantityBefore`、`quantityAfter`、`lockedBefore`、`lockedAfter`、`unitCost` 和 `createdAt`。调整必须保留调整前后数量、锁定量和原因。

### 期初库存导入

导入任务字段：`companyId`、`id`、`warehouseId`、`warehouseName`、`balanceAsOfDate`、`fiscalYear`、`fiscalPeriod`、`fileName`、`status`、`totalRows`、`validRows`、`importedRows`、`errorRows`、`importedById`、`importedByName`、`importedAt`、`createdAt`、`updatedAt`、`version` 和 `rows`。

导入行字段：`id`、`importJobId`、`rowNumber`、`materialId`、`materialCode`、`materialName`、`materialCategory`、`specification`、`unit`、`locationId`、`locationCode`、`lotId`、`batchNo`、`onHandQuantity`、`lockedQuantity`、`safetyQuantity`、`unitCost`、`rowStatus`、`errorMessage`、`appliedBalanceId` 和 `createdAt`。预览只校验和保存预览，不改变库存；确认后才建立库存事实。

## 公共财务与业务快照字段

前端统一字段注册表 [`frontend/src/data/finance/screenshotFields.js`](../frontend/src/data/finance/screenshotFields.js) 同时服务于列表、详情、CSV 和打印。以下字段按语义归类，具体业务类型由 `screenshotProfile` 决定：

| 字段组 | 字段键 | 来源/用途 |
| --- | --- | --- |
| 来源审核 | `sourceApprovalFlag`、`sourceClosedFlag`、`sourceVoidFlag`、`sourcePostedFlag`、`sourceRedBlue`、`sourceApprovedByName`、`sourceApprovedAt` | 来源快照，只读；不等于仓储系统审核 |
| 来源状态 | `sourceDocumentStatus`、`sourceExecutionStatus`、`sourceRequisitionStatus`、`releasedDate`、`releasedByName`、`closedDate`、`closedByName` | 生产/委外/领料来源进度 |
| 经办人员 | `createdByName`、`sourceCreatedByName`、`buyerName`、`departmentName`、`salespersonName`、`custodianName`、`acceptorName`、`issuerName`、`receiverName` | 来源快照或本系统真实操作人 |
| 单据描述 | `documentCategory`、`summary`、`purpose`、`salesMethod`、`outsourcedType`、`projectName`、`costObjectCode`、`costObjectName`、`lineNote` | 用户录入或业务描述快照 |
| 价格金额 | `unitPrice`、`taxInclusiveUnitPrice`、`priceTaxTotal`、`sourceUnitPrice`、`sourceAmount`、`sourceTaxInclusiveUnitPrice`、`sourcePriceTaxTotal`、`plannedUnitPrice`、`plannedAmount` | 来源/计划价格；不自动参与库存成本计算 |
| 辅助计量 | `auxiliaryAttribute`、`auxiliaryUnit`、`conversionRate`、`auxiliaryQuantity` | 快照展示；不替代基本单位数量 |
| 计划信息 | `planningMode`、`planningTrackingNo`、`productCode`、`productName`、`productSpecification` | 来源或计划快照 |
| 生产投料 | `componentType`、`unitDosage`、`standardDosage`、`lossRate`、`scrapQuantity`、`plannedIssueDate`、`requiredQuantity`、`plannedIssueQuantity`、`lossQuantity` | 生产/委外投料来源 |
| 实际库存 | `unitCost`、`costAmount`、`receivedQuantity`、`pendingQuantity`、`remainingQuantity`、`stockPosted`、`postedByName` | 服务端从库存和流水计算，不能由前端估算 |
| 仓库审核 | `warehouseReviewFlag`、`warehouseReviewer`、`warehouseReviewedAt` | 本系统真实审核事件；没有事件时显示未提供 |
| 打印 | `sourcePrintCount`、`printCount` | 来源历史打印次数与本系统打印发起次数分开 |

详情组件会根据单据类型选择字段 profile，并结合公司字段配置控制显隐和排序。字段没有值时显示“未提供”，不表示字段必填。

## 技术字段附录

以下字段用于接口定位、版本控制、幂等、审计和事件，不应直接作为普通业务表单字段：

| 字段 | 用途 |
| --- | --- |
| `id`、`companyId` | 真实记录和公司归属；名称和单号不能替代 ID |
| `version`、`revision`、`sourceRevision` | 记录或来源版本校验，防止旧页面覆盖新数据 |
| `workflowVersion` | 区分历史旧流程和当前流程，不能据此伪造历史质检 |
| `receiptToken`、`registrationToken`、`returnToken`、`handoffToken` | 业务命令幂等；相同内容重试不得重复记账 |
| `registrationSignature`、`sourceSignature`、`creationSignature` | 草稿/来源内容签名，内容变化后原操作令牌失效 |
| `commandToken`、`idempotencyKey` | 事件和库存流水幂等键 |
| `createdAt`、`updatedAt`、`occurredAt` | 创建、修改和业务事件时间；显示规则由统一时间规范处理 |
| `actorUserId`、`actorName` | 发起操作的实际身份 |
| `effectiveUserId`、`effectiveUserName` | 代理或实际生效身份 |
| `fromStatus`、`toStatus`、`eventType`、`text` | 状态事件的前后状态、事件类型和说明 |
| `rowVersion` | 库存余额并发控制版本 |

事件列表通常最多返回最近 100 条；事件只记录事实，不允许通过修改事件字段逆向改变库存或单据状态。

## 数量、金额和状态口径

- 来源需求、登记数量、实收数量、合格数量、待办理数量、剩余可登记数量和已记账数量分别展示。
- 数量以字符串传输，最多六位小数；按基本单位分别汇总，不把不同单位相加。
- 单价保留四位小数，金额保留两位小数；来源金额、计划金额和库存成本保持不同口径。
- 草稿、审核、备货、质检和上架分配不自动改变库存；只有实际记账动作写入库存流水。
- 全部公司范围可以查询和导出，但业务写入、审核、记账和打印登记必须选择具体公司；调拨按调出/调入公司分别校验。
- 历史旧流程允许部分新字段为空；文档不补造不存在的审批人、质检记录、打印事件或库存流水。

## 维护与验收

字段变更时依次核对后端 Model、Serializer、输入 Serializer、应用服务、前端字段注册表、公司字段配置和 Excel 字段矩阵。新增字段必须说明来源、可编辑性、精度、状态影响和导出/打印用途。

验收要求：

- 来源单、入库、出库、领料、调拨、盘点、采购退货、库存调整和期初导入均有对应字段章节。
- API 返回字段、数据库字段和前端展示字段之间可以通过字段表追溯。
- 其他入库和其他出库的可选来源说明不会被描述成真实来源关联。
- 来源审核与仓储审核、来源打印次数与本系统打印次数、计划价格与库存成本均保持区分。
- 文档内路径可访问，且仓储范围 `git diff --check` 通过；字段映射测试保持通过。
