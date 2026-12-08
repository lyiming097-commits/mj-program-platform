# 项目节点任务分组

桌面项目详情支持节点内自定义分组；分组不是模板节点标签，也不影响独立任务页的分组。

## 读取

项目详情及节点响应增加只读 `taskGroups: [{id, name, sortOrder}]`、`taskLayoutVersion`。任务增加只读 `taskGroupId`，`null` 表示未分组。卡片摘要不附带分组明细。

`GET /api/dev-management/projects/{projectId}/stages/{stageId}/task-groups` 返回 `{ok, taskGroups, taskLayoutVersion, items}`；`items` 是当前节点全部未删除任务。沿用项目可见范围和 `project.view`。

布局版本是服务端计算的摘要，涵盖分组定义及顺序、全部有效任务 ID、归属、排序、完成分区、完成时间与完成区手动顺序。普通内容修改不改变布局版本；任务创建、删除、换节点或完成状态变化会使旧布局失效。

## 分组维护

- `POST .../task-groups`：`{name, layoutVersion}` 创建分组，追加到末尾。
- `PATCH .../task-groups/{groupId}`：`{name, layoutVersion}` 重命名。
- `DELETE .../task-groups/{groupId}`：JSON 请求体 `{layoutVersion}`。任务按原相对顺序追加到未分组的未完成／已完成区域，不删除任务。

名称去除首尾空白后必填，最多 128 字，同节点唯一，保留名称“未分组”不可使用。不同节点可以同名；分组只能用于其所属节点。

## 原子布局保存

扩展 `POST .../tasks/reorder`，新请求提交：

```json
{
  "layoutVersion": "读取返回的版本",
  "taskGroups": [
    {"id": null, "taskIds": [101, 102], "completedTaskIds": [102]},
    {"id": 10, "taskIds": [103], "completedTaskIds": []}
  ]
}
```

数组首项必须是未分组，其他项顺序即分组顺序，空组也必须提交。完整覆盖当前节点有效任务，每个任务只出现一次。各组内部未完成在前、已完成在后；`completedTaskIds` 必须与该组任务数组的完成后缀一致。固定任务可以换组，状态、标题、日期、完成时间、附件和固定属性不被布局接口修改。

成功返回与读取相同的完整布局。版本失效、任务或分组缺失、重复、跨节点以及完成分区不符返回 `409 / TASK_LAYOUT_CONFLICT`；同名返回 `409 / TASK_GROUP_NAME_CONFLICT`。前端保留原布局和表单，显示刷新入口，刷新后由用户核对并重新操作，不自动重试。

省略 `taskGroups` 的旧 `taskIds`／`completedTaskIds` 请求继续沿用原规则，保留分组归属；响应兼容增加最新布局信息，手机排序后切回桌面可继续操作。普通任务 PATCH 不能写入 `taskGroupId`；任务详情及创建、更新、删除响应附带最新 `taskLayoutVersion`，供当前节点缓存更新。

## 权限、事务与兼容

分组写入和原子布局保存复用项目内容编辑权限，不授予任务执行者额外权限。项目先加锁，再锁分组和任务；变更与审计在同一事务，任一步失败整体回滚。读取布局响应在项目锁内取一致数据；身份变化或节点切换后的旧响应不得应用。

迁移 `0080_project_task_groups` 新增分组表和任务可空关联，不回填历史业务内容。现有任务保持未分组；普通编辑、手机排序不清除归属。模板同步保留存续任务的归属，新任务默认未分组，分组变更使旧同步预览过期；原安全删除规则不变。

手机保留原平铺表格、排序及入口。生产后端未接入时，预览明确提示“分组功能尚未接入当前后端，修改未保存”，不发起分组写入，不伪报成功。正式迁移须在发布确认后执行，并保留数据库备份及旧镜像。
