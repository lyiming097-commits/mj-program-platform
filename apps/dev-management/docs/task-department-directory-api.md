# 任务部门目录接口

`GET /api/dev-management/directory/employees` 继续要求登录和现有 `directory.view` 权限。

可选参数：

| 参数 | 含义 |
| --- | --- |
| `includeExternal=true` | 沿用原规则附带本业务范围的外部人员 |
| `includeDepartments=true` | 额外返回 Auth 当前启用部门的最小树形结构 |

响应的 `items`、`count`、`orgRevision`、`directorySource: "auth"` 保持兼容。未传 `includeDepartments=true` 时不增加 `departments` 字段。传入时新增：

```json
{
  "departments": [
    {
      "deptId": 1,
      "name": "总部",
      "parentDeptId": null,
      "order": 0,
      "pinyin": "zongbu",
      "pinyinInitials": "zb",
      "children": []
    }
  ]
}
```

上例仅说明结构，不是业务默认数据。子项使用相同字段，`deptId` 使用 Auth 原始稳定标识。兄弟部门按组织排序值排列，相同排序值保留快照次序，不披露管理者、电话等管理信息。

员工与部门使用一次 `get_auth_organization_snapshot` 的同版本结果；跨 Auth 分页或接口版本变化由现有组织客户端重读。受限人员目录仍仅返回可见项目参与者；部门裁剪为这些可见员工的直属部门及其启用祖先，不返回其余兄弟或后代，也不扩大任务范围。异常祖先环不返回为有效组织层级。外部人员不参与组织部门裁剪。

Auth 不可用时沿用 `AUTH_ORG_UNAVAILABLE` 和相应错误状态，不返回按名称猜测的目录。没有部门返回空数组，不创造部门。没有此接口权限仍返回 `403`，该参数不提供管理员目录访问权。

## 桌面任务筛选约定

部门多选只调整已有可见任务的展示，不写入后端，不新增数据库字段或迁移。选择一个部门包含全部后代，空选择表示全部可见；失效 ID 保留，不能静默视为全部。

按任务 `assigneeUserId` 查找当前员工的 `departments`，取成员关系顺序中第一个有效且匹配范围的直属部门。一个任务不因多部门或范围重叠重复出现。缺失稳定用户 ID、离职或无有效部门的负责人进入“未指定部门”；外部 ID 进入“外部人员”。虚拟选项独立于组织部门 ID。个人筛选和小于 768px 的原行为保持不变。
