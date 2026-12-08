# 脑图边界修复与验证记录

范围：任务管理 1。保持现有页面布局和操作方式；任务系统 2.0、一步撤销不在本轮修改范围。

## 已实现

1. 重启任务从当天开始新执行轮次，清空预计完成日期、回到进行中；保存旧执行区间，完成后至重启前的空档不再出现任务。旧数据由 `0052_task_timeline_history` 按处理记录回填。
2. 硬复制读取粘贴时的最新内容，保留附件、负责人、确认设置等业务内容，流程从头开始，不复制旧完成状态、处理过程和审核申请。引用保持共享。
3. 日期全级复制／引用按当天有效逻辑子树取范围，折叠不影响，已结束或尚未出现的任务不混入。
4. 交办入口与日志位置区分身份，复制交办入口不再串入日志位置下级。
5. 无关任务改派后，过期的辅助 `dayTaskIds` 不再阻塞其他任务移动／复制；来源、目标仍须通过权限与个人工作归属检查。响应会通知前端清掉失效队列项。
6. 双屏同步日期结构版本，保护正在编辑的草稿及登录身份；仅结构变化不触发两个工作区全量刷新。
7. 历史任务支持跨月份搜索定位；原有固定目录与日期搜索保留。
8. 个人工作详情关联列表和角标统一按当前日期实际任务卡片统计、定位。普通树混合路径保留全部任务和标签祖先。可映射的本人旧个人位置转到日期卡片，不能映射的位置明确标记。
9. 标签形态仍可共享标题内容，但不计入任务卡片关联数，不可绕过最后一个任务卡片的移除保护。标签只有删除；任务保留移除位置／删除任务两种含义。
10. 日期结构操作历史记录操作人、生效日期范围、前后路径及排序／形态变化。私人整理历史按用户隔离，避免同一任务和不同类型标签 ID 相同造成串记录。

权限继续使用当前服务端授权；本轮没有新增逐节点 ACL，也没有放宽跨视图读写权限。

## 验证

- 112 项相关后端用例在隔离 PostgreSQL 中通过，覆盖复制、引用、移动、删除、日期继承、重启和迁移回填。
- 52 项前端逻辑用例通过，覆盖历史日期、未来待开始状态、跨月搜索、关联路径、剪贴板身份及既有日期投影规则。
- 浏览器使用真实 Vue 组件及模拟 API，验证当天关联详情跳转、双屏结构同步、跨月搜索、移除／全局删除、复制／引用／转换与日期选择。没有向生产写入测试任务。
- 新镜像构建、Django 系统检查、`makemigrations --check --dry-run`、差异空白检查通过。
- 数据库备份：`backups/apps/task-management/task-management-db-20261013-005913.dump`。恢复到隔离 PostgreSQL 后演练 `0051 → 0052`，26 张应用表原有内容／树结构保持，4 个任务恢复重启区间；仅相关任务开始日期、版本和工作区版本按迁移规则更新。

## 扩大回归中已有的失败

`TaskDomainTests` 在本轮代码和部署前旧镜像（`1901c37b68a1`）中均出现同样的 9 项失败，无本轮新增失败。它们不是本轮全部通过的依据，也未为消除报错修改业务逻辑：

- `test_assignee_patch_rejects_inactive_employee_without_mutation`
- `test_category_patch_same_parent_uses_tree_structure_permission`
- `test_category_relative_creation_rolls_back_when_anchor_is_outside_container`
- `test_category_relative_to_nested_task_is_rejected_without_mutation`
- `test_department_workspace_aggregates_without_id_and_rejects_unauthorized_explicit_id`
- `test_direct_task_create_requires_manage_but_subtask_mismatch_is_rejected`
- `test_task_node_move_rejects_hidden_target_parent_without_moving_source`
- `test_undo_task_node_remove_restores_node_and_promoted_children`
- `test_workspace_exposes_fixed_projection_roots_even_when_empty`

这些断言涉及旧预计日期默认值、标签授权／定位、部门返回字段、错误码及最后位置保护，需要单独核对测试契约。本轮未进行真实多用户登录端到端和大规模并发压力测试。

## 部署结果

2026-10-13 09:08（北京时间）完成目标前后端部署：

- 后端镜像 `fa68a8347aa8`，前端镜像 `8daa4335f9ba`，页面脚本 `index-C7GTvyuV.js`。
- 迁移 `0052_task_timeline_history` 已执行；线上 4 个重启任务区间校验通过。
- 页面与脚本 HTTP 200；live、ready 返回正常，前后端容器均 healthy。
- PostgreSQL 容器未重建或重启，任务系统 2.0 未部署。
- 旧 Compose 在重建容器后出现依赖服务查找错误，已核对目标新容器并单独启动后端，迁移及健康检查通过。
- 临时隔离演练容器在验证后清理，原数据库备份保留。

## 跨日顺延补正（2026-10-13 09:46，北京时间）

- 未完成任务（含待确认）从历史日期移出，保留今天和已开始的未来计划；标签结构及存储的日期位置保留，不删除业务数据。
- 每轮完成／终止只保留最终显示日；重启后保留之前的完成日，新的执行轮次继续顺延。未来安排提前完成仍保留原安排日。
- 前端画布、搜索和关联计数，以及后端复制／引用范围统一按上述日期规则判断。旧日标签的全级复制不会夹带已经顺延的任务。
- 35 项前端逻辑、33 项隔离 SQLite 后端用例通过；3 项真实 Vue／模拟 API 浏览器用例通过，包含不中断页面的午夜顺延、完成日保留、刷新、跨月搜索和关联计数。没有向生产写入测试任务。
- 无模型或迁移变化，线上 migration 检查通过。部署前备份 `backups/apps/task-management/task-management-db-20261013-014434.dump`。
- 已更新后端 `cddbf36fdaa1`、前端 `342095c71a8d`；脚本 `index-D3Qiq4xO.js`。页面、脚本、live／ready 均返回 200，前后端容器 healthy，数据库容器未重启。
- Compose 的 `--no-deps` 仍在重建后报依赖服务查找错误；核对数据库和 Redis 均健康后，单独启动已创建的新后端容器完成部署。
