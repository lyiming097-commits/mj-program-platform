# 全局任务归档（2026-11-30）

已于本日随 `task-archive-audit-20261130-v1` 正式发布，迁移0092、前端、API和日期worker均已生效。发布核对另补齐共用摘要API的归档标记，见 [正式发布与验收](task-archive-audit-release-2026-11-30.md)。下文保留开发阶段的实现和验证记录。

## 行为

- 归档作用于任务本身。同一任务的本体、所有引用和并列窗口同步，不移动或删除任何节点。
- 仅已完成、已终止任务提供橙色“归档”按钮。按钮位于来源行右侧、重启右边，与重启沿用相同的悬停显示规则。
- 归档后卡片状态显示“归档”；原完成／终止边框、底色、勾选、划线和实际完成日期保留。阶段筛选和列表列归入“已归档”，不重复计入完成／终止列。
- “已归档”追加在阶段筛选末尾，所有新旧账号默认不勾选。旧全选偏好不会自动选中它；之后按原有用户＋视图偏好保存。两侧打开同一视图时同步选择，其他用户不受影响。
- 已归档仍可登记；“取消归档”恢复原完成／终止结果，重启清除归档状态并沿用原重启流程。
- 归档、取消归档权限沿用重启：发起方／负责方。纯管理员模式不额外授予这三种能力；外部任务也不自行取得本地操作权限。
- 独立“任务归档”快照模块保持原有规则；这里的全局阶段不创建或改写私人快照。

## 数据与接口

`TaskItem.is_archived` 保存全局状态，`workflow_stage` 继续保留完成／终止结果，用于原配色、完成时间、终态计算及取消归档。迁移 `0092_task_archival_state` 默认所有旧任务未归档，并以数据库约束禁止非任务或非终态记录归档。

任务序列化新增 `isArchived`，继续返回原 `workflowStage/workflowState`，归档时 `workflowStateLabel` 为“归档”。显示与筛选通过共用 `taskWorkflowDisplayState` 派生为 `archived`，卡片通过 `taskWorkflowCardMeta` 保留原终态颜色。

沿用 `POST /tasks/{id}/process-records`，新增 `task_archived`、`task_unarchived` 动作；仍校验身份权限、任务版本、阶段和组织版本，生成历史并递增任务及工作区版本。旧 `archived` 动作实际是“确认完成”，必须保持兼容，不可用来调用新归档。前端只消费服务端返回的授权动作；旧后台不提供新按钮。

直接 PATCH `isArchived/is_archived` 拒绝为 `WORKFLOW_ACTION_REQUIRED`。重复归档、不匹配的取消归档、过期版本和非终态动作拒绝且不写历史。普通标题等局部保存保留归档，真正重启时清除。归档历史使用独立 `archived` 状态，不能再按旧别名解释为“已完成”。

## 验证

- 644 项前端源文件单测通过，另 13 项视图列表／偏好测试通过。
- 隔离 PostgreSQL 实际执行迁移；109 项流程、权限、延期、私人快照及阶段夹具检查通过。补充 38 项归档、文档权限／转换／撤销和接收数据库检查通过（包含重复覆盖）。
- 新增统一预览浏览器验证通过：旧用户默认不勾选、两个窗格、本体与引用同步、两种终态配色、实际日期、按钮顺序／几何、取消归档、独立列表列、去重和重启；所有 API 使用拦截夹具，无生产写入。
- 既有卡片操作、公司／部门关系筛选、双窗自动接收共 22 项浏览器检查通过。
- `makemigrations --check --dry-run`、任务目录 `git diff --check` 通过。
- 使用正式公开配置和隔离源码执行 `scripts/frontend-release.py build --app task-management --env-file server.env.docker --source-root /tmp/task-global-archive-build-aGONLO`，构建通过。共享依赖、工作台采用正式冻结基线，没有混入其他 AI 的工作台改动。保留已有大分包警告（TaskWorkspace 约 597 kB）。

初次新增测试的 Node 别名依赖及 HTTP 409 断言已修正；扩展后端回归首次缺少共享 `platform_auth` 挂载，补齐隔离挂载后 38 项全部通过。浏览器颜色比较统一到未悬停状态，避免把原有悬停加深误判为归档改色。

最新视觉证据：`/tmp/task-global-archive-VnPd3S/archived-both-panes.png`、`archived-card.png`、`final.png`。日志：`/tmp/task-archive-unit.log`、`/tmp/task-archive-backend.log`、`/tmp/task-archive-documents.log`、`/tmp/task-archive-browser-geometry.log`、`/tmp/task-archive-regression-browser.log`、`/tmp/task-archive-build.log`。

## 发布边界

开发阶段仅更新源码、统一预览及隔离验证。后续正式发布已完成新盘备份、数据库副本演练、迁移0092和前端／API／日期worker配套更新；同批全部任务主树补齐和移除独立交办入口一并生效，完整证据见上方发布记录。
