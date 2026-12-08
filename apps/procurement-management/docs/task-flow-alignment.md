# 采购任务执行详情最终原型对齐

2026-11-05 变更：按用户要求移除拆单功能；下方原型对照及历史验收证据保留追溯。当前备料、装配表为九列，产品摘要为六列，不再提供拆单标识、展开或维护入口；原拆单 API 和专用代码已删除。历史执行数据隔离仍保留。

2026-11-03，基准为浏览器运行 `采购订单管理资料/迈杰采购订单管理系统-V2.3.html` 后的最终界面，包含外层补丁和内嵌页面的最终覆盖。原始完整节点栏已保存为 [11 个节点](evidence/task-flow-final/prototype-axis-11.png)。只修改采购 App，不部署；桌面使用平台视觉、真实 Auth 身份与业务权限，手机保留旧详情。

## 最终结构

```text
接单审批 → 任务接收 → 备料 → 装配 → 检验 → 入库 → 出库 → 辅费登记 → 发票 → 付款 → 归档
```

待接收或有审批历史的任务显示接单审批；历史已接收且没有审批历史的任务隐藏该节点。合同不再作为独立节点，来源合同从来源任务单预览查看，采购合同归入备料。`contract/request/review/bom/arrival/purchase_invoice/purchase_payment` 等旧节点链接继续映射。

备料、装配、结算和归档的节点推进图默认展开，用户可折叠，切换节点后保留本次打开任务时的折叠选择。装配的订单明细与流程动态默认折叠；备料只保留聊天和流程动态，不重复放通用产品表或操作表。备料与装配催办按钮放在各自节点聊天区，使用“发起催办 / 我的催办 / 别人催我的”。图纸默认“未出图”，BOM 手工标识默认“未完成”，真实 BOM 快照与技术标识分别保存。完成日期按中国时区展示。归档的仓库检查在没有采购单时显示“仓库入库与质量”，存在采购单时显示“仓库入库与退货”；未确认无外采的空财务记录保持待处理，不自动视为完成。

## 原型截图—页面—字段—操作—测试

截图来自相同合同、项目、客户、产品、数量、单位、交期和定制字段。原型中注入隔离数据，不修改原型文件；当前页面使用临时数据库和真实 Django API。身份、系统单号、事件时间与计算状态由各自系统产生，不复制原型的演示完成量或虚构仓库结果。完整可见表头、区块、按钮与文本见 [字段及操作对照 JSON](evidence/task-flow-final/comparison/fields-and-actions.json)。

下表链接顶部截图；同目录还保存各节点 `-middle.png`、`-bottom.png`，备料与装配另有横向滚动后的 `-right.png`。

| 节点 | 原型 / 当前截图 | 字段与区块顺序 | 操作与验证 |
| --- | --- | --- | --- |
| 接单审批 | [原型](evidence/task-flow-final/comparison/prototype-intake-approval.png) / [当前](evidence/task-flow-final/comparison/current-intake-approval.png) | 来源、项目、交期、制单人；5 列产品表；真实系列采购分工；备注；历史 | 点击节点打开审批弹窗；调整系列负责人、通过、退回、修改来源重提；B8、B9 |
| 任务接收 | [原型](evidence/task-flow-final/comparison/prototype-pending-top.png) / [当前](evidence/task-flow-final/comparison/current-pending-top.png) | 来源预览；8 项任务信息；产品代码、产品名称、规格型号、物料属性、数量、纳期、定制内容；接收人/时间/备注 | 接收表单与退回来源修改；B1、B8、B9 |
| 备料 | [原型](evidence/task-flow-final/comparison/prototype-purchase-top.png) / [当前](evidence/task-flow-final/comparison/current-purchase-top.png) | 推进图、来源单预览、10 列产品表、节点聊天、流程动态 | 拆单、定制、技术标识、库存/成品/零部件/生产四入口；B2、B3、B4 |
| 装配 | [原型](evidence/task-flow-final/comparison/prototype-assembly-top.png) / [当前](evidence/task-flow-final/comparison/current-assembly-top.png) | 装配任务单、10 列操作表、节点聊天、折叠订单明细、折叠流程动态 | 制作、编辑、查看、下发；按产品及拆单办理、交付、工资、检验返工、附件；B5 |
| 检验 | [原型](evidence/task-flow-final/comparison/prototype-quality-top.png) / [当前](evidence/task-flow-final/comparison/current-quality-top.png) | 6 列产品汇总；6 列采购物料质量；5 列成品检验记录 | 主节点只读，无伪造检验结果的按钮；B1、D1 |
| 入库 | [原型](evidence/task-flow-final/comparison/prototype-warehouse-top.png) / [当前](evidence/task-flow-final/comparison/current-warehouse-top.png) | 6 列产品汇总；6 列到货物料检验入库；5 列成品入库记录 | 仓库实际过账及回执只读，不将采购登记当作入库；B1、D1 |
| 出库 | [原型](evidence/task-flow-final/comparison/prototype-shipping-top.png) / [当前](evidence/task-flow-final/comparison/current-shipping-top.png) | 6 列成品汇总；成品、发货数量、物流公司/单号、发货时间、客户状态 | 只读；分批数量及当前有效回执；B1、D1 |
| 辅费登记 | [原型](evidence/task-flow-final/comparison/prototype-expense-top.png) / [当前](evidence/task-flow-final/comparison/current-expense-top.png) | 3 项统计；费用编号/类别、关联采购单、收款单位、金额/日期、凭证附件、备注/操作 | 新增、编辑、作废、分摊、完成/重新登记、附件、导出、管理台账；B6、D2 |
| 发票 | [原型](evidence/task-flow-final/comparison/prototype-invoice-top.png) / [当前](evidence/task-flow-final/comparison/current-invoice-top.png) | 3 项统计；7 列采购单及条件性辅费汇总；6 列收票核验记录 | 登记、多单多费用分摊、核验、退回、作废、原件预览与附件、导出；B6、B7 |
| 付款 | [原型](evidence/task-flow-final/comparison/prototype-payment-top.png) / [当前](evidence/task-flow-final/comparison/current-payment-top.png) | 实付/占用/未付；9 列货款表；条件性 7 列辅费表；7 列申请及实际流水 | 结算详情、付款约定、扣减、红字、联合申请、受理、退回重提、流水、附件；B6、B7、D2 |
| 归档 | [原型](evidence/task-flow-final/comparison/prototype-archive-top.png) / [当前](evidence/task-flow-final/comparison/current-archive-top.png) | 3 项成本、7 项检查、4 列采购仓库资料、4 列结算凭证、补充附件 | 条件性无外采确认、勾选归档确认、真实凭证预览、导出；B6、D1 |

备料和装配共用的 10 列依次为：产品名称（带编码）、品牌、单位、数量、定制标识、拆单标识、图纸情况、BOM情况、完成状态、本阶段操作内容。

### 二级界面与状态

| 界面 | 内容与条件 | 当前截图 / 自动化 |
| --- | --- | --- |
| 审批、接收、来源原件 | 系列分工使用 Auth 目录；接收备注独立于来源备注；已通过历史只读；目录资料缺失阻断通过但可退回 | B8、B9；[重提历史](evidence/task-flow-final/intake-resubmitted.png) |
| 拆单、定制 | 拆单展开逐项办理；技术标识、数量、BOM run、执行引用各自隔离；定制内容来自真实来源要求 | B4；`TaskFlowCustomization.vue`、`TaskFlowPreparationForms.vue` |
| 库存调用 | 数量、累计调用、缺口、登记日期/人员、说明、附件、历史；部分调用后保留剩余成品采购或自有产品备料入口 | [库存](evidence/task-flow-final/preparation-stock.png)；B2、D1 |
| 成品采购 | 数量、供应商、历史价、单价/金额、要求/实际到货、仓库累计记录、合同、提醒和附件；不得手工增加仓储事实 | [成品](evidence/task-flow-final/preparation-finished.png)；B2 |
| 零部件采购 | 全部 BOM 叶子项、备库、供方、价格、已选购买清单、单项合同/下推与到货；已执行分流项锁定 | [零部件](evidence/task-flow-final/preparation-parts.png)；B2、D1 |
| 车间生产 | BOM 数量、备库、生产与委外、完成数/剩余、图纸、生产进度或委外合同、催办、过程与附件 | [生产](evidence/task-flow-final/preparation-production.png)；B2、D1；委外合同复用既有独立办理窗口 |
| 装配执行、工资、检验 | 已下发任务、分次交付、执行人员/时间、过程附件；计时工时/计件工资；24h 修改、48h 提醒、锁定申请；不合格扣除有效完成量并支持返工 | [交付](evidence/task-flow-final/assembly-delivery.png)、[工资](evidence/task-flow-final/assembly-wage.png)、[检验](evidence/task-flow-final/assembly-inspection.png)；B5、D1 |
| 辅费编辑 | 收款及开票主体、账户、支付约定、补票日期/责任人、按金额/数量/重量分摊、凭证；存在有效发票/付款时保护已占用字段 | [辅费](evidence/task-flow-final/expense-editor.png)；B6、D2 |
| 发票登记、核验 | 上传/手动、用途、开票方、票号、日期、税率、价税、图片/PDF 原件预览、关联多采购单/辅费、核验意见与退回 | [发票](evidence/task-flow-final/invoice-editor.png)；B6、B7 |
| 付款申请、详情 | 预付/应付/分期、账户、发票证据、补票安排；货款和辅费各自金额与账户；申请占用、处理历史、实际凭证、更正、撤回和重提 | [申请](evidence/task-flow-final/payment-application.png)、[联合付款](evidence/task-flow-final/joint-payment.png)；B6、B7、D2 |
| 归档确认 | 7 项服务端检查全部通过，显式核对确认后归档；归档锁定后保持只读和附件可查看 | [已归档](evidence/task-flow-final/archive-completed.png)；B6、D1 |

## 持久化、授权和兼容

- 节点计划日期和提前／逾期天数已连接公共标准工期；以最早要求交期为归档截止日，从归档向接单审批倒排全部 11 个节点，含付款、发票和辅费登记。实际执行时间独立保存，晚开始和返工保留截止日期。历史顺排及以出库为终点的旧计划可显式转换，配置、历史修复及验证见 [任务节点工期](task-flow-timing.md)。
- `GET tasks/{id}/execution-detail` 保留旧十节点 `nodes`，增量返回最终 11 节点 `taskFlow`，提供显示条件、产品/拆单、手工技术标识、日期、状态、操作能力、聊天、装配与结算投影。
- 迁移 `0028_taskflowcommand_taskflowstate_and_more` 保存技术标识、备料登记、辅费确认、无外采确认和幂等命令；`0029_bomrun_split_key` 独立保存拆单 BOM 来源。开发库已应用；最终 `makemigrations --check --dry-run` 无差异。旧模型缺少 `split_key` 时保留原签名，历史迁移可升级。
- 生产、采购、装配、结算、仓库和附件复用既有领域服务。节点记录保存真实操作者与时间；内部装配报工/工资/检验记录不能通过普通聊天接口伪造。PostgreSQL 不可变报工记录不覆盖，后续工资录入通过节点审计投影。
- 完成率、实际入库/出库、收票核验、可付/占用、成本和归档检查由服务器业务事实计算。单行超收不能覆盖另一采购行缺口；历史采购价格仅使用当前账套可见的已审批/已下单合同。
- 各写入均校验真实角色、对象、账套、关联人员、版本和归档锁；使用 `operationId` 防重。联合货款和辅费申请在一个事务中创建，任一失败整批回滚。
- 草稿保护覆盖节点/视图/侧栏切换、二级界面替换和关闭、浏览器历史及刷新。503 保留草稿，409 不自动换版本；执行记录已保存而后续附件失败时，重试只上传剩余文件，不重复建单。

## 验证结果

浏览器使用隔离身份、临时 SQLite、真实 Django API 和隔离 Vite；PostgreSQL 使用独立临时测试库和附件目录。测试完成后清理，不向开发库注入验收业务数据。

| 编号 | 测试入口 | 结果 |
| --- | --- | --- |
| B1 | `task-detail-autosave.integration.test.mjs`：最终节点/表头/只读/旧链接/历史条件/尺寸 | 通过；1440×900、1920×1080、1024×768；分栏鼠标/键盘调整、宽表横向和内部纵向滚动、刷新、前进/后退 |
| B2 | 同文件：四备料入口/库存缺口/分流/技术/聊天附件 | 通过；刷新恢复 |
| B3 | 同文件：草稿/失败/版本冲突/手机 | 通过；390×844 保留原界面及手动保存 |
| B4 | 同文件：拆单与第二附件失败重试 | 通过；未重复生成登记或上传首个附件 |
| B5 | 同文件：装配单/交付/工资/附件/检验返工 | 通过 |
| B6 | 同文件：辅费/发票/付款流水/归档 | 通过 |
| B7 | 同文件：真实付款约定/扣减/红字/联合付款/退回重提 | 通过 |
| B8 | `intake-alignment.integration.test.mjs`：真实上传审批接收；资料缺失/409/只读 | 2 项通过 |
| B9 | 同文件：退回、修改来源重提、重新审批 | 通过 |
| D1 | `test_task_flow_alignment`、`test_execution_detail` | SQLite 与 PostgreSQL 通过；包含无事实/部分/完成、只读、授权、幂等、回滚、拆单归属和归档 |
| D2 | `test_flow_settlement`、`test_settlement` | SQLite 与 PostgreSQL 通过；联合申请原子性、跨账套/角色、红字版本、分摊回滚 |
| D3 | `test_migration_repair` | PostgreSQL 3 项通过，覆盖历史迁移升级和保留数据 |

最终后端完整 SQLite 套件 **308 项（279 项通过，29 项按预期跳过）**；相关 PostgreSQL 业务套件 **39 项通过**，迁移回归 **3 项通过**。前端单元测试 **188 项通过**；生产构建、Django check、迁移检查通过；平台 **21 个 manifest** 检查通过（按命令跳过 Secret 文件）。

`node scripts/check-backdrop-dismiss.cjs` 的采购检查通过；全平台命令因本任务以外的 `apps/task-management/frontend/src/components/MindMapNode.vue:1332` 既有直接关闭绑定失败，未修改其他 App。Vite 仍提示既有主包大于 500 kB，不影响构建产物生成。

[1440 分栏](evidence/task-flow-final/layout-1440.png)、[1920 分栏](evidence/task-flow-final/layout-1920.png)、[1024 布局](evidence/task-flow-final/layout-1024.png)、[手机回归](evidence/task-flow-final/mobile-390.png)。

复现：

```sh
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test --test-concurrency=1 apps/procurement-management/frontend/tests/task-detail-autosave.integration.test.mjs
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test apps/procurement-management/frontend/tests/intake-alignment.integration.test.mjs
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node apps/procurement-management/frontend/tests/capture-task-flow-comparison.mjs
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test procurement_management_api
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py makemigrations --check --dry-run
python3 scripts/appctl.py check --skip-secrets
node scripts/check-backdrop-dismiss.cjs
```
