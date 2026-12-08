# 采购结算原型对齐

日期：2026-11-11。范围：`procurement-management` 的桌面采购结算；手机保留原有工作区。

依据为根目录 `迈杰采购订单管理系统-V2.3.html` 的最终运行版本，重点使用末尾 `procurement-settlement-script` 对付款、发票、辅费的覆盖实现。原型只作参考，Vue 页面和数据办理使用本 App 后端，不加载原型页面或其本地财务状态。用户明确保留现有配色，本轮验收页面内容与业务动作；继续使用平台外壳、蓝灰 token 和共享抽屉，不将配色差异列为缺项，也不宣称外壳像素一致。

| 原型内容 | 本次实现 |
| --- | --- |
| 付款四项统计 | 未付货款、当前可申请、待财务处理、退款待到账；实际后端口径 |
| 采购单台账 | 九列：来源/采购单、内容/供应商、到货、合同金额、已付/占用、未付、可申请/质保、结算异常、操作 |
| 申请与待办 | 七列；待核对/我的待处理、近期到期、逾期未付、逾期待补票、退回、全部六队列；采购默认台账，财务/管理默认待办 |
| 采购单详情 | 结算金额与约定、申请、发票和辅费、应付扣减及红字凭据、退款到账记录；无已兑现凭据时不能自由抵扣 |
| 申请办理 | 预付/应付/分期、货款与辅费联合申请、撤回、退回、修改重提、受理、分次付款、更正；联合申请保留不同收款方及账户 |
| 申请详情 | 收款资料、补票期限和责任人、关联发票及原件、实际流水与替代链、按真实时间生成的处理历史 |
| 独立款项 | 草稿保存及编辑、显式提交待办、取消；退回重提保留原申请与用途明细 |
| 进项发票 | 四项统计、开票方/资料状态/搜索、八列台账、上传或手工登记、税率及自动拆税、查看/编辑多目标关联、原件预览下载、财务核验/退回；已用于付款时锁定票面和关联，允许补充原件并重新核验 |
| 辅费 | 四项统计、八列台账、服务商与实际收款方、费用编辑、收票筛选、关联发票、先付后票审批、申请付款 |
| 自动分摊 | 复用任务节点的金额/数量/重量分摊；缺少真实依据则阻断，整数分尾差归末单 |
| 选票时核对采购内容 | 采购内容、来源、采购人搜索；剩余可关联金额相同的候选优先展示；“查看采购单 / 物料”按需读取真实明细，关闭预览保留发票草稿 |
| 结算约定 | 采购/财务/管理可维护普通约定；合同到期付款仍须财务/管理确认；原因及合同到期日由服务端校验 |
| 导出 | 付款台账、进项发票和辅费 CSV；使用当前账套和当前筛选，来源及金额来自后端，公式前缀与引号复用现有转义 |
| 导航和状态 | 三条独立路由；付款工作区、队列及详情使用 URL；支持直达、刷新、前进/后退；保留草稿离开和提交中保护 |

## 实现边界

- `SettlementWorkspace.vue` 负责桌面/手机适配，`SettlementDesktopWorkspace.vue` 组织桌面工作台；台账、单据、详情和办理表单独立组件承担各自职责。
- 复用 `PlatformDetailDrawer`、`DataTable`、共享 Toast 与禁用原因，以及任务节点已有发票、辅费、付款和结算约定表单。编辑/详情使用分层抽屉，完整遮罩点击和未保存确认继续生效。
- 新增单据详情、工作台读模型与补票接口；发票和辅费的可选分摊与登记/编辑同事务保存。精确金额以字符串传输，409 保留输入。单据已保存但原件失败时锁住已保存内容并只重试剩余上传，避免重复建单。
- 业务身份、授权账套、对象可见范围和归档锁沿用既有服务端规则；已使用发票按原型锁定票面和关联，允许补充原件；普通结算约定按原型开放给采购岗位，合同到期付款仍由财务/管理确认。原型演示人员和示例账户不会成为真实身份或付款依据。
- 没有模型变动、数据迁移或开发库财务写入；未修改其他 App，未部署。

## 本轮验收修复

- 金额口径按原型最终公式修正：无日期的质保金继续保留；部分合格到货不重复扣质保金；折让及退货后按剩余应付比例折算。受理、付款前重查当前额度、合同版本、已核验发票和原件，阻断受理后金额变化导致的超付。
- 辅费支持选择已有发票，并按父辅费和各发票版本原子更新；零金额解除关联，保留其他采购单/辅费的关联 ID，修改后重新核验。多票中任意一票失败则全部回滚。
- 允许未使用的已核验发票编辑后重新核验；原核验历史和原件保留。已申请付款的辅费仍可补说明，金额、开票方、实际收款方及分摊按占用情况锁定，不再删除重建未变化的分摊。
- 已用于付款的发票在台账及详情提供“补充原件”，票面信息和关联只读；补充上传保留旧文件、核验记录、分摊 ID 及付款事实，状态回到待核验，财务重新核验后继续办理后续付款。多文件部分成功后仅重试剩余文件，不调用票面更新接口；后端继续拦截票面修改、分摊修改和作废。
- 付款详情补齐受理和付款动作；付款依据附件失败后只重试上传，联合申请也不重复生成。分期尾款填写外购入库单编号并上传依据附件；文件未补齐时不能受理。
- 到期队列按今天至三天内、逾期按今天之前划分；退回发票不再计入有效补票证据。扣减依据与退款银行凭证防重，实际退款只冲减真实到账金额。
- PostgreSQL 验收修复了事务外加行锁的问题：先进入账套命令事务再锁定、重读对象；受理、核验、修改、付款、更正及幂等重放使用当前版本。

## 验证与证据

相关命令：

```sh
npm --prefix apps/procurement-management/frontend run build
npm --prefix apps/procurement-management/frontend test
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test procurement_management_api.business_tests.test_settlement_prototype procurement_management_api.business_tests.test_settlement_workspace procurement_management_api.business_tests.test_flow_settlement procurement_management_api.business_tests.test_settlement_transactions procurement_management_api.business_tests.test_settlement_invoice_originals --noinput
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test --test-concurrency=1 apps/procurement-management/frontend/tests/settlement-workspace.integration.test.mjs
```

浏览器使用临时 SQLite、媒体目录及隔离身份，运行真实业务 API；测试服务退出后自动清理验收数据。截图保存于 [付款台账](evidence/settlement-prototype/payment-ledger.png)、[发票详情](evidence/settlement-prototype/invoice-detail.png)、[辅费台账](evidence/settlement-prototype/auxiliary-fees.png)、[选票时查看采购物料](evidence/settlement-prototype/purchase-material-preview.png)及[已用发票补充原件](evidence/settlement-prototype/invoice-original-supplement.png)。

后端结算/任务节点相关 63 条 PostgreSQL 测试通过，包含独立测试库的完整迁移、自动提交模式和 4 条真实事务/并发用例；两条并发关联命令分别验证版本冲突和相同操作 ID 重放，另验证并发核验只能成功一条，以及独立草稿至付款更正的真实事务链路。新增原件专项覆盖部分付款后多次补充、重新核验前阻断后续付款、核验后继续付清、票面/关联/作废仍锁定、过期版本/无权限/已作废上传拦截，以及上传失败时文件和状态回滚。测试库名称每次随机生成，禁止使用开发库名称；测试完成后自动销毁。SQLite 运行同一组用例，59 条通过，4 条 PostgreSQL 专用测试明确跳过；Django check 和前端构建通过。

14 条隔离浏览器测试全部通过，覆盖统计和列、详情直达刷新与历史、实际上传/编辑/核验/原件、已有辅费发票关联及解除、费用分摊、联合申请、受理/分次付款/更正、独立草稿/退回重提、折让/红字凭据/退款到账、上传失败重试、防重复建单、409 保留草稿、岗位默认视图、滚轮及固定操作区、1440×900/1024×768 和 390×844 手机回归。新增已用发票补充原件专项使用独立费用及付款记录，验证台账和详情入口、票面与关联只读、多文件部分成功后重试、旧原件和既有付款保留，以及财务再次核验；发票候选采购明细预览及普通采购维护约定纳入同一套浏览器用例。

全 App 前端单元测试为 271/272 通过；唯一失败为既有其他工作区的禁用原因扫描，最终报告未包含本次结算组件。结算金额分摊、证据选择及联合申请 3 条单元测试通过。全平台遮罩检查在任务管理 `MindMapNode.vue:1332` 报既有违规，采购范围检查没有违规。`appctl.py check --skip-secrets` 通过，明确未验证 Secret。没有为这些失败修改其他模块。

## 保留差异及未覆盖边界

- 列表仍沿用现有全量分页收集策略，本轮未进行服务端分页性能改造。
- 兼容旧客户端预付申请和历史快照，不给历史申请补造入库单号、附件或逐单分摊事实。没有把隔离验收数据描述为真实银行支付、仓储入库或存量开发数据的完整验收。
