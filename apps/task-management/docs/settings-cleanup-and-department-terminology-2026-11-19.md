# 设置清理与部门术语

设置清理与部门术语已于 2026-11-19 北京时间 10:40:27 随 `department-order-20261119-v1` 正式发布，后台提示同步生效，见 [发布与回退](department-order-release-2026-11-19.md)。继续保留应用部门列表排序、编辑草稿与底部固定按钮；下文为开发期验证记录。

## 部门名称

| 显示名称 | 含义与位置 |
| --- | --- |
| 系统部门 | 平台后台维护的组织目录，在设置中用作管理员授权或应用部门成员的来源，可包含下级系统部门。 |
| 钉钉部门 | 人员的实际组织归属，显示在权限成员表、应用部门成员表与人员选择列表中，替换旧“所在部门”列名。 |
| 应用部门 | 任务系统自行维护的业务部门，使用独立主管与成员配置；任务分配、业务视图、来源、任务池、交办和业务权限均使用此名称。 |

系统部门与应用部门是两种部门模型；“钉钉部门”是人员真实组织归属的展示名称，不新增第三种部门模型。应用部门主管的说明改为按应用部门设置生效，避免与钉钉组织岗位混淆。

固定视图改名为“应用部门任务”，旧服务返回固定视图 ID `department` 时由前端规范名称；用户自定义视图名称、实际部门名称保持。后端业务提示和权限来源标签同步调整，存储字段、ID、枚举、成员与授权关系均不变，不新增迁移、不修改生产数据。历史迁移、存储模型内部 choices 和旧中文输入别名保持兼容。

## 移除旧任务设置

删除旧侧栏入口、旧页面及独立状态、标签权限编辑器、相关请求和未使用的 API 包装函数、样式。业务仍用到的标签数据、任务标签功能与后端历史接口继续保留。

现有管理员“设置”保留“权限分配／应用部门设置”。旧链接使用地址替换规范到现有页面：

- `/task-management/settings/` 与 `?tab=departments` 进入 `/task-management/settings/permissions/?tab=departments`。
- 旧 `?tab=tags` 进入 `/task-management/settings/permissions/?tab=permissions`。
- 无尾斜线及浏览器历史跳转同样兼容；普通用户仍显示无管理员权限，不请求管理数据。

## 验证范围

浏览器使用全模拟业务 API 与隔离上下文，不写生产任务、权限或部门配置。验证覆盖设置旧链接、管理员与普通用户边界、草稿保护、部门列表排序、主管／成员／排除来源、停启用、部门分配、画布显隐、权限及来源导航。

- 前端构建通过：`/tmp/task-settings-cleanup-final-build-20261119.log`。
- 前端 `src/*.test.js` 481 项单测通过：`/tmp/task-settings-cleanup-final-unit-20261119.log`；API 与来源 27 项定向复测通过：`/tmp/task-settings-final-unit-20261119.log`。
- 设置与部门浏览器：`/tmp/task-settings-cleanup-browser-20261119.log`，旧选择器修正后复测见 `/tmp/task-settings-cleanup-recheck-20261119.log`、`/tmp/task-settings-navigation-final-20261119.log`、`/tmp/task-settings-source-navigation-final-20261119.log`。
- 后端 37 项部门配置、分配、交办测试通过：`/tmp/task-settings-cleanup-backend-20261119.log`。使用无网络隔离容器、只读源码、SQLite 内存数据库，未执行 PostgreSQL 或生产写入验收。
- 人工检查设置与应用部门页面截图，1440 宽度下标签、表头和来源正常；截图目录 `/tmp/task-custom-departments-ui-IDYGIz/`、`/tmp/task-settings-navigation-jW4YIK/`。

首批 12 条浏览器流程中 10 条通过；另外两条为旧选择器，修正后均通过。最终设置导航、部门设置／排序及完整双窗口来源导航复测通过，来源导航截图 `/tmp/task-personal-regression-LhZ5ys/`。没有因测试修改任务池布局或归档业务规则。统一预览健康检查正常。

来源导航的旧浏览器用例同步适配当前交办模块的任务池选择按钮和归档快照响应，不为旧用例改变业务行为。部署后才能使后端新提示在正式 API 生效；当前统一预览直接读取前端工作树。
