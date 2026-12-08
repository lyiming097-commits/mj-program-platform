# 仓储管理

2026-11-26 采购／委外来源及库存成本链路已配套支持六位金额，含成本输入与显示、37 个字段扩容及隔离验证。**已配套正式发布**，已先于采购六位写入上线，详见[字段、迁移及验证记录](docs/money-precision-six-20261126.md)。

2026-11-18 17:40:16（北京时间）采购 `inventory-summary` 批量库存 POST 与采购 App 配套正式上线，版本 `all-pending-20261118-173153`。接口使用服务鉴权，最多 5,000 个目标编码、单页最多 500 条，完整目标集绑定同一不可变快照。原 GET 兼容，仓储无需迁移。仓储后端及两个 worker 健康，正式采购已验证鉴权调用。见[内部读取接口](docs/procurement-read-api.md)及[联合发布记录](../procurement-management/docs/deployment-all-pending-20261118-173153.md)。

仓储设置清理、期初导入写入口停用及全部待发布仓储变更已正式上线，见 [2026-11-14 设置正式发布记录](docs/settings-publication-20261114.md)。

2026-11-14 已正式发布当前采购、仓储全部待发布改动；实际镜像、读取性能、验证边界及回退见[联合发布记录](docs/deployment-all-pending-20261114.md)。

采购成品入库登记通过内部 `finished-inbounds` 接口生成其他入库草稿，沿用核验、上架与记账流程；关联、回执和接口见 [成品入库下推](../procurement-management/docs/finished-inbound-dispatch.md)。

App ID: `warehouse-management`.

采购读取快照已在源码中改为索引明细分页，涉及全局库存及五个账套范围接口；隔离验证、缓存迁移与发布限制见 [采购读取快照分页修复](docs/procurement-snapshot-pagination-20261114.md)。

服务器 2026-11-13 源码升级、验证及分阶段发布记录见 [本次服务器升级](docs/source-upgrade-2026-11-13.md)。

新版前端及侧栏焦点、选框加载提示修复已正式上线，见 [2026-11-13 前端发布记录](docs/frontend-publication-2026-11-13.md)。

公司范围及表格筛选的重复加载动画修复与预览验证见 [候选加载提示修复](docs/picker-loading-fix-2026-11-13.md)。

仓库负责人的 Auth 实时搜索、人员 ID 绑定及正式发布记录见 [仓库负责人目录接入](docs/warehouse-manager-auth-2026-11-13.md)。

旧 Excel 物料主档显式导入的确认口径、维护命令、备份和核查方式见 [物料档案导入](docs/material-catalog-import.md)。原分类导入命令仍只处理分类，实际物料导入使用独立命令。

采购 BOM 材料预留已接入真实生产任务的领料单，备货可使用本单预留批次，实领才消费预留和库存；投料来源与完工入库资格分别校验。接口、旧单转换和验证见 [采购生产领料](../procurement-management/docs/production-feeding.md)。

物料档案、目录和库存阈值全局共享，默认仓库按公司配置；接口、迁移及核对结果见 [全局物料档案](docs/global-materials.md)。跨公司调拨沿用同一全局物料，保留来源成本和收货日期。调出公司审核、备货、发出，调入公司到达、整单接收，继续使用六阶段流程，见 [跨公司调拨](docs/cross-company-transfers.md)。

物料分类采用全局共享的多层树，物料可归属任意层级，查询父分类默认包含后代。管理员在“设置 → 通用设置 → 物料档案”维护分类；手工新增按分类自动编号，换类保留原编码，采购同步保留上游编码，未匹配物料进入待归类。分类与产品组成目录独立，库存仍按公司分别记账。操作、API、Excel 预览／导入和编号预留见 [物料分级管理](docs/material-categories.md)，本地迁移与测试结果见 [分类验收](docs/material-categories-acceptance.md)。

采购普通下推、委外自动来源以及收货／质检／实际入库／采购退货事实现已接通真实服务接口。管理员在公司管理中明确绑定账套与收货仓库，后台专用 worker 持续同步；运行与排障见 [采购协同](docs/procurement-collaboration.md)，测试及现场受限项见 [协同验收](docs/procurement-collaboration-acceptance.md)。

2026-11-05 本地仅启用迈杰 `mj → MJ-001 → WH-001` 采购对接，优学时代暂不启用。实际配置、后台核对、备份及未验证业务范围见 [本地采购对接启用记录](docs/procurement-connection-local.md)；本地配置不代表线上已启用。

公司管理列表跟随左侧公司范围，表格占满剩余工作区，表头和分页固定。采购对接从工具栏按需打开共享抽屉；全部公司只读，具体公司的绑定配置沿用管理员权限，保存后继续留在抽屉。两种桌面尺寸的截图及交互验证见 [公司管理布局验收](docs/company-management-layout-acceptance.md)。

通用设置保留物料档案、公司管理、仓库设置、库位设置、条码管理五项。原 `tab=initialData` 链接归一到物料档案，并保留公司范围。期初库存仅保留历史记录查询和流水追溯，不提供手工录入或 Excel 导入入口；接口、验证和分阶段发布说明见 [移除初始数据设置](docs/initial-data-removal-20261114.md)。

库存台账纵向滚动已修复，表头与筛选行整体固定、分页保持可见；三种桌面尺寸的滚轮、键盘、翻页及真实数据截图见 [台账滚动验收](docs/inventory-ledger-scroll-acceptance.md)。

2026-10-26 Excel 字段升级以根目录 `仓库业务模块.xlsx` 的“仓库财务-模块”36 张截图为字段依据。字段、顺序、来源、查询、导出及限制见 [字段矩阵](docs/excel-fields/matrix.md)；真实数据库、浏览器及历史核对结果见 [本轮验收](docs/excel-fields/acceptance.md)。业务流程仍保留现有六页和公司只读约定，字段依据不改变既有审核、单位或成本规则。

仓储所有来源单据、入库、出库、生产领料、调拨、盘点、采购退货、库存调整和期初导入的字段总目录见 [单据字段总目录](docs/document-fields.md)。该目录区分 API 字段、数据库字段、来源快照、实时库存事实、状态事件和技术控制字段，不作为运行时字段配置文件。

手工扩展字段按其他入库、其他出库和调拨分别显示，单笔与批量使用同一规则；取消源单类型、入出库类型和摘要的手填入口，领料人仅保留一个录入位置。具体保留项见 [手工表单可录入的扩展字段](docs/document-fields.md#手工表单可录入的扩展字段)，验证记录见 [扩展字段精简验收](docs/description-fields-acceptance.md)。

详情中的“来源与业务字段快照”使用独立的类型规则，只补充基本信息、物料明细尚未展示的适用字段；按底层 `sourceKey` 去重，保留空值、零值及布尔含义。来源详情和单笔／批量办理复用该规则，CSV 和打印仍使用完整字段契约。[快照精简与本地清理验收](docs/snapshot-fields-acceptance.md)包含截图、检查结果及默认只预览的开发库清理命令。

录入与办理表单统一使用红色 `*` 标识当前阶段必填项；内容不完整或格式不合法时禁止下一步及正式提交，并可查看禁用原因。草稿保存保留原阶段规则。逐项字段条件及验证记录见 [表单必填项与下一步校验](docs/required-fields-acceptance.md)。

库存页现在只有一个“库存台账”入口。实时余额与服务端当前业务日期的期初、收入、发出、期末同表展示；日期就绪后才发起报表请求，不再提供历史期间查询。库存流水从库存行详情按真实库存位置和期间加载。旧 URL 的 `view=instant|ledger|receipts-issues` 参数会归一到 `/inventory/`，查询及导出规则见下文“Excel 字段与库存报表”。

筛选、搜索、日期、排序和分页使用平台共享控件；筛选下拉不再显示“应用／取消”，点击选项即生效，多选支持连续勾选。再次点击已打开的控件或按 Escape 可收起菜单，保留已选结果。实现、专项截图与完整回归状态见 [筛选共享组件与再次点击收起验收](docs/filter-controls-acceptance.md)。

时间展示统一使用北京时间：日期 `YYYY-MM-DD`，列表到分钟且悬停可查看秒，操作详情及库存流水到秒；原始时间、版本、查询排序和 CSV 保持原口径。规则及专项验证见 [时间显示统一验收](docs/time-display-acceptance.md)。

不可操作的按钮、选择器、复选框、记录行及锁定区域共用仓储禁用提示：点击或按 Enter／空格显示具体原因的警告 Toast，4.2 秒后自动消失，相同消息去重；悬停／聚焦只提供说明。原生禁用、业务限制和草稿保护保持有效，只有最上层浮层接收操作。公共机制、最新批量入口及两个桌面尺寸的证据见 [不可操作入口提示验收](docs/disabled-action-feedback-acceptance.md)；原多选接口继续保留。

当前验收入口：[业务类型与日期拆列及回归验收](docs/table-columns-regression-acceptance.md)，包含最新实现、完整回归结果及证据路径。[加载与提交反馈验收](docs/loading-feedback-acceptance.md)记录本次加载反馈专项及尚未完成的浏览器回归；[打印完善与工程收尾](docs/printing-engineering-acceptance.md)保留打印专项、PDF 样张、历史加载测量及实机待验证项；其他文档保留各阶段当时的结果。

新增或办理后当前列表不更新的修复见 [操作后列表与摘要刷新验收](docs/mutation-refresh-acceptance.md)。其他出入库沿用父子 Gateway 刷新链路，总览辅助信息与已展开设置概况同步更新；读取失败仅重试查询，不重复提交业务。

2026-10-21 加载性能专项见 [服务端分页与首屏加载验收](docs/loading-performance-acceptance.md)。业务列表默认每页 50 张单据或 50 条库存，可选 20／50／100；完整明细随所属单据展示，筛选、排序与汇总面向全部匹配结果。详情、候选、库龄及辅助摘要按需读取，导出点击后每批读取至多 200 条，不截断为当前页。本专项记录真实 Gateway 测量与相关业务回归，不替代其他阶段的完整验收。

来源单详情已改为基本信息、办理进度和物料明细三个区块；字段映射、公司只读、未保存保护及关联详情返回的专项结果见 [来源单分组详情验收](docs/source-detail-acceptance.md)。

详情抽屉在每次打开期间保留已显示内容的最大宽度需求，切换页签或关联详情时只扩宽、不缩窄，关闭后重置。正文切换采用 160ms 轻量淡入，扩宽采用 220ms 平滑过渡；系统要求减少动态效果时关闭这些动画。窗口缩小或导航栏变宽时仍按可用空间收紧，恢复空间后还原；面板始终位于导航栏实际右边界加 7px 之后，遮罩仍覆盖整页。普通详情期望宽度为 720px。实现范围、两种桌面尺寸的回归与截图见 [抽屉动态宽度验收](docs/drawer-layout-acceptance.md)。

生产领料统一校验有效下达、公司、来源及投料剩余需求；既有领料单按服务端可用动作继续办理。委外耗用关联详情改为按真实出库 ID 按需加载，支持失败重试及返回上下文。最新专项结果见 [领料资格与委外关联详情验收](docs/feeding-linked-detail-acceptance.md)。

## 当前范围

这是仓储管理的独立桌面端 App。当前原型基准为子模块中的 [迈杰仓库出入库管理系统(姚总)-融合版.html](../../prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html)。前端已有仓储总览、入库管理、出库管理、库存台账、盘点与调拨、基础设置六个业务页面，并保留真实登录会话和权限管理。

仓储业务经同源 Gateway 调用真实 API，保存在仓储独立 PostgreSQL 中；刷新页面继续读取数据库，不再恢复内存模拟记录。

按产品档案生成的本地模拟展示数据使用独立 `DEMO-PA-` 仓库、批次与明确备注，经现有业务服务写入真实仓储库；不会覆盖原有库存或恢复前端假数据。双公司范围、模拟成本说明、预览及幂等初始化命令见 [产品档案模拟展示数据](docs/product-archive-demo.md)。

- 前端调用链：`warehouseStore → warehouseGateway → api-actions → warehouseApi`。页面读取只读状态，通过具名动作办理业务。
- 采购按收货、逐项/批量质检、合格品上架办理；待质检、待上架占用来源额度，不提前记账。支持未入库不合格品和入库后采购退货，下推不扣库存，实际退回才释放补货额度。
- 采购首次进入来源列表、候选、汇总和导出须审批明确通过；不合格且无仓储历史的来源在分页前排除。有仓储历史的来源继续保留，失效后停止新收货、质检、上架分配及入库记账，真实退货仍按原单及可退数量办理；恢复后继续核对原来源版本，不通过刷新重绑。[来源准入与业务边界验收](docs/source-admission-acceptance.md)记录本轮规则及证据。
- 生产、委外收货先待上架；销售只接收真实下推，仓库审核、备货均不扣库存。生产领料保存备货草稿、实领及未领原因，支持分批实领和待补领。委外实际耗用、生产退料关联真实原单，按实际输入数量记账。
- 五类入库均支持批量登记及按阶段办理。每批限同一具体公司、同一种类型；来源登记、核验、质检和上架分配不增库存，仅批量确认入库记账。操作方式、接口及回归证据见 [全类型批量入库验收](docs/all-inbound-batches-acceptance.md)。
- 出库页“批量办理”支持销售、生产领料、调拨和其他出库；盘点与调拨页复用调拨批量入口。每批限定同一公司、类型和阶段，最多 200 张单据、2000 行明细；任一单失败整批回滚。接口、重试规则及验收见 [批量出库](docs/outbound-batches.md)。
- 支持库存调整与锁定、调拨发出/接收、实盘数量保存和差异确认、扫码查询、条码打印及带 UTF-8 BOM 的 CSV 下载。库存详情从真实流水接口按物料、批次、仓库、库位查询，可筛选期间、导出及打开关联原单，关闭后返回库存详情。
- 盘点与调拨的“库存作业概况”始终展开，不提供折叠入口；进入页面自动读取两类作业统计，公司切换及列表更新后重新读取。
- 主数据、字段配置和规则参数经服务端保存。期初导入资源仅保留 GET 列表、详情；POST 创建／预览返回 405，旧确认路由返回 404。历史已导入记录及未确认预览均保留。
- 来源与实际记录共用单据分组表格；已发出的调拨投影为一条实际出库记录，后续接收不重复生成。采购退货有独立组合查询、原单追溯与当前结果 CSV。数量合计按基本单位以六位小数精度分别计算，缺失单位明确标注。
- 采购来源抽屉包含订单、收货办理、入库和退货记录；出库来源包含详情、办理与记录。关联详情关闭后恢复来源页签、草稿、滚动与焦点，离开编辑仍经过未保存保护。
- 入库、出库、调拨、生产领料及采购退货均可预览单据。预览不计次数；预览中的“打印”先持久化一次发起事件，再调用浏览器打印。取消系统打印对话框仍算一次发起，不表示纸张已输出；打印不改业务版本、状态或库存，条码标签沿用独立路径。
- 总览保留当前公司的看板配置只读展示；内置指标来自真实统计，自定义展示沿用已有配置数据，不提供看板编辑功能。
- 总览按“指标栏 → 快捷操作 → 待处理工作 → 库存分析 → 辅助信息”排列。待处理工作与库存分析上下独立、默认展开，间距为 7px；待办保留待入库、待出库和库存预警三个页签，库存分析独立展示库龄模式、筛选和分页，默认全部库存，不重复显示指标卡片。分析区随窗口高度扩展，避免明细只能显示一两行；列表和宽表内部滚动，空间不足时总览工作区纵向滚动。[专项验收与截图](docs/overview-layout-acceptance.md)。
- 总览固定显示“快捷操作”“待处理工作”“库存分析”区块标题。库存金额、库龄异常指标定位至独立分析区的全部库存或异常关注，保持当前待办页签及指标焦点。各区按当前公司范围显示查看或办理说明，全部公司仍只读；辅助信息默认展开并加载“仓库占用”，可手动收起及切换出入库趋势、最近动态。公司切换保留当前页签和展开状态，展开时加载新范围数据，收起时延后至再次展开；状态仅保留于当前页面，刷新或重新进入后恢复默认。各类待办有独立空状态。
- 总览三个待办页签使用真实总数及服务端分页，默认每页 50 条，可选 20、50、100 条，不再受五条摘要限制；分页与页签同行，保留 320–360px 区块及内部滚动。各页签独立保留分页和滚动位置，公司或身份切换后清空旧范围，详情返回保留焦点。待办包含未完成的实际入库、实际出库及低于安全线的库存余额；调拨未发出时进入调出方待出库，发出未接收时进入调入方待入库，同一单据不在同一队列重复出现。不包含尚未生成单据的来源及独立盘点分类。
- 当前业务日来自服务端；原型历史日期用于月份和库龄验收。原型 fixtures 已移到 `frontend/tests/fixtures/`，只用于测试；运行时不引用，也没有业务失败时的模拟数据回退。
- 后端包含 62 张仓储业务表及 9 张采购协同持久化表；[DBML](warehouse_management.dbml) 不计 Django 框架表。跨 App 只使用正式 API，不导入其他 App 源码、不直连其他 App 数据库。

## 原型子模块

平台根目录 `prototypes/` 是独立的 Git 子模块，远端仓库由根目录 `.gitmodules` 声明。当前仅保留 `prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html` 作为仓储基准。旧版 `迈杰仓库出入库管理系统.html` 和根目录 `仓管(1).html` 已删除，历史内容可从各自仓库的 Git 提交中恢复。其他 App 的原型本轮不迁移。

已有平台仓库，在根目录初始化或同步到主仓库指定的原型版本：

```bash
git submodule update --init --recursive -- prototypes
git submodule status -- prototypes
```

新克隆平台仓库时，可一次性获取子模块：

```bash
git clone --branch dev --recurse-submodules git@github.com:Silaszhuw/mj.git
```

主仓库只记录原型子仓库的固定提交；更新主仓库后重新执行 `git submodule update --init --recursive -- prototypes`，不会自动跟随远端分支。子仓库与主仓库需要各自的访问权限。

维护原型时，在 `prototypes/` 内独立提交并推送文件，再回到主仓库提交原型版本指针；先确认子仓库提交可从远端获取，避免其他协作者无法初始化。已有主仓库克隆执行子模块更新后可能处于 detached HEAD，编辑前应切换到子仓库的工作分支。原型业务内容的修改仍需由具体任务授权。

## 多公司业务范围

公司由仓储独立维护，结构为“公司 → 仓库 → 库位”。物料及目录全局共享，非空物料编码全局唯一；默认仓库按公司配置。来源和业务单据、条码及业务配置仍归属公司；余额与流水从仓库确定公司，批次明确保存公司，明细继承所属单据。仓库编码/名称及来源单号在公司内唯一。所有操作使用真实 ID，编码和名称仅供展示、搜索。

- 公司选择固定在左侧栏底部，六个业务页面共用，不再占用工作区顶部。URL 显式提供 `companyId` 时优先作为当前范围且不改写个人默认值；URL 未提供时读取仓储 `user-preferences` 服务端偏好，缺省为“全部公司”，恢复后用 `replaceState` 规范 URL。只有公司选择器的主动切换会更新偏好；保存失败保留当前范围并可重试。偏好以 Auth 实际操作账号 `actorUserId` 为键，无代理账号时回退有效 `userId`，不写入 Auth 用户资料。刷新、重新登录及换设备均恢复该用户配置；停用公司可保留作历史筛选，删除公司后偏好自动回到全部公司。切换仍经过未保存和请求中保护。权限分配页保留当前公司显示但禁用切换，并说明权限为全 App 范围。汇总仅允许查看、查询、扫码定位与导出；新增、编辑、审核、记账、配置维护和打印登记必须先选择具体公司，不能按已有记录归属自动绕过。管理员的公司管理、全局物料档案及目录、App 权限分配为全局例外。
- 具体公司拥有独立字段、看板和业务参数版本；汇总使用只读默认展示配置，返回 `revision: null`。权限配置仍为 App 级。
- 基础设置的“通用 → 公司管理”提供管理员公司维护。公司编码及既有记录公司不可变；名称可修改。有业务引用的公司只能停用；停用后历史可查，新增、记账和状态办理被拒绝，启用后可继续。
- 调拨允许同公司或跨公司不同仓库，依次待审核、待备货、待发出、运输中、待接收确认、已完成。调出公司创建、删除待审核单、审核、备货及发出，调入公司到达和整单接收；双方可查看、导出和登记打印，全部公司仅查看、导出和预览。同公司沿用原物料和批次；跨公司沿用同一全局物料，接收生成目标公司独立批次并保留来源成本与库龄。仅发出扣来源、接收加目标，两侧分别校验归属，其他业务继续禁止跨公司混用。
- 新条码含公司编码，打印显示公司名称。旧条码在当前范围唯一命中才定位；汇总重复命中提示先选公司，扫码不自动记账。CSV 增加公司编码、名称；历史期初记录仍按公司范围查询。

公司选择是业务筛选，**不是访问权限隔离**。不新增公司授权，普通用户和管理员继续使用现有 Auth 会话及 App 权限。

### API 契约

用户默认公司范围：登录后 `GET` / `PUT /api/warehouse-management/user-preferences`。读取返回 `preferredCompanyId`（空值表示全部公司）和 `updatedAt`；写入只接受 `preferredCompanyId`，公司 ID 由服务端校验，身份取当前 Auth 会话的实际操作账号。URL 显式 `companyId` 不读写该偏好，只有公司选择器主动切换才保存。

公司资源：`/api/warehouse-management/master-data/companies`（不带尾斜杠）。列表、库存、流水、库龄、来源、总览接受 `companyId`；省略或 `all` 为汇总，具体 ID 限定查询。响应返回 `companyId`、`companyName`、`companyCode`。

业务新增、来源导入和期初预览必须带具体 `companyId`；缺失、all 或与记录归属不一致时拒绝。全局物料及目录维护不接收公司字段。调拨为明确的双侧例外：`companyId` 仍表示调出归属，动作请求的 `companyId` 表示本次办理公司，服务端按阶段核对调出或调入方；创建跨公司调拨另需 `toCompanyId`，逐行沿用来源全局物料，兼容的 `toMaterialId` 提供时必须与来源相同。配置写入和排序/恢复默认必须带公司及该公司当前版本。常见业务错误包括 `COMPANY_REQUIRED`、`INVALID_COMPANY`、`COMPANY_MISMATCH`、`COMPANY_IMMUTABLE`、`COMPANY_INACTIVE`、`BARCODE_AMBIGUOUS`；原有数量、审批、版本及幂等保护继续生效。

### 分页只读查询

- `GET overview?section=pending&kind=inbound|outbound|alerts` 读取总览当前工作队列，接受 `companyId`、`warehouseId`、`page`、`pageSize`，返回 `items` 和 `pagination: {page, pageSize, total}`。入库、出库按真实 ID 倒序，预警按真实 ID 升序；每项带 `resource`、`recordKey` 和原有单据或库存字段，只序列化当前页。分页不重算总览指标或趋势，原总览响应的摘要字段保留兼容，页面不再使用摘要推导完整待办。
- `GET operations/movement-sources` 与 `GET operations/movement-records` 按 `direction=inbound|outbound` 聚合不同业务类型；`sourceType` 为当前业务标签，`companyId` 为公司范围。统一筛选、稳定排序及调拨去重后分页，不拼接各资源第一页。`filters` 为 JSON 对象，`sort` 例如 `number-asc`、`date-desc`；返回真实 `recordKey`、类型、ID 及当前页单据的完整明细。
- 库存余额、库龄、采购退货、盘点、调拨和设置主数据保留原资源路径，支持当前页面所需的筛选、排序与分页。响应沿用 `items`、`pagination: {page, pageSize, total}`，附加全结果 `summary`，库存另返回分类、仓库金额及必要筛选信息；数量以六位小数字符串按单位汇总。
- 查询缓存与完整实体缓存分开；一页数据不会被标记为完整集合。公司或身份变化清除范围缓存，写入后仅失效受影响列表与统计。详情按类型及真实 ID 查询，表单候选远程搜索，创建全仓盘点省略 `balanceIds`，由服务端选择完整仓库范围。
- 翻页清空批量选择，“全选当前页可办理单据”仅针对当前页。导出使用相同筛选和排序逐批读取，全部成功后生成 UTF-8 BOM CSV；导出结果不回灌列表缓存。
- 分页改造没有数据库结构、迁移或业务写入端点变更；仍保留实时版本、额度、库存和权限校验。

### 成本必填与零成本确认

采购、生产、委外和其他入库的库存单位成本必须明确填写，非负且最多四位小数；来源未提供成本时留空，来源明确为 0 时保留零值。仓储补填成本不会改写来源单价或计划价格。退料、调拨接收、盘盈和库存调整继承原批次成本，只读展示，不执行重估。期初数据的内部建数方法仅供测试、开发验收使用，继续保留原成本校验；生产 HTTP 不再提供导入命令。

零成本登记及最终零成本增库分别使用一个合并确认框，按钮为“确认按零成本办理”。请求传严格布尔 `zeroCostConfirmed`；缺少确认返回 `ZERO_COST_CONFIRMATION_REQUIRED` 和明细，缺少成本返回 `COST_REQUIRED`。成本、确认结果参与新命令的幂等校验；结果不明时必须保留原请求重试。出库、盘亏、锁定和解锁不触发确认。

`warehouse_inventory.0006` 为流水增加 `zero_cost_confirmed`（历史默认 false）；`warehouse_source_documents.0014` 允许采购、委外来源单价为空以区分缺失与零值。增量迁移不改写历史库存、成本或流水；旧单未完成的零成本增库执行新确认规则。初始化及验收命令必须显式提供实际库存成本，不得静默补 0。

字段定义见 [单据字段目录](docs/document-fields.md#库存单位成本与零成本确认)，验证证据见 [成本规则验收](docs/inventory-costs-acceptance.md)。

### 全类型批量入库

入库的采购、生产、委外来源标签可勾选当前页来源后批量登记；退料、其他入库在“全部来源”或“其他入库”选择对应批量类型，分别选择真实原领料明细或添加独立入库单组。实际记录中选择办理阶段，再勾选当前页同类型可办理记录。公司、类型、阶段、筛选或分页改变时清空选择；刷新剔除已失效项，排序仍保留当前页有效选择。

每组必须独立核对数量和位置；采购质检必须逐单确认，默认合格数不等于已经核对。批量位置赋值只作用于当前单据组的明确目标，逐行覆盖继续保留。每次提交限 200 个输入组、2000 条明细，按位置分单后也不得超过 200 张入库单。

| POST 路径（前缀 `/api/warehouse-management/operations/`） | 作用 |
| --- | --- |
| `purchase-orders/batch-receive` | 采购来源按订单、仓库、库位登记为待质检 |
| `production-tasks/batch-receive`、`outsourced-orders/batch-receive` | 生产／委外来源按来源、仓库、库位登记为待上架 |
| `inbound/batch-create` | 退料按原领料单、仓库、库位分单；其他入库按人工单据组创建草稿 |
| `inbound/batch-verify-arrival`、`inbound/batch-quality` | 分别核验到货、采购逐项质检，不记账 |
| `inbound/batch-putaway`、`inbound/batch-post` | 分配上架位置、确认入库记账 |

新批量请求携带具体 `companyId`、UUID 批次 `key` 以及各项独立 `key`；来源携带 `revision`，已有入库记录携带 `version`。采购批量收货和质检保留旧调用兼容，新页面始终携带完整令牌。批次与单项签名保存在现有事件中，无新增模型或迁移。任一项失败均回滚；相同令牌和内容重放先于版本／状态检查，修改公司、内容、成员或阶段复用令牌会冲突。

网络结果不明时冻结提交内容与令牌，阻止关闭、公司切换和路由离开，仅可原样重试核对结果。明确业务失败保留草稿并允许修改。成功但刷新失败保留本批结果，需点击重新加载恢复只读数据，不能重发已成功写入。草稿仅保留当前页面生命周期，刷新前仍须处理未保存保护。数量输入保留十进制字符串，不通过浮点数中转。

本地验收数据预览命令如下；显式追加加 `--apply`，同一 UUID 重跑不覆盖配置、不重复补库存。命令只允许开发模式，生成带 `warehouse-acceptance:e2e:` 标记的采购、生产、委外来源与真实领料出库，供退料验收使用。

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py \
  seed_warehouse_workflow_case --company mj \
  --case-id 2bc2a774-5977-4e8b-84aa-4e298f3d6ce0 --all-inbound-batches
```

### 批量出库

出库与入库共用列表批量操作的界面顺序：在来源单／实际记录上方选择类型和办理阶段，勾选当前页可办理记录，点击“批量＋阶段名称”直接编辑确认，不再切换到独立“批量单据”视图或重复选单。具体业务标签预填类型；全部来源需先选类型。阶段资格通过现有候选接口核对，不可选原因支持鼠标和键盘提示。来源 ID 与下推出库单／领料单 ID 分开处理；同一来源关联多张可办理单据时明确显示张数，并在编辑中逐单核对。实际生产实领记录仅供追溯，后续办理从来源单进入。调拨和其他出库的“批量创建”独立显示，不使用已选记录创建新单。类型、阶段、公司、查询、排序和分页变化清空选择，进入编辑前再次复核真实 ID、版本和资格。全部公司下复选框可见但只读。盘点与调拨页保留同一弹窗内选择及编辑的原入口。

销售以真实下推出库单为办理对象；生产新建使用任务，后续阶段使用真实领料单；调拨与其他出库新建使用独立单据组，无需勾选已有记录。各步骤分别提交，备货不预占库存。只有确认出库／实领、调拨发出与接收改变库存。全部公司可查看候选及不可办理原因，提交要求选择具体公司；历史单据遵循原流程版本的允许动作。

- `GET /api/warehouse-management/operations/outbound-batches/candidates`：具体 `companyId`、`type`、`stage` 和分页查询，返回真实 ID、类型、版本及可办理原因。
- `POST /api/warehouse-management/operations/outbound-batches/{stage}`：具体公司、类型、批次及单项 UUID、每单版本和必要明细。新建使用稳定 `clientKey`；生产新建还需任务 ID 和版本。
- 单据、来源和库存统一锁内校验；多单共用库存与投料需求合计校验，任何失败回滚全部状态、库存、进度及事件。批次回执复用现有事件，无模型或迁移变更。
- 网络结果不明时冻结原始请求，原样重试；明确失败保留输入；成功但刷新失败保留结果入口，只重新加载、不重复提交。

完整操作矩阵、请求示例、错误定位、测试及显式验收数据初始化命令见 [批量出库接口与验收](docs/outbound-batches.md)。

### 增量迁移与历史兼容

本次升级在现有七领域迁移链上追加结构，保留历史 ID、数量、金额、流水与事件；已有完成单据标记为 workflowVersion=1，不伪造质检、不重新记账。新单据使用 workflowVersion=2。升级前必须备份并检查关系、库存余额与流水；禁止清库、重置迁移或使用 fake 绕过。更早的根 App 迁移链若与当前七领域结构不一致，应停下单独核对备份和实际迁移状态，不套用本升级步骤。

API 创建新公司在事务内初始化标准默认配置，不复制其他公司的自定义项。验收初始化和来源导入命令接受 `--company`（公司编码）；来源导入必须指定，验收/配置初始化默认 `mj`，重复运行不覆盖既有数据。全新库须先创建公司，不再通过历史数据迁移自动生成公司。

`warehouse_operations.0010` 仅给入库、出库、调拨和采购退货事件补充可空唯一命令令牌与内容签名；生产领料复用已有字段，不增加业务表、不重新记账。五类资源的 `POST record-print` 接受具体 `companyId`、当前 `version`（领料使用 `revision` 的字符串值）和 UUID `key`，返回只读 `printCount` 与 `lastPrintedAt`。相同键和内容重试不重复登记，跨单据、跨类型或变更内容复用键返回冲突。历史已有打印次数保留为基数，历史没有打印时间时返回空值。

此前原型缺口及收货对齐的阶段证据见 [历史验收记录](docs/prototype-gaps-acceptance.md)；当前结果统一见 [业务类型与日期拆列及回归验收](docs/table-columns-regression-acceptance.md)。

## 后端组织

`warehouse_management_api` 保留为 URL 组合根、管理命令和测试入口，本身不拥有业务模型。其内部注册七个独立 Django App：

| 目录 | Django App label | 模型表数 | 职责 |
| --- | --- | ---: | --- |
| `companies/` | `warehouse_companies` | 1 | 公司及公司范围 |
| `access/` | `warehouse_access` | 3 | App 权限规则、配置版本和用户偏好 |
| `master_data/` | `warehouse_master_data` | 7 | 仓库、库位、物料、产品树和条码 |
| `source_documents/` | `warehouse_source_documents` | 14 | 采购、生产、委外、销售及下推快照 |
| `inventory/` | `warehouse_inventory` | 7 | 批次、余额、流水、调整和期初导入 |
| `operations/` | `warehouse_operations` | 19 | 入库、采购退货、出库、领料、调拨和盘点 |
| `configuration/` | `warehouse_configuration` | 4 | 查询字段、清单字段、看板及参数 |

另注册 `integrations/procurement/`（`warehouse_procurement`，6 表），专门负责采购连接、稳定绑定、事务回执和只读投影，不承担库存记账。

每个领域包含 `apps.py`、`models.py`、显式 `serializers.py`、`views.py`、`urls.py` 和 `migrations/`。模型从所属领域导入；根 `models.py` 不再聚合所有模型。

- `platform_api/` 提供平台认证、公共 Permission、异常封装、分页和共享字段；健康、会话、总览为独立 APIView。
- 各领域使用 `SimpleRouter(trailing_slash=False)`、具名 ViewSet 和显式 action；写入 Serializer 拒绝未知字段，不再使用中央资源/动作分发或运行时生成 Serializer。
- `application/` 负责事务、幂等、行锁、状态流转及业务校验，并持有不依赖 HTTP 的业务异常、操作者数据和数值/版本校验；selector 返回 QuerySet 或领域投影，不依赖 DRF 序列化或分页。
- 表名、字段、索引、约束及业务关联保留，接口继续使用原 camelCase、字符串 ID/数量/金额和响应封装。

初始迁移由 companies 向 master_data、source_documents、inventory 和 operations 建立依赖；`warehouse_inventory.0002_initial` 在 operations 建表后添加库存指向作业的关联，避免双向外键形成循环。access 的 `0002_warehouseuserpreference` 依赖公司初始迁移并以 `SET_NULL` 保存可空公司范围。数据库包含 56 张业务表、7 张采购协同表及 `django_migrations`，不安装 Django Auth、ContentTypes 或 Sessions。

## 开发入口

- 开发前阅读 `../../skills/mj-platform-standards/SKILL.md` 及对应参考。
- 前端入口：`frontend/src/App.vue`。
- 视觉参数：`frontend/src/platform-tokens.css`。
- 应用样式：`frontend/src/styles.css`。
- 权限页面：`frontend/src/components/AdminPermissionSettings.vue`。
- 后端业务、权限、会话和健康检查：`backend/warehouse_management_api/`。
- 保持常规改动位于 `apps/warehouse-management/`，不要手工修改根 Compose、网关、Auth 或 Portal。

## 路由

- 前端：`/warehouse-management/`、`inbound/`、`outbound/`、`inventory/`、`operations/`、`settings/`；旧 `movements/` 跳转入库并保留公司参数。
- API：`/api/warehouse-management/`
- 权限设置：`/warehouse-management/settings/permissions/`

## 最小本地开发环境

仓储开发环境包含 Gateway、Redis、Auth、平台门户和仓储管理本身，不需要启动 Auth 同步任务或其他业务 App。

首次运行先准备 Auth、Portal 与仓储 Secret，再生成只包含这三个 App 的本地运行时：

```bash
python3 scripts/appctl.py secrets ensure --app auth
python3 scripts/appctl.py secrets ensure --app portal
python3 scripts/appctl.py secrets ensure --app warehouse-management
python3 apps/warehouse-management/scripts/prepare_dev_runtime.py
```

如果已有 Auth PostgreSQL 数据卷，但重新生成了 `secrets/apps/auth/database-password.secret`，必须先将数据库角色 `auth_user` 的密码同步为新 Secret；不要直接删除包含本地用户和组织数据的数据卷。

如果已有 Portal PostgreSQL 数据卷，但重新生成了 `secrets/apps/portal/database-password.secret`，必须先将数据库角色 `portal_user` 的密码同步为新 Secret；不要直接删除门户数据卷。

首次构建使用 DaoCloud 基础镜像；Portal 与仓储前端开发容器默认使用 DaoCloud Node 镜像：

```bash
PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.11-slim \
NGINX_IMAGE=docker.m.daocloud.io/library/nginx:1.27-alpine \
docker compose \
  -f compose.yaml \
  -f apps/warehouse-management/.runtime/compose.apps.yaml \
  -f apps/warehouse-management/compose.dev.yaml \
  --env-file local.env.docker.example \
  build auth-backend auth-frontend portal-backend warehouse-management-backend
```

构建完成后启动最小服务集合；日常启动不要附加全量 `--build`：

```bash
docker compose \
  -f compose.yaml \
  -f apps/warehouse-management/.runtime/compose.apps.yaml \
  -f apps/warehouse-management/compose.dev.yaml \
  --env-file local.env.docker.example \
  up -d \
  redis gateway \
  auth-postgres auth-backend auth-frontend \
  portal-postgres portal-backend portal-frontend \
  warehouse-management-postgres \
  warehouse-management-backend \
  warehouse-management-frontend
```

`apps-registry.json` is atomically replaced when the runtime is prepared. Recreate
the registry consumers after preparing the runtime so new Portal entries take effect:

```bash
docker compose \
  -f compose.yaml \
  -f apps/warehouse-management/.runtime/compose.apps.yaml \
  -f apps/warehouse-management/compose.dev.yaml \
  --env-file local.env.docker.example \
  up -d --no-build --force-recreate auth-backend portal-backend gateway
```

默认访问地址：`http://127.0.0.1:18081/warehouse-management/`。

### Windows / WSL 局域网访问

Compose 的 `0.0.0.0:18081` 绑定位于 WSL 内。Windows 还需建立局域网地址到 WSL 的 TCP 转发；仅有 localhost 转发时，其他设备无法访问。后端的 `DEV_DJANGO_ALLOWED_HOSTS` 也须包含当前 Windows 局域网 IP。

在管理员 PowerShell 中进入仓库根目录，使用当前地址运行修复脚本（下面是本机地址示例）：

```powershell
.\apps\warehouse-management\scripts\repair_dev_lan.ps1 `
  -ListenAddress 192.168.16.134 -ConnectAddress 172.21.178.194 -Port 18081
```

`ListenAddress` 为 Windows 局域网 IPv4，`ConnectAddress` 为运行 Docker 的 WSL `eth0` IPv4。脚本先检查后端可达及网卡已设为专用网络，再更新指定地址/端口的转发，必要时刷新 IP Helper 服务，并设置仅限该网卡、专用网络和本地子网的 TCP 18081 入站规则。脚本不关闭防火墙；最后验证局域网地址上的网关健康接口。WSL 或局域网地址变化后，须用新地址重跑；未从其他局域网设备实测时，不代表已验证路由器或无线客户端隔离设置。

查看状态：

```bash
docker compose \
  -f compose.yaml \
  -f apps/warehouse-management/.runtime/compose.apps.yaml \
  -f apps/warehouse-management/compose.dev.yaml \
  --env-file local.env.docker.example \
  ps
```

停止本次启动的服务：

```bash
docker compose \
  -f compose.yaml \
  -f apps/warehouse-management/.runtime/compose.apps.yaml \
  -f apps/warehouse-management/compose.dev.yaml \
  --env-file local.env.docker.example \
  stop \
  redis gateway \
  auth-postgres auth-backend auth-frontend \
  portal-postgres portal-backend portal-frontend \
  warehouse-management-postgres \
  warehouse-management-backend \
  warehouse-management-frontend
```

## 验证

### 数据库迁移和本地验收数据

#### 原型演示公司与仓库

演示主数据来自原型子模块固定版本 `76e41644534b51c6a3285c5ff98c55fad0d7d266` 的最终生效数据，保存在后端 `acceptance/fixtures/demo_catalog.json`。六家公司分别为迈杰教育、宝诺智能、智学未来、优学时代、德昌视讯、德峰智能；公司编码沿用 `mj`、`baonuo`、`zhixue`、`youxue`、`dechang`、`defeng`，不使用原型旧帐套编码建立另一套归属。

原型最终只有六个仓库，均归迈杰教育：`WH-01 原材料一库`、`WH-02 半成品库`、`WH-03 成品库`、`WH-04 不良品隔离区`、`WH-05 待处理仓库`、`WH-06 封存仓库`，附带十三个库位；不将历史脚本曾生成的其他公司仓库副本当作最终数据。

本地 DEBUG 环境启动后，先预览，备份当前开发库，再显式追加缺失资料：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py seed_warehouse_demo_catalog
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py seed_warehouse_demo_catalog --apply
```

默认预览不写入。执行时整批事务创建缺失资料，新公司初始化标准默认配置；已有公司、仓库、库位、用户配置、库存及业务记录均不覆盖，重复执行不重复创建。编码与名称冲突、同名不同编码或停用公司需要补建资料时明确拒绝，不猜测合并。其他五家公司按最终原型不预置仓库或库存，后续可在真实公司范围维护。

该命令只初始化公司及仓库主数据，不生成采购、库存或出入库记录，也不会删除旧公司。前端仍经真实 API 读取，未恢复运行时模拟数据。业务验收记录使用下文的独立命令。

2026-10-20 按用户要求已清理本地非原型公司及关联数据，当前公司、仓库、库位分别为 6、6、13 条。专用清理命令只在 DEBUG PostgreSQL 环境可用，默认预览；执行前停止会写入开发库的浏览器测试并备份，再将当前预览返回的 `planHash` 传给执行命令：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py cleanup_warehouse_demo_catalog
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py cleanup_warehouse_demo_catalog \
  --apply --expected-plan PREVIEW_PLAN_HASH
```

清理会永久删除非原型公司的仓库、库存、流水、来源、单据及公司配置，保留全局物料及目录；受影响记录 ID 全部在事务内解析，摘要变化拒绝执行。原型公司的已有业务与配置保留，原型公司、仓库和库位字段按固定 fixture 对齐；额外仓库或库位只有在没有保留业务引用时才删除。有归属异常、余额不符、保留记录引用或保留业务摘要变化时整批回滚。权限规则和全 App 修订保持不变，不削弱正常 API 的引用保护。重复执行没有待删除项。本次备份及精确删除统计见验收文档；后续再次运行写入型浏览器套件仍会生成新的验收数据。

本地执行及验证结果见 [原型演示公司与仓库验收](docs/demo-catalog-acceptance.md)。

独立 PostgreSQL 定向测试：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_demo_catalog \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests.test_demo_catalog warehouse_management_api.tests.test_catalog_cleanup \
  --settings=mj_backend.test_settings --noinput
```

#### 迁移、备份与业务验收数据

先启动上面的本地服务。以下命令通过容器入口加载现有 Secret；不要把数据库密码写入命令行或文档。全新空库可直接迁移；已有七领域开发库先备份并核对关系、余额与流水，不清库。以下备份文件名须未被使用，并检查归档目录：

```bash
mkdir -p apps/warehouse-management/.runtime/backups
docker exec mj_warehouse_management_postgres \
  sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  > apps/warehouse-management/.runtime/backups/warehouse-before-latest-prototype.dump
docker exec -i mj_warehouse_management_postgres pg_restore --list \
  < apps/warehouse-management/.runtime/backups/warehouse-before-latest-prototype.dump
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py audit_warehouse_companies
```

已有开发库备份和审计通过后，后端启动入口会执行增量迁移；也可在后端启动后显式执行并查看七个领域的迁移状态：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py migrate
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py showmigrations \
  warehouse_companies warehouse_access warehouse_master_data warehouse_source_documents \
  warehouse_inventory warehouse_operations warehouse_configuration
```

空库先建立验收公司和默认配置（不会覆盖已有公司）：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py shell -c \
  "from warehouse_management_api.companies.models import WarehouseCompany; from warehouse_management_api.configuration.catalog import seed_configuration; company, _ = WarehouseCompany.objects.get_or_create(code='mj', defaults={'name': '杭州迈杰教育科技有限公司', 'short_name': '迈杰教育'}); seed_configuration(company=company)"
```

命令默认只展示当前数据库状态，不写入。确认在本地 DEBUG 开发库后，显式 `--apply` 初始化原型验收数据：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py seed_warehouse_acceptance --company mj
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py seed_warehouse_acceptance --company mj --apply
```

独立 fixtures 位于 `backend/warehouse_management_api/acceptance/fixtures/prototype.json`。初始化标记为 `warehouse-acceptance-v1`，库存批次以 `AC-` 开头；由业务服务生成期初流水、完成单据、调拨和盘点，不直接插入已完成状态。首次初始化包含今日入库/出库各 20 条及历史记录。可用 `--date YYYY-MM-DD` 指定初始化业务日，默认使用服务端当日；已初始化后的重复执行整批跳过，不重设日期、不覆盖用户业务记录或已有配置。检测到冲突时整批回滚，不清库、不创建 Auth 用户。

最新原型的采购、委外来源使用 `seed_warehouse_acceptance --company mj --latest-prototype` 预览，追加 `--apply` 才写入。独立销售下推、生产投料和委外用料验收来源使用 `seed_warehouse_workflow_case --company mj --case-id UUID` 预览，追加 `--apply` 写入；同一 UUID 重跑不覆盖已有记录。上述命令只在本地 DEBUG 库可用，浏览器测试调用同一显式命令，不在前端生成业务数据。

生产入库逐行位置与来源资格专项使用 `seed_warehouse_workflow_case --company mj --case-id UUID --receiving-alignment` 预览，追加 `--apply` 后生成两行生产任务、未下达/已结案任务及未审批采购/委外来源。命令需要当前公司已有两种有效物料，以及两个带有效库位的仓库；只追加带验收标记的来源，不登记收货、不增加库存、不覆盖同一 UUID 已有的办理结果。`receiving-alignment.spec.js` 使用这些来源验证逐行位置、来源限制、待上架进度和最终入库持久化。

来源导入命令 `load_warehouse_sources KIND FILE --company mj --actor-id USER_ID` 接收采购、生产、销售及委外快照，`KIND` 分别为 `purchase`、`production`、`sales`、`outsourced`，`FILE` 为容器内 JSON 文件路径，`USER_ID` 使用现有管理员 ID；命令不创建用户。销售的 `deliveryPushes` 保存上游下推编号、时间、版本和真实来源行，仓库不得自行修改下推需求或审批。新增委外 `feedingLines` 仅保存原单用料及单位，不引入自动耗用公式。

来源准入与历史保留契约、回归及当前验收状态见 [来源准入与业务边界验收](docs/source-admission-acceptance.md)。无仓储历史的不合格来源不进入仓库；有收货、领料、下推或明确历史办理数量的来源继续保留在来源列表，失效后停止正常新增与推进。来源剩余登记额度与已有记录办理资格分别判断；真实原单退货、退料继续按可退额度和库存办理。来源布尔值必须为 JSON 布尔，审批缺失不视为通过。

专项验收命令 `seed_warehouse_workflow_case --company mj --case-id UUID --source-admission` 默认预览，显式 `--apply` 才追加带标记案例；同一 UUID 不覆盖既有办理。案例含无历史的不合格来源、撤回审批前已收货并完成部分合格质检的历史采购、可在编辑中撤回的独立来源。历史案例用于验证失效停办与真实不合格品退货，不允许撤回后新增质检。使用同一 UUID 加 `--withdraw-admission` 默认仅预览撤回；加 `--apply` 只更新该命令创建且标记完全匹配的 live 验收来源，不更新用户业务来源。

只读盘点现有异常来源，可从仓库根目录执行（输出保留在本地，不自动修复）：

```bash
docker exec -i -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py shell -v 0 \
  -c 'import sys; exec(sys.stdin.read())' \
  < apps/warehouse-management/scripts/audit_source_admission.py
```

作业响应同时返回 `version` / `revision` 和 `availableActions`。后者表示当前范围、来源版本与办理阶段允许的命令；全部公司或停用公司返回空列表。前端据此收起不可办理的下一步；提交时仍由服务端在事务与库存锁下重新校验数量、来源和权限。

迁移后执行 `audit_warehouse_companies`，余额与流水差异必须为 0。若已将升级前备份恢复到隔离审计库，可用 `compare_warehouse_history --baseline-database 数据库名` 只读对比原有记录与字段；应在验收业务写入前执行，后续真实业务造成的余额变化需按流水解释。

### 自动化检查

从仓库根目录运行：

```bash
python3 scripts/appctl.py secrets ensure --app warehouse-management
python3 scripts/appctl.py check --skip-secrets
```

后端：

```bash
python3 -m venv .local/venvs/warehouse-management
.local/venvs/warehouse-management/bin/python -m pip install -r apps/warehouse-management/backend/requirements.txt
.local/venvs/warehouse-management/bin/python apps/warehouse-management/backend/manage.py makemigrations --check --dry-run
.local/venvs/warehouse-management/bin/python apps/warehouse-management/backend/manage.py check
.local/venvs/warehouse-management/bin/python apps/warehouse-management/backend/manage.py test
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
```

前端：

```bash
npm --prefix apps/warehouse-management/frontend ci
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e
```

宿主后端检查使用临时 SQLite。以下测试使用独立 PostgreSQL 数据库 `test_warehouse_acceptance`，执行权限行锁、并发出库、事务回滚及幂等记账；不在开发数据库中运行测试：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
```

可通过 `WAREHOUSE_TEST_DB_NAME` 指定以 `test_warehouse_` 开头的独立测试库，禁止与开发库同名。

浏览器测试需要先初始化验收数据，Gateway 和 Auth 开发登录可用，宿主安装 Chromium。默认浏览器路径 `/usr/bin/chromium`，可用 `WAREHOUSE_CHROMIUM_PATH` 覆盖；`WAREHOUSE_E2E_BASE_URL` 只允许 localhost/127.0.0.1。Playwright 已在仓储前端本地锁定依赖，单 worker 串行运行。测试使用现有 Auth 管理员及已有普通代理目标，不创建/修改 Auth 用户，不保存登录凭据或 trace。

业务浏览器测试会在当前开发库保留带 `warehouse-acceptance:e2e:` 标记的单据/批次，并操作 `AC-` 验收库存；重复运行是新增验收办理，不是重置数据库。CSV 下载、打印和导入均检查真实浏览器结果。截图和 HTML 报告分别在 `.runtime/screenshots/` 和 `.runtime/browser-report/`，不进入交付包。

完整浏览器回归期间不要修改 `frontend/` 内的源码或测试文件；Vite 会因测试文件变化而整页刷新，打断正在办理的用例。先完成测试、构建及文件修改，再运行整轮浏览器套件。

长套件需要脱离交互终端运行时，可在仓库根目录执行以下命令。它启动独立后台任务，打印 PID、日志与状态文件路径；状态文件须为 `state: passed` 且 `exitCode: 0` 才算整轮通过。浏览器仍为单 worker 串行执行，运行期间同样冻结前端文件：

```bash
node apps/warehouse-management/scripts/run_browser_regression.mjs
```

## Excel 字段与库存报表

字段依据为 `仓库业务模块.xlsx` → `仓库财务-模块`。矩阵按工作表行号、图片序号、区域和字段顺序定位；相同字段重复出现时分别列出。来源描述使用有类型的快照字段，在收货、销售下推、领料、退料和委外耗用时冻结到实际记录，后续来源修订不覆盖历史单据。辅助单位、换算率、计划单价和金额仅保存填写值，不换算数量、不改变库存成本。

来源审核、关闭、作废、记账、红蓝字、制单及打印次数与本系统真实事件分开。本系统审核人员只取已有审核事件；不具备审核流程的业务显示未提供，不增加审核节点。作废或红字来源被普通正向入口拒绝。缺失值显示“未提供”，真实零和 false 保留。原单金额不按本次分批数量重新估算。

统一库存台账只读报表端点（无尾斜杠）：

- `GET /api/warehouse-management/inventory/reports/ledger`

沿用字符串 ID、十进制字符串、`items`、`pagination`、全结果 `summary.byMaterial` 和 `companyId` 契约。每个物料、仓库、库位、批次组合只返回一行，同时包含实时余额字段和当前业务日的收发字段。报表 API 固定使用服务端业务日期；传入其他日期或会计期间会被拒绝。期初、收入、发出、期末基于真实已记账流水，当前库存字段来自实时余额。

台账使用表头即时筛选：物料代码、名称、规格、单位、分类、仓库、库位、批次、可用数量范围及库存状态分别作用于对应字段；高级字段启用时支持计划跟踪号筛选。实体候选使用真实 ID 并受公司范围约束。物料代码与最近变动时间可在表头排序；单列清除和清除全部会立即更新结果。按公司、物料及基本单位汇总，同一全局物料的库存不跨公司合并。锁定流水不计收发；调拨发出和接收各按真实流水计一次。原流水成本不一致时合计单价显示未提供，不估算平均成本。

报表按字段设置独立列宽，长编码和名称换行，六位小数及成本不拆行；宽表仅在内部横向滚动，可聚焦后使用左右方向键浏览。事务类型优先展示来源保存值，期初、调整、盘点及调拨等没有来源事务类型时，复用真实记账类型名称；汇总行不补造事务类型。

筛选变更后自动重置分页并读取服务端结果；CSV 使用同一组公司、筛选与排序条件读取全部匹配结果，包含公司归属及 UTF-8 BOM。报表原单入口按单据类型和真实 ID 定位，支持期初导入和库存调整的只读详情及返回焦点。未记账、辅助单位收发、VMI、MTO 没有完整流水支持，不以估算结果补齐。

本地增量迁移包括 `warehouse_source_documents.0006–0012`、`warehouse_operations.0011–0016`、`warehouse_configuration.0002–0007`；不新增业务表，不重新记账。迁移前开发库备份位于 `.runtime/backups/before-finance-fields-20261026.dump`，不可打包或提交。新增默认字段只追加缺项；用户原有名称、显隐、顺序、时间及版本保持。`0007` 仅修正本轮刚引入且仍等于原内置说明的“报废数量”标签，不覆盖自定义名称。

独立验收数据默认预览；以下命令追加 `--apply` 才写入。同一个 UUID 重跑不覆盖业务或配置，不重复生成库存流水，生产模式拒绝执行：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py \
  seed_warehouse_workflow_case --company mj \
  --case-id b9ff2cad-99c2-48f0-bbda-f9caeddf7ec1 --finance-fields
```

验收包含独立标记的仓库、件／张两种物料、已审批采购来源、真实期初 `10.000001` 及调整 `-1.000001`，最终余额 `9.000000`。来源制单、审核、原单价税、零辅助数量和六位小数用于核对展示；登记收货不会提前增加库存。

```bash
node apps/warehouse-management/scripts/check_excel_field_matrix.mjs
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_finance_20261026 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput --keepdb
node apps/warehouse-management/scripts/run_browser_regression.mjs
```

## 当前边界

- 采购及委外经明确绑定接入采购 App 已发布来源，并自动回传仓储事实；生产、销售仍使用本地来源快照，不包含上游自动同步。采购绑定未启用的公司不会自动接收来源。
- 真实 Auth 和现有 App 管理员政策保持不变。配置/主数据写入由服务端要求管理员，普通代理目标不会继承操作者管理员权限。
- 同单位记账，调拨整单接收；不支持单位换算、分批调拨接收、移动端或新增岗位权限。
- 规则参数维护保持原型能力，不自动生成新的流程引擎或审批模块。
- Excel 解析依赖单独异步加载；生产构建有约 500kB 的解析器 chunk 提示。

入库、出库两排工具栏、字段与排序浮层及桌面截图见 [出入库紧凑工具栏验收](docs/movement-toolbar-acceptance.md)。

批量收货、质检、单据加行与调拨多选见 [融合版批量操作验收](docs/batch-operations-acceptance.md)，打印及工程阶段结果见 [打印完善与工程收尾](docs/printing-engineering-acceptance.md)，打印阶段源码清单见 [交付清单](docs/printing-delivery.md)。来源办理抽屉内切换见 [来源单办理抽屉内切换验收](docs/source-inline-work-acceptance.md)。历史阶段依次为 [本地业务闭环](docs/local-business-acceptance.md)、[五页入口](docs/frontend-entry-acceptance.md)、[多公司](docs/multi-company-acceptance.md)、[六页原型升级](docs/latest-prototype-acceptance.md)、[原型缺口及收货对齐](docs/prototype-gaps-acceptance.md)，其中早期测试计数不代表当前版本结果。

## 部署

本任务不执行部署。需要在开发者电脑部署时，必须显式使用本地环境：

```bash
bash scripts/app-deploy.sh warehouse-management local.env.docker
```

生产环境由平台维护人员使用 `server.env.docker` 部署。不得分发或提交 Secret、数据库、上传文件、缓存、`node_modules` 或 `dist`。


采购内部库存、收货、出库及退货读取 API 见 [采购事实读取接口](docs/procurement-read-api.md)，本轮仅隔离验证，不部署。

采购与仓储联合开发数据由两个 App 各自的本地管理命令办理，入口与操作范围见 [产品档案基准的联调数据重建](../procurement-management/docs/procurement-warehouse-development-rebuild.md)。

无效设置清理保留通用基础资料、三项有效库龄阈值、出入库清单字段及权限维护；移除说明型规则和旧库存查询配置。旧链接、兼容边界、隔离验收及预览发布说明见 [设置清理验收](docs/settings-cleanup-20261114.md)。既有库龄规则文字解析问题及优先级记录在 [技术债务](TECHNICAL_DEBT.md)。

## 产品档案物料接入（2026-11-17，已正式发布）

物料与分类改为产品档案 BOM 物料的只读镜像；空单位允许查询，新增业务要求先在来源补齐单位。安全线、最低／最高库存及相关预警退役。公司默认仓库和条码打印继续使用仓储权限。

操作、接口与分阶段发布见 [物料主档接入说明](docs/product-material-authority-20261117.md)。旧物料导入文档仅作为历史记录，候选版本已删除离线主档写命令。正式主档已切换，物料共 31,716 条，31,712 条启用、4 条停用。[正式发布记录](docs/product-material-authority-release-20261117.md) 包含数据核对、必要兼容补丁及采购既有单位冲突清单。


2026-11-24：材料保障只读查询已正式发布，见[发布范围、验证及回退](../production-scheduling/docs/deployment-material-availability-20261124.md)。本轮仅更新材料查询所需前后端及对应 worker；独立任务单接收迁移和无关工作未包含。
