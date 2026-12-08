# 项目内管理权限与指派目录

项目负责人、显式成员、有效任务执行人，以及按既有组织规则继承这些范围的主管，对所属项目拥有完整管理权限。普通参与者的 Session 不增加 `project.edit`、`task.edit` 或 `template.manage` 全局能力，所有写入仍校验目标项目。

## 项目和任务

项目列表卡片及详情的 `access` 新增 `canManage`；有项目管理范围时，`canEdit`、`canEditContent`、`canManageLifecycle`、`canDelete` 和 `canManageParticipants` 同时为 true。项目创建仍要求全局权限。项目字段、产品关联、可见需求关联、成员、节点、成果、附件、推进、回退、暂停／恢复、删除及模板同步开放给项目管理者，业务校验不变。

固定任务返回 `access.canManage=true`，允许修改负责人、日期、详情、进展、状态及风险。直接删除仍返回 `409 FIXED_TASK_CANNOT_BE_DELETED`；直接改变已有任务的固定属性返回 `409 TASK_FIXED_ATTRIBUTE_IMMUTABLE`。非全局管理者不能直接新建固定任务，结构变化使用模板同步。

重新指派、清空或删除最后一个任务后，下次请求重新计算权限；其他任务、当前负责人或显式成员关系仍有效时保留权限。任务自动参与不会写入显式成员表。外部人员不产生登录权限。共享需求、共享附件和版本主干仍执行各自授权。

## 人员目录

`GET /api/dev-management/directory/employees?purpose=assignment` 向具有全局或至少一个项目管理范围的用户返回完整有效员工候选，仍使用 Auth 启用部门、在职及账号启用过滤。返回已有 `items`、`count`、`orgRevision`、`directorySource`，员工仅含 ID、姓名、头像、拼音及最小部门信息，不含电话或组织管理资料。

`includeExternal=true` 附加全部未删除外部人员；`includeDepartments=true` 返回同一快照的最小部门树。项目成员仅接受内部员工，保存成员继续校验 `orgRevision` 并在变化时返回 409。新增的项目内指派权限校验目标内部员工仍在当前有效目录；外部人员沿用加锁校验。历史未变更绑定可以正常保存。

省略 `purpose` 保持原有可见范围裁剪；非法用途返回 `400 INVALID_DIRECTORY_PURPOSE`，无指派资格返回 403。筛选与指派缓存独立，指派候选不扩大任何任务或项目查询结果；身份切换清理两类缓存并拒绝过期响应。

## 模板读取和同步

`GET /api/dev-management/templates?projectId=<id>` 及 `GET /api/dev-management/templates/<templateId>?projectId=<id>` 校验目标项目的管理权限，只返回启用的同类型模板。参数非法返回 400；目标不存在或超出范围返回 404。省略 `projectId` 保持原模板读取权限，所有模板写入仍要求全局模板管理能力。

`POST /projects/<id>/template-sync/preview` 和 `POST /projects/<id>/template-sync` 按目标项目管理权限开放，沿用预览凭证、组织外的模板版本校验、冲突跳过和执行记录保护；不修改来源模板。预览后撤权会在提交时重新拒绝。桌面项目详情的同步入口只操作当前项目，复用已有同步弹窗。

本次没有数据库字段或迁移，先进行隔离后端验证和统一前端预览，再经确认配套发布。

项目范围新建硬件／软件需求和追加关联见 [功能需求管理接口](project-requirements-management-api.md)。同样按目标项目管理权限校验，普通需求页的全局创建权限不变。
