# 流程节点负责人、产品两级分组

发布更新：本功能已随采购应用全部冻结改动于北京时间 2026-11-17 10:58:18 配套正式发布，前后端及两个 worker 健康，0080 迁移完成。当前状态及回退边界见[正式发布记录](deployment-all-pending-20261117-022404.md)；下文“仅预览”“旧后端”或“待发布”是实现阶段的历史记录，不代表当前线上状态。

2026-11-17：实现完成，统一前端预览可读取当前源码。兼容后端及两个 worker 已于北京时间 09:57:35 随[总账套版本](aggregate-ledger-20261117.md)发布，前端未正式发布；无新增迁移或生产测试单据。预览连接正式 API；针对旧后端的“后端待发布”保护继续保留，不在当前订单页上拼接不完整分组。

预览入口：https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management 。服务已运行，匿名访问返回 401，沿用原登录与预览资格。新接口的完整联调在本地隔离 Django、临时 SQLite、固定测试 Auth 目录中完成。

## 行为与接口

- 仅桌面“待接收”“备料中”启用。负责人使用产品 `TaskAssignment.purchaser_user_id`；使用审批已确认分工，不读取废弃整单负责人，不重新套用分类默认负责人。
- 本人置顶展开，其他人与未分配默认折叠；产品组默认展开。使用原生按钮、`aria-expanded`，支持 Enter/Space。手动设置以 sessionStorage 按有效用户、账套、节点隔离；翻页、筛选、数据刷新、页面重载不重置，新浏览会话恢复默认。显式详情定位展开对应祖先；随后手动折叠不会被普通数据刷新强制打开。
- 二级身份采用来源产品 ID，旧行采用绑定物料 UUID，再结合型号、品牌、单位；没有可靠身份的行独立分组。组内保留订单原行、数量及定制标志，不按编码、名称合并行。
- 查询、候选、导出共用可选参数 `workflowGrouping: "owner_product"`；仅允许桌面 workflow 模式的 pending/purchase。省略或空字符串沿用旧行为，手机及其他节点不传该参数。
- 分组模式只纳入本节点产品：未接收行进入待接收；已接收且备料未完成的产品进入备料中，直接采购跳过备料。历史任务沿用原有节点判断及进度事实。
- 响应增加 `workflowGrouping`、`paginationUnit: "productGroup"`、`orderTotal`；`total` 为负责人下产品组数，`productTotal` 为明细数。行增加 `buyerUserId`、`ownerGroupKey`、`productGroupKey`、型号、品牌、单位。`groupMeta` 返回两级名称、层级、祖先键、订单/明细/产品组总数与本页数量。
- 先筛选、排序、分组，再按 20/50/100 个产品组分页，单组不拆页，负责人可跨页。节点标签仍统计订单；折叠不影响筛选、数量及全量导出。订单 rowspan 仅在同一产品组内合并。
- 复用 App DataTable，增加可选受控折叠数组及更新事件；不传时仍使用原内部折叠状态。无数据库模型变更。

## 验证结果

| 检查 | 结果与证据 |
| --- | --- |
| 后端 | 新增 8 项、原工作台分页 12 项，共 20 项通过。[backend.log](evidence/workflow-groups-20261117/backend.log) |
| 新增及相关状态单测 | 6 项通过，含本人默认、会话保留、用户/账套/节点隔离、新会话重置。[frontend-targeted.log](evidence/workflow-groups-20261117/frontend-targeted.log) |
| 前端全量单测 | 最终 365 项全部通过。[frontend-unit.log](evidence/workflow-groups-20261117/frontend-unit.log) |
| 两级分组真实接口浏览器 | 3 项全部通过；1440×900、1024×768、390×844，产品组完整分页、两级键盘折叠、刷新保留、详情定位、导出、加载、错误重试、旧接口提示与手机旧协议。[browser-groups.log](evidence/workflow-groups-20261117/browser-groups.log) |
| 原工作台分页浏览器 | 原 5 项中，首次通过 3 项；另 2 项在详情导入修正后独立复测通过。原日志与[两项复测](evidence/workflow-groups-20261117/browser-pagination-retest.log)均保留 |
| Django / 迁移一致性 | check 无问题，makemigrations --check --dry-run 无变化。[django-check.log](evidence/workflow-groups-20261117/django-check.log) |
| 前端构建 | 成功，保留既有大 chunk 提示。[build.log](evidence/workflow-groups-20261117/build.log) |

后端覆盖人员同名隔离、姓名快照变化、同产品跨订单、多个无编码来源、无绑定行、型号/品牌/单位差异、部分接收、历史进度、直接采购、完整导出、旧协议及账套授权。未将 SQLite 结果表述为 PostgreSQL 迁移或生产规模验收；本轮不增加迁移。

验收同时发现并最小修正：采购工作区的 operation-ledger 导入曾位于 `<script setup>` 外，打开详情报 `operationState is not defined`；将原导入移入脚本，保留其业务逻辑。另补齐既有负责人单测缺少的 `purchases` 夹具字段。

截图：[1440 桌面](evidence/workflow-groups-20261117/workflow-groups-1440.png)、[1024 桌面](evidence/workflow-groups-20261117/workflow-groups-1024.png)、[负责人跨页](evidence/workflow-groups-20261117/workflow-groups-owners.png)、[详情定位](evidence/workflow-groups-20261117/workflow-groups-detail.png)、[加载](evidence/workflow-groups-20261117/workflow-groups-loading.png)、[错误](evidence/workflow-groups-20261117/workflow-groups-error.png)、[后端待发布](evidence/workflow-groups-20261117/workflow-groups-backend-pending.png)、[手机旧布局](evidence/workflow-groups-20261117/workflow-groups-mobile.png)。截图全部来自隔离测试数据。

## 扩展检查边界与后续

[扩展浏览器日志](evidence/workflow-groups-20261117/browser-regression.log)原始 15 项中 4 通过、11 失败。其中 2 项为上述已修正并复测通过的详情问题；其余 9 项不能宣布通过：1 项旧 66 字段参考未提供现有 demandType/executionLabel；7 项默认节点夹具缺少现行 bootstrap，1 项滚动夹具对业务 API 一律返回 `{}`，均在应用初始化阶段失败。参考比较不请求新分组模式；未为通过旧夹具放宽启动、身份或业务权限。纳入既有 PM-TEST-003（P2）维护。

本次功能无临时授权、数据完整性或计算口径妥协，无新增业务实现技术债务。兼容后端已配套发布，尚未完成项为用户确认后的前端正式发布（P1）；后端新盘备份、健康检查和上线核验见[总账套发布记录](aggregate-ledger-20261117.md)。正式前端仍保持上一版，不能将统一预览视为已上线。

可重复运行的入口：后端 `manage.py test procurement_management_api.business_tests.test_workflow_groups procurement_management_api.business_tests.test_workbench_pagination`；前端 `node --test tests/workflow-groups.test.js` 和 `node --test --test-concurrency=1 tests/workflow-groups.integration.test.mjs`。浏览器测试设置 `PROCUREMENT_TEST_PYTHON` 为采购虚拟环境 Python、`CHROMIUM_PATH` 为本机已安装 Chrome，`PROCUREMENT_TEST_EVIDENCE_DIR` 可指定截图目录。测试服务只监听回环地址，并自动清理临时数据库与附件。
