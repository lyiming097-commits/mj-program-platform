# 采购结算 V3：128 项验收矩阵

2026-11-25 界面复核补充：此前能力验收不能代表界面已与原型逐项对齐。本轮重新对照最终浏览器渲染，补齐主/次导航、指标、列表列序/样式及制单/登记弹窗，实测、保留的正式业务约束及预览/发布状态见[原型界面对齐记录](settlement-prototype-ui-20261125.md)。

正式状态更新：已于 **2026-11-25 09:02:14（北京时间）** 纳入 `all-pending-20261125-003915` 配套正式发布；本页以下开发阶段的“待发布／旧后端”说明保留为当时记录。当前镜像、迁移、健康、回退过程及验收边界以[本次正式发布记录](deployment-all-pending-20261125-003915.md)为准。

以 [原差异报告](settlement-prototype-v3-comparison-20261124.md) 编号逐项对应。状态表示当前开发版本的实现核对与隔离验证，**不表示已经生产发布或用户预览确认**。

“按本次确认调整”仅用于用户计划明确口径；“保留当前能力”保留正式服务端保障；“原型演示不引入”不复制示例和外部系统模拟。其他项目按实现源码核对，测试覆盖完整链路，并非声称每一字段均有独立浏览器测试。验证总数、命令、环境与边界见 [交付记录](settlement-v3-implementation-20261124.md)。

| 编号 | 比较项 | 处理状态 | 最终行为／口径 | 证据 |
| --- | --- | --- | --- | --- |
| A01 | 页头结构 | 已补齐 | 页签直接放在工作区顶部，移除重复标题。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A02 | 主页签名称和顺序 | 已补齐 | 顺序统一为申请付款、辅费登记、发票管理。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A03 | 付款子视图 | 已补齐 | 待申请、申请记录、草稿和员工垫付分别办理。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A04 | 付款默认落点 | 已补齐 | 默认待申请，URL 可恢复其他落点。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A05 | 付款指标 | 已补齐 | 全结果业务余额、报销、审核处理中及退回指标。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A06 | 待办来源范围 | 已补齐 | 采购、委外和辅费通过本地 SQL 联合分页。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A07 | 付款来源列表字段 | 已补齐 | 独立编号、来源、收款对象、经办人、业务余额及资料状态。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A08 | 申请记录列表字段 | 已补齐 | 摘要、项目、用途、来源、预计日期、金额及发票状态独立列。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A09 | 付款列表筛选 | 已补齐 | 当前月默认，月份、队列、搜索与表头筛选写入 URL。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A10 | 多选和批量工具栏 | 已补齐 | 共享多选及已选余额工具栏；批量提交后端原子归组。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A11 | 分页 | 已补齐 | 页面只读当前页，默认20，可选50/100。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A12 | 表头筛选、固定列 | 已补齐 | 共享表头文本/数值/日期筛选、固定首列和操作列。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A13 | 详情与编辑外观 | 按本次确认调整 | 付款用居中票面，记录详情和资料编辑用共享抽屉。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A14 | URL及刷新恢复 | 已补齐 | 账套、页签、筛选、页码、详情及前进后退恢复。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| A15 | 刷新和失败状态 | 已补齐 | 各工作区独立缓存，失败保留列表和指标，序号及身份隔离旧响应。 | [工作区](../frontend/src/workspaces/SettlementV3Workspace.vue) · [状态](../frontend/src/composables/useSettlementV3.js) · [浏览器验收](../frontend/tests/settlement-v3.integration.test.mjs) |
| B01 | 单据定位 | 已补齐 | 付款单/预付单分别成票，可独立打印。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B02 | 编号 | 已补齐 | 付款单 MJ-FKD、预付单 MJ-YFD 独立编号，保留主键及历史编号。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B03 | 单据日期 | 已补齐 | 单据日期与申请日、期望付款日分别保存。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B04 | 汇率类型 | 按本次确认调整 | 维护汇率类型；实际结算限定人民币、汇率1。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B05 | 原币与本位币展示 | 按本次确认调整 | 原币和本位币金额、折扣双栏显示，CNY 下相等。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B06 | 核算项目类别 | 已补齐 | 根据真实来源显示供货商、委外商、辅费或员工报销。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B07 | 现金类科目 | 按本次确认调整 | 往来科目预置，付款银行和现金科目管理员维护，实际付款必选。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B08 | 核算单位选择 | 按本次确认调整 | 核算单位承接正式收款主体；总账套新单明确选公司账套，不导入演示单位。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B09 | 银行账号带入来源 | 已补齐 | 来源详情及提交校验优先合同冻结账户，缺失回退供应商资料。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B10 | 所属项目 | 已补齐 | 项目单独保存，列表、票面及交接包一致。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B11 | 项目用途 | 已补齐 | 用途/摘要与项目用途备注分别维护，保留来源。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B12 | 产品级付款明细 | 已补齐 | 按真实任务产品及采购分配关联，不允许任意改产品身份。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B13 | 明细结算数量 | 已补齐 | 产品结算数量受正式来源数量与金额上限共同约束。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B14 | 产品编码和名称 | 已补齐 | 产品代码和名称来自正式来源，只读显示。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B15 | 行级申请号、合同号、订单号 | 已补齐 | 付款申请号、独立合同号和任务订单号逐行保存/显示。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B16 | 往来科目 | 已补齐 | 往来科目1123/2202/2241；停用、跨账套及不存在科目拒绝。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B17 | 产品行折扣 | 已补齐 | 折扣独立留档及双栏展示；正式应付扣减继续走财务应付调整，不由票面字段自动记账。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B18 | 明细校验 | 已补齐 | 同产品重复、账套、来源、数量、科目及行合计独立校验。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B19 | 付款草稿 | 已补齐 | 所有场景有服务端草稿，草稿不占额；提交草稿原子标记已提交。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B20 | 提交步骤 | 已补齐 | 先预览真实分组，再原子提交指定主管；失败保留输入。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| B21 | 默认场景和日期 | 已补齐 | 有明确预付政策时建议预付，日期取已维护约定，不从合同文字静默生效。 | [付款票面](../frontend/src/components/settlement/v3/PaymentTicketDialog.vue) · [付款服务](../backend/procurement_management_api/settlement/v3_payments.py) · [付款测试][v3tests] |
| C01 | 主管审核阶段 | 按本次确认调整 | 所有申请统一进入指定主管，不允许申请人自审。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C02 | 付款审批入口 | 已补齐 | 付款审批快捷入口进入待我审核队列，详情办理。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C03 | 审批进度 | 已补齐 | 申请、主管、财务受理和付款结果四阶段及历史。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C04 | 岗位划分 | 已补齐 | 独立财务岗位；采购、主管、财务、普通管理员不混同。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C05 | 实际付款、调整、退款权限 | 已补齐 | 核验、受理、实付、更正、调整和退款要求财务权限。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C06 | 撤回和重提人员范围 | 已补齐 | 撤回只限本人且未支付；退回重提新申请并关联原记录。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C07 | 总账套写入 | 保留当前能力 | 保留全部账套办理，写入具体UUID且操作后保持查看范围。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C08 | 催办 | 已补齐 | 催办记录对象、内容、人员和历史，不自动发消息。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C09 | 财务反馈来源 | 已补齐 | 实际付款/更正必填财务反馈来源并持久化。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C10 | 无票申请的提交材料 | 按本次确认调整 | 采用正式来源合同/收货事实及发票证据保护，先付后票明确批准；不复制演示材料绕过。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C11 | 单笔简化申请补票信息 | 按本次确认调整 | 先付后票原因、责任人和补票日必填，不补虚构默认值。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C12 | 辅费先付后票批准时点 | 已补齐 | 辅费申请可先进入主管审核，财务另行确认先付后票。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C13 | 关联发票与财务核验顺序 | 已补齐 | 完整原件未核验票可提交；实付必须核验通过。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C14 | 分批补发票 | 已补齐 | 不足额补票分批保存，剩余缺口继续显示，不伪装齐全。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C15 | 受理和付款再校验 | 保留当前能力 | 受理、实付及更正重新核对额度、来源版本及证据。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| C16 | 权限真实性 | 保留当前能力 | 复用正式鉴权、系统白名单和有效代理用户，不导入演示角色。 | [岗位](../backend/procurement_management_api/access/queries.py) · [状态机](../backend/procurement_management_api/settlement/v3_payments.py) · [权限/核验测试][v3tests] |
| D01 | 待申请/可申请含义 | 已补齐 | 分别维护业务余额、场景可申请额、占用、实付和退款待到账。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D02 | 预付比例来源 | 按本次确认调整 | 合同文字仅解析建议，管理员/采购确认的结构化政策才生效。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D03 | 未配置预付比例 | 按本次确认调整 | 预付必须有明确比例或额度，不自动放开剩余合同额。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D04 | 场景与额度判断 | 已补齐 | 场景结合已确认预付、合格接收、到期及质保金限制。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D05 | 结算日期推算 | 已补齐 | 支持发生日/月底加天数、次月指定日及手工日期规则。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D06 | 员工垫付事实 | 已补齐 | 独立员工垫付事实、来源、日期、员工和原凭据。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D07 | 垫付对外余额 | 已补齐 | 员工已垫付金额只冲减供应商/服务商可付余额一次。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D08 | 员工报销 | 已补齐 | 员工报销占用及支付只结员工余额，避免供应商重复已付。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D09 | 未报销与结清 | 已补齐 | 结清检查包含未报销垫付及应完成产品成本分摊。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D10 | 多采购来源一张付款单 | 已补齐 | 多采购来源同账套、收款主体/账户、币种、类型及条件归并。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D11 | 货款和附加辅费联合办理 | 已补齐 | 符合正式结算条件的货款及辅费可联合分组办理。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D12 | PaymentBatch语义 | 已补齐 | 批次输出真实归组后单据和明细，单据创建全事务。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D13 | 辅费月结合单 | 已补齐 | 同收款及结算期间辅费合单，条件不同明确分组。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D14 | 分次付款的来源分配 | 已补齐 | 各行剩余额度比例分配，最大余数补分币并稳定排序。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| D15 | 合格金额数据来源 | 保留当前能力 | 沿用正式仓储回执和本地采购事实，不读取原型示例库存。 | [分组](../backend/procurement_management_api/settlement/v3_groups.py) · [余额](../backend/procurement_management_api/settlement/payment_balances.py) · [资金回归][v3tests] |
| E01 | 辅费指标 | 已补齐 | 全结果费用总额、已付/垫付、待付款及待产品分摊。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E02 | 登记流程 | 按本次确认调整 | 登记资料与业务受益、独立产品成本办理分开；共享抽屉。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E03 | 负责人 | 已补齐 | 独立费用负责人必填，按正式岗位目录校验。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E04 | 服务商和收款人 | 保留当前能力 | 保留服务商/开票方与实际收款人分离。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E05 | 资金处理方式 | 已补齐 | 公司支付或员工垫付属性，垫付事实另凭真实凭据登记。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E06 | 费用发生日期语义 | 已补齐 | 发生日期独立保存，不能晚于当天。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E07 | 计划结算日期及周期 | 已补齐 | 现结、月结及约定日，保存计划付款日期和结算规则。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E08 | 批次和期间 | 已补齐 | 批次和结算期间独立维护，参与正式分组。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E09 | 费用发票状态维护 | 按本次确认调整 | 发票状态由完整原件及关联事实计算，不开放人工无需发票绕过。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E10 | 是否计入产品成本 | 已补齐 | 不计成本无需产品分摊；付款资格与成本分摊分离。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E11 | 保存最低关联要求 | 按本次确认调整 | 允许先登记待关联并申请余额；计入成本确认前需真实产品。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E12 | 业务受益关系与成本关系 | 已补齐 | 产品受益关联与不可变成本版本分别保存。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E13 | 分摊目标粒度 | 已补齐 | 目标是稳定任务产品，服务端校验账套及可见范围。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E14 | 分摊入口 | 已补齐 | 独立产品辅费分摊抽屉，试算后确认。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E15 | 分摊方式 | 已补齐 | 金额、数量、重量、体积、价格、手动及平均七种。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E16 | 推荐与默认设置 | 已补齐 | 按费用类别推荐，管理员可维护版本化默认规则。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E17 | 基数维护与去重 | 已补齐 | 真实产品数量/单位，产品去重；缺基数或单位冲突阻断。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E18 | 尾差算法 | 已补齐 | 统一最大余数分币，守住总金额及稳定顺序。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E19 | 分摊版本与修改保护 | 已补齐 | 分摊版本保留前后值、依据及原因；付款后可调整成本不改资金事实。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| E20 | 附件及保存后去向 | 已补齐 | 支持费用附件，首次登记后进入付款待申请；失败仅重试附件。 | [成本](../backend/procurement_management_api/settlement/v3_expenses.py) · [分摊抽屉](../frontend/src/components/settlement/v3/CostDrawer.vue) · [分摊测试][v3tests] |
| F01 | 发票子页 | 已补齐 | 发票台账与待补发票两个子视图。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F02 | 缺票对象 | 已补齐 | 合同采购、委外与费用缺原件完整金额及负责人台账。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F03 | 缺票多选上传 | 已补齐 | 同账套同开票方多选后上传并关联，前后端核对。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F04 | 同开票方合并行 | 已补齐 | 当前页按开票方稳定排序并合并单元格。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F05 | 受票方 | 已补齐 | 购买方名称及税号独立维护和显示。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F06 | 发票税号和代码入口 | 已补齐 | 销售方税号、发票代码等票面录入完整。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F07 | 其他票面信息 | 已补齐 | 金额大写、开票人、币种及票面状态持久化。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F08 | 业务类别 | 已补齐 | 采购、委外、辅费、其他进项与发票种类区分。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F09 | 原件必需时点 | 按本次确认调整 | 可先手工登记，缺原件不能核验或作为有效付款证据。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F10 | 原件格式与选择方式 | 按本次确认调整 | PDF/图片/XML；容量沿用实际附件配置，可补传多份原件。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F11 | 自动识别 | 已补齐 | 持久化受限后台识别，失败留原件、可手填；迟到建议不覆盖人工修改。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F12 | PDF页数和多票防护 | 已补齐 | PDF最多10页，检测疑似多票；XML拒绝DTD/实体并限制节点。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F13 | 净额和税额维护 | 已补齐 | 净额、税额、合计独立维护并核对。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F14 | 票面产品明细 | 已补齐 | 票面产品行维护名称、规格、单位、数量、单价、净税及合计。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F15 | 多税率与逐行汇总 | 已补齐 | 同票多税率，逐行与票头金额一致性校验。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F16 | 外币发票留档 | 已补齐 | 允许外币留档，禁止参与本轮有效付款。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F17 | 票面作废状态 | 已补齐 | 票面有效/作废与系统记录状态分开维护。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F18 | 匹配评分 | 已补齐 | 同开票方按名称、价格、金额评分及解释，用户确认关联。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F19 | 关联来源资格 | 已补齐 | 候选可含已制作合同来源，付款仍要求已确认下单。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F20 | 重复票识别 | 已补齐 | 有效票号及原件摘要重复硬拦，相同开票方/日期/金额软提示。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F21 | 下发财务 | 已补齐 | 采购提交财务核验留事件；修改票面或补原件重置核验。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F22 | 核验通过条件 | 已补齐 | 票面完整且有原件可核验，无需全额关联。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F23 | 付款使用门槛 | 已补齐 | 未核验原件可申请，财务付款前核验仍独立阻断。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F24 | 用票后的编辑锁 | 已补齐 | 已占用及已付归属保护；未使用余量可分批关联，保留历史证据快照。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| F25 | 原件交互 | 已补齐 | 发票号打开原件，详情支持预览、下载及非XML原件打印。 | [发票](../backend/procurement_management_api/settlement/v3_invoices.py) · [后台任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [发票测试][v3tests] |
| G01 | 导出范围设置 | 已补齐 | 导出范围、账套、日期及实际日期类型可选择。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G02 | 付款不同视图的导出 | 已补齐 | 导出对象跟随来源/申请/草稿/垫付等当前视图。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G03 | 付款导出字段 | 已补齐 | 付款导出含完整票面、来源产品、项目和用途。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G04 | 辅费导出字段 | 已补齐 | 辅费导出含产品受益、成本各版本和垫付事实。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G05 | 分摊历史导出 | 已补齐 | 独立产品分摊历史导出，包含依据、比例与前后值。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G06 | 发票/缺票导出 | 已补齐 | 发票/缺票分别导出，发票含票面产品行、购销方及净税额。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G07 | 付款财务交接包 | 已补齐 | 受控离线ZIP含本地HTML、票面、审批、付款分配、证据及附件；权限复核。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| G08 | 付款单票面打印 | 已补齐 | 付款单/预付单可打印，采购单打印/PDF按钮仍移除。 | [导出任务](../backend/procurement_management_api/settlement/v3_jobs.py) · [打印](../backend/procurement_management_api/settlement/v3_print.py) · [导出测试][txtests] |
| H01 | 正式数据存储 | 保留当前能力 | 保留Django/PostgreSQL及服务端UUID事实，不移入浏览器存储。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H02 | 事务与并发 | 保留当前能力 | 复用账套/来源锁、版本、幂等和审计，增量完整性约束。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H03 | 金额处理 | 保留当前能力 | 服务端Decimal及最大余数，前端仅作提示。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H04 | 附件提交原子边界 | 保留当前能力 | 保留业务先保存、附件独立重试边界，识别暂存原件受控关联。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H05 | 来源保护 | 保留当前能力 | 保留真实来源、合同版本、归档、引用及已付证据保护。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H06 | 财务/银行系统 | 原型演示不引入 | 人工记录财务反馈；不接银行打款或外部财务自动回传。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H07 | 大数据读取 | 已补齐 | 服务端分页、批量统计及一致事务分批导出；不全量仓储、不逐物料查询。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |
| H08 | 初始化数据 | 原型演示不引入 | 不导入演示账套、银行、用户、合同或业务事实。 | [增量模型](../backend/procurement_management_api/settlement/v3_models.py) · [事务/恢复测试][txtests] · [性能](settlement-v3-performance.json) |

共 128 项：已补齐 101 项；按本次确认调整 15 项；保留当前能力 10 项；原型演示不引入 2 项。

[v3tests]: ../backend/procurement_management_api/business_tests/test_settlement_v3.py
[txtests]: ../backend/procurement_management_api/business_tests/test_settlement_v3.py

## 验证证据索引

- 资金与岗位：`test_every_application_supervisor_first_and_no_self_approval`、`test_finance_role_does_not_gain_procurement_editing`、`test_proxy_uses_effective_user_not_actor_finance_grant`。
- 并发与事务：`test_concurrent_requests_cannot_over_reserve_one_expense`、`test_concurrent_replay_has_one_financial_fact`、`test_failed_second_group_rolls_back_first_group`、`test_database_rejects_v3_total_mismatch`。
- 旧保存端点版本保护：`test_legacy_expense_writes_cannot_omit_optimistic_version`、`test_legacy_invoice_writes_cannot_omit_optimistic_version`、`test_legacy_policy_adjustment_and_refund_require_source_version`，覆盖省略版本、错误版本、失败无写入及有效版本继续保存。
- 余额与报销：`test_expense_advance_and_reimbursement_do_not_pay_supplier_twice`、`test_legacy_payments_and_new_lines_have_consistent_list_balances`、`test_actual_payment_requires_maintained_payer_and_proportional_cents`。
- 成本：`test_cost_methods_distribute_multiple_products_and_reject_mixed_quantity_units`、`test_paid_expense_can_change_cost_version_without_changing_payment`、`test_changed_beneficiaries_keep_previous_cost_values_in_new_version`。
- 发票：`test_unverified_original_can_apply_but_finance_must_verify_before_payment`、`test_invoice_partial_association_keeps_paid_snapshot_and_unused_balance_editable`、`test_partial_invoice_supplement_is_saved_without_faking_completion`、`test_xml_product_lines_and_mixed_tax_are_suggestions_only`、原件专项回归。
- 本地识别：`test_pdf_text_local_image_ocr_and_ten_page_limit` 使用真实 PDF 文字及本地图片 OCR，验证结果不自动核验和 11 页 PDF 拒绝；[日志](evidence/settlement-v3/recognition.log)。XML 后台任务、外部实体拒绝及人工修改保护另有接口与浏览器用例。
- 输出：`test_export_matches_all_filtered_rows_and_releases_readonly_transaction`、`test_handoff_has_local_files_and_escapes_untrusted_text`、`test_expired_job_lease_resumes_and_old_worker_cannot_publish`；[大规模导出](settlement-v3-export-performance.json)。
- 桌面：[10 项真实隔离 API 浏览器用例](../frontend/tests/settlement-v3.integration.test.mjs)，包含 768/1024/1440px、完整付款、分摊、识别、下载、失败保留、旧请求隔离及未保存保护。
- [票面截图](evidence/settlement-v3/payment-ticket-1440.png)、[分摊截图](evidence/settlement-v3/product-cost.png)、[识别截图](evidence/settlement-v3/invoice-recognition.png)。
