# 采购任务仅保留产品采购分工

发布更新：本功能已随采购应用全部冻结改动于北京时间 2026-11-17 10:58:18 配套正式发布，前后端及两个 worker 健康，0080 迁移完成。当前状态及回退边界见[正式发布记录](deployment-all-pending-20261117-022404.md)；下文“仅预览”“旧后端”或“待发布”是实现阶段的历史记录，不代表当前线上状态。

2026-11-17：已实现并接入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。兼容后端及两个 worker 已于北京时间 09:57:35 随总账套版本正式发布，前端尚未正式发布。销售、内部需求、备库及采购需求共用本次规则；发布证据见[总账套记录](aggregate-ledger-20261117.md)。

## 业务行为

- 审批、接收和任务详情移除整单采购负责人的选择、展示、必填校验和请求字段；审批仍须核对完整有效的产品分工。
- 接收不再检查历史整单负责人；实际接收人使用当前有效身份。产品勾选、部分接收、来源签名、版本冲突及人员校验沿用原规则。
- 任务产生的成品、辅料、BOM 普通采购和委外采购单使用对应产品已审批的采购负责人；不同产品负责人不能合成同一张新采购单。缺少分工返回 `PRODUCT_ASSIGNMENT_REQUIRED`，不回退历史整单负责人或经办人。
- 实际经办人默认当前有效身份。已有采购单的负责人继续沿用原单；合同商业资料保存不从任务回填负责人。任务新制供应商合同的负责人随产品分工锁定，后端也校验一致性。
- 工作台产品行、筛选和导出使用产品分工；缺失时显示“未分配”。节点负责人仍来自节点操作，实际接收人、业务经办人和三级权限保留。手机沿用现有页面布局。

## 接口与历史兼容

`bootstrap.access.features.productAssignmentsOnly` 和 `access/me.features.productAssignmentsOnly` 返回 `true`，`permissionsVersion` 保持 `3`。

审批、分工、接收接口兼容旧请求里的 `ownerUserId`，忽略其值且不写入任务。节点操作的同名字段属于独立节点负责人，继续生效。

历史 `ProcurementTask.owner_user_id` 原值、审计和任务签名算法保留；新任务使用原列的空字符串默认值。本次没有新增迁移，也不批量清空历史列。与修改前备份比较，`task_signature` 除注释外完全一致；历史审批与 BOM 快照继续使用原签名，来源、分工和版本变化仍使签名失效。

预览连接未返回此能力标识的后端时，受影响的审批、接收、分工编辑及任务制单入口只读，并提示需要配套后端；命令层再次阻止请求。查看内容、其他业务权限及登录审计继续沿用现有规则，未增加预览权限。

## 验证证据

日志位于仓库根目录的 `backups/apps/procurement-management/remove-task-owner-20261117-005732/`，截图位于本应用 `docs/evidence/product-responsibility/`、`docs/evidence/intake-layout/` 和 `docs/evidence/direct-purchase/`。

| 检查 | 结果与证据 |
| --- | --- |
| 前端单元测试 | 366 项通过，`frontend-unit-final.log`；最终责任分工定向 3 项另见 `frontend-responsibility-final.log` |
| 前端生产构建 | 通过，`frontend-build-final.log`；保留原有大资源包提示 |
| Django 检查及遗漏迁移 | `check` 通过，`makemigrations --check --dry-run` 无变化，`backend-check-final.log` |
| PostgreSQL 正向迁移 | 独立 PostgreSQL 17.4 完整执行本应用 79 项迁移至 `0079_workshop_aps`；不接触生产数据库 |
| 主回归 | 接单、部分接收、辅料制单、合同上传、采购合并及三级权限共 80 项；首次 79 项通过，新增历史兼容测试的金额夹具已修正，并在最终定向回归通过，原日志 `backend-tests.log` 保留 |
| 扩展回归 | 统一需求、工作台分类/分组、备料及 PostgreSQL 共 69 项；67 项通过，旧整单负责人断言修正后并发复测通过；另有一项既有迁移回退限制，见下文，`backend-extra.log` |
| 最终采购责任定向回归 | 6 项通过，覆盖能力标识、旧请求忽略、成品/BOM/委外制单、缺失分工、历史签名及保留已有采购负责人，`backend-responsibility-final.log` |
| 并发及代理 | 并发接收 2 项通过，`backend-concurrency-final.log`；代理身份下接收、成品制单按被代理人记录，`backend-proxy-final.log` |
| 浏览器 | 桌面 1440/1024 与手机 390 的审批、接收及旧后端保护 2 项通过，`browser-responsibility-final.log`；直接采购原前两项通过见 `browser-tests.log`，分人接收定向复测通过见 `browser-direct-final.log` |
| 紧凑及长内容布局 | 长内容单滚动区、吸顶表头、人员选择和错误保留通过，`browser-layout-final.log`；三行产品、只读记录、1440/1024/768/390 断点复测见 `browser-layout-short-pg-final.log` |

所有模拟写入使用独立数据库与回环测试 API。没有向生产业务、权限或历史数据写入测试记录。浏览器接收用例明确传入所选产品，不改变“有业务权限者可接收待办理产品”的现有规则。

旧 `PostgreSQLTests.test_upgrade_from_0001_preserves_both_platform_tables` 试图从当前版本退回 `0001`，在既有不可逆迁移 `0073_shared_supplier_relations.remove_supplier_scope` 报 `IrreversibleError`。本次不修改历史迁移，也不把该扩展用例计为通过；完整正向迁移、当前模型及本次业务回归单独核验。

现有共享表单增加了公司账套只读字段，布局测试因此改为检查产品分工首屏可见、可滚动访问备注及底部操作始终可见；只读审批记录允许只读账套输入。测试等待执行详情就绪后再打开菜单，避免初始节点切换关闭菜单的竞态。未据此修改页面布局。

## 预览、备份与发布边界

修改前确认 `backups/` 实际挂载 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。源码基线、校验摘要、回归日志及工作树差异保存在上述备份目录；其物理位置为 `/data/disk1/backups/mj_program_platform/apps/procurement-management/remove-task-owner-20261117-005732/`。

保留工作区同时存在的公司账套操作、工作台分组、车间及结算等其他开发修改；备份中的全工作树差异包含这些并行工作，不能整体反向应用来撤销本任务。

统一预览直接提供当前源码，已核对预览服务运行、页面返回 200 及责任分工兼容模块内容；公网预览入口保留登录验证。预览仍连接生产 API，完整新业务链使用隔离后端验证。后端及两个 worker 已随总账套版本配套更新，正式前端仍为上一版；无本次新增迁移或生产测试单据。

后端阶段已按根 `AGENTS.md` 核实新盘，备份源码、配置、数据库和运行镜像，三个服务健康及兼容检查通过。待用户确认预览后再发布前端，沿用[总账套阶段发布及回退记录](aggregate-ledger-20261117.md)，不覆盖后续真实数据。

## 技术债务和剩余工作

新增兼容债务为 [PM-TASK-OWNER-001](../TECHNICAL_DEBT.md)：历史列和签名输入暂留，优先级 P2。后续须在历史审批/BOM 引用可校验、调用方已退役且具备恢复备份后设计版本化迁移，不能直接删列或清空。没有放宽权限、数量、库存、幂等、归档或审计约束。

业务代码及兼容后端发布已完成；剩余为预览确认及前端正式发布。冻结后新增的“接收时调整产品采购负责人”不属于本次已发布后端，保留后续工作及能力标识兼容；前端上线前仍须复核最终候选范围。
