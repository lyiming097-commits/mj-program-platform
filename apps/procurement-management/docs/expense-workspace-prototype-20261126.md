# 辅费工作区与 V3 原型对齐

> **发布状态更新：2026-11-30 10:20:32（北京时间）已配套正式发布**，0120迁移及新后端能力已上线；下文“本次没有发布／后端尚未更新／待发布”指开发阶段。当前以[正式发布记录](deployment-all-pending-20261130-013807.md)为准。

日期：2026-11-26。范围为采购 App 桌面辅费工作区及必要后端配套。代码已进入统一前端预览；**本次没有正式发布、生产迁移或生产业务写入**，历史库存清理继续暂停。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。沿用正式登录、岗位、代理及 API。新能力尚未部署到正式后端时，登记表单会明确提示并禁止保存；完整写入验证使用隔离 PostgreSQL 和真实业务 API，不放开正式权限。

## 实现内容

- 台账保留公共表格、独立筛选行和紧凑分页，对齐四项指标、业务列和多行产品。关联业务为采购／委外类型，订单编号为业务单号，任务编号归入产品上下文。搜索、筛选、导出和指标读取完整结果。
- 登记／编辑复用共享 `BusinessDialog`，恢复三步提示和双列表单。768px 窗口宽度744px，1024／1440px窗口宽度900px。总账套先选具体公司，编辑归属只读；操作后不改变顶部总账套视图。
- 开票方、账户、批次、期间、月结、补票和附件归入折叠区。条件必填错误自动展开并定位；明确填写计划日期时保留人工日期，留空才按结算规则计算。
- 业务产品候选真分页，提供搜索和采购／委外筛选、多行产品与来源、右侧数量／货值、本页全选和跨页保留。允许先保存待关联；新增成功进入付款待申请，编辑返回原上下文。
- 详情、产品分摊、分摊记录改为居中弹窗。详情包含费用凭据、业务与产品、当前成本、历史、垫付、发票及付款申请，复用现有办理组件。
- 分摊支持七种方式、部分产品及部分金额。每次确认创建完整新版本并替换当前归属，确认后打开记录；重新打开时恢复当前版本的方式、产品选择和目标金额。
- 历史包含独立分摊号、版本、确认人、时间、依据、产品及业务份额、前后值和本费用全部历史导出；补齐最终原型脚本生成的表头筛选、匹配统计和清空筛选入口。筛选仅改变查看，导出仍包含该费用全部历史。编号为 `FP-<完整版本UUID>`，不使用截断 UUID。
- 关闭、遮罩、Escape、取消均保留提交中／未保存保护；修复 `v-if` 弹窗卸载后焦点未归还的问题，已有新弹窗获得焦点时不抢回旧焦点。

## 数据和业务边界

增量迁移：[`0120_expense_prototype_workspace.py`](../backend/procurement_management_api/migrations/0120_expense_prototype_workspace.py)，依赖0119。

| 变化 | 口径 |
| --- | --- |
| `PurchaseExpense.invoice_registration_status` | 未收票、部分收票、已收票、无需发票；独立于原件、实际关联金额和财务核验 |
| `PurchaseExpense.planned_date_manual` | 明确手填日期优先；不依赖页面推算代替后端校验 |
| `ExpenseBusinessLink` | 费用＋采购／委外单＋正式任务产品唯一；六位冻结货值及来源快照；删除保护、唯一和非负约束 |
| 原受益产品关联 | 仍按任务产品唯一；旧关联可查看、补充，不推断历史业务单关联 |
| 当前成本 | 只读取当前版本；部分金额为部分分摊，余额／指标／导出／结清采用同一口径 |
| 历史 | 无批量重算；新增迁移不改历史成本、付款、合同、审计或原始证据 |

候选来自授权范围内已制作的采购／委外单及正式来源分配，不要求已下单；排除取消、合并或作废单据，无法解析来源时不猜关联。业务货值采用已经保存的采购行金额及其正式分配，额外备库和未分配部分不灌入产品货值。

保存费用与业务关联使用同一事务、版本、幂等操作号和固定顺序锁。账户／金额等已有财务保护继续生效。附件沿用原上传服务：费用及关联成功、附件失败时保留已保存 ID 和上传进度，重试只补附件，不重复登记。

自动分摊先按唯一任务产品确定金额，再按冻结业务货值分给该产品所关联的业务单；业务货值全零时均分。手动业务金额先汇总产品，合计须等于本次目标。全部金额采用六位最小单位及稳定最大余数；产品基数不因跨单重复计算。缺基数、数量单位不一致、跨账套或金额越界仍阻断。成本调整不修改已经支付的事实和冻结证据。

旧客户端省略新增字段时保留原值；旧受益关系接口不能移除已关联业务或当前已分摊产品。声明“已收票／无需发票”不产生付款豁免：无原件明确提示，付款仍走原发票证据与先付后票审批。

## 接口

| 接口 | 本次能力 |
| --- | --- |
| `GET /settlement/expense-business-products` | `ledgerId`、`businessType`、`search`、`page`、`pageSize=20/50/100`；返回业务类型／单号／合同号、来源任务、产品、数量、货值 |
| `POST /settlement/expenses`、`PUT /settlement/expenses/{id}` | 同事务保存 `businessLinks`，登记票状态、人工计划日期；编辑沿用版本及财务保护 |
| `GET /settlement/v3/expenses`、`GET /settlement/v3-details/expenses/{id}` | 多行业务产品、实际票证状态、当前分摊与历史、垫付附件、按本费用归属的付款申请金额 |
| 原受益产品接口 | 旧产品关系及基数维护兼容；禁止绕过业务来源和当前成本保护 |
| 原 `product-costs` 试算／确认接口 | `taskProductIds`、`targetAmount`、`businessItems`；完整版本替换及业务份额 |
| 原后台导出接口 | 费用／业务来源、登记及实际票状态；`cost-history` 可按 `expenseId` 导出该费用全部历史 |
| Bootstrap | `features.expensePrototypeWorkspace=true`；缺能力时新工作区不回退到不完整的旧写入逻辑 |

列表及候选只读本地数据库，关联批量读取，不调用仓储全量接口。同步修复历史导出的文件键被日期过滤变量覆盖的问题，导出结果可按正确存储键下载。

## 原型对照与验收

依据 `program_resource/迈杰采购订单管理系统-V3.0结算.html` 的最终脚本执行结果。对照窗口高度900px，宽768／1024／1440px。原型演示数据与隔离正式 API 测试数据不同；不导入演示银行、人员、编号和业务记录。公共台账、六位金额、正式权限、后台分页、产品唯一基数及证据要求均采用本次确认口径。

| 验收项 | 结果与证据 |
| --- | --- |
| 四指标、业务列、多行产品、公共表头／单元格／紧凑分页 | 浏览器公共样式回归；`common-expenses-{width}.png`、`common-table-measurements.json` |
| 三步、双列、11项字段顺序、必填、弹窗尺寸 | 三宽真实浏览器断言；`expense-editor-fields-{width}.json`、登记并排图 |
| 折叠附加区及条件错误定位 | 月结缺天数自动展开并聚焦；0次错误POST；显式日期及收票声明独立保存 |
| 总账套先选公司、编辑只读归属、保存保持总账套 | 三宽主流程及隔离 API；新建后进入待申请，编辑后回原上下文 |
| 候选采购／委外混选、正式来源及未下单单据 | PostgreSQL原子关联测试和23条真分页浏览器夹具 |
| 本页全选、跨页保留、取消／Escape未保存保护 | 浏览器选择20＋3条并返回第一页核对 |
| 不关联即可保存；非法关联整次回滚；跨账套拒绝 | PostgreSQL专项及浏览器待关联登记 |
| 附件失败重试 | 浏览器模拟首次上传503，登记POST仅1次，重试附件成功 |
| 详情四指标、凭据、业务／产品、成本、垫付、发票、付款分区 | 详情三宽截图；复用现有付款／垫付／发票组件回归 |
| 七种方法、缺基数及单位冲突 | `test_settlement_v3`原有多产品测试，未放宽阻断 |
| 部分产品／金额、后续完整版本替换 | PostgreSQL专项；当前余额 `9.999994`，旧版本保留，不累加 |
| 同产品跨单去重、按业务货值分配 | 两单货值比例1∶2，`0.000007`分为`0.000002`与`0.000005`；唯一受益产品1条 |
| 全零业务货值 | 数量基数只算一次；`0.000007`均分为`0.000003`与`0.000004` |
| 当前版本与结清一致 | 部分分摊时真实归档检查不通过；全额版本后辅费检查通过；产品成本分别仅为当前版本金额 |
| 手动业务金额汇总、错误合计回滚 | PostgreSQL专项；保存产品合计及业务细分，失败不增版本 |
| 独立分摊号、版本、前后值、依据及费用范围导出 | 历史三宽截图及PostgreSQL下载CSV断言；导出事务退出 |
| 已付款成本修改不改资金事实 | 结算V3既有专项回归 |
| 发票登记与原件／核验不混用 | 声明已收票但无原件返回待补原件，缺票金额保持；先付后票必填继续阻断 |
| 旧客户端省略字段、历史关系回读 | 新字段及业务关联保留；已分摊来源不能静默移除 |
| 版本冲突、并发及幂等 | PostgreSQL并发：两份过期版本仅一份成功；相同操作只产生一次版本 |
| 采购／财务／无岗位／代理权限 | PostgreSQL结算V3及财务浏览器读取测试；无岗位对新候选及登记API均为403，财务不获得采购编辑权，代理按有效身份 |
| 列表只读、本地批量读取、旧结果刷新 | SQL无INSERT/UPDATE/DELETE，查询数有固定上限；浏览器仓储请求为0，刷新与迟到响应回归通过 |
| 深链、前进后退、关闭焦点和其他结算列表 | 相关浏览器及449项前端单元回归 |

并排图左侧为原型、右侧为实现：

| 工作区 | 768px | 1024px | 1440px |
| --- | --- | --- | --- |
| 登记 | [对照](evidence/expense-workspace-20261126/compare-editor-768.png) | [对照](evidence/expense-workspace-20261126/compare-editor-1024.png) | [对照](evidence/expense-workspace-20261126/compare-editor-1440.png) |
| 业务产品候选 | [对照](evidence/expense-workspace-20261126/compare-products-768.png) | [对照](evidence/expense-workspace-20261126/compare-products-1024.png) | [对照](evidence/expense-workspace-20261126/compare-products-1440.png) |
| 附加资料 | [对照](evidence/expense-workspace-20261126/compare-more-768.png) | [对照](evidence/expense-workspace-20261126/compare-more-1024.png) | [对照](evidence/expense-workspace-20261126/compare-more-1440.png) |
| 详情 | [对照](evidence/expense-workspace-20261126/compare-detail-768.png) | [对照](evidence/expense-workspace-20261126/compare-detail-1024.png) | [对照](evidence/expense-workspace-20261126/compare-detail-1440.png) |
| 分摊 | [对照](evidence/expense-workspace-20261126/compare-allocation-768.png) | [对照](evidence/expense-workspace-20261126/compare-allocation-1024.png) | [对照](evidence/expense-workspace-20261126/compare-allocation-1440.png) |
| 历史 | [对照](evidence/expense-workspace-20261126/compare-history-768.png) | [对照](evidence/expense-workspace-20261126/compare-history-1024.png) | [对照](evidence/expense-workspace-20261126/compare-history-1440.png) |

原型自带示例的产品来源未解析；历史的有数据截图先在独立浏览器内存补充一份明确标注的视觉夹具来源，再由原型自身界面试算、确认生成，仅用于对照，不调用业务API、不进入任何数据库。操作说明见`reference-history-fixture.json`；原始无历史截图也保留。

## 验证结果与复现

证据目录：[`evidence/expense-workspace-20261126/`](evidence/expense-workspace-20261126/)。运行源码摘要见 `source-sha256.json`；最终汇总见 `verification.json`。

- 隔离 PostgreSQL：结算V3 58项＋辅费专项10项，共68项通过。最初67项联合通过，补充分摊／结清与零货值断言后辅费10项再次通过。
- 前端单元449项通过。统一前端构建显式指定 `server.env.docker`，使用隔离源码，不复制Secret。
- 浏览器结算集成29个唯一场景通过；完整运行与修正后的定向运行按名称去重，不把跳过计为通过。最后样式调整另行定向复验三宽辅费、月结与公共台账。
- Django检查0问题；迁移一致性无遗漏；0120在隔离PostgreSQL应用成功；采购范围`git diff --check`通过。
- 统一预览匿名读取返回401，保留鉴权。

保留最初失败日志以便追溯：完整浏览器运行有一处测试截图误用未定义的`width`，已修正并定向通过；补充分摊历史筛选时，测试最初只键入自由文本而未确认公共选择器，补充Enter提交后筛选及清空回归通过。上述失败不计为最终通过，最终按场景名称及最新成功复验汇总。

```bash
DB_ENGINE=postgresql DB_HOST=127.0.0.1 DB_PORT=55467 DB_NAME=settlement_v3_browser DB_USER=postgres \
  .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_settlement_v3 \
  procurement_management_api.business_tests.test_expense_workspace --keepdb --noinput

python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker --source-root .runtime/expense-workspace-20261126/source
```

浏览器夹具限loopback、指定隔离库及显式测试开关，启动时清理的仅为隔离测试库；不得指向正式数据库。测试使用构建产物，三宽真实浏览器读取／写入真实隔离API。

## 尚未执行与交付边界

正式迁移、配套后端／worker发布、用户预览确认及前端切换按既有流程另行执行。本次无生产业务写入。没有可用的真实授权用户／代理会话，因此不将隔离角色验收称作正式用户验收；真实登录核对沿用既有P1事项。

无新增核心业务技术债务，无权限、财务正确性或事务保护妥协。已有公共大分块构建提醒沿用P2；全平台遮罩扫描报告其他App三处既有问题，采购范围无违规，不宣称全平台扫描全绿。保留其他工作树修改、其他结算列表公共样式、现有打印票面和已移除的采购单打印／PDF入口现状。
