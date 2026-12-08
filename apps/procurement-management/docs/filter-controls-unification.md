# 采购 App 全端筛选控件统一

2026-11-15，已核对正式上线，并随采购完整前端版本重新构建及回归验证，见 [发布记录](deployment-all-pending-20261115.md)。

[打开采购统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。沿用平台登录、生产 API、业务权限和审计；以下自动化验证使用隔离接口夹具或临时测试数据库，不写生产业务数据。

## 修复原因与实现

“仓储公司”原来同时受旧选择器宽度类、页面通用 input 样式及选择器内部样式影响，出现标签换行、输入未铺满和双重边框。搜索选择分支固定使用 compact，也让工具栏尺寸与其他控件不一致。

公有 `packages/platform-ui/src/PlatformPickerFrame.vue` 统一负责外框、背景、焦点、选中、禁用和错误状态。内部输入为无边框的透明内容，完整填满外框；高度和最小高度使用同一变量，外框禁止纵向收缩。下拉菜单仍由原选择组件管理并 Teleport，不增加业务状态层。

| 公有属性或插槽 | 作用 |
| --- | --- |
| `as` | 根节点类型，默认 `div`；按钮支持原生 `disabled` |
| `size` | `control` 默认 36px、`filter` 32px、`compact` 30px |
| `selected / invalid / disabled` | 外框状态，不管理选择值 |
| 默认插槽、`suffix` | 输入或内容，以及尾部操作 |
| 原生属性和事件 | 透传根节点，包括 ARIA、键盘和鼠标事件 |

共享 `PlatformTableFilterMenu`、增强搜索选择及日期触发器复用公有外框，保留原事件、值格式和公开方法。单选、多选、远程搜索、候选缓存、分页、重试和清空仍使用原选择逻辑。

App 统一从 `ProcurementFilterControl` 进入：纯搜索、年月和数值输入复用外框，选择使用共享选择器，日期使用共享日期组件，复杂数值／日期范围和交期触发器复用外框。动态属性在每次渲染时读取，避免缓存 `useAttrs()` 后漏掉 `required`、`name` 等更新；页面 class/style 留在适配器布局节点。

共享选择／日期菜单及范围／交期弹层按 `visualViewport` 的实际可见范围定位，并监听其 resize 和 scroll，适应手机键盘挤占、页面缩放和滚动。范围弹层继续保留原校验、应用、取消及清空规则。

桌面工具栏 32px，密集表头 30px。手机仅在 `.pm-filter-scope` 与 Teleport 的 `.pm-filter-menu` 内覆盖尺寸变量至 44px；业务录入表单不受筛选尺寸变量影响。仓储公司桌面外框宽 230px，标签与选择框同行；手机按剩余空间排列，空间不足时整项换行。长选值省略，候选文字允许换行。

移除页面对共享输入的边框、背景和最小高度覆盖、重复箭头及过期选择器类。页面只控制筛选项的宽度、间距和排列。复合字段由外部校验指令统一注册，避免内部重复注册清掉错误；规则编辑器为必填字段提供独立标签，避免星号挤占手机宽度；账套和分页去掉重复的禁用说明包装。

## 入口覆盖清单

范围是当前 Vue 路由中已有的筛选入口，包含桌面和手机。没有增加新业务入口。

| 区域 | 已统一入口 | 对应实现 |
| --- | --- | --- |
| 流程节点、进度视图 | 工具栏、列查询、单多选、数值及日期范围、交期 | `WorkflowWorkspace`、`ProgressWorkspace`、`ProgressColumnMenu`、`DataTable`、`ProcurementTableFilter` |
| 表格设置弹窗 | 规则、分组、排序、字段查询 | `TableSettingsDialog` |
| 库存与备库 | 仓储公司、搜索、表头筛选、类别、来源 | `StockWorkspace`、`StockCompanyFilter` |
| 到货、采购计划及资料查询 | 已有工具栏和表头筛选 | `PlanWorkspace`、`SourceWorkspaces`；保留现存 `BomWorkspace` 的复用能力 |
| 采购结算 | 桌面订单、进项发票、辅费查询；手机既有筛选 | `SettlementDesktopWorkspace`、`SettlementMobileWorkspace` |
| 结算关联查询 | 付款申请、发票及辅费里的订单／发票检索 | `TaskFlowPaymentApplication`、`TaskFlowInvoiceEditor`、`TaskFlowExpenseEditor`、`SettlementExpenseInvoices` |
| 供应商往来 | 目录搜索、合作状态、结算方式，各页签表头和日期查询 | `SupplierRelationsWorkspace`、`SupplierDirectoryFilters` |
| 供货关系弹窗 | 关联物料检索 | `SupplierSupplyEditor` |
| 车间排单 | 任务搜索，交接完毕的年、月、周、日、人员查询 | `WorkshopSchedulingWorkspace` |
| 催办 | 搜索、范围内已有选择和状态查询 | `TaskSystemWorkspace` |
| 账套与公共设置 | 账套查询、设置内容查询、工艺物料目录查询 | `LedgerMaintenanceWorkspace`、`ProcurementSettingsWorkspace`、`ProcessMaterialDirectory` |
| 应用权限 | 既有来源选择与查询 | `AdminPermissionSettings` 使用平台共享选择组件 |
| 公共操作区 | 账套切换、分页尺寸 | `ProcurementLedgerSwitcher`、`WorkbenchPagination` |

静态复核活跃 Vue 模板里的原生搜索、旧选择器及查询模型，未发现仍需迁移的筛选入口。状态页签、统计快捷按钮、勾选项和业务录入表单保持原有职责。`modules/migrated` 的历史 DOM 原型没有活跃路由调用，本次不将其重新接入。手机车间仍为原参考页，没有新增桌面筛选或承诺手机办理能力。

## 验证与截图

尺寸为 1440×900、1024×768、390×844。新增真实库存页和实际结算／供应商／车间路由的尺寸断言，以及挂载业务样式的公共控件夹具，验证外框高度与最小高度相等、内层边框为 0、内层无焦点阴影、输入填满、最多一个箭头及页面无横向溢出。

交互覆盖搜索清空及焦点归还、单选键盘操作、多选、禁用、远程加载失败重试和空结果、长选值、数值六位小数、范围倒置校验、应用／取消／清空、日期和交期模式、嵌套 Escape、动态属性及键盘事件透传。手机使用缩小视口模拟键盘挤占，并通过 Chromium 页面缩放验证 `visualViewport` 内菜单定位；未在实体 iOS／Android 键盘上验证。

最终测试结果及对应日志如下。迭代日志包含修复前失败，不能作为最终通过结论；`regression-business-final.log` 中范围套件曾遇到并行后端模型／迁移更新期间的测试库启动失败，之后单独复测以 `regression-ranges-final.log` 为准。

| 验证 | 结果 | 证据 |
| --- | --- | --- |
| App 单元测试 | 349/349 通过 | `evidence/filter-controls/regression-unit.log` |
| 实际库存页及公有筛选布局 | 2/2 通过 | `evidence/filter-controls/regression-layout-final.log` |
| 共享新选择器及公有外框 | 2/2 通过 | `evidence/filter-controls/regression-pickers.log` |
| 共享旧选择器与相关浮层 | 28/28 通过 | `evidence/filter-controls/regression-shared.log` |
| 表单校验及库存公司回归 | 21/21 通过 | `evidence/filter-controls/regression-validation-stock.log` |
| 分页、筛选重置及失败恢复 | 5/5 通过 | `evidence/filter-controls/regression-pagination.log` |
| 范围偏好、结算／供应商／车间实际页面及供应商路由 | 3/3 通过 | `evidence/filter-controls/regression-ranges-final.log` |
| 催办、人员搜索、筛选计数、导出和手机布局 | 4/4 通过 | `evidence/filter-controls/regression-business-final.log` 第 4–7 项 |
| 供应商目录、筛选保留、供货关系、失败重试和手机入口 | 6/6 通过 | `evidence/filter-controls/regression-suppliers-final.log` |
| 车间订单树、排单、交接导出、装配、手机及工序轴路由 | 7 项覆盖通过：完整运行 6 项通过，工序轴 1 项定向复测通过 | `evidence/filter-controls/regression-workshop-final.log`、`regression-workshop-axis-final.log`；工序轴刷新前增加 URL 已同步的等待后通过 |
| 设置相关定向回归 | 5/5 通过，12 项未匹配跳过 | `evidence/filter-controls/regression-settings-final.log` |
| 账套来源 | 9/9 通过 | `evidence/filter-controls/regression-forms-settings.log` 第 16–24 项 |
| 销售任务单 | 8/8 通过 | 同日志第 25–32 项；空表提交、长错误换行、手填、识别回填、人员／物料匹配、失败草稿、离开保护及手机上传 |
| 前端构建 | 通过 | `evidence/filter-controls/build-final.log`；保留现有大 chunk 提示 |

代表截图：

- 库存：[桌面 1440](evidence/filter-controls/inventory-1440.png)、[桌面 1024](evidence/filter-controls/inventory-1024.png)、[手机](evidence/filter-controls/inventory-390.png)。
- 结算：[进项发票桌面](evidence/filter-controls/settlement-invoice-1440.png)、[手机原工作区](evidence/filter-controls/settlement-payment-390.png)。
- 供应商：[桌面 1024](evidence/filter-controls/supplier-orders-1024.png)、[手机](evidence/filter-controls/supplier-orders-390.png)。
- 车间：[桌面](evidence/filter-controls/workshop-1024.png)、[手机原参考页](evidence/filter-controls/workshop-390.png)。
- 数值范围错误：[桌面](evidence/filter-controls/range-error-1440.png)、[手机](evidence/filter-controls/range-error-390.png)。
- 公有控件：[桌面](evidence/filter-controls/controls-1440.png)、[手机](evidence/filter-controls/controls-390.png)。

## 交付边界

本次未改后端接口、筛选值格式、URL 参数、分页重置和权限规则；保留工作树其他修改。已核对正式上线，并完成当前完整采购版本的候选与公网验证，见 [发布记录](deployment-all-pending-20261115.md)。

本次没有采用临时控件或绕过校验的妥协方案，没有新增实现技术债务。既有原型及权限测试与当前应用的偏差单独记录到 `TECHNICAL_DEBT.md`，不为旧断言改变业务授权或手机入口。

验证限制：完整旧设置套件仍有 6 项岗位断言按旧的 7 岗位设计，而当前应用为 3 岗位；结算完整集成中 1 项沿用旧的默认工作区假设；历史原型的 `range-filters.browser`、`task-toolbar` 不再能按旧方式挂载。与本次改动直接相关的实际页面、共享控件和定向设置验证独立执行，不宣称所有历史完整套件全部通过。后续建议 P2 更新这些测试夹具与当前路由和岗位定义，见 PM-TEST-003。
