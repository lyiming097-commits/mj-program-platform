# 应用部门排序与设置清理发布

2026-11-19 02:40:27 UTC（北京时间 10:40:27）已正式发布 `department-order-20261119-v1`，用户本轮明确授权部署。

## 生效范围

- “应用部门设置”可在编辑状态调整部门顺序，排序按钮固定在左栏底部，统一保存，取消仍恢复草稿。
- 任务分配、标题 @、批量／转交、部门来源与接收、权限、交办视角、任务池来源及显示设置中的应用部门统一按保存的配置顺序列出。搜索、已选状态及权限裁剪不重排；个人画布位置独立保留。
- 移除旧“任务设置”，旧链接进入现有管理员设置；普通用户权限不变。
- 业务统一叫“应用部门”，设置中的平台组织来源叫“系统部门”，人员实际组织列叫“钉钉部门”。后台提示同步更新，兼容旧输入枚举。

基于上一正式版的冻结源码制作隔离构建，覆盖本轮已验证的任务系统前端及 7 个后台文件，沿用上一版共享依赖与运行配置。仅更新任务系统前端、API、timeline worker 三个服务；无数据库结构变化、无数据清理或初始化，不改部门配置、任务及个人画布。

## 备份与构建

发布目录：`backups/apps/task-management/department-order-release-20261119-hwYquh/`。

备份前确认指定 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。目录保存数据库 custom dump、切换前第二份 dump、附件、旧镜像、冻结源码、Compose 快照、校验摘要、切换脚本及验证证据。数据库归档清单及压缩包检查通过。

前端由 `scripts/frontend-release.py build --app task-management --env-file server.env.docker --source-root <发布目录>/build-context` 构建，公开配置预检通过，没有复制生产 Secret 到源码。新镜像：

- `mj_program/task-management-frontend:department-order-20261119-v1`
- `mj_program/task-management-backend:department-order-20261119-v1`（API／worker 共用）

正式配置仍使用原网关与入口；`server` 镜像标签在上线验证通过后同步到新镜像。没有重建无关系统容器或修改平台路由。

## 验证结果

- 冻结源码 483 项前端单测、5 条设置／排序／权限浏览器流程通过。
- 新后台镜像无网络隔离的 SQLite 测试 37 项通过，涵盖自定义部门、分配及交办；迁移差异检查为 `No changes detected`。本次没有新的 PostgreSQL 迁移，未以 SQLite 测试声称完成迁移演练。
- 候选与正式产物各通过 4 条模拟 API 浏览器流程：旧设置地址规范化、部门停启用与顺序保存，以及任务分配／@／详情、部门交办与池切换。浏览器未向生产写入测试数据。
- 正式三个服务健康；Django check 与 migrate --check 通过；API／worker 的 7 个后台文件摘要与冻结源码一致。
- 正式入口 HTML 与 51 个资源逐一比对摘要成功，上一版入口脚本继续可访问；未登录的部门设置与工作区 API 均返回 401。
- 生产只读事务核对发布前后应用部门配置及目录：12 个部门、revision 6，配置顺序与实际 sort_order 顺序一致，前后结果完全相同。
- 三个服务挂载一致，其他平台容器 ID 与启动时间保持；临时候选容器已清理。

证据位于发布目录 `evidence/`：`unit.log`、`backend-tests.log`、`browser-source.log`、`browser-candidate*.log`、`browser-published*.log`、`cutover.log`、`public-assets.json`、`readonly-before.json`、`readonly-after.json`、`published-settings.png` 等。构建保留既有大包提示，不影响本次排序及设置功能验证。

## 回退

上一版为 `department-disable-20261118-v1`。发布目录的 `cutover.sh` 保留失败自动回退逻辑，指向 `department-disable-release-20261118-Ex5m6u/release.override.yaml`；实际已完成上线验证，无需回退。

如后续需要回退，应在平台发布锁下使用保留的 Compose 快照及上一版 override，仅更新上述三个服务，并同步镜像标签。无 schema 变化，正常代码回退不覆盖数据库或用户新写入的内容。不要直接重复执行已经完成的 cutover 脚本，其上线前版本检查会拒绝重复发布。
