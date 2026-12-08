# 生产与装配备料校验

2026-11-12。

## 业务顺序

1. 确认产品 BOM，计算部件生产原料和装配直接用料。
2. 使用本任务可分配库存；缺口生成采购草稿，继续原审批、下单、仓储收货和入库流程。
3. 已制单物料入库后，在“备料 → 零部件采购”对应行点击“保存到料库存计划”，将到料预留给原需求。此操作保留采购合同、审批、数量及历史。
4. 有下级用料的自制件，全部用料到位并明确实际耗用工序后，才能正式下达部件生产；无下级自制件按下述临时兼容规则办理。草稿编制可以提前办理。
5. 自制部件完工交接，其他装配用料到位后，才能下发装配。装配只领用直接投入的部件与材料，不再次领用部件生产已消耗的原料。

采购合同已制作、审批通过或已下单都不能代替材料到位。可用预留只计算本任务、产品、执行项及已确认 BOM 对应的仓储实际库存；其他任务占用、调拨在途和取消中的预留不计入。正式下发前读取最新仓储预留事实，网络请求在写事务之前完成；已成功命令的相同请求仍可离线重放。

## 用料口径

- 自制部件进入车间生产清单，已维护的外购原料进入零部件采购清单。装配直接使用的外购件同时进入采购清单。
- 普通整件采购仍截断下级需求，禁止整件采购或普通整件库存与子项重复执行。委外统一为我方供料，按 BOM 展开下级外购、自制及委外件，允许父项合同与供料计划并存。委外件自身库存覆盖的数量不再加工，也不再展开相应用料，见 [委外供料与数量规则](outsourcing-supply.md)。
- 用料按 BOM 累计比例计算。已登记的额外生产数量向下传递到原料需求；同种材料的多个 BOM 位置共享可分配库存预算，不能重复抵扣库存。
- 正式生产下达按当前生产数量计算全部直接输入，校验数量到六位小数。必须完整确认领料归属，不能只勾选一部分材料放行。
- 装配齐套以完整部件为准。原料到齐不能替代自制部件完工；未确认的 BOM 预览也不能替换已确认执行依据。
- 已有领料归属的任务，下发后报工仍受本任务仓储实领量限制，库存预留和下发操作都不提前扣库或虚构完成量。

BOM 不存在、快照缺失、当前已确认轮次找不到对应自制来源，或来源数量无效时仍阻止下发。不能把缺少有效 BOM 当作无下级自制件。

多级自制件的上层生产同样要求直接输入部件有有效仓储预留；当前不把中间部件的生产交接直接当作下一张生产单可领用的库存。中间件若尚无入库及预留依据，保守阻止上层生产下发；跨生产单直接投料及其独立数量分配仍不在本次实现范围内。

## 自制件无下级的临时兼容（2026-11-12）

按用户确认，已确认 BOM 中的自制件可以暂不维护下级用料，继续下发、逐工序报工和交接。下发材料清单及领料计划为空，报工沿用 `required=false`、`state=not_required`；此状态只表示暂不核算原料，不表示存在实际库存或已经完工。不生成原料采购需求、预留、领料或仓储事实，也不推测同层材料属于该自制件。

下发与未分配领料的报工均按当前自制件的直接用料判断，同一产品其他部件的材料不会误阻断该自制件。已有领料归属的任务继续按原冻结计划和仓储实领量控制；其他工序段仍受前道数量和交接约束。历史已下发的无下级任务适用同一规则，无须重建或改写记录。

无下级警告及专用前端提示已移除；真实 BOM 快照缺失警告和校验保留。桌面生产详情对后端明确返回“不需要领料”、且没有历史领料行的任务显示“不需要领料”，不再展示确认领料按钮；已有领料的任务继续显示原状态，手机布局与入口保留。装配仍须等自制件实际完工交接、其他直接材料满足既有齐套规则，不会因原料留空自动增加齐套或完工进度。

本轮验证：

- 后端 102 项回归通过，在隔离 SQLite 测试库应用实际迁移后执行并自动销毁。包含空下级下发及重放、逐工序和跨车间报工交接、历史任务、无效 BOM 和非自制来源阻断、数量约束、已有领料冻结计划、真实装配完工交接，以及既有预留匹配和缺料拦截。
- 前端相关单测 23 项通过；下发和报工浏览器回归共 18 项通过，覆盖空领料提交、桌面“不需要领料”状态、已有用料的实领限制、工序数量、窄屏及手机原入口。
- 前端构建、Django `manage.py check` 和 `git diff --check` 通过。构建仍有现有的大分包提示。
- 18081 只读检查开发任务：`3.1.03.0013`、`3.1.03.0014` 无领料计划，返回 `not_required`；`3.1.03.0015` 已有冻结领料行，继续按实领量返回等待状态。实际抽屉确认“不需要领料”、无确认领料按钮、可分批报工，1440、1024、390 宽度无溢出或脚本异常，见 [开发页截图](evidence/material-preparation/empty-self-made-1440.png)。

本轮没有数据库模型或迁移变更，未改写历史业务记录、未向开发库提交生产或领料操作，未部署。SQLite 和只读开发页结果不代表 PostgreSQL 并发或真实仓储领料闭环验收。

## 分批备料的预留识别修复（2026-11-12）

开发任务 `CG-194F7FBB33E54C448DC825EA4122BF52` 暴露出采购显示库存覆盖、装配却提示相同材料缺料的问题。定位到两处原因：

- 分批保存材料会产生多个已确认 BOM 轮次。整轮 `source_signature` 包含实时库存和任务状态，库存变化就可能产生新签名；原下发校验和领料候选只接受最新轮次的签名，错误排除了旧轮次仍有效的预留。
- 真实仓储分配行使用 `materialId` 标识仓储物料，没有采购本地的 `itemId`。原校验只匹配 `itemId`，导致真实预留量变成零；此前隔离夹具同时包含两个字段，未暴露此差异。

现在通过 `bom/reservation_basis.py` 核对预留所属任务、账套、产品、执行项，以及已确认材料和完整父级链的物料身份、单位、规格、用量和供货方式。只有用料依据相同才沿用旧预留；真正改变用量或父级结构、未知签名及未确认快照仍不放行。仓储预留的原签名和已下发领料快照不改写，后续装配批次沿用原冻结材料计划。

仓储 `materialId` 经采购已核验的当前库存位置映射到本地物料，并核对公司、仓库和单位；存在不一致的 `itemId` 时不会覆盖仓储身份。相同规则用于下发可用量、候选领料及装配完整 BOM 展示。

该任务的 28 项外购用料均有足额预留。修复后不再误报这些材料缺料；装配仍被 3 个尚未完工的自制总成阻止：5080自制升降杆组件、交大助教台木板-组件、交大小讲台-喷塑。

产品档案真实 BOM 中的 `3.1.03.0013`、`3.1.03.0014`、`3.1.03.0015` 标为自制但没有生产原料子项，现按上面的空下级兼容规则办理；零部件采购不为它们推测原料或缺口。旧的缺项警告和下发阻断已移除，预留识别修复保持有效。

验证：

- 新增 `test_bom_reservation_basis`，覆盖增量确认后的生产与装配、分批装配冻结计划、真实 `materialId` 响应、错误物料与单位、真实用料变化阻断及整件供货边界；无下级用例现改为允许空用料，并单独验证真实 BOM 缺失警告保留。
- `docker exec -e DB_ENGINE=sqlite mj_procurement_management_backend python manage.py test procurement_management_api.business_tests.test_bom_reservation_basis procurement_management_api.business_tests.test_production_feeding procurement_management_api.business_tests.test_production_material_gate procurement_management_api.business_tests.test_assembly procurement_management_api.business_tests.test_bom_production_requirements procurement_management_api.business_tests.test_reservation_readiness procurement_management_api.business_tests.test_workshop_material_readiness procurement_management_api.business_tests.test_preparation_progress --noinput`：84 项通过。使用隔离测试库并自动销毁，未在开发业务库写入测试单据。
- 相关前端单测 16 项、前端构建及 Django check 通过。
- 上一轮 18081 真实开发页面核对 28 行采购材料、当时的 3 条原料缺失提示和装配剩余 3 项真实缺口；1440、1024、390 宽度无页面横向溢出，无前端异常。`docs/evidence/material-preparation/bom-gaps-{1440,1024}.png` 仅记录该轮修复时的旧提示，当前已移除。

本次未改产品档案、仓储代码、数据库模型或业务单据，未部署。真实开发库验证限于读取及常规 BOM 预览，未替用户执行采购、领料、生产或装配下发；隔离 SQLite 回归不代表 PostgreSQL 并发验收。

## 接口

沿用现有接口和模型，无数据库迁移。

- `POST /bom-runs` 的实时库存结果按完整采购用料计算，含已保存生产草稿的额外用料需求。
- `POST /tasks/{id}/flow/preparation` 的 `action=parts` 明细新增支持 `action=reserve`，表示只保存到料库存计划；要求本次需求全部可预留且无额外采购数量。该方式保留原采购合同，不触发商业字段保存。
- `GET /production-tasks/{id}` 返回 `materialAvailability`，包含 `canIssue`、缺料原因和逐项需求、可用预留、缺口；领料候选限定为当前生产对象的直接输入，附 `requiredQuantity`。
- 装配详情返回 `materialAvailability`，完整 BOM 展示保留各材料的生产／装配边界；实际领料候选限定为装配直接输入。
- 生产下达缺料返回 `409 PRODUCTION_MATERIALS_NOT_READY`，领料不完整返回 `409 PRODUCTION_FEEDING_INCOMPLETE`。装配分别返回 `409 ASSEMBLY_MATERIALS_NOT_READY`、`409 ASSEMBLY_FEEDING_INCOMPLETE`。到料预留仍缺料返回 `409 MATERIAL_NOT_READY`。

## 验证

隔离数据库用例覆盖：生产原料与装配直接用料同时计算、共享库存、额外生产用料、采购入库后只补预留且不改合同、缺料和部分领料阻断、在途与公司隔离、任务回滚、最新仓储事实读取、事务外网络请求、幂等离线重放，以及采购补料到部件生产和装配的完整流程。

浏览器检查生产缺料提示、确认禁用、工序与领料交互、宽表滚动和关闭；覆盖 1440、1024、768、390 像素。缺料提示截图保存在 `docs/evidence/material-preparation/`。

本地隔离验收结果：

- 后端核心回归 92 项通过：生产用料、仓储预留、装配、采购计划、备料进度和首页查询；另有 BOM、工艺路线、生产登记、合单和装配范围回归 56 项通过。覆盖部件完工但装配直接材料不足时拦截、装配漏选领料时整笔回滚，以及无直接外购项的有效 BOM 仍能预览。
- `node --test tests/arrived-material-reservation.test.js tests/preparation-material-lines.test.js tests/preparation-purchase-groups.test.js`：13 项通过。
- `node --test tests/workshop-issue-layout.browser.test.mjs tests/assembly-preview-dispatch-layout.browser.test.mjs`：23 项通过。
- `PROCUREMENT_TEST_PYTHON=<采购虚拟环境的 Python> node --test --test-concurrency=1 tests/production-preparation.integration.test.mjs tests/parts-purchase-selection.integration.test.mjs`：12 项通过。测试通过真实采购 API 执行原料预留、生产下发、报工、返工及任务单导出；Auth、产品档案和仓储事实使用隔离夹具。
- `npm run build`、Django `manage.py check` 通过。
- 全量前端 `npm test`：292 项通过，1 项失败。失败项为 `disabled-feedback.test.js`，涉及供应商、历史表单及车间列表等其他页面现存的禁用操作原因提示，本次未扩展修改这些页面。

数据库测试使用隔离 SQLite，浏览器使用隔离服务和夹具；未向开发业务库写入验收数据，未部署。该结果不代表已验收真实仓储服务和 PostgreSQL 并发环境。
