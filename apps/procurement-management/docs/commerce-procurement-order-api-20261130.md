# 商务与采购订单接口开发规范 V1

> 2026-12-03 更新：本文盘点中的旧销售快照导入及本地建单已退役。当前销售写入仅走本文的商务 V1 协议；旧接口不得作为兼容回退。历史比较保留供追溯。

日期：2026-11-30（北京时间）。状态：**V1 已实现并完成隔离联调，统一预览交付；尚未正式发布或切换生产**。

适用方：商务订单系统 `production-order-new`、采购系统 `procurement-management`。本仓库没有名为 `commerce` 的独立 App；本文“商务 App”指已有销售、商务岗位以及订单确认、拆单、合同录入的 `production-order-new`。如后续更名，使用版本化适配调整，不另建一份订单事实。

## 1. 业务边界

**销售订单由商务维护，采购读取商务正式发布的执行需求，在本地形成来源快照和采购任务，再走采购自己的接单审批及执行流程。**

“商务订单”和“向供应商出具的采购单”是不同单据：

| 数据 | 权威维护方 | 另一方允许做什么 |
| --- | --- | --- |
| 销售订单、客户、项目、销售合同、交付需求、商务拆单结果 | 商务；客户等主档继续引用 CRM | 采购受控读取并保留发布版本 |
| 产品身份、标准编码、名称、单位及 BOM | 产品档案 | 两方按稳定产品 ID 引用；采购保留原有产品匹配和 BOM 校验 |
| 采购公司账套 | 采购；公司主体引用平台目录 | 按主体 ID 建立明确映射，不能按公司名称猜测 |
| 接单审批、产品采购分工、预采购、采购单、委外单、供应商合同及采购结算 | 采购 | 商务读取必要进度投影，不能直接修改采购执行事实 |
| 实际库存、预留、实领、收货及退货 | 仓储及对应业务系统 | 两方引用正式事实；本接口不制造库存或发货事实 |
| 生产任务及实际排程执行 | 采购现有投递流程／生产排程 | 本接口不重复下发生产任务 |

新销售来源应通过商务发布取得；采购现有手填／OCR 入口只作为切换前兼容和历史资料入口，停用新建的时间须在配套实施时安排。内部需求、备库、辅料需求不强制改为商务销售订单。本文定义接口规范，当前实现及验收见文末交付记录；不直接关闭现有入口、迁移历史订单或切换生产。

```mermaid
sequenceDiagram
    participant B as 商务 App
    participant P as 采购后台同步
    participant D as 采购本地库
    participant U as 采购办理页面
    B->>B: 确认订单、锁定执行明细，原事务保存发布版本和事件
    P->>B: 读取增量事件与指定版本快照
    P->>D: 校验映射与版本，原子保存来源、任务及待审批轮次
    P->>B: 回传持久化接入结果
    U->>D: 按页读取本地任务，审批后接收及执行
    P->>B: 回传接收状态与必要执行进度
    opt 采购在首次接收前退回
        U->>D: 保存退回原因、问题明细及待发事件
        P->>B: 异步回传采购退回事件
        B->>B: 有权人员修改，明确重新提交并发布新版本
        P->>D: 应用新版本，保留原任务并新增审批轮次
        P->>B: 回传重新送审及后续审批结果
    end
```

## 2. 当前实现与缺口

以下为 2026-11-30 开发前核对的基线与当时缺口。当前 V1 实现和逐项验收结果见 [交付记录](commerce-procurement-v1-handoff-20261130.md)，不把界面阶段状态等同于真实采购状态。

| 项目 | 当前行为 | V1 要补的内容 |
| --- | --- | --- |
| 商务订单事实 | `SalesOrderRecord`、`SalesOrderLine` 持久化在商务自己的库；部分既有页面接口仍叫 `crm-parity/contracts` | 新增明确的采购来源发布接口，不能让采购依赖浏览器兼容接口或直接读商务库 |
| 商务采购阶段 | 当前阶段展示／重新确认不等于真实采购单据或接收回执 | 显示真实发布、接入、退回及执行状态 |
| 采购来源承接 | 已有 `DemandDocument`、`DemandLine`、`ProcurementTask`、`TaskSource`、`TaskProductSource` | 在这些对象上补服务鉴权、商务稳定身份及接入编排，复用原接单审批 |
| 旧销售快照导入 | `SalesInput` 支持来源 App、外部 ID 和 revision；`import_snapshots` 有预检、同版本冲突和旧版跳过 | 它目前依赖采购业务身份，不是开放给商务的内部 HTTP 契约；不能直接当作已接通 |
| 旧导入覆盖 | `import_sales` 在任务未接收时允许更新；`install_lines` 会重建产品及来源行 | 新接口须按稳定来源行维护映射，不能用重排行号或整删重建破坏已有引用 |
| 已接收保护 | 旧导入返回 `409 SOURCE_RECEIVED`；采购已有接收前来源退回 | 保留保护；已接收后的商务变化形成冲突／变更请求，不自动覆盖 |
| 接单审批退回 | `review_task(decision=return)` 和接收前 `request_source_change` 已保存本地退回、原因及审计 | 补退回事件 outbox、商务待修改入口、退回问题与版本、重新发布关联及新审批轮次；当前本地退回不代表已回传商务 |
| 商务产品映射 | 商务现有行有金蝶编码、产品名称、单位、CRM ID；不保证有采购所需产品档案 ID 和版本 | 增加发布前身份解析和差异确认，不能只按名称匹配 |
| 日期 | 采购要求逐行明确日期；商务履约可能是“预付款后25天”等文本 | 新增明确的逐行要求交期，不能把文字条件或合同签订日猜成日期 |
| 金额精度 | 采购六位；商务现有销售单价／金额字段两位、合同行数量三位 | 边界无损转为六位字符串，不补造原库不存在的精度；不把销售价作为采购价 |

## 3. 发布时点与执行明细

### 3.1 发布准入

商务只有满足以下条件才能发布 `upsert` 需求：订单已完成订单确认且当前不要求重新确认、拆单结果已锁定、订单未删除／取消／归档，主体、人员、全部执行行身份及逐行交期完整。选择了设计定制路线的行，还须完成该路线要求的有效产品身份；直达采购路线不强制补造设计流程。

销售合同录入当前是独立分支，因此**合同编号和合同附件不作为所有采购来源的通用前置条件**；未录入时传空合同号和空附件集合，不能用内部订单号冒充合同号。若某订单自身具有额外的有效业务限制，商务须在发布前执行并返回具体原因，不能要求采购推测界面状态。

商务审核通过不等于采购接单审批通过。接入后初始为采购 `pending_review`，由采购确认分工、审批并接收；不得由服务同步替用户审批或接收。

### 3.2 哪些行传给采购

1. 每个合同产品根据锁定后的最终履约结果确定执行行。已被真实拆单子产品替代的父行只保留来源关系，不再作为另一条需求重复传入。
2. 尚无拆分子行且确需采购执行的原合同产品，生成稳定的执行行身份；不能每次刷新随机生成新 ID。
3. 纯库存直发、不需采购办理的行排除；该订单全部直发时不发布空采购任务。已发布订单后来全部改为直发，须发布撤回事件并执行保护检查。
4. 商务执行数量 `quantity` 是**最终总需求数量**。如来自“父产品数量 × 单件用量”，在商务端精确算定并冻结；采购不再乘一次。保存 `sourceContractLineId` 和单件用量作为依据。
5. 同产品的不同合同来源行、不同拆单行、不同日期或定制要求分别保留，不因物料相同合并。后续合并采购单由采购按来源分配处理。
6. 商务拆单只确定交付产品和来源。采购仍按产品档案读取 BOM，不把商务页面的展示子行自动当作完整 BOM，更不能把父产品和 BOM 子件一起当成成品需求重复展开。
7. 一张商务订单首期映射一份销售来源及一张采购任务，一份发布最多 500 条有效执行行；超限明确阻断，不静默截断或自动拆单。确需多批发布时另行扩展稳定批次身份。

## 4. 身份、字段及精度

### 4.1 身份与编号

| 契约字段 | 来源／映射 | 规则 |
| --- | --- | --- |
| `sourceApp` | 固定 `production-order-new` | 由服务端确定，不相信浏览器传值 |
| `sourceOrderId` | `SalesOrderRecord.id` | UUID，不因改编号、重启阶段或换合同而变化 |
| `sourceOrderNumber` | `SalesOrderRecord.business_no` | 稳定商务业务编号；不是合同号 |
| `contractNumber` | 当前 `SalesOrderRecord.order_no` | 该字段实际上保存 `contractNo`，允许空；旧库上限128，采购上限100，超过100须明确报错，不能截断 |
| `sourceRevision` | 新增发布专用单调整数 | 以字符串传输，范围1至9223372036854775807；不同于 `updatedAt`，也不等于采购 `row_version` |
| `releaseId` | 每一发布版本新建 UUID | 固定指向不可变内容；同一订单同一 revision 只能有一份内容 |
| `sourceLineId` | 稳定商务执行行 ID，最长128字符 | 新增／拆分行使用新 ID；改排序、备注或日期保留原 ID；删除后不复用 |
| `sourceContractLineId` | 商务合同产品稳定 ID | 必填；现有孤立历史拆单行须人工核实，不能靠名称补关联 |
| `procurementDocumentId` | 采购生成的 `DemandDocument.id` | 在接入映射中持久化，不覆盖商务 ID；旧导入需 UUID key 时可由服务端按固定命名空间生成并固化映射 |
| `procurementTaskId`／`taskProductId` | 采购本地 UUID | 回执给商务；商务不得拿其替代自身来源 ID |

唯一接入身份为 `(sourceApp, sourceOrderId)`；唯一执行行身份为 `(sourceApp, sourceOrderId, sourceLineId)`。数据库加相应唯一约束；不能按合同号、客户名、项目名或行号去重。

### 4.2 公司与人员

- 商务 `companySubjectId` 来自有效我方公司主体。当前 `crm_company_entity_id` 经平台目录核实后适配，不能把历史 CRM ID 直接视为平台主体 ID。
- 采购以 `Ledger.subject_id` 进行明确映射并验证启用状态。零个或多个匹配均返回 `LEDGER_MAPPING_REQUIRED`；多账套共主体时管理员须配置 `(sourceApp, companySubjectId) → ledgerId`，不自动选第一个。
- `ledgerId` 仅由采购解析得到。`all` 是页面查看范围，不能写入业务归属；登记及操作不改变顶部“全部账套”视图。
- `requesterUserId` 为发布来源确定的制单／申请人员，`salesUserId` 对应商务订单 `owner_user_id`，`businessUserId` 对应 `business_user_id`。使用 Auth 稳定 userId，姓名只作快照。当前订单缺有效制单人时显式补齐，不用同步服务或任意采购人员代替。
- 发布时校验人员存在、在职启用及本单授权；历史读取保留原姓名快照。采购负责人由采购审批分工确认，商务销售／商务负责人不能自动变成采购负责人。

### 4.3 表头数据字典

下列字段属于 `payload`。来源及版本字段位于外层发布对象，不能在两处保存互相矛盾的值。

| 字段 | 类型／长度 | 必填 | 采购落点／说明 |
| --- | --- | --- | --- |
| `companySubjectId` | string，128 | 是 | 解析具体 `ledgerId`，保存主体快照 |
| `companyName` | string，255 | 是 | 展示快照，不参与身份匹配 |
| `documentDate` | `YYYY-MM-DD` | 是 | `DemandDocument.document_date`；明确的制单日期，不默认取同步当天 |
| `title` | string，255 | 是 | 来源及任务标题 |
| `customerId` | string，128 | 是 | 商务／CRM 稳定客户引用，保存来源快照 |
| `customerName` | string，255 | 是 | `DemandDocument.customer_name` |
| `projectName` | string，255 | 是 | `DemandDocument.project_name` |
| `contractNumber` | string，100 | 是，可空 | `DemandDocument.contract_number`；缺合同不伪造 |
| `requesterUserId`／`salesUserId`／`businessUserId` | string，各64 | 是 | 申请、销售、商务分别保存 |
| `packagingMethod` | string，255 | 是，可空 | 包装要求 |
| `orderType` | string，100 | 是，可空 | 保留商务含义，不直接映射采购办理方式 |
| `warrantyPeriod` | string，100 | 是，可空 | 质保信息 |
| `requestedDueDate` | `YYYY-MM-DD` | 是 | 必须等于全部有效行最早交期，双方独立核对 |
| `deliveryTerms` | string，10000 | 是，可空 | 商务原始履约文字，仅存来源快照，不作为已解析日期 |
| `note` | string，10000 | 是，可空 | 来源说明，不与逐行备注混用 |
| `lines` | array，1–500条 | `upsert` 是 | 完整版本的全部有效执行行，不是补丁 |
| `attachments` | array，0–100项 | 是 | 本次发布可供采购读取的原件清单，可空 |

`documentDate`、逐行交期、包装／质保等不能从商务库确定时，发布前提供相应字段或人工确认入口。不得把合同签订日期、付款条件文本解析结果未经确认直接写入。

### 4.4 执行行数据字典

| 字段 | 类型／长度 | 必填 | 规则／采购映射 |
| --- | --- | --- | --- |
| `sourceLineId` | string，128 | 是 | 稳定执行行身份 |
| `sourceContractLineId` | string，128 | 是 | 原商务产品行身份；无拆分也保留 |
| `lineNo` | integer，1–500 | 是 | 唯一展示顺序，不参与身份 |
| `productArchiveId` | 正整数字符串 | 是 | 产品档案真实 ID；采购适配为 `sourceProductId`，不等于 CRM 产品 ID或采购 item UUID |
| `productArchiveRevision` | string，64 | 是 | 产品档案有效版本，参与匹配校验 |
| `itemCode` | string，128，可空 | 是 | 标准编码；空编码须有明确产品 ID 和有效显式确认 |
| `itemName` | string，255 | 是 | 产品档案标准名称 |
| `model` | string，500，可空 | 是 | 规格／型号；不把 `brand_model` 原样同时写入品牌和型号 |
| `brand` | string，100，可空 | 是 | 有明确品牌才填写；商务合并文本原样另存来源快照 |
| `unit` | string，32 | 是 | 基本单位，不能无条件补“个”或做隐式换算 |
| `quantity` | decimal string，最多6位小数 | 是 | 正数，最终总需求数量；采购 `Quantity` 上限22位总精度（16位整数＋6位小数） |
| `perUnitQuantity` | decimal string，最多6位小数／null | 是，可空 | 单件用量依据，不再参与采购端二次相乘 |
| `requestedDueDate` | `YYYY-MM-DD` | 是 | 本行客户要求日期，不同于采购确认交期或自动到料日期 |
| `isCustom` | boolean | 是 | 商务父行 `customization_type=custom` 可作为父行依据；拆单子行的定制属性须明确维护，不能因父行勾选而推断继承 |
| `customizationContent` | string，10000，可空 | 是 | 定制要求原文 |
| `materialAttribute`／`salesType`／`shippingMethod` | string，各100，可空 | 是 | 原有采购销售明细字段 |
| `labelContent` | string，5000，可空 | 是 | 标签内容 |
| `note` | string，2000，可空 | 是 | 产品备注 |
| `productMatch` | object | 是 | 产品匹配依据，见下文 |

商务可从编码唯一匹配获得候选，但存在多候选、无编码、名称／单位差异时必须人工选定。`productMatch` 保存 `original`、`final`、档案版本、确认人、代理操作者、时间以及差异／数量确认标记。确认人身份必须由商务后端校验并固化，采购信任的是认证后的商务发布证据，不能只接受浏览器勾选的 true。

采购适配到既有产品匹配校验，核对本地 `ProductSyncBinding`、启用／删除状态、产品 ID、版本、编码、名称、单位及数量。当前既有校验包含淘汰产品的显式确认要求，继续执行；废弃／删除对象禁止新增需求。不得自造空确认来跳过差异或单位数量核对。

### 4.5 数值、日期与签名

- 数量和所有可选金额均传普通十进制字符串，不使用 JSON 浮点数、科学计数法、千分位或 `NaN`。金额固定六位，数量最多六位；允许无损去除超出的尾随零，真实超精度报错，不静默舍入来源需求。
- 商务两位销售金额只作销售资料快照时可补零为六位；不改写历史销售值。**销售单价不能写入采购的供应商单价、参考价、合同价或结算额度。** V1 执行需求不要求提供销售金额。
- 日期使用公司业务日期 `YYYY-MM-DD`；时间使用含时区 RFC3339，示例采用 `+08:00`。不按服务器日期自动补交期。
- `contentSignature` 使用 `sha256:` 加64位小写十六进制。对完整发布对象去掉 `contentSignature` 后计算 RFC8785/JCS 规范化 JSON；十进制和 revision 已是字符串，字符串不额外裁切或改 Unicode。数组顺序冻结，`lines` 按 `lineNo,sourceLineId`，附件按 `attachmentId` 固定排序。
- 商务持久化规范化内容和签名，后续读取原版本返回相同内容。不能临时拼最新产品、最新附件或当前时间导致同一版本签名变化。`X-Request-Id` 和传输页元数据不放入发布对象。

### 4.6 采购适配层映射

本契约**不能直接原样提交给现有 `SalesInput` 或 `SalesUploadData`**，它们是严格序列化器，且尚不具备本契约的服务身份和稳定来源行处理。开发一个明确的 V1 适配服务，复用既有领域校验，避免给旧入口放开未知字段。

| V1 数据 | 采购适配结果 | 必须补充的行为 |
| --- | --- | --- |
| 外层来源、订单及发布身份 | `DemandDocument.source_app/external_document_id/external_revision/source_snapshot` | 外部 ID为商务订单 UUID字符串；完整发布留原签名，单独保存本地映射和处理版本 |
| 主体映射 | 具体 `ledgerId` | 校验启用、歧义与固定归属；有任务后不通过新版本转账套 |
| 制单、客户、项目、销售人员等 | 对应 `DemandDocument` 原有列 | 显式保存 `business_user_id`；不能因旧 `import_sales` 未填而丢失商务负责人 |
| `sourceOrderNumber` | 商务来源编号及快照 | 本地来源编号可复用原编号生成器，采购任务继续生成CG号；展示同时保留商务编号和采购编号 |
| `sourceLineId/sourceContractLineId` | 新增稳定来源行映射 | 关联 `DemandLine`、`TaskProduct`、`TaskProductSource`，不能只塞备注或改 `line_no` |
| `productArchiveId/productArchiveRevision` | `sourceProductId/sourceProductRevision`、本地 `itemId` | 按档案绑定解析，不能用 CRM ID或源行 UUID代替 |
| `productMatch` | 既有 `matchConfirmation` 及服务器来源证据 | 映射版本、original/final、显式选择、差异／数量／淘汰确认；确认人审计留商务证据和同步服务双来源 |
| `isCustom/customizationContent` | `is_custom/custom_requirements` 及销售说明 | 显式布尔值权威，不仅靠旧 `salesType` 含“定制”的文字判断 |
| 办理方式、系列 | 产品档案／采购审批决定 | 不从商务订单类型推断 `buy/make/outsource`；默认 `pending` 的仍须在采购审批明确选择 |
| 来源原件 | 既有需求附件服务 | 按发布版本归档和授权；没有原件不调用OCR伪造识别资料 |

未知字段在当前契约版本报错；新增兼容字段先发布能力和版本说明，再由消费者接入，不能静默丢掉交期、来源或定制资料。

## 5. 鉴权、部署与调用范围

所有以下 `/api/internal/...` 均为**拟新增内部路由**，由各 App manifest 声明受控网络和服务发现，不直接对浏览器或公网开放；不在本文中假设现有网关已转发这些路径。开发时配置明确上游地址，不能写死容器 IP。

请求头沿用平台：

```http
Content-Type: application/json
X-Internal-Service: procurement-management-backend
X-Internal-Auth-Secret: <调用方自身的内部服务密钥>
X-Request-Id: <链路追踪 UUID>
```

商务调用采购时服务名为 `production-order-new-backend`。接收方将服务名和 Secret 原样提交 Auth `POST /api/internal/auth/service/validate`，核对返回的 `ok`、`serviceName`、`appId` 和调用方白名单，失败关闭访问。密钥只从本 App 的 Secret 文件读取，不复制对方密钥、不写文档或日志。

| 接收方 | 允许调用方 | 最小范围 |
| --- | --- | --- |
| 商务内部发布、原件、回执接口 | `procurement-management-backend`／`procurement-management` | 仅显式发布给采购的订单版本和其中允许共享的附件 |
| 采购内部接入结果、进度接口 | `production-order-new-backend`／`production-order-new` | 仅映射回本商务来源的必要状态和数量，不开放供应商底价、付款账户或其他来源任务 |

后台服务身份只能执行来源同步和回执，不自动获得采购岗位、接单审批、合同审批或财务权。人员操作通过各自浏览器 BFF 使用正式 Auth 身份和对象范围；代理以有效 userId 授权并另记 actorUserId，不信任请求体中的角色或代理标识。后台无用户令牌时按服务记审计，保留发布时已核验的业务操作人证据，不冒充个人。

## 6. 商务侧需要实现的接口

### 商务人员发布入口

拟新增浏览器 BFF：`POST /api/production-order-new/sales-orders/{sourceOrderId}/procurement-releases`。它不接收内部服务密钥，使用商务正式 Auth会话、同源写保护和当前订单的办理范围；仅该单有确认／发布资格的商务或应用管理员可调用，不能只凭销售人员能查看订单就放行。

```json
{
  "operationId": "ee02be9c-c8d6-4157-b2fb-fe11aba4efc8",
  "expectedUpdatedAt": "2026-11-30T15:00:00+08:00",
  "action": "upsert",
  "reason": ""
}
```

`action` 为 `upsert|withdraw|cancel`，撤回／取消必须写原因；`cancel` 仅在订单取消已生效或同一正式取消事务内允许。服务端锁定订单，从正式库重新组装发布内容，生成 revision及签名，不接受前端提交 `ledgerId`、发布版本或任意产品覆盖。

首次返回201 `{ok:true,item:{releaseId,sourceOrderId,sourceRevision,action,publishedAt}}`；相同 operationId同内容重放返回200。每次仍重新检查权限，再查已保存幂等结果；新操作才核对 `expectedUpdatedAt`，冲突409 `VERSION_CONFLICT`。同业务内容重复发布复用原版本及原时间，不只因新的 `publishedAt` 生成新签名。

首份发布由商务明确操作。发布后的有效需求修订、已发布订单取消／删除必须在原业务事务生成对应版本和事件，或明确阻断该变更直到完成正式变更；不能只改订单而不通知采购。采购退回后的资料修改按6.6节保存为待重提内容，须明确重新提交才发布，不能每次保存都自动重启采购审批。仅修改页面浏览、阶段重启事件、无关票款记录，不产生重复需求。主动撤回与采购拒绝／要求修改属于不同事实，商务页面须区分展示。

以下前缀为 `/api/internal/production-order-new/procurement`，全部待实现。

| 方法／路径 | 用途 |
| --- | --- |
| GET `/capabilities` | 契约及能力协商 |
| GET `/releases` | 初始全量／对账，分页读取截至固定边界的各订单最新发布摘要 |
| GET `/changes` | 按持久化事件序号读取增量，含更新、撤回和取消 |
| GET `/releases/{releaseId}` | 读取指定不可变发布版本的完整对象 |
| GET `/releases/{releaseId}/attachments/{attachmentId}/content` | 读取该版本允许共享的原件 |
| POST `/receipts` | 采购回传来源接入、更新／撤回处理结果 |
| POST `/intake-events` | 采购回传接单审批退回、重新送审、审批及接收的业务事件，见6.6节 |

### 6.1 能力协商

`GET /capabilities`：

```json
{
  "ok": true,
  "contractVersion": "commerce-procurement-v1",
  "features": {
    "immutableOrderReleases": true,
    "stableExecutionLineIds": true,
    "incrementalChanges": true,
    "sourceWithdrawal": true,
    "releaseAttachments": true,
    "intakeReturnEvents": true,
    "intakeReturnResubmission": true
  },
  "limits": {"pageSize": 100, "linesPerRelease": 500, "attachmentsPerRelease": 100}
}
```

这是新接口自身的协商，不表示当前线上 `bootstrap.features` 已有这些字段。能力缺失时停止接入新写入，保留本地已有任务可读，不能回退到批量导入或手工伪造成功。

### 6.2 初始全量与增量分页

`GET /releases?pageSize=20&companySubjectId=...&q=...&cursor=...`：默认20条，允许20／50／100。内部初次全量不加公司或搜索条件；筛选参数仅供对账。第一页建立固定 `snapshotSequence`，后续沿用不透明 cursor，稳定按 `sourceOrderId` 排序，读取该边界内各订单最新版本；包括取消／撤回状态，不因非活动过滤漏掉删除事实。

```json
{
  "ok": true,
  "items": [
    {
      "releaseId": "a5e83ca2-c3b3-4a7b-981f-4df868edcb16",
      "sourceOrderId": "b11cb6eb-9d3c-4164-9a3b-4ad4f2cf22ac",
      "sourceOrderNumber": "DD-INTEGRATION-EXAMPLE",
      "sourceRevision": "3",
      "action": "upsert",
      "contentSignature": "sha256:<完整发布对象的64位十六进制摘要>"
    }
  ],
  "pageSize": 20,
  "snapshotSequence": "1842",
  "nextCursor": null,
  "hasMore": false,
  "asOf": "2026-11-30T15:00:00+08:00"
}
```

`GET /changes?afterSequence=1842&pageSize=100` 从严格大于1842的事件开始。首次请求固定 `upperSequence`，续页使用返回的 cursor，不同时传新的 `afterSequence`。按全局 `sequence` 升序返回，序号允许跳号，不要求相邻。

```json
{
  "ok": true,
  "items": [
    {
      "sequence": "1843",
      "eventId": "757d90a0-6aa0-4e9c-94dd-5c23370491ae",
      "releaseId": "a5e83ca2-c3b3-4a7b-981f-4df868edcb16",
      "sourceOrderId": "b11cb6eb-9d3c-4164-9a3b-4ad4f2cf22ac",
      "sourceRevision": "3",
      "action": "upsert",
      "occurredAt": "2026-11-30T15:01:00+08:00"
    }
  ],
  "upperSequence": "1843",
  "nextAfterSequence": "1843",
  "nextCursor": null,
  "hasMore": false
}
```

实现要求：

- 业务修改、发布专用 revision、完整不可变发布及 outbox 事件在商务同一数据库事务提交；事务回滚不得留下可见事件。事件顺序要与提交可见性一致，不能只用可能乱序提交的自增序号，避免消费者越过尚未提交的低序号事件。可用单一发布水位锁串行分配可见序号。
- 初始全量取完固定边界后，从 `snapshotSequence` 接续增量，消除全量扫描期间的变更缺口。
- cursor 绑定调用方、查询条件和固定边界，有效期24小时；过期返回410 `CURSOR_EXPIRED`。回退到持久化序号重读，不能解释为已读完。
- 增量序号 checkpoint 与分页 cursor 分开保存。所有事件至少先落入采购持久化 inbox 才能推进 checkpoint；应用失败的事件另行持久化重试，不能被下一页冲掉。若采用无 inbox 的顺序应用实现，则整页成功后才能推进 checkpoint。
- 版本和事件首期不自动清理。今后增加保留期必须先补事件保留水位及410 `RESYNC_REQUIRED`，重建同步时也不能删除已有业务任务。
- GET 只读取本地数据，不生成新版本、不写同步缓存、不跨 App 调库存；不能用时间戳 offset 分页或全量反序列化后切页。

### 6.3 完整发布对象

`GET /releases/{releaseId}` 返回 `{ok:true,item:<发布对象>}`。下面为字段齐全的示例，UUID、人员和产品均为说明值，不代表正式单据；签名占位需要由开发实现实际计算。

```json
{
  "contractVersion": "commerce-procurement-v1",
  "releaseId": "a5e83ca2-c3b3-4a7b-981f-4df868edcb16",
  "sourceApp": "production-order-new",
  "sourceOrderId": "b11cb6eb-9d3c-4164-9a3b-4ad4f2cf22ac",
  "sourceOrderNumber": "DD-INTEGRATION-EXAMPLE",
  "sourceRevision": "3",
  "sourceUpdatedAt": "2026-11-30T15:00:00+08:00",
  "action": "upsert",
  "publishedAt": "2026-11-30T15:01:00+08:00",
  "publishedBy": {"userId": "business-user-example", "actorUserId": "business-user-example", "isProxy": false},
  "payload": {
    "companySubjectId": "company-subject-example",
    "companyName": "示例公司主体",
    "documentDate": "2026-11-30",
    "title": "示例项目采购执行需求",
    "customerId": "customer-example",
    "customerName": "示例客户",
    "projectName": "示例项目",
    "contractNumber": "",
    "requesterUserId": "maker-user-example",
    "salesUserId": "sales-user-example",
    "businessUserId": "business-user-example",
    "packagingMethod": "",
    "orderType": "",
    "warrantyPeriod": "",
    "requestedDueDate": "2026-12-20",
    "deliveryTerms": "",
    "note": "",
    "lines": [
      {
        "sourceLineId": "split-line-example-1",
        "sourceContractLineId": "contract-line-example-1",
        "lineNo": 1,
        "productArchiveId": "12345",
        "productArchiveRevision": "product-revision-example",
        "itemCode": "PRODUCT-EXAMPLE",
        "itemName": "示例产品",
        "model": "示例规格",
        "brand": "",
        "unit": "台",
        "quantity": "10.000000",
        "perUnitQuantity": "1.000000",
        "requestedDueDate": "2026-12-20",
        "isCustom": false,
        "customizationContent": "",
        "materialAttribute": "",
        "salesType": "",
        "shippingMethod": "",
        "labelContent": "",
        "note": "",
        "productMatch": {
          "original": {"itemCode": "PRODUCT-EXAMPLE", "itemName": "示例产品", "unit": "台", "quantity": "10.000000"},
          "final": {"itemCode": "PRODUCT-EXAMPLE", "itemName": "示例产品", "unit": "台", "quantity": "10.000000"},
          "sourceProductRevision": "product-revision-example",
          "explicitSelection": true,
          "differencesConfirmed": false,
          "quantityConfirmed": false,
          "obsoleteConfirmed": false,
          "confirmedByUserId": "business-user-example",
          "actorUserId": "business-user-example",
          "isProxy": false,
          "confirmedAt": "2026-11-30T15:00:00+08:00"
        }
      }
    ],
    "attachments": []
  },
  "contentSignature": "sha256:<完整发布对象的64位十六进制摘要>"
}
```

`action=withdraw|cancel` 使用同一外层身份、新 revision 及签名；`payload` 改为 `{companySubjectId, reason, effectiveAt}`，不提供空 `lines` 冒充普通更新。`withdraw` 表示撤回采购需求，`cancel` 表示商务取消来源。重复发布相同内容不增加版本；真实改变及撤回后重新发布必须增加 revision。接收历史版本读取不受当前订单已取消影响，但仍限制服务和附件访问。

### 6.4 原件下载

附件清单字段：`attachmentId`（稳定string，128）、`filename`（255）、`contentType`、`size`（正整数字符串）、`sha256`（64位hex）、`purpose`（`sales_task|sales_contract|drawing|supplement`）、`sourceLineIds`（明确关联行数组，可空）。不得传本地文件路径、Secret、任意外网 URL 或采购无权访问的客户隐私资料。

下载仅在该 `releaseId` 的清单内授权；返回实际文件及正确 `Content-Type`、安全的 `Content-Disposition` 和 `Content-Length`。内容摘要与版本清单一致。重传同 ID 不得替换已发布文件；修订生成新附件版本。原版本所引用原件保留，不能随删除最新附件而丢失。

采购可流式下载并校验长度、摘要及实际类型，沿用正式附件容量限制，超限明确阻断。签名、附件归档和业务落库要作为一个完整接入结果：必需共享原件失败时不标记接入完成；幂等重试复用已完成归档，不重复上传。商务本来没有原件的发布允许空附件，不强制生成 PDF 或调用 OCR。

### 6.5 接入结果回执

`POST /receipts`：

```json
{
  "operationId": "53bb542a-01f1-4c69-a62b-977da0f510c2",
  "releaseId": "a5e83ca2-c3b3-4a7b-981f-4df868edcb16",
  "sourceOrderId": "b11cb6eb-9d3c-4164-9a3b-4ad4f2cf22ac",
  "sourceRevision": "3",
  "contentSignature": "sha256:<该发布对象的实际摘要>",
  "status": "applied",
  "procurementDocumentId": "577d852d-4c9e-498d-a2ee-3c038c15d221",
  "procurementTaskId": "ebcc2d34-eec9-42e4-9490-7c49d1695954",
  "procurementTaskNumber": "CG-EXAMPLE",
  "resultVersion": "1",
  "processedAt": "2026-11-30T15:02:00+08:00",
  "issues": []
}
```

状态：`applied`（已接入／更新，**不代表采购已审批或接收**）、`replayed`、`ignored_older`、`blocked`（资料／映射待补）、`change_required`（已接收或存在引用，须正式变更）、`withdrawn`、`cancelled`。未成功建任务的回执中采购 ID 为 null。问题字段为 `code,field,sourceLineId,message,retryable`。

回执 operationId 相同且请求内容相同返回原结果；同 operationId 改内容返回409。`resultVersion` 为同一来源的采购投影单调版本，与6.6节业务事件共用版本分配；旧回执可记历史，不得覆盖较新技术接入投影，相同结果版本不同内容报冲突。技术回执不得清空业务退回或重置接单状态。回执丢失只重试回执，不重新生成采购任务。正常响应 `{ok:true,item:{operationId,accepted:true,resultVersion}}`，首次201、重放200。

### 6.6 接单审批退回商务与重新提交

本节为**待开发的完整业务闭环**。采购已有本地退回能力，仍须实现事件发送、商务接收和重新送审适配后才算接通。`/receipts` 记录来源版本的技术接入结果；`/intake-events` 记录人员办理结果。采购退回不得记为 `blocked`、`change_required`、商务主动撤回或订单取消。

#### 6.6.1 退回入口与适用边界

| 采购入口 | 人员与前置状态 | 提交后的事实 |
| --- | --- | --- |
| POST `/api/procurement-management/tasks/{id}/review`，`decision=return` | 具有现有接单审批资格，任务为 `pending_review`，存在有效待审批轮次 | 原审批轮次记 `returned`，任务及销售来源记 `returned`，生成 `origin=intake_review` 的退回记录 |
| POST `/api/procurement-management/tasks/{id}/source-change` | 具有现有业务办理资格，任务为 `pending_receive` 且原审批及来源签名仍有效 | 保留 `SourceChangeRequest`，使原审批失效，任务及来源记 `returned`，生成 `origin=before_receipt` 的退回记录 |

两入口均须在原事务重新核对具体账套启用、对象权限、`expectedVersion`、`sourceSignature`、当前应用的商务发布版本，以及**所有产品均未接收且无执行引用**。不能只检查整单 `received_at`；任一产品已接收，或已有BOM执行、库存预留、采购、生产、结算等引用时，整次拒绝并走正式变更，不能退回未接收部分来覆盖整单。

退回必须填写 `note`（去空白后1–2000字符）。配套扩展这两个现有请求，增加必填 UUID `operationId` 和可选 `issues`（最多100项），其他字段及岗位口径保持兼容；商务来源启用本能力后，旧请求缺少操作号须提示配套更新。历史／非商务来源沿原兼容规则，不向商务伪造回传。

问题项为 `{code,field,sourceLineId,message}`：`code` 最长64字符，`field` 最长255字符，使用发布 `payload` 的字段路径；`sourceLineId` 为本次被退回版本中的稳定行 ID，表头问题为 null；`message` 为1–500字符。至少有总退回原因，问题数组可以为空。不得按当前行号回填历史问题或让客户端指定其他订单的行。退回人、代理操作者和时间由采购后端从正式身份及事务生成。

本地退回、来源／审批状态、不可变退回记录、审计与待发事件必须同事务提交。商务暂时不可用时仍保留采购已退回事实，页面区分“已退回，待同步商务”和“商务已接收”，后台持久化重试；不能因网络失败再次退回或回滚成可接收状态。

#### 6.6.2 退回事件接口与字段

拟新增 `POST /api/internal/production-order-new/procurement/intake-events`，使用第5节采购服务鉴权。商务先持久化事件，再按版本更新本地投影，不能在请求里调用采购审批或执行跨库事务。

```json
{
  "operationId": "c51e0a7c-fc39-4c10-9a08-0b4d1dfdf771",
  "eventId": "c51e0a7c-fc39-4c10-9a08-0b4d1dfdf771",
  "eventType": "intake_returned",
  "sourceOrderId": "b11cb6eb-9d3c-4164-9a3b-4ad4f2cf22ac",
  "releaseId": "a5e83ca2-c3b3-4a7b-981f-4df868edcb16",
  "sourceRevision": "3",
  "contentSignature": "sha256:<被退回发布对象的实际摘要>",
  "procurementDocumentId": "577d852d-4c9e-498d-a2ee-3c038c15d221",
  "procurementTaskId": "ebcc2d34-eec9-42e4-9490-7c49d1695954",
  "procurementTaskNumber": "CG-EXAMPLE",
  "resultVersion": "2",
  "intakeStatus": "returned",
  "reviewId": "5cf089ea-5555-4baf-8bbd-570ea00317b4",
  "reviewRound": 1,
  "occurredAt": "2026-11-30T15:10:00+08:00",
  "operator": {
    "userId": "procurement-reviewer-example",
    "name": "示例采购审批人",
    "actorUserId": "procurement-reviewer-example",
    "isProxy": false
  },
  "return": {
    "returnId": "792345dd-2d93-4b43-8e90-0d983062efca",
    "origin": "intake_review",
    "reason": "请补充产品定制说明并重新核对要求交期",
    "issues": [
      {
        "code": "CUSTOMIZATION_INCOMPLETE",
        "field": "lines[0].customizationContent",
        "sourceLineId": "split-line-example-1",
        "message": "请补充本产品的定制要求"
      }
    ]
  }
}
```

| 字段／约束 | 开发要求 |
| --- | --- |
| `operationId`／`eventId` | UUID，由采购在业务事务内生成；事件投递固定使用同一值，不能每次重试换 ID。与人员原始操作号分别保存关联 |
| 来源身份及签名 | 必须精确指向已接入的商务 `upsert` 版本；商务核对本地不可变发布，不能只凭订单号接受退回 |
| 采购身份 | 核对该来源已经确认的文档及任务映射，不能用回传字段重新绑定别的任务或公司 |
| `resultVersion` | 正整数字符串，与6.5节回执共用**同一来源的投影版本空间**，在采购锁内递增；同一版本只产生一份可改变投影的事件／回执 |
| `intakeStatus` | `pending_review`、`pending_receive`、`returned`、`partially_received`、`received`；是接单投影状态，`received` 不表示采购执行完成，也不强制等于任务表的状态枚举 |
| `reviewId`／`reviewRound` | 被退回或本次办理对应的真实审批 UUID及正整数轮次，保留历史，重新审批不得复用旧轮次 |
| `operator` | 有效业务 userId、姓名快照及真实代理 actorUserId；只是已核验操作证据，不赋予商务任何采购审批权 |
| `return` | `intake_returned` 时必填；稳定 UUID `returnId` 对应一次退回事实，`origin` 为 `intake_review` 或 `before_receipt`；原因及问题限制沿6.6.1 |

商务响应 `{ok:true,item:{eventId,accepted:true,projectionApplied:true,resultVersion}}`，首次201、完全相同事件重放200。`accepted` 仅表示事件已持久化，**不表示问题已修正或采购重新审批通过**。旧业务版本事件保留历史、`projectionApplied=false`；同事件 ID或同 `resultVersion` 改内容返回409 `IDEMPOTENCY_CONFLICT`／`RESULT_VERSION_CONFLICT`，不能覆盖。

同一接口还接收 `intake_reopened`、`intake_approved`、`intake_partially_received`、`intake_received`，分别对应新版本待审批、审批通过待接收、部分接收和全部接收；共用来源、映射、版本及人员证据字段。`intake_reopened` 为后台应用结果，`operator=null`，保留原发布人证据，不假造审批人。除退回事件外不重传 `return` 原文，改传可空 `relatedReturnId`，仅用于关联已存在的退回记录；由退回重提产生时必须填写。撤回／取消状态继续由6.5节回执维护，不伪造成审批退回。

#### 6.6.3 商务处理界面与权限

商务订单的采购办理区增加“采购退回／待修改”，展示本次原因、逐行问题、退回人及时间、被退回版本、原发布资料和历次退回／重提记录；负责人使用该单已有的商务负责人，不因收到事件自动给人员授予新权限。不自动发送外部消息。

拟新增商务浏览器只读接口：

- GET `/api/production-order-new/sales-orders/{sourceOrderId}/procurement-returns?page=1&pageSize=20`：默认20、允许50／100，稳定按退回时间倒序及 returnId 排序，返回 `items,page,pageSize,total,totalPages`。
- GET `/api/production-order-new/sales-orders/{sourceOrderId}/procurement-returns/{returnId}`：返回原因、问题、原版本、重提版本、处理状态、`returnVersion`、原操作人和完整处理历史。

两接口只读商务本地已持久化记录，遵守该订单现有读取权限。能查看不代表能修改／重新发布；修改及重提仍需第6节该单的确认／发布权限。所有操作按有效代理身份授权并保留 actor，不能信任前端声称的负责人。

退回仅开放相关采购来源资料的正式修正流程；不直接撤销商务既有订单确认、已签合同、设计或其他履约事实，也不自动重启整个商务阶段。修改触发现有商务重新确认／拆单锁定规则时，必须先完成那些规则再重新发布。公司主体及采购任务归属保持固定，不允许借退回修改跨公司转单。采购侧在新版本成功接入前保持 `returned`，不能接收或执行旧版本。

#### 6.6.4 修改后重新发布

复用商务 `POST /api/production-order-new/sales-orders/{sourceOrderId}/procurement-releases`，不增加绕过原发布校验的直接“恢复采购审批”接口。退回期间可分次保存待重提资料；明确点击重新提交时携带：

```json
{
  "operationId": "5de1accc-66be-4b94-b87d-d8c268efc23e",
  "expectedUpdatedAt": "2026-11-30T15:30:00+08:00",
  "action": "upsert",
  "reason": "已补齐退回资料，重新提交采购接单审批",
  "returnResolution": {
    "returnId": "792345dd-2d93-4b43-8e90-0d983062efca",
    "expectedReturnVersion": "1",
    "resolutionNote": "已补充定制说明，确认交期仍为2026-12-20"
  }
}
```

`returnVersion` 是商务退回处理记录自己的单调版本，以正整数字符串传输，不等于订单 `updatedAt`、来源 revision或采购 `resultVersion`。商务固定顺序锁定订单及退回记录，核对两项预期版本、退回所属订单、最新有效退回、状态和发布准入；`resolutionNote` 去空白后1–2000字符，必须说明处理结果。已经被后续退回替代或关闭的记录不能再次重提。

原发布、问题和审批历史不可改写。重提生成新的 `releaseId` 和更大 `sourceRevision`；已存在的 `sourceLineId`、采购任务及产品映射保持稳定，确属新增／拆分的行才创建新身份。完整发布对象允许新增可选外层 `returnResolution`，由服务端组装 `{returnId,returnEventId,returnedReleaseId,returnedSourceRevision,resolutionNote}`，纳入第4.5节整体签名，首次普通发布可省略；浏览器不得覆盖被退回版本和退回事件身份。两端均须声明 `intakeReturnResubmission` 后使用。

有效退回期间，较新 `upsert` 必须绑定当前退回，不能以普通自动更新绕过重提；不带关联返回409 `RETURN_RESOLUTION_REQUIRED`。即使商务认为原内容无需调整，也允许在说明充分且其他准入满足时明确重提：新的退回处理证据构成新业务版本，必须增加 revision，不能被“相同产品内容复用旧版本”规则吞掉。相同重提操作号及内容只返回原发布；旧事件再次消费不重复创建审批。

采购应用新版本时，在同一锁事务重新核对有效退回及未接收／无执行引用条件，更新来源、使旧审批失效、创建 `roundNo+1` 的待审批轮次，并登记 `intake_reopened` 事件。仍须由采购人员重新审批、填写或确认分工并接收，商务重提不能自动通过。任一校验或原件归档失败均保留原退回状态及旧完整版本，回执明确失败，不能先恢复待接收再异步补资料。

| 退回处理状态 | 含义及迁移依据 |
| --- | --- |
| `open` | 商务已收到退回，尚未正式重提；保存修改不改变采购状态 |
| `resubmitted` | 新发布及处理说明已在商务原子提交；分别展示待接入、接入失败或已待采购审批，不视为解决 |
| `resolved` | 对应新版本接单审批通过，由采购业务事件／进度确认；HTTP成功或技术回执 `applied` 均不足以标记解决 |
| `superseded` | 新一轮采购再次退回时，旧记录关联新 returnId并保留历史；新记录重新从 `open` 开始 |
| `closed` | 正式撤回／取消已由采购确认生效，保留关闭原因；商务单方面点击或发布失败不能关闭 |

商务处理状态是本地展示投影，不替代采购事实。每次变化递增 `returnVersion` 并留审计；处于 `resubmitted` 但接入失败时允许有权人员修正后再次发布，仍绑定原退回，保留全部尝试。只有采购确认后才能改变已解决或关闭状态。

#### 6.6.5 乱序、重试及对账

- 退回与接收竞争同一任务及产品行锁和预期版本，只能一方成功；一旦任何产品接收，退回整次拒绝，不产生事件或部分修改。
- 商务同时比较当前发布 `sourceRevision` 和采购投影 `resultVersion`。例如已重提第4版后才收到第3版退回，记录历史但不把第4版页面改回“待修改”；尚未收到新接入回执时显示“第4版待采购接入”。同一来源旧业务事件也不能被更晚重放的技术接入回执回滚为待审批。
- 事件至少一次投递，采购 outbox和商务去重记录持久化、带租约、支持重启恢复。商务已接收但响应丢失时以相同事件 ID重放；重提超时以同一人员操作号重放，均不新建退回、发布或任务。
- 业务事件先于技术映射回执到达，或新审批事件先于其关联退回到达时，商务持久化为待补依赖并后台重试／对账，不猜任务映射或丢弃旧退回历史。补齐历史后按已保存的最新业务事件恢复处理状态，不能因退回原文迟到把已通过的新审批降级。
- `/receipts` 与 `/intake-events` 共用版本分配器，但技术接入和接单业务分别保存已应用水位，不能互相覆盖。仅在同类投影中比较版本，并同时保护来源 revision：例如退回业务事件版本2迟于技术重放回执版本3到达，仍须在无更新业务事件时应用退回；技术回执绝不将其恢复成待审批。事件缺失通过7.3节进度与退回历史接口对账，不依赖浏览器打开页面触发同步。新版本暂未接入时，商务分别展示“最新发布版本”和“采购实际接入版本”。
- 商务能力缺失时，不把本地退回显示为已送达商务。启用新来源流程须先验证两端能力及事件回传；既有历史本地退回不得凭当前订单反向猜测版本，应按稳定来源映射人工确认后补送原事实。

## 7. 采购侧接入与商务读取配套

### 7.1 本地接入事务

新增独立商务来源同步任务，使用采购现有持久化任务、去重和租约方案；不占库存同步线程、不放在页面 GET 或接单按钮请求中。后台初始建议60秒轮询，失败退避5／15／60秒，最多300秒，持久化错误并允许人工重试。网络调用在业务行锁事务外完成，禁止拿着数据库锁等待商务、Auth 或文件下载。

建议接入顺序：

1. 校验服务、能力、版本对象及完整签名，先持久化 inbox；下载并校验需要归档的附件。
2. 根据主体解析具体账套，按产品档案 ID／版本解析采购本地 item；缺映射或资料时保留待处理事件，不创建半份任务。
3. 按固定顺序锁账套、来源映射、任务和稳定来源行，重新检查启用、来源版本、接收状态、业务引用及确认依据。
4. 首次创建 `DemandDocument(kind=sales, source_app=production-order-new)`、需求行、`ProcurementTask(pending_review)`、任务来源、逐行来源映射、待审批轮次及原有工期基线；保留逐行交期，表头取最早日期。
5. 完整落库、附件关联、审计及待发回执在同一事务提交。任一行失败整体回滚；清理本次临时文件或保留可重试的已校验归档，不能留下可办理的部分单据。
6. 事务提交后异步发送回执。接单审批、产品负责人填写／更换、接收及后续备料仍使用采购既有岗位、版本和幂等保护。

不得直接复用 `import_sales` 的整删重建路径更新有审批、聊天、BOM 或其他引用的行。相同 `sourceLineId` 保留采购行及产品 ID；只有确无引用的新增／删除才按完整版本应用。既有审批失效须留存旧轮次并重新审批，不能覆盖旧证据。

### 7.2 版本与变更处理表

| 输入／当前状态 | 行为 |
| --- | --- |
| 首次合法 `upsert` | 原子创建来源与待审批任务，回执 `applied` |
| 同 revision、同签名 | 返回原对象，`replayed`，不再次创建审批轮次或附件 |
| 同 revision、不同签名 | 409 `SNAPSHOT_CONFLICT`，拒绝整次变更 |
| 较旧 revision | `ignored_older`，不能覆盖更新事实 |
| 采购已退回，较新 revision | 必须绑定最新有效 `returnResolution`，完整校验后更新原任务并新增审批轮次；缺关联／退回过期均拒绝，见6.6节 |
| 较新 revision，未接收、无执行引用 | 按稳定行校验并更新；审批失效、重新进入待审批，历史保留 |
| 较新 revision，任一产品已接收或存在业务引用 | 原事实保留，`change_required`，记录新旧逐字段差异；不能仅凭整单 `received_at` 为空放行部分接收任务 |
| `withdraw/cancel`，未接收、无执行引用 | 关闭接入需求和未执行任务，保留单号、行、审批及审计；不得物理删除 |
| `withdraw/cancel`，已接收／有预留、BOM执行、采购、生产、结算等引用 | 不自动撤销业务，返回 `change_required` 和阻断原因，沿正式变更／取消流程处理 |
| 商务阶段重启／重新确认 | 不自动撤回或重建采购；只有正式的新发布或撤回事件才能改变来源投影 |
| 采购归档后新来源版本 | 保持历史，记录冲突并人工处理，不悄悄重开任务 |

接收后的正式变更批准流程不在现有旧导入接口里。该流程实现前必须阻断，不能以“稍后重试”无限覆盖或替双方作业务决定。涉及采购行数量、合同、库存占用和生产的变更继续分别使用原有领域校验。

### 7.3 商务所需采购进度接口

已实现的采购内部路由（尚未正式发布）：

| 方法／路径 | 返回 |
| --- | --- |
| GET `/api/internal/procurement-management/commerce/orders/{sourceOrderId}` | 本来源接入版本、最新待处理版本、任务状态、接单／接收状态、更新时间、错误及逐行进度；行进度独立分页 |
| GET `/api/internal/procurement-management/commerce/orders/{sourceOrderId}/lines?page=1&pageSize=20` | 默认20、允许50／100；按稳定 `sourceLineId` 排序，返回 `items,page,pageSize,total,totalPages` |
| GET `/api/internal/procurement-management/commerce/orders/{sourceOrderId}/intake-returns?page=1&pageSize=20` | 默认20、允许50／100，按退回时间倒序及 returnId排序；返回本来源退回、原发布及重提关联、原因、问题、审批轮次和处理依据，供后台补偿对账 |

进度以 `progressVersion` 和 `asOf` 标记，GET 读取本地投影，不访问仓储、不写缓存。未知状态返回 null 加原因，不假装零或完成。**2026-11-30 用户确认调整：两个系统独立管理自身流程。商务订单的“采购备料”阶段保留原有人工完成确认与独立重启规则，不受采购状态联动控制。采购接入、接单、接收及实际齐套情况作为独立只读字段展示，不自动完成或重启商务阶段；仅“采购实际齐套”字段必须按采购明确齐套结果，不能用预采购、生成采购单、制作合同或发布回执推断。**

订单进度另返回 `appliedReleaseId`、`appliedSourceRevision`、`intakeStatus`、`intakeResultVersion`、`currentReturn`（无则null）、`latestReview`。`currentReturn` 至少包含 returnId、退回事件及原发布身份、原因、问题、人员、时间、已接入的重提版本和后续审批结果；商务已发布但采购尚未接入的尝试仍由商务本地记录展示，不推断为采购已收到。退回历史响应携带一致的 `progressVersion,asOf`，变化时重新对账，不以分页列表缺项删除历史。此内部读取仍只限匹配商务来源，不开放其他采购来源及私人资料。

逐行至少包含 `sourceLineId`、`taskProductId`、需求数量、预采购待制单量、已制单量、已确认下单量、合格到货归属量及实际齐套状态。这些数量是不同口径，不能相加当库存；跨订单合单按来源分配展示本订单份额，额外备库不算本订单完成量。没有正确产品归集依据时只返回状态及原因，不能从 BOM 子件数量直接汇总为成品数量。

商务展示关联采购单可取得采购单号、单据类型、合同状态和采购应用内的受控详情引用；打开后仍执行采购权限。商务服务不得提供借道修改采购单、签合同、审批、登记付款的接口。

## 8. 错误、幂等与恢复

错误格式统一：`{ok:false,code,error,detail:{retryable,field,sourceLineId,requestId}}`。数组验证可增加 `issues`，不回传 Secret、堆栈或完整私人附件内容。

| HTTP／代码 | 处理 |
| --- | --- |
| 400 `INVALID_PAYLOAD`／`PRECISION_EXCEEDED` | 修正必填、枚举或精度，不能自动取整／截断 |
| 403 `SERVICE_AUTH_REJECTED`／`CALLER_NOT_ALLOWED` | 停止调用，核对正式服务登记及白名单 |
| 404 `SOURCE_NOT_FOUND`／`ATTACHMENT_NOT_FOUND` | 核对来源和本版本附件权限，不改成本地成功 |
| 409 `LEDGER_MAPPING_REQUIRED`／`LEDGER_DISABLED` | 人工补齐映射或启用有效账套；未产生部分任务 |
| 409 `PRODUCT_MAPPING_REQUIRED`／`PRODUCT_CHANGED`／`UNIT_CONFLICT` | 核实产品身份、版本、单位与数量确认 |
| 409 `SNAPSHOT_CONFLICT`／`IDEMPOTENCY_CONFLICT` | 同身份同版本内容不一致，禁止自动覆盖 |
| 409 `VERSION_CONFLICT`／`RETURN_VERSION_CONFLICT` | 订单、任务或退回处理记录已变，保留输入，重新核对后提交，不自动换版本重试 |
| 409 `RETURN_RESOLUTION_REQUIRED`／`RETURN_SUPERSEDED` | 采购退回后须绑定当前有效退回重新提交；旧退回不得恢复新状态 |
| 409 `RESULT_VERSION_CONFLICT` | 同来源同投影版本出现不同回执／业务事件，停止覆盖并核对事件日志 |
| 409 `SOURCE_RECEIVED`／`SOURCE_IN_USE` | 留原事实并进入 `change_required` |
| 410 `CURSOR_EXPIRED`／`RESYNC_REQUIRED` | 从持久化序号／全量边界安全恢复；不能清空采购业务 |
| 413 `PAYLOAD_TOO_LARGE` | 超过行数、附件或容量限制，明确拆分／资料处理方案 |
| 429／503 `SOURCE_UNAVAILABLE`／`SERVICE_AUTH_UNAVAILABLE` | 保留旧结果，按 `Retry-After` 或退避重试 |

商务发布使用发布操作 ID及订单 `updatedAt` 校验，事务内重新读取确认／拆单状态；不能用旧浏览器快照直接发版。采购本地消费唯一约束覆盖 releaseId、来源 revision和事件 ID；回执 outbox、消费 inbox均有租约及中断恢复。网络超时不说明业务失败，按相同操作 ID查询或重放，不能换 ID重复创建。

后台单次请求建议连接5秒、普通响应10秒，超时后重试；附件使用独立流式任务和容量限制。页面继续保留现有15秒上限，GET不得同步执行全量接入。

## 9. 两端开发分工及切换顺序

| 负责方 | 必做项 |
| --- | --- |
| 商务 | 明确制单日期、逐行交期、产品档案 ID／版本／匹配依据；规范锁定拆单与最终执行数量；不可变发布、revision、可见事件水位及 outbox；内部读取／原件／回执；退回事件持久化、待修改与历史、带版本重新发布；页面显示真实接入结果和冲突 |
| 采购 | 主体到账套映射；服务鉴权及能力协商；独立同步队列、inbox、游标与重试；稳定来源行映射及原子建任务；退回命令幂等、业务事件outbox及统一投影版本；重提关联及新审批轮次；接收后变更保护；来源状态与受控进度／退回历史读取 |
| 平台配套 | 依 manifest 配置受控网络、服务 Secret、Auth验证与调用方白名单；不扩散为普通人员权限 |

建议兼容迁移增加商务发布／事件／回执／退回处理表及采购来源映射／消费任务／退回事件outbox记录，而不是往现有整张订单 JSON 里无约束累积历史。索引至少覆盖来源唯一键、`(sourceOrderId,sourceRevision)`、事件sequence、任务状态＋下次重试时间和来源行唯一键；退回相关唯一约束覆盖事件ID、returnId及来源＋resultVersion，人员命令覆盖任务＋operationId。商务原子提交退回处理版本、重提发布和outbox，采购原子提交审批／来源修改、业务事件和审计。每个 App只迁移自己的库。

先上线两端兼容模型与内部能力，保持旧业务可读；在隔离环境完成全链路，再只读核对正式主体、产品及人员映射。首次导入前固定来源清单，与采购已存在手填／OCR单逐笔确认关联或排除，不能按合同号／文件名自动合并；存在已执行业务的旧单不得重建。

启用同步前记录初始边界和映射版本；验证新来源进入待审批、退回到商务、修正重提、新审批轮次及进度回读完整后，再按实施范围关闭采购新建销售来源的旧写入口。关闭需同时覆盖后端直接请求，历史原件查看继续可用。回退时关闭新同步并恢复兼容代码，保留新增兼容表和正式业务事实，不回灌全库抹掉切换后业务。

本文件不授权部署、正式导入或历史数据清理；这些操作另按采购和商务 App发布流程执行。历史库存清理保持当前暂停要求。

## 10. 联调验收清单

| 编号 | 必须通过的场景 |
| --- | --- |
| C01 | 商务完成确认、锁定有效执行行后可发布；未确认、待重新确认、未锁定或无明确日期时阻断 |
| C02 | 尚无销售合同号／附件但其他准入完整时可以发布；不伪造合同号 |
| C03 | 至少两个公司主体及一个停用账套：正确映射；同主体多账套、未知主体、`all` 写归属均拒绝 |
| C04 | 未拆父行、已拆父子行、纯直发行、孤立拆单行；不重复传父子需求，不生成空任务 |
| C05 | 同产品不同来源／日期／定制分别保留；父数量10、单件用量2时最终需求20，采购不再乘10 |
| C06 | 无编码、重复编码、CRM ID与档案 ID不同、产品版本变化、停用／删除、单位差异及淘汰确认 |
| C07 | 商务三位数量无损补为六位；真实六位通过、超六位非零报错；大数字不经过 JS浮点；销售价不作为采购价 |
| C08 | 同事件重放、同版本冲突、乱序、并发发布及事务回滚；版本和序号字符串不按字典序比较 |
| C09 | 初始全量期间并发新增／修改／撤回，固定边界后接增量无遗漏；cursor过期、中途重启可恢复 |
| C10 | 多行中一行失败、原件下载失败、落库中断、回执丢失；无部分任务，重试无重复单据／附件 |
| C11 | 未接收更新按稳定行处理，审批重新确认；任一产品接收或有BOM／预留／采购／生产引用后整次保护 |
| C12 | 未执行撤回与已执行撤回分别处理；商务阶段重启不重建采购、不会使旧订单静默回到草稿 |
| C13 | 合单采购仍按商务订单及来源行区分；预采购、合同制作、采购审批均不冒充到货或齐套 |
| C14 | 无服务密钥、冒用服务名、无权限用户、普通销售／商务、采购主管、财务及代理分别授权；跨源附件拒绝 |
| C15 | 两方列表GET只读、批量关联、无逐行仓储调用；20次及5并发下本地分页P95≤2秒、单次≤5秒为验收目标，未测不得宣称达到 |
| C16 | 现有7张采购单及来源、合同、金额、库存、结算事实不变；正式不创建测试业务，隔离PostgreSQL验证约束／并发／恢复 |
| C17 | 接单审批退回必须填写原因；本地审批、任务、来源、不可变退回记录及outbox同事务，任一失败整体回滚 |
| C18 | 审批人从待审批退回与业务人员从审批通过待接收要求修改均回传商务；无岗位、无审批权、越账套、伪造操作人及越源行直接API均拒绝 |
| C19 | 商务按正式订单范围读取原因、逐行问题及历史；只有有权人员能修正和重提，不自动解锁已签合同或重启其他商务阶段 |
| C20 | 退回期间多次保存不自动发版；明确重提绑定returnId及两项预期版本，发布新revision，原任务／稳定来源行不变，新增审批轮次且不自动通过 |
| C21 | 原内容无需调整时有说明仍可明确重提；同操作号只生成一个发布／审批轮次，再次退回生成新returnId并关联旧记录 |
| C22 | 退回与逐产品接收并发只能一方成功；部分接收、预留或采购／生产引用后整次退回拒绝，无事件或部分写入 |
| C23 | 商务已保存事件但响应丢失、worker重启、重复投递及重提超时均幂等；新发布原件失败仍保留采购退回及完整旧版本 |
| C24 | 第4版重提后迟到的第3版退回不降级；技术回执与业务事件交错不覆盖退回，业务版本2晚于技术版本3仍可正确应用；同版本异内容报冲突 |
| C25 | 重提 `applied` 只表示接入，不关闭问题；新审批通过才resolved，再退回旧记录superseded，正式撤回／取消确认后才closed |
| C26 | 能力缺失明确未接通；退回历史及进度可后台对账补偿，历史未映射退回不猜版本、不重复补建任务 |

## 11. 代码依据与交付状态

采购依据：

- [来源模型](../backend/procurement_management_api/demands/models.py)、[任务与来源行模型](../backend/procurement_management_api/tasks/models.py)、[公司账套](../backend/procurement_management_api/catalogs/models.py)。
- [销售创建与事务](../backend/procurement_management_api/demands/sales_creation.py)、[销售字段](../backend/procurement_management_api/demands/serializers.py)、[产品标准校验](../backend/procurement_management_api/demands/sales_validation.py)、[产品匹配依据](../backend/procurement_management_api/demands/product_matching.py)。
- [旧快照字段](../backend/procurement_management_api/shared/import_serializers.py)、[旧导入版本编排](../backend/procurement_management_api/shared/imports.py)、[旧销售导入](../backend/procurement_management_api/demands/import_services.py)、[接收及来源退回](../backend/procurement_management_api/tasks/intake.py)。
- [销售任务单现有接口](sales-task-entry.md)、[采购既有接口总览](backend-api.md)；早期文档权限说明以当前后端及专项发布记录为准。

商务与平台依据：

- [商务现有说明](../../production-order-new/README.md)、[销售订单和产品模型](../../production-order-new/backend/production_order_new_api/domain/sales_records.py)、[商务字段及拆单适配](../../production-order-new/backend/production_order_new_api/api/sales_records.py)、[现有路由](../../production-order-new/backend/production_order_new_api/urls.py)。
- [订单确认及合同独立分支](../../production-order-new/docs/order-review-verification-2026-11-24.md)、[阶段重启与事实保留](../../production-order-new/docs/order-stage-restart-2026-11-30.md)。
- [Auth内部服务认证](../../../ai写代码前必读/auth内部接口说明.md)、[平台基础资料接口](../../../docs/PLATFORM_BASE_DATA_API.md)。

2026-11-30 实现更新：两端 V1 代码、兼容迁移、内部路由、桌面页面和独立 worker 已完成，隔离 PostgreSQL／HTTP／浏览器验证已运行。当前为统一预览交付，尚未正式部署、启用生产同步或执行历史切换。用户已确认第 7.3 节按“两端独立阶段，采购状态只读展示”实施。字段解释、85 项后端回归、HTTP 联调、C01—C26 逐项覆盖和未验证边界见 [实现交付记录](commerce-procurement-v1-handoff-20261130.md)。文中现状缺口为开发前基线，当前状态以交付记录为准。
