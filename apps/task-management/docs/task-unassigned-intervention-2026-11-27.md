# 未分配任务不能发起领导介入

状态：北京时间 2026-11-27 10:55，已随 `task-admin-20261127-v1` 配套发布前后端。无新迁移或生产测试写入，详见 [正式发布记录](task-administrator-mode-release-2026-11-27.md)。下方保留实现阶段记录。

## 问题与规则

未分配任务的“领导介入”原先只限制普通发起方／接收方，管理员条件位于限制外。正式后端同样允许管理员提交申请，不只是前端显示问题。旧卡片测试没有模拟真实接口的 `canTransferTask: true`，被前端旧兼容分支提前拦住，未覆盖管理员实际按钮组合。

本次统一为：未分配任务不能新建领导介入申请，管理员和发起人兼管理员均受限。分配、登记、直接完成／终止仍按既有角色权限判断。已分配给个人或部门的任务保持原有介入规则。

## 实现边界

- 后端 `task_deadline_workflow.available_actions` 把 `acceptance_state(task) != "unassigned"` 放在全部角色条件之外；摘要、详情的可用动作及介入元信息共用此判断，提交接口在锁内复核同一能力。
- 使用现有分配状态计算，兼容部门负责人及仅存在于 `TaskAssignee` 的历史人员分配；不以某一个人员字段为空判断未分配。
- 前端 `taskAllowedProcessActions` 统一过滤未分配任务的 `intervention_requested`，覆盖 API 规范化、各卡片、详情及提交入口；旧后端返回多余能力时也不显示该操作。只缩减能力，不根据阶段新增权限。
- 无数据库迁移，不取消或改写历史介入申请，不修改工作台页面及共享平台组件。

## 验证

- 修复前新增回归成功复现：管理员能力包含介入，直接提交返回 201；前端真实权限组合仍显示介入。日志：`/tmp/task-unassigned-intervention-before-backend-20261127.log`、`/tmp/task-unassigned-intervention-before-frontend-20261127.log`。
- 后端角色／撤回／接收／延期／介入模块共发现 73 项，67 项通过，6 项 PostgreSQL 并发测试在 SQLite 环境跳过。测试运行于无网络、源码只读挂载的独立容器及内存数据库，不连接生产数据库。新增检查覆盖管理员、发起人兼管理员、历史接收标记、直接请求 403 且任务／版本／申请／处理记录／审计／幂等记录不变化，以及部门和关系表人员分配的正常介入。日志：`/tmp/task-unassigned-intervention-backend-20261127.log`。
- 前端工作流、卡片呈现和 API 规范化共 64 项单元测试通过。日志：`/tmp/task-unassigned-intervention-frontend-20261127.log`。
- 浏览器回归通过，覆盖树节点、任务池、列表、详情卡片、时间看板、交办看板；保留原各阶段来源及接收检查，新增六类卡片各两种管理员身份组合，验证可分配时仍隐藏介入、其他授权按钮保留。全部业务请求拦截，无生产业务写入。日志：`/tmp/task-unassigned-intervention-browser-20261127.log`，截图目录：`/tmp/task-card-unassigned-YrOx5h/`。
- 前端验证构建通过：`/tmp/task-unassigned-intervention-build-20261127-I8MRCC/`，日志：`/tmp/task-unassigned-intervention-build-20261127.log`。此目录只用于开发验证，不作为生产发布产物；正式部署须重新按生产配置构建。
- 统一预览入口返回 HTTP 200。预览仍连接正式 API，因此后端的强制拒绝需后续配套发布才在正式接口生效。
