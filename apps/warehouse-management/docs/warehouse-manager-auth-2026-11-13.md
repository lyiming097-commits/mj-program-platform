# 仓库负责人接入 Auth

## 正式发布（2026-11-13）

用户确认后已正式发布本轮固定前端镜像 `mj_program/warehouse-management-frontend:manager-auth-20261113T085745Z`，后台及 worker 的 `WAREHOUSE_MANAGER_AUTH_REQUIRED` 均为 `1`，worker 保持 `DJANGO_DEBUG=0`。仓储当前待发布修改、既有焦点和单一加载提示修复一并包含。

发布记录：`.runtime/warehouse-manager-auth-publish-20261113T092415Z/`；配置、源码、镜像及数据库备份：`backups/apps/warehouse-management/manager-auth-publish-20261113T092415Z/`。已再次核验备份盘 UUID、镜像配置 ID 和数据库归档可读取性。仅定向切换仓储三个服务，保留 PostgreSQL 容器及数据卷。

上线核对：服务健康，六页和正式静态资源正常，匿名页面跳转 Auth，目录及物料 API 拒绝匿名请求。进程内只读验证确认强校验开启、仅姓名负责人被拒绝，实时 Auth 返回 141 人、组织版本 5180，精确 ID 回显正常。切换前后 72 张业务表内容一致，分类 152 条、物料 32,284 条。

正式静态资源浏览器回归合计 3 项通过，覆盖 1440×960、1024×768：六页、刷新、焦点、同名人员、前导零、单一加载动画及未保存保护。业务 API 使用隔离模拟身份和数据，真实匿名登录保护单独验证；未使用真实登录业务会话，未向正式业务库写入。初次验收脚本未等待放弃提示完全关闭，补齐等待后受影响用例通过，未改动应用代码。

以下保留实现和预览阶段记录。

“设置 → 通用设置 → 仓库设置”的负责人仅能从 Auth 实时搜索选择。候选只含 Auth 可见范围内的在职、启用人员，支持姓名、人员 ID、姓名全拼及首字母搜索，显示姓名、部门和字符串 ID 以区分同名人员。选择框每次打开重新查询，不把人员目录复制到仓储数据库，也不触发钉钉同步。

旧的手填姓名保留显示，不按姓名自动匹配。新版页面编辑保存前必须选定有效 Auth 人员；新增仓库不再默认填写“管理员”。使用已有 `managerUserId` / `managerName` 字段，无新增模型或迁移。选择负责人不会授予 App 管理员、公司或其他业务权限。

## 接口

`GET /api/warehouse-management/directory/employees` 要求登录并具有当前有效身份的仓储管理员权限，与仓库维护一致；代理继续使用被代理人的有效权限。目录遵循 Auth 启用部门裁剪，不依据仓储公司名称推断人员所属范围。

参数：`q` 为搜索词，`page` 从 1 开始，`pageSize` 默认 20、上限 100；`userId` 精确回显当前负责人，ID 保留前导零；后续分页可传 `orgRevision`。响应为 `items`、`pagination: {page,pageSize,total}`、`orgRevision`，人员仅返回 `userId`、`name`、`pinyin`、`pinyinInitials`、部门 ID/名称，不返回手机号等管理资料。响应使用 `Cache-Control: no-store`。

后端复用现有内部服务凭据访问 Auth `users/search` / `users/departments`。保存负责人时再次精确校验 ID，忽略客户端提供的姓名并采用 Auth 当前姓名；空 ID、无效、离职、停用及不可见人员均拒绝。仅更新仓库状态等不涉及负责人的 PATCH 不重新绑定历史负责人。Auth 失败返回错误且整笔保存回滚，不降级到手填或本地名单。

常见错误：`WAREHOUSE_MANAGER_REQUIRED`（400）、`WAREHOUSE_MANAGER_UNAVAILABLE`（400）、`AUTH_ORG_UNAVAILABLE`（503）、`ORG_REVISION_CONFLICT`（409）。翻页遇到组织版本变化时丢弃旧页并重新读取第一页；人员草稿不随查询词变化而被清除。异步查询丢弃过期响应，保存仍由后端重新核实。

## 分阶段运行（预览记录）

代码的 `WAREHOUSE_MANAGER_AUTH_REQUIRED` 默认值为 `1`。本次后台先行、前端待预览确认，manifest 在该阶段为后台及 worker 显式设置 `0`，以兼容旧正式前端只发送姓名的请求。**即使为 0，只要请求携带 `managerUserId`（包括空值），仍必须通过 Auth 校验**；已绑定 ID 的旧版姓名更新也不能覆盖 Auth 姓名。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=warehouse-management>。预览保留原登录、预览资格、业务权限和操作审计，连接正式 API。该预览阶段正式页面保留原镜像，现已按用户确认完成正式切换。

确认后将 manifest 中后台和 worker 的 `WAREHOUSE_MANAGER_AUTH_REQUIRED` 同时改为 `1`，按本轮记录的固定镜像定向发布正式前端及强校验后台；不得单独提前开启开关而让旧手填页面无法保存。正式生效后，姓名独立写入无法创建或绑定负责人。已有历史记录没有自动更新或批量绑定。

## 本轮交付与验证

- 操作记录：`.runtime/warehouse-manager-auth-20261113T085745Z/`。
- 备份：`backups/apps/warehouse-management/manager-auth-20261113T085745Z/`，已核验 `/dev/sda` XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`。
- 后台候选：`mj_program/warehouse-management-backend:manager-auth-20261113T085745Z`；前端候选：`mj_program/warehouse-management-frontend:manager-auth-20261113T085745Z`。
- 前端单元测试 359 项通过；负责人浏览器验收覆盖 1440×960、1024×768；侧栏焦点、重复加载提示和六页只读导航回归通过。界面截图来自隔离身份及模拟人员目录，不代表在正式库创建了示例员工或仓库。
- Python 3.11 / 独立 PostgreSQL 验证 Auth 筛选、精确 ID、姓名篡改、代理权限、停用/不可见拒绝、历史记录绑定、临时兼容开关、版本冲突及失败整笔回滚。后端共 598 项，合计 596 项通过、2 项跳过；初次有 8 项受测试库主机别名保护限制，改为隔离测试网络别名后，受影响模块 11 项全部通过，未放宽维护命令保护。检查与迁移一致性检查通过。
- 后台及 worker 已于 `2026-11-13T09:17:29Z` 完成切换并健康，正式前端与 PostgreSQL 容器未变。切换前后 72 张业务表内容摘要一致。实际 Auth 目录只读查询返回 141 名可选人员，组织版本 `5180`，精确 ID 回显正常；匿名目录请求仍返回 401。未使用真实登录会话执行正式浏览器业务操作，详见本轮 `release-record.json`。

截图：`.runtime/warehouse-manager-auth-20261113T085745Z/screenshots/warehouse-manager-auth-1440.png`、`warehouse-manager-auth-1024.png`。截图测试加载与实际 App 一致的工作区样式，并验证真实设置弹窗、未保存保护及保存确认。

后台部署仅替换仓储 backend/worker，保留原 PostgreSQL 与正式前端容器。无新增迁移、初始化、演示数据、物料导入或权限分配。失败恢复对应运行配置与镜像，数据库卷保留；提交后的数据恢复需单独核查业务引用与后续写入，不自动覆盖正式库。
