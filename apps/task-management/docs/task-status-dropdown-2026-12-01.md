# 状态选择下拉多选

状态：统一前端预览，未正式部署。

原右上角横向阶段条统一改为 `状态选择（N）`，展开后按原顺序竖向排列原生复选框，保留全选、阶段配色和即时筛选。N只计算实际选中的状态，不含全选。原账号／视图记忆、同视图双窗同步及“我负责的”禁选未分配保持；未分配被禁选时不计入数量，也不能被全选恢复。

公司、部门、个人及自定义脑图和它们的列表模式共用 `TaskWorkflowFilter`。复用平台选择器外框，菜单使用浏览器原生popover顶层，避免被画布或卡片浮层裁剪；连续多选保持打开，点击外部、再次点击入口、Esc或离开视图关闭。支持Tab、空格、上下箭头和Home／End；Esc回到入口。小窗口菜单内部滚动，不缩放脑图。原有任务合集的独立单选筛选不改变语义。

## 验证

- 显式 `server.env.docker` 构建通过，原有大包提示保留。
- 33项阶段筛选及偏好单测通过。
- 统一预览公司／部门浏览器回归通过：数量0／6／7／8／9／10、全选／半选／清空、连续多选、竖排、外点及入口关闭、键盘焦点、小窗口滚动、视图切换、关系筛选和刷新记忆。证据：`/tmp/task-view-relations-QjQMba/`。
- 统一预览个人双窗口归档回归通过：勾选归档后另一窗同步，完成／终止视觉保留，其他流程不变。证据：`/tmp/task-global-archive-ZI9O41/`。
- API均由浏览器脚本隔离，无真实任务读写；未修改工作台、共享平台包、后台或生产数据。
- 原源码备份：`backups/apps/task-management/task-status-dropdown-20261201-kpb03f/`，写入前已核验新盘XFS与UUID。

## 同轮转交报错诊断

后续用户明确要求修复，后台源码已完成修改与隔离验证，待正式部署；见 [转交修复记录](task-transfer-context-fix-2026-12-01.md)。下文保留首次只读诊断边界。

用户截图管理员模式开启，转交提示“没有编辑此任务的权限”。源码与正式容器的 `task_views.task_item` 同一校验存在不一致：当普通 `can_edit_task` 为false，独立转交权限分支只允许负责人字段以及 `version/revision/orgRevision/operationId`；脑图客户端的 `currentWriteContext → mapWriteContext → taskApi.updateTask` 同时提交 `documentStorageVersion/mapVersions/taskVersions`，导致字段集合判断失败，尚未判断 `can_transfer_task` 就返回 `TASK_EDIT_FORBIDDEN`。

这不是要给管理员普通内容编辑权。后续修复应正确区分任务修改字段与文档版本上下文，保留转交权限、目标有效性、任务版本和文档并发保护。当前只读检查了源码及正式容器，没有代用户转交真实任务，也未修改后台。
