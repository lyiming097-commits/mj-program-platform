# BOM 库存预留转生产领料

2026-11-10。采购与仓储独立保存数据，只通过已有服务认证的 HTTP 接口交换来源和事实。

## 办理流程

1. 在采购备料中保存 BOM 材料库存使用计划，仓储只锁定库存。采购显示“待关联生产任务”，不生成其他出库单。
2. 加工任务下达或装配任务下发时，在“领料明细确认”中勾选实际投入的材料，明确消耗它的生产对象、车间及工序段，并确认该生产对象的总用料需求。未选择材料也能正常下发。
3. 下发事务同时保存真实车间任务、冻结用料计划、分批投料行和待同步发布记录。后台同步成功后，仓储按“真实生产任务＋领料仓库”生成或复用生产领料草稿，带入预留批次、库位和建议备货量。
4. 仓库进入“出库 → 生产任务单 → 办理”，继续关联的领料单。预留仓库和批次固定；备货可以使用本单自己的预留额度，其他单的预留仍不可用。备货完成不扣库存。
5. 仓库填写领料人及本次实领数量，确认实领后原子扣减库存、消耗对应预留，生成“生产领料”出库单及流水。部分实领继续办理；库存未覆盖的需求等待后续到货和补领。
6. 采购通过原预留事实查询展示领料单、出库单及实际已领量。下发、同步、生成草稿和调拨发出都不计为已领用。备料齐套继续按有效预留与实际领用累计，不重复增加。

已下发任务可在车间任务详情使用“确认领料明细”补充归属。已发布的材料身份、比例及数量依据被冻结，不能通过补充确认重写已实领历史。同一部件多次经过同一车间时，必须选择实际耗用材料的工序段，不自动选第一段或最近下发的任务；后续生产交接不会重复领料。

本地加工任务实际下发后，生产数量计入桌面的“备料进度”，同一执行链不重复累计；只登记生产草稿或编制标准生产任务单不计入。该展示指标与实际领料、产品齐套独立，下发不会增加实领量、报工额度或实际完成量。计算口径见 [备料进度](preparation-progress.md#生产下发计入备料进度2026-11-12)。

整机库存调用继续沿用原业务性质。跨公司 BOM 材料先调拨，到达需求公司并实际接收后，才关联需求公司的生产领料。

## 拆料轮次与执行依据

产品 BOM 主数据由产品档案维护；采购在拆料预览和确认时实时读取来源。采购保存的 `BomRun` 是该任务产品的拆料结果，包含订单需求、材料和库存依据，其轮次不等同于产品档案 BOM 的修订号。

领料候选和提交校验统一采用同一任务产品、同一拆单项下最新已确认的拆料结果。后续生成但尚未确认的重算记录不替换既有执行依据，也不会因下达生产而自动确认。这样，同一份 BOM 因任务或库存依据变化生成新轮次后，已确认材料仍可用于加工下达、装配下发及历史任务补充领料。

新轮次确认后，旧轮次的领料明细返回 `409 BOM_RUN_STALE`，提示重新打开生产窗口核对；仅有未确认拆料时不提供领料候选，并拦截手工提交。既有材料预留身份、来源签名、物料有效性、数量上限及冻结用料比例继续独立校验，其他拆单项的轮次互不替代。产品档案或订单需求的真实变更仍须重新核对并确认，不自动覆盖已下发和已实领事实。

2026-11-11 验证：新增 6 项轮次回归，覆盖未确认重算后的加工下达、历史补领确认、装配下发、新确认轮次替代、拆单隔离和无已确认依据拦截。连同既有工艺、装配与车间流程共 31 项 PostgreSQL 测试通过，临时测试库已删除；Django check 及开发网关 health 检查通过。现场两条材料通过了阻止所有写入的服务校验，生产草稿和领料计划记录未改变。

## 采购接口

现有加工下达和装配下发请求增加可选 `feedingPlan` 数组，默认空数组。历史补充使用：

```text
POST /api/procurement-management/workshops/tasks/{taskId}/feeding-plan
```

继续携带原命令的 `operationId`、`expectedVersion` 和有效账套上下文；具体人员角色、任务版本、BOM 与预留资格由服务端再次校验。数组每项：

| 字段 | 含义 |
| --- | --- |
| `ownerId` | 采购 BOM 材料预留所有者 UUID |
| `runLineId` | 当前已确认 BOM 行 UUID |
| `sourceSignature` | 对应 BOM 来源签名 |
| `workshopCode` | `sheet`、`wood` 或 `assembly` |
| `targetId` | 具体生产明细或装配下发明细 UUID；用于多对象精确匹配 |
| `routeSegment` | 实际消耗车间的工序段；重复经过同车间时必须明确 |
| `totalQuantity` | 该生产对象在该归属范围内的总材料需求，十进制文本，最多六位小数 |

详情增加 `feedingCandidates`、`feedingLines`、`feedingSyncStatus`、`feedingSyncError`。候选包含 BOM 路径、需求、预留及已分配量；同步状态为 `unlinked`、`pending`、`ready` 或 `blocked`。冻结计划和来源身份见 [已实现 DBML](procurement-tasks-implemented.dbml) 的 `production_feeding_*` 三表。

总材料需求以整条生产对象的生产总数量为比例基数。第 n 批的累计应分配量为 `floor6(累计下发生产数量 × 确认材料总需求 ÷ 生产总数量)`；本批量为它减去此前批次已分配量，最后一批直接承接剩余量。允许早期批次为零，例如总需求 `0.000001`、三批各生产 1 件时分配为 `0、0、0.000001`。全部归属合计不能超过 BOM 需求减去旧单已实际出库量。

## 桌面领料候选的可选性

2026-11-12 修复：候选材料可能已全部分配给其他生产对象，可分配量为零。原界面仍允许勾选并带入零用量，触发浏览器 `min="0.000001"` 校验，导致下达被阻断。

桌面加工下达、装配下发及历史任务补充领料，按当前可分配量和实际耗用归属共同判断是否可选。没有余额且没有匹配冻结计划时禁用勾选，行内及禁用说明显示原因；同一生产对象、同一车间及同一工序段的冻结计划仍可选择，选择实际耗用任务后带回原总需求，继续按批分摊。重复经过同一车间的其他工序段不能复用该计划。修改工艺使归属失效时清理相关选择，防止提交旧归属。

材料均不可选时仍可不领料正常下达。服务端的数量、来源与冻结校验保持生效，不通过增加用量或改动既有分配解除限制；手机保持原界面与交互。

`frontend/tests/workshop-issue-layout.browser.test.mjs` 的 8 项浏览器回归及前端构建通过，覆盖零余额拦截、冻结复用、重复工序段、工艺改变、不领料提交、1440／1024／768 像素桌面和 390 像素手机。另通过 `production-feeding.integration.test.mjs`、`production-issue.integration.test.mjs` 的 9 项隔离后端浏览器回归，覆盖历史补领、直接下达、重试与版本冲突。禁用状态见 [无可分配量](evidence/production-issue-layout/unavailable-1440.png)。本轮不写开发业务库，隔离测试库及附件目录结束后自动清理。

## 装配下发完整 BOM 展示（2026-11-12）

装配确认下发的桌面“生产领料明细”使用详情接口的 `feedingMaterials`，完整展示当前已确认 BOM 的材料、原始层级路径、需求、当前预留及已分配量。原 `feedingCandidates` 继续保留，手机沿用原候选入口；加工下达和历史任务补领继续采用各自原接口。

每行提供稳定的 `runLineId`、`parentRunLineId`、装配明细 `targetId`、`directForAssembly` 与 `assignmentBlockedReason`。缺少预留、预留未生效、来源变化、物料未匹配、物料停用和公司归属未确认的材料继续展示，禁用勾选并显示原因。前道加工投入的子件仅供核对，不在整机装配重复领用；已有分配、冻结比例和服务端校验继续生效。过期来源的预留不计作当前可领用量。

现场只读复核：`X-B77EA2053AE84282B13D3A417DEEA8FF` 的第 9 轮拆料共 68 行，其中 12 项为整机直接装配组件；原列表只返回 2 种卡扣。修复后完整显示 68 行，卡扣作为前道加工材料保留展示并说明原因，未改写任何库存、预留或领料事实。

验证：相关 13 项 Django 业务测试、23 项浏览器测试、Django check 和前端构建通过。浏览器覆盖 1440／1024／768 像素桌面与 390 像素手机、未预留／来源变化／未匹配材料、无预留的多行稳定选择及既有冻结计划；后端测试库结束后删除。完整清单截图见 [1440 像素](evidence/assembly-task-sheet-layout/dispatch-complete-bom-1440.png) 和 [768 像素](evidence/assembly-task-sheet-layout/dispatch-complete-bom-768.png)。

## 内部来源与回执

沿用 `/api/internal/warehouse-collaboration/production-sources`，列表和单条查询增加 `purpose=feeding`。不传该参数仍使用现有完工入库契约。

投料来源使用真实车间任务 UUID，包含 `feedingRevision`、`issuedAt` 和 `feedingLines`。每行包含稳定 UUID、冻结物料映射、六位小数计划量，以及 `reservationBasis`：`ledgerId/companyId/taskId/productId/splitKey/ownerKey/sourceSignature`。仓储精确匹配上述依据与物料 ID，不按物料编码猜归属。

投料列表使用固定窗口、签名游标，按真实下发时间及发布 UUID 排序。仓储使用独立的 `feeding_cursor/feeding_window_until/feeding_last_success_at/feeding_error`，与完工入库扫描分别推进；新到库存按先下发任务优先关联。失败保留最后一次有效投料快照和历史事实；旧版本不会覆盖新版本，错误版本不会误释放预留。

仓储分别保存 `feeding_snapshot` 与完工入库 `source_snapshot`，分别判断 `feeding_source_valid`、`receipt_source_valid`。只发布投料来源的任务，合格完工数量为零且无入库资格；不会因为领料开放完工入库额度。正常完工发布及合格交接继续沿用 [生产来源协同](workshop-production-bridge.md)。

反馈继续走 `POST feedback`，增加 `feeding_ack`，含 `taskId/ledgerId/companyId/feedingRevision/status/error/productionTaskId`。实领数量继续走既有预留事实，不把同步回执当成已领数量。预留事实保留兼容分配类型，并增加 `purpose=production`、关联领料单和 `linkState`，区分最终领用、调拨和未关联任务。

## 报工按实际领料限制

2026-11-12 修复：原报工服务只检查工序、前车间交接及装配齐料，钣金和木工没有检查实领材料，因此空领料计划、只有预留或只生成领料单时也能推进生产。现在保留提前下达与排单，在报工事务内检查本任务已同步的实际领料事实。

仓储既有 `GET reservations` 和命令查询中的每个 owner 增加 `productionConsumptions`，按采购车间任务与采购投料行聚合：

```json
{
  "productionConsumptions": [
    {"taskId": "采购 WorkshopTask UUID", "feedingLineId": "采购投料行 UUID", "consumedQuantity": "3.000000"}
  ]
}
```

身份取真实领料绑定的来源字段，合并同一 owner 历史预留和多仓多批次的累计实领。这里的 `taskId` 是车间任务，不是外层 owner 的采购订单任务 ID。备货量不计入；取消未领关联后仍保留已领历史。原 owner 的 `consumedQuantity`、`legacyConsumedQuantity`、分配及单据字段继续保留。没有该字段的旧快照不能按总已领量猜测任务额度。

每项材料的累计可生产量为 `floor6(本任务本投料行累计实领量 × 本任务生产数量 ÷ 本投料行分摊需求量)`，上限为任务数量；多种材料取最小值。历史整数任务继续向下取整为整件。每道工序的累计报工不能超过该值，同时继续检查前道、前车间交接和装配齐料。例如生产 10 件需要材料 8 件，实领 3 件最多报工 3.75 件，补领 5 件后累计最多 10 件。各工序不重复扣减材料，零分摊早期批次沿用既有六位小数尾差规则。

有材料需求但本生产对象没有任何领料归属时返回 `unassigned`，允许先排单并补充“确认领料明细”；已明确由同一生产明细其他工序段耗料的非耗料段继续受前道限制，不要求重复领用。没有直接投料行的装配沿用原齐料校验，已经绑定投料行的装配还需满足实领。缺少最新已确认 BOM 依据的加工任务不能将材料状态视为已就绪。

任务详情返回 `materialReadiness`，提供累计可生产量、每项需求/实领量和阻断原因；超额报工返回 `409 MATERIAL_NOT_READY`，整个命令回滚。桌面任务详情、工序轴和生产登记显示限制及原因，无额度时禁用报工；有额度时允许部分报工，空数量按当前可交付剩余量填写。手机布局和入口保持原样，服务端执行相同校验。没有补写或修改开发库的实际领料和报工记录。

本轮双 App PostgreSQL JSON 联调已验证预留及生成领料单仍禁止报工、实领 3 后可报工 3.75、补领 5 后累计可报工 10、重复领料请求不重复记账。两个 App 分别使用一次性测试库，结束后自动删除；浏览器验证与实际扣库联调分别执行，不视为同一场真实浏览器全链路验收。

本轮最终验证：

- 采购 PostgreSQL 39 项通过：`test_workshop_material_readiness`、`test_production_feeding`、`test_workshops`、`test_assembly`、`test_operation_postgresql`；覆盖空计划、同步不等于实领、任务/投料行隔离、部分报工、幂等、短板材料、无效事实、前车间交接、六位小数及历史整数规则。
- 仓储 PostgreSQL 22 项通过：`test_production_reservations`、`test_production_feeding_concurrency`、`test_requisitions`、`test_procurement_production`；新字段覆盖多任务、分批补领、多仓多批次合计和取消保留实领。
- 浏览器 16 项通过：`workshop-material-readiness.browser.test.mjs`、`workshop-task-drawer.browser.test.mjs`、`production-feeding.integration.test.mjs`、`workshop.integration.test.mjs`；桌面检查 1440／1024，既有手机入口与 390 像素抽屉回归通过。材料待料、部分可报工及超额输入均使用真实组件；截图见 [1440](evidence/workshop-material-readiness/partial-1440.png) 和 [1024](evidence/workshop-material-readiness/partial-1024.png)。
- 双后端系统检查、前端构建及 `git diff --check` 通过，开发网关两个 health 均正常。无模型变更，无新增迁移；独立测试库、临时附件已清理，未部署。

开发库只读复核：车间任务 `98a43e03-21f5-44ae-abc6-b0d70a90a143` 的两种 5080 卡扣需求各 40，当前本任务实领均为 0；返回 `waiting`、累计可生产量 0。现有后台同步已获取新增分任务实领字段，没有通过补造领料或改写历史报工解除限制。

## 取消与旧单转换

取消领料关联只释放尚未实领的关联额度，实际消耗历史保留。材料预留是否取消由原预留命令控制；取消生产任务本身不会偷偷释放物理库存锁定。公司、生产任务、领料单及库存按固定顺序加锁；重复命令使用原幂等键重放。

仓储命令先预检，显式执行时逐单事务重新核对：

```bash
python manage.py convert_procurement_requisitions --company-id 公司ID
python manage.py convert_procurement_requisitions --company-id 公司ID --apply
```

仅转换采购 BOM 预留生成、没有实际出库或库存流水、预留仍有效的“其他出库”。原单取消并记录转换原因，旧出库行保存在 `legacy_outbound_line` 追溯字段；锁定、批次、公司、数量和来源关系保留。已有明确领料归属的由核对任务生成领料草稿，其余待确认归属。已出库、部分出库、混合明细或处理中预留跳过，已领历史继续占额度。重复执行不会再次转换或记账。

本地公司 `584` 已转换 1 单、2 条批次分配；转换前后锁定、消耗和释放量相同，没有新增库存流水。另一张预留处理中或已取消的单据已跳过。

## 验证与边界

- 采购 PostgreSQL：`business_tests.test_production_feeding`，4 项；覆盖加工、装配、历史补充、角色与版本、重复工序的明确归属及六位小数尾差。
- 仓储 PostgreSQL：`tests.test_production_reservations`、`tests.test_production_feeding_concurrency`、`tests.test_requisitions`、`tests.test_procurement_production`，21 项；覆盖多仓多批次、调拨到货、部分实领及补领、取消、版本、转换和并发出库。
- 既有库存预留、替换、转换接口、并发、跨公司调拨及批量出库回归 58 项通过；原生产入库双 App 联调的 4＋6 分批入库、重试及累计事实去重通过。
- 真实双 App JSON 联调：`python3 apps/procurement-management/scripts/verify_feeding_bridge.py`。两个 App 分别使用一次性 PostgreSQL 测试库，只交换 JSON；验证预留无其他出库、真实任务及投料身份、重复同步、无额外入库额度、3＋5 实领及重试、采购累计显示实际已领 8。
- 采购浏览器：`frontend/tests/production-feeding.integration.test.mjs`，隔离后端验证历史任务确认、版本冲突保留草稿、未保存保护，以及 1440×900、1024×768 和手机回归。截图见 [采购确认](evidence/production-feeding/confirmation-1440.png) 与 [窄屏确认](evidence/production-feeding/confirmation-1024.png)。
- 仓储浏览器：`frontend/tests/browser/production-reservations.spec.js` 使用隔离 API 快照，经真实 App 组件办理备货及实领，验证本单预留额度和固定仓库/批次。1440×900、1024×768 无页面溢出；390×844 保留仓储既有桌面最小宽度，未增加溢出，不能据此宣称仓储已适配手机。

仓储截图：[1440 桌面](../../warehouse-management/docs/evidence/production-feeding/requisition-1440.png)、[1024 窄屏](../../warehouse-management/docs/evidence/production-feeding/requisition-1024.png)。两个前端构建、两个后端 `check`、迁移一致性检查及仓储 DBML 71 表字段/公司约束检查通过；平台 `appctl check --skip-secrets` 通过，本项不检查本机 Secret 内容。开发同步 worker 已重启并恢复健康，已启用公司投料同步无错误。

浏览器仓储写入使用测试响应；实际扣库、预留消耗和采购反馈由双 App PostgreSQL 联调验证，不将两者表述为同一场真实浏览器端到端验收。独立测试库结束后自动删除，浏览器不写开发业务数据。两个 App 均包含增量迁移，开发库已应用；本轮不部署。
