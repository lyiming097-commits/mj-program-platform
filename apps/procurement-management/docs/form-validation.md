# 采购 App 表单校验

本次只修改采购 App 的前端及测试，不变更采购业务 API、数据库、其他 App 或部署环境。必填与数值约束沿用现有业务规则；搜索筛选、可选字段、允许清空的设置和空授权配置不增加必填要求。

## 交互契约

- 初次打开保持中性。离开一个完整字段后检查该字段；提交检查该动作的全部适用字段。错误出现后随草稿变化检查，通过即清除。
- 必填星号、红框、具体原因与 `aria-invalid`、`aria-describedby` 同步。员工、物料、日期等平台选择器的内部输入及挂到 body 的菜单属于同一个字段。
- 缺填允许点击提交并指出错误。权限、处理状态、已登记、缺料、来源失效和不确定请求重试等业务限制继续生效。
- 第一个错误触发页签显露、折叠区展开、滚动与聚焦。采购设置验证完整草稿；合同正式动作继续使用完整合同校验；分组备料只检查本组适用字段。
- 动态行使用对象或业务 ID 作为校验身份，字段路径仍对应服务端的索引。删除、调序、重新过滤后错误不会串到另一行。
- 服务端 400/422 字段错误映射到字段；修改后清除，恢复原值也不会重新显示旧错误。网络、权限、409 和库存等业务限制保留整体提示。
- 合同自动保存、合同手动保存草稿不执行正式生成所需的整表校验，也不抢焦点。已提交但结果未知的操作仍使用原命令及原附件重试。

## 实现位置

| 职责 | 文件 |
| --- | --- |
| 纯值规则、草稿规则、交互状态、服务端错误规范化 | `frontend/src/domain/form-validation.js` |
| 动作规则及完整草稿规则 | `frontend/src/validation/` 中的 `procurement-rules.js`、`settings-rules.js`、`preparation-rules.js`、`workshop-rules.js`、`production-completion-rules.js`、`settlement-rules.js`、`table-settings-rules.js` |
| 需求、接单及合同接口字段与编辑字段的对应 | `frontend/src/validation/procurement-errors.js`、`frontend/src/data/server/contract-errors.js` |
| 表单边界、提交拦截、隐藏字段显露、首错定位 | `frontend/src/validation/form-controller.js` |
| 原生及平台控件适配、稳定行身份、提示和 ARIA | `frontend/src/validation/field-adapter.js` |
| 保存方法与 UI 共用入口 | `frontend/src/validation/validation-gate.js` |
| Vue 指令 | `frontend/src/validation/index.js` |
| 字段及浮层接入 | `FormField.vue`、`BusinessDialog.vue`、`common/ValidatedDetailDrawer.vue` |
| 错误态样式 | `frontend/src/styles/form-validation.css` |

组件用 `v-validation-field="{ key, value, identity, required }"` 提供草稿值；动态行必须传稳定的 `identity`。有隐藏字段或条件动作时，作用域用 `rules` 验证完整草稿，用 `only` 限定动作适用范围、`reveal` 显露首错字段。直接保存方法调用同一 `validationGate.validate()`，不能只依赖按钮或原生浏览器校验。

合同作用域设置 `focusServerErrors: false`，由正式动作在处理状态结束后定位字段；后台自动保存仅保留错误提示，不展开区块或移动焦点。附件错误按 File 对象身份记录，更换为同名、同大小的原件也会清除旧错误。人员、物料等选择器保持自己的无障碍名称；由校验器补充的名称随计时／计件等字段标题变化更新。既有字段错误没有 ID 时补上 ID，确保提示可以通过 `aria-describedby` 读取。桌面和手机复用同一路径的字段只聚焦当前可见版本。

## 编辑入口与动作清单

“桌/手机”表示复用现有入口；“桌；手机无入口”表示保留现有终端边界。表内列出每个提交动作和条件，不能把同一模块的一个表单视为其余表单的验收。测试文件均位于 `frontend/tests/`，公共交互场景另见下一节。

| 编辑入口 | 提交动作 | 条件及允许为空的情况 | 终端 | 业务回归入口 |
| --- | --- | --- | --- | --- |
| 新增、修改内部需求 | 保存需求／重新提交 | 需求名称、申请人、交期、产品行；修改时说明 | 桌/手机 | `server.integration.test.mjs`、`direct-purchase.integration.test.mjs` |
| 新增、修改采购需求 | 保存采购需求 | 表格、备注两种明细模式；手填辅料可无预估单价 | 桌/手机 | `direct-purchase.integration.test.mjs` |
| 备库需求 | 提交备库申请 | 明细及备库原因；原有重复确认保留 | 桌/手机 | `direct-purchase.integration.test.mjs` |
| 销售任务填写 | 确认生成销售任务 | 有效账套、人员、物料匹配及全部明细；桌面原件可选 | 桌 | `sales-task-editor.integration.test.mjs` |
| 销售任务上传 | 识别单据 | 仅检查该动作的文件，不提前标红校对表头 | 手机 | `sales-upload.browser.test.mjs` |
| 销售任务识别结果 | 校对后生成 | 同上；未匹配物料、人员不能创建 | 桌/手机 | `sales-task-editor.integration.test.mjs`、`sales-upload.browser.test.mjs` |
| 接单审批 | 审批通过 | 整单及产品采购分工；原有来源质量阻断保留 | 桌/手机 | `intake-entry.integration.test.mjs`、`server.integration.test.mjs` |
| 接单审批 | 退回修改 | 只检查退回原因，不要求补完通过所需信息 | 桌/手机 | `intake-entry.integration.test.mjs` |
| 任务接收 | 确认接收 | 本次接收产品集合；不扩大当前人员可接收范围 | 桌/手机 | `intake-entry.integration.test.mjs`、`direct-purchase.integration.test.mjs` |
| 退回来源申请 | 确认退回 | 修改原因；来源状态及权限继续限制 | 桌/手机 | `server.integration.test.mjs` |
| 产品字段、备注内联编辑 | 保存退出／保存备注 | 交期、品牌、定制、交付、备注依原字段规则；可清空字段仍可清空 | 桌/手机 | `task-detail-autosave.integration.test.mjs`、`product-details.browser.test.mjs` |
| BOM 拆料行编辑 | 生成分流单据 | 有效处理方式；错误先返回调整区，保留选择 | 桌/手机 | `server.integration.test.mjs`、`preparation-purchase-merge.integration.test.mjs` |
| 成品库存预留 | 保存执行登记 | 数量、日期、经办人；库存签名和仓库可用条件保留 | 桌/手机 | `stock-call-form.integration.test.mjs`、`stock-reservation.integration.test.mjs` |
| 库存调用历史 | 保存更正 | 历史登记版本及实际领用事实不变 | 桌/手机 | `stock-call-form.integration.test.mjs` |
| 取消剩余预留 | 确认取消 | 取消原因；不确定结果按原请求核对 | 桌/手机 | `stock-reservation.integration.test.mjs`、`reservation-retry.integration.test.mjs` |
| 已有成品入库登记 | 保存并下推仓库 | 日期、经办人、数量及目标仓库；零成本按原确认规则 | 桌；手机保留原登记 | `finished-inbound-dispatch.integration.test.mjs`、`stock-reservation.integration.test.mjs` |
| 成品入库历史 | 补推／重试下推 | 原登记与目标仓库，失败保留；不重复建单 | 桌 | `finished-inbound-dispatch.integration.test.mjs` |
| 成品采购登记 | 保存并制作采购单 | 当前行的采购、经办及到货字段；历史仅改执行信息 | 桌/手机 | `parts-purchase-form.integration.test.mjs` |
| 零部件逐项采购 | 制作采购单／保存库存计划 | 只验证选中及未锁定的适用物料；存在采购缺口或额外备库时检查供应商、到货日期，库存覆盖免填 | 桌/手机 | `parts-purchase-form.integration.test.mjs`、`parts-stock-plan.integration.test.mjs` |
| 零部件批量采购 | 批量保存／制单 | 待办理明细集合、各行库存与缺口；未选择时点击提示 | 桌 | `parts-purchase-selection.integration.test.mjs`、`parts-purchase-form.integration.test.mjs` |
| 供应商分组合单 | 保存本组／确认合单预览 | 只检查本组，其他组草稿及错误状态保持独立 | 桌 | `preparation-purchase-merge.integration.test.mjs` |
| 已到货物料 | 保存到料库存计划 | 使用实际需求及库存事实；备注可选；原合同不修改 | 桌 | `parts-stock-plan.integration.test.mjs` |
| 车间生产备料 | 单项／批量登记生产 | 自制、委外分支及选中行适用字段；已登记行排除 | 桌/手机 | `production-preparation.integration.test.mjs` |
| 委外供应商分组 | 保存本组委外合同 | 本组供应商、数量、单价、交期等；其他组不标红 | 桌 | `outsourcing-supplier-groups.integration.test.mjs` |
| 人工实际完工 | 确认完工并更新进度 | 至少一条累计数量、日期、确认人、说明及确认；未填的其他行不必填 | 桌；手机无入口 | `manual-production-completion.browser.test.mjs`、`form-validation.test.js` |
| 普通／委外采购合同草稿 | 自动保存／保存合同草稿 | 继续允许不完整草稿，不触发正式动作校验 | 桌/手机 | `contract-autosave.integration.test.mjs`、`contract-editor.integration.test.mjs` |
| 普通／委外采购合同 | 生成、预览、导出、提交审批 | 保留各动作原有完整性要求；不把草稿保存升级为正式校验 | 桌/手机 | `contract-validation.integration.test.mjs`、`contract-editor.integration.test.mjs` |
| 采购审批 | 通过／退回 | 退回要求原因；通过不要求退回原因 | 桌/手机 | `contract-validation.integration.test.mjs`、`server.integration.test.mjs` |
| 到货跟进 | 保存跟进 | 计划、延误、下一步等按原规则；不新增必填日期 | 桌/手机 | `purchase-execution-overlays.integration.test.mjs`、`server.integration.test.mjs` |
| 采购关联 | 保存关联 | 动态任务及数量分配，保持原目的及数量限制 | 桌/手机 | `purchase-execution-overlays.integration.test.mjs` |
| 退货申请 | 提交退货申请 | 有效数量、退货原因，保留可退数量限制 | 桌/手机 | `purchase-execution-overlays.integration.test.mjs` |
| 退货跟进 | 保存物流／处理中／关闭／撤销 | 每个动作自己的物流或处理原因，非适用字段不检查 | 桌/手机 | `purchase-execution-overlays.integration.test.mjs` |
| 采购下推仓库 | 确认下推 | 备注可选；审批、下单、发布及公司范围继续限制 | 桌/手机 | `preparation-warehouse-dispatch.integration.test.mjs` |
| 车间任务计划 | 保存日期／行内保存 | 允许空计划；填写时保留起止顺序校验 | 桌/手机 | `workshop.integration.test.mjs`、`process-scheduling.integration.test.mjs` |
| 生产任务单编制 | 保存任务单 | 表头、生产用途及稳定明细行，按原规则检查纳期数量 | 桌/手机既有入口 | `production-task-sheets.integration.test.mjs` |
| 生产任务单下达 | 单据保存后按组／整单一键下达 | 路线、实际工序、版本及领料归属；沿用后端校验 | 现有任务单入口 | `production-handling.integration.test.mjs`、`production-group-issue.integration.test.mjs`、`production-sheet-issue.browser.test.mjs` |
| 工艺转换 | 确认工艺转换 | 实际工序集合、每道工序；无适用工序不生成虚假默认值 | 桌/手机既有入口 | `process-scheduling.integration.test.mjs` |
| 补充领料归属 | 保存领料计划 | 当前候选材料及数量，保留仓储事实限制 | 桌/手机既有入口 | `production-feeding.integration.test.mjs` |
| 工序报工 | 保存生产登记 | 工序、完工量、人员及适用计薪方式；按分支显示工时费率 | 桌/手机 | `workshop.integration.test.mjs`、`process-scheduling.integration.test.mjs` |
| 工序交接 | 接收／返工 | 接收人、时间；返工才检查其适用信息 | 桌/手机 | `workshop.integration.test.mjs` |
| 生产仓储协同 | 下推／填写回执 | 原回执字段；真实库存及仓储事实不改为采购人工填报 | 桌/手机既有入口 | `workshop.integration.test.mjs` |
| 装配任务单 | 编制／编辑保存 | 表头、用途、装配组、人员及动态产品行 | 桌/手机 | `workshop.integration.test.mjs`、`assembly-task-sheet-layout.browser.test.mjs` |
| 装配任务单 | 确认下发 | 路线及领料归属；真实齐料、任务状态继续限制 | 桌/手机 | `assembly-preview-dispatch-layout.browser.test.mjs`、`workshop.integration.test.mjs` |
| 装配执行 | 保存执行登记／附件重试 | 本次交付、人员、日期；已下推仓库明细只读 | 桌/手机 | `assembly-paths.integration.test.mjs`、`workshop.integration.test.mjs` |
| 装配检验 | 保存检验登记 | 合格、不合格分支，适用说明及数量 | 桌/手机 | `workshop.integration.test.mjs` |
| 装配计薪 | 保存工资 | 保留计时／计件各自工时、费率和数量约束 | 桌/手机 | `workshop.integration.test.mjs` |
| 检验、入库、出库节点 | 查看事实／相关填写 | 仓储事实保持只读；采购可编辑的节点备注、附件独立校验 | 桌/手机 | `all-node-chat.integration.test.mjs`、`assembly-paths.integration.test.mjs` |
| 付款申请 | 货款／辅费／联合／独立申请 | 各场景对应分配、收款及银行信息；后补发票才检查责任人及期限 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 独立款项 | 保存草稿／提交待办／退回重提 | 每个动作保留原完整性要求，不把正式提交要求加给草稿 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 实际付款 | 登记付款／更正 | 本次金额、日期、方式、凭据及更正原因 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 进项发票 | 登记／编辑／匹配分配 | 税额、原件、动态关联金额及原有全额匹配要求 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 发票原件 | 补充／仅重试附件 | 文件选择单独校验；已锁定票面不要求重填 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 发票核验 | 核验通过／退回 | 退回才检查其原因；票面锁定及权限保留 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 辅助费用 | 登记／编辑／分摊 | 收款、金额、分摊明细和后补发票条件，分批规则保留 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 折让及退款 | 登记调整／补红字凭据／实际退款 | 各动作自己的金额、日期、凭据及原因 | 桌/手机 | `settlement-workspace.integration.test.mjs` |
| 任务结算归档 | 保存结论／归档 | 保留原清单、归档状态及结论要求；附件失败可重试 | 桌/手机 | `task-flow-timing.integration.test.mjs`、`settlement-workspace.integration.test.mjs` |
| 供应商结算规则 | 保存默认／保存约定 | 无约定允许清空；月结天数等按结算类型适用 | 桌/手机既有入口 | `supplier-overview.integration.test.mjs`、`settlement-workspace.integration.test.mjs` |
| 供应商合作约定 | 保存／关闭约定 | 约定内容；关闭通过带字段提示的原因弹窗，保留离开保护 | 桌/手机既有入口 | `supplier-overview.integration.test.mjs` |
| 供货关系 | 新增／编辑保存 | 物料、供货类型、价格等按原规则；停用后不强制首选 | 桌；手机保留原入口 | `supplier-supplies.integration.test.mjs` |
| 供应商历史导入 | 预检／确认／重试 | 文件、导入模式及预检状态；有结构错误时继续阻断确认 | 桌；手机保留原入口 | `supplier-overview.integration.test.mjs` |
| 催办 | 发出催办 | 节点、接收人、正文或附件至少一种 | 桌/手机 | `reminders.integration.test.mjs` |
| 催办办结 | 确认办结 | 处理说明、附件沿原规则 | 桌/手机 | `reminders.integration.test.mjs` |
| 节点聊天／节点办理记录 | 发送／保存／附件重试 | 正文、结果、附件满足原组合规则；只重试已保存记录的附件 | 桌/手机 | `all-node-chat.integration.test.mjs` |
| 库存参数 | 保存参数 | 目标库存、周期、日均耗用；0 有效，安全库存只读 | 桌/手机 | `server.integration.test.mjs` |
| 备库撤销 | 确认撤销 | 原撤销原因要求 | 桌/手机 | `server.integration.test.mjs` |
| 采购设置全部分类 | 工具栏保存 | 完整草稿包含隐藏分类；空分工数组和可选项可清空 | 桌/手机 | `settings-scopes.integration.test.mjs`、`form-validation.test.js` |
| 工艺与工时 | 保存公共路线 | 工序集合、适用工艺及标准工时；无工时不新增业务必填 | 桌/手机既有入口 | `process-scheduling.integration.test.mjs` |
| 车间基础配置 | 保存设置 | 原人员、工时、比例数值范围 | 桌/手机 | `process-scheduling.integration.test.mjs` |
| 账套维护 | 新增／编辑保存 | 账套编码、权威公司目录；历史主体展示不阻断其他字段 | 桌；手机保留既有入口 | `settings-scopes.integration.test.mjs` |
| 应用及业务岗位权限 | 保存授权 | 不新增必填员工、部门；空授权配置仍合法 | 桌/手机 | `server.integration.test.mjs` |
| 表格视图配置 | 保存字段／保存整个视图 | 名称、宽度、条件等各自原约束；单字段保存不标红其他配置 | 桌/手机既有入口 | `form-validation.browser.test.mjs` |

无可编辑字段的确认操作（例如已存在装配单直接下推仓库、只读来源预览）不增加虚构的必填项。搜索、筛选、分页和视图切换不属于业务提交动作。

BOM 清单管理本身仍是只读档案入口；本次覆盖已有的 BOM 拆料调整及分流表单，不增加档案编辑功能。

## 公共交互验证

`form-validation.browser.test.mjs` 在 1440×900、1024×900、390×844 检查初始中性、失焦、空表提交、修正清除、原生输入、平台人员选择、日期、动态工序、工具栏保存和草稿旁路；另检查隐藏页签显露并聚焦、稳定行调序删除、索引式服务端错误、条件字段、分组提交、附件及空集合、挂到 body 的菜单焦点。

`form-validation.test.js` 检查状态机、0 与可选字段、完整设置草稿、退回动作适用范围、服务端字段路径与业务错误区分，以及人工累计完工数量边界。各业务回归继续检查真实 API、失败保留、防重复、未保存保护及原有手机入口。

验收使用独立临时数据库、上传目录和浏览器上下文，测试结束由环境助手清理，不向开发库灌入验收数据。

## 验证记录（2026-11-13）

| 检查 | 本次结果与范围 |
| --- | --- |
| `npm test` | 343 项通过，包含表单状态、条件规则、设置完整草稿、附件身份、服务端路径、动态行及分组库存抵扣规则 |
| `node --test tests/form-validation.browser.test.mjs` | 15 项通过；检查 1440×900、1024×900、390×844，以及跨页签、折叠区、复合控件焦点、附件替换、原有提示 ARIA、响应式首错定位 |
| 合同相关专项 | 自动保存 4 项、编辑 4 项、字段校验 4 项通过；手机生成缺填提示、后台错误不抢焦点、正式动作显露错误、未完成草稿继续可保存 |
| 需求及销售任务 | 内部需求 3 项、销售任务编辑 7 项通过；补测空表、物料行缺填、需求接口行字段错误映射与修改清除，保留手机原入口 |
| 接单与接收 | 4 项入口回归通过，保留来源质量阻断、岗位范围及手机审批入口 |
| 备料及供应商分组 | 零部件制单、库存使用、委外分组专项通过；折叠后的负数备库行提交会自动展开聚焦，独立采购合同编辑仍保留不完整草稿；备料制单按现有后端规则检查实际缺口的供应商及到货日期 |
| 库存与成品入库 | 库存调用字段语义、附件失败重试、未保存保护、取消预留和成品入库真实下推专项通过 |
| 生产及装配 | 排单与工艺设置、领料归属、任务单编制、人工完工、装配路径及分组下达专项通过；补测空装配明细、制单日期、空报工人员和时间及计价方式切换 |
| 结算 | 台账 14 项通过；另补测搜索隐藏的发票分摊金额，错误时恢复明细、聚焦且不提前创建发票；节点内辅费、发票、付款、扣减、退款、归档回归通过 |
| 供应商往来 | 概览及历史导入、供货关系专项通过（历史验收；上传功能已退役）；默认规则可清空、合作约定条件和关闭原因覆盖桌面及手机 |
| 催办与节点记录 | 催办 4 项、节点聊天 8 项通过；11 个节点分别检查空内容提交，再填写发送；422 字段错误可修改，网络重试、附件及离开保护保留 |
| 设置与授权 | 公共设置、账套目录及版本冲突 5 项通过；岗位权限保留其他授权及冲突草稿回归通过；空授权配置继续合法 |
| `npm run build` | 通过；保留现有超过 500 kB 的分块提醒 |
| `git diff --check -- apps/procurement-management` | 通过 |

复现时在 `frontend/` 执行相应测试文件；真实 API 测试的 `PROCUREMENT_TEST_PYTHON` 指向安装了采购后端依赖的 Python。涉及仓储隔离夹具时，`WAREHOUSE_TEST_PYTHON` 同样指向安装对应依赖的 Python。测试文件名和动作对应关系见上方清单。三种尺寸的公共错误态截图保存在 `docs/evidence/form-validation/invalid-1440.png`、`invalid-1024.png`、`invalid-390.png`。

### 上一轮未通过项的复核

上一轮完成了校验实现和专项检查，但未逐个关闭广范围回归中的失败项。失败包含实际前端缺陷、旧断言与现有交互不一致、隔离数据未满足当前业务前置条件，不能统一归类为旧测试问题。

- **生产计划重开**：实时用料总量包含已经登记的备库量，前端又把它当作订单需求并另加备库，造成数量重复计算和“已修改”误判。前端按订单需求与备库分别展示；下级仍继承父项全部用料，保留委外整件库存抵扣及六位小数向上取整。保存重开、修改后恢复、跨 BOM 轮次及重复登记阻断均已通过。
- **历史需求编辑**：服务端读取时补齐的默认办理类型不等于用户选择了新的录入方式。提交历史文字明细时不再把这些默认值当作要求新增档案的显式声明；原有明细、联系方式、定制字段及修改说明回归通过。
- **零部件缺口校验**：后端对实际采购缺口已有供应商和到货日期要求，前端此前仅对委外行补齐了相应规则。普通零部件采购现在同步显示字段错误并在缺填时阻止请求；库存覆盖不要求商务字段，额外备库产生缺口时参与检查。分组提交只按本组分摊库存，不占用其他组未提交的选择；独立合同草稿的完整性要求不变。
- **刷新失败与窄屏分类**：刷新失败保留整体错误并捕获异常，避免进入浏览器未处理异常；窄屏隐藏接单审批分类时回到有效的全部分类。真实后端回归通过。
- **销售上传旧断言**：改为点击生成后检查字段错误且不发送创建请求，保留人员与物料校对、更改匹配和原件查看。旧十节点说明区断言已移出上传用例；现行十一节点布局由独立真实接口用例验证。
- **预留重试旧断言**：保存成功后继续在工作区办理，测试等待已保存状态并通过取消关闭；保留原请求核对、新请求标识及防重复断言。5 项通过。
- **夹具与数据契约**：测试补充实时库存签名和隔离仓储服务，成品入库填写成本并走真实下推，成品及零部件采购填写原有必填到货日期；停止调用已经移除的设备预约接口。数量按六位小数值比较，不能因补零差异判定业务数值被修改。流程节点定位同时覆盖百分比及“无需装配”状态；十一节点布局已通过。现有业务校验和接口保持原有要求。

| 复核套件 | 结果 |
| --- | --- |
| `sales-upload.browser.test.mjs` | 2 项通过（含字段校对子用例） |
| `production-preparation.integration.test.mjs` | 6 项通过，含独立重跑跨 BOM 轮次用例 |
| `reservation-retry.integration.test.mjs` | 5 项通过 |
| `server.integration.test.mjs` | 9 项通过 |
| `task-detail-autosave.integration.test.mjs` | 7 项分项通过；其中十一节点布局及连续备料办理分别重跑，缺填时检查字段错误且不发送请求 |
| `parts-purchase-form.integration.test.mjs` | 2 项通过，保留桌面／手机布局、失败草稿、附件及历史编辑 |
| `preparation-purchase-merge.integration.test.mjs` 分组提交用例 | 1 项通过；只提交本组、其他组缺填不标红，保留其他组草稿及多单到货汇总 |

本轮跟踪的上述失败项已逐项关闭；任务详情和跨 BOM 轮次采用失败用例独立重跑，避免重复执行已经通过的场景。未全量重跑整个仓库的全部历史套件，不将本次专项通过等同于全仓库全部测试通过。完整编辑入口清单及对应回归文件见上表。
