# 个人工作纳入规则（2026-10-12）

## 实施范围

- 自己固定个人工作内创建的任务持续保留，负责人改派或清空不改变创建来源。
- 公司、部门、自定义视图（含自己的）和他人的个人工作均属于外部；外部任务只在当前负责人是自己时纳入，并显示在“他人交办”，本人发起也适用。
- 创建来源由服务端保存为 `TaskItem.personal_work_owner_id`；客户端不能修改，移动及引用不改变，独立复制采用新目标来源。个人整理不改变任务内容权限。
- 工作区、日期写入及前端即时投影使用一致规则。已有日期结构、顺延和完成截止行为保留，无界面布局或操作方式变更。
- 补充拦截：转交后旧日期引用不能继续修改任务标题；关联任务改名在 PostgreSQL 只锁任务本表，避免 nullable join 的 `FOR UPDATE` 错误。

## 数据迁移

备份：`backups/apps/task-management/task-management-db-20261012-101213.dump`，正式备份工具已验证归档。

在独立 PostgreSQL 17 容器、无外部网络的环境恢复备份并应用 `0051_personal_work_creation_source`：

- 比较 26 张应用表迁移前后的全部原有字段，逐项摘要一致，任务内容、负责人、真实位置、日期快照与日志均保留；工作区版本仅增加一次。
- 活动真实任务 205 条：33 条内部创建、172 条外部创建。活动纯标签 450 条：55 条内部、395 条外部；标签来源保留给后续首次转任务使用。
- 唯一没有普通树位置的活动任务具备时序创建审计，正确纳入来源回填。
- 来源优先读取创建审计，兼容旧标签创建记录、移动前快照与同期未移动的原始位置；后加引用不是创建证据。

## 验证

- 91 项隔离 PostgreSQL 检查全部通过：来源判定、自建视图来源、伪造来源字段、当前负责人关系、引用／独立复制、旧来源回填、日期快照、转换、重命名、移动、历史／未来日期、并发版本及应用权限／代理规则。
- 48 项前端单元检查通过：来源分组、纳入与退出、共享任务投影、日期继承、完成截止及 API 归一化。
- 新浏览器场景 `frontend/tests/personal-work-source.browser.test.mjs` 通过：内部任务出现在日志；自建视图和别人的个人工作任务进入来源分组；仅可见而非负责的外部任务不出现；在原有负责人选择器中改派外部任务即时退出，内部改派仍保留，刷新结果一致。
- Django check、模型迁移一致性检查、差异空白检查、前端生产构建及前后端镜像构建通过。

扩大到 309 项后端检查时，还发现 9 项旧失败。使用部署前后端镜像 `c4977f6ab759` 在另一隔离数据库逐项复现相同失败；本轮不改其业务规则或既有断言，也不声称完整回归通过：

| 用例 | 旧版与本轮相同差异 |
| --- | --- |
| `test_assignee_patch_rejects_inactive_employee_without_mutation` | 旧断言仍期望默认预计完成日期，当前为留空 |
| `test_category_patch_same_parent_uses_tree_structure_permission` | 旧标签路径拒绝写入 403 |
| `test_category_relative_creation_rolls_back_when_anchor_is_outside_container` | 双父级校验先返回 400，而非旧断言 409 |
| `test_category_relative_to_nested_task_is_rejected_without_mutation` | 位置不存在返回 404，而非旧断言 400 |
| `test_department_workspace_aggregates_without_id_and_rejects_unauthorized_explicit_id` | 返回值已包含个人部门摆放字段 |
| `test_direct_task_create_requires_manage_but_subtask_mismatch_is_rejected` | 旧标签授权路径返回 403 |
| `test_task_node_move_rejects_hidden_target_parent_without_moving_source` | 错误码已细分为 `TASK_NODE_MOVE_FORBIDDEN` |
| `test_undo_task_node_remove_restores_node_and_promoted_children` | 最后一个任务位置不允许单独移除，返回 409 |
| `test_workspace_exposes_fixed_projection_roots_even_when_empty` | 旧部门根创建权限断言与当前规则不一致 |

## 部署

已更新 `task-management-backend` 和 `task-management-frontend`。线上 `0051` 迁移成功，来源统计与演练一致；页面、JS/CSS 及 live/ready 接口均为 200，前后端和数据库容器均 healthy。

- 后端镜像：`a66a8a90bdbf`；前端镜像：`73aba6308e44`。
- 前端资源：`index-D71-tm_s.js`／`index-B0Q6N3Hv.css`，已确认 JS 包含新来源判定字段。
- 原数据库启动时间仍为 `2026-10-04T08:14:04.278296603Z`，未重启数据库或其他应用。
- 本机 Compose 2.5 在完成后端重建后报已有的依赖查找错误 `no such service: task-management-postgres`；核对新容器镜像后启动该容器完成部署，未修改共享 Compose 或其他服务。
- 本次无外部网络的临时 PostgreSQL 演练容器已删除；生产数据库保留，演练数据可从上述备份重新恢复。
