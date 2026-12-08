# 分级通知交付记录

2026-11-04 22:46（北京时间）已按用户“部署”指令正式发布 Auth 后端、Auth 前端和 Portal 前端，正式 PostgreSQL 迁移已完成。验证未向真实人员发送通知。

## 实现结果

- 同一通知分别配置确认并接受、普通、抄送三个等级的部门/人员，移除独立“确认”选项。
- 同一人按 `accept > ordinary > cc` 生效一次；部门可选择包含下级，姓名、ID、拼音搜索沿用共享选择器。
- 编辑页与发布前审核按最终等级展示所有人员姓名、人员 ID 和部门。首次发布前由服务端解析名单，发布时再比较审核指纹；名单变化返回 409，草稿保留。
- 发布前、发布后的“预览发布效果”复用真实接收弹窗，可切换三个等级。预览不会请求待处理通知或提交确认记录。
- 提醒按接收人等级排序；抄送关闭即可，不写已读时间和确认记录，不计入未完成。抄送关闭后继续下一条，本次首页访问中保持关闭，刷新后可再次查看。
- 发布后固定名单及各人等级，详情可按等级查看人员及完成情况。历史确认审计原样保留。

## 预览和正式更新

统一入口：`https://oa.hzmaijie.com:4433/__preview/`，选择后台管理，再进入“消息工具 → 通知”。预览沿用现有登录及业务权限。

预览连接生产 API。尚未更新的 API 不包含 `capabilities.recipientLevels: true`，新版页面因此拦截分级草稿保存与首次发布，允许配置人员、审核和查看弹窗。现有通知的正常管理操作仍连接生产数据。

正式更新已包含 Auth 前后端、迁移 `0030_notification_recipient_levels` 和门户共享提醒组件。生产接口已启用 `capabilities.recipientLevels`，新版分级草稿可正常保存和发布。

接口细节见 README 的“Auth 定向通知”一节。旧版单等级请求仍兼容；新增分级请求采用 `recipientSelection.groups.{accept,ordinary,cc}`。

## 验证

通过：

- Auth 与 Portal 前端生产构建。
- Django `check`、`makemigrations --check --dry-run`。
- 33 项后端用例：既有通知权限/代理/附件/撤回/过期/确认；新增分级优先级、逐人声明校验、抄送不记已读、名单变化拒绝发布、固定名单、分组统计、旧确认数据迁移保留审计。
- 44 项浏览器用例：通知编辑、分级流程、发布审核、预览不写入、自动展示发布效果、失败重试、旧 API 保存保护及门户提醒。桌面验证 1440/1024，原门户回归包含 390 手机宽度及登录/页签隔离。
- 通知角色权限与 Auth 登录隔离浏览器回归。
- 遮罩静态检查、共享遮罩浏览器基础、各应用代表遮罩回归、商城 Dialog/Drawer/MessageBox/Workbench/Roles/PDF 浮层回归。

独立检查中的失败：`apps/crm/frontend/tests/backdrop.browser.test.mjs` 的模拟模块 `crm-test-platform` 未导出 `PlatformDetailDrawer`，三个 CRM 测试页面未能启动。该错误与本次通知代码无调用关系；没有修改 CRM 及其已有工作树内容。其它共同运行的共享遮罩/应用代表用例通过。

迁移已先在隔离 PostgreSQL 恢复生产备份演练，再在正式 PostgreSQL 执行。所有通知写入与人员发送验证使用 mock API 或隔离测试数据库。

## 视觉证据

截图目录：`.codex-artifacts/notification-recipient-levels/`。

- `groups-1440.png`、`groups-1024.png`：分级选择。
- `review-1440.png`、`review-1024.png`：发布前最终人员审核。
- `popup-accept-1440.png`、`popup-accept-1024.png`：确认并接受弹窗。
- `popup-cc-1440.png`、`popup-cc-1024.png`：抄送弹窗，无已读动作。

旧有编辑流程的截图保存在 `.codex-artifacts/notification-template/`。

## 正式部署结果

用户于本会话明确要求“部署”。发布完成于 2026-11-04 22:46:07（北京时间）。

- 版本：`notification-levels-20261104-224243`。
- 更新：`mj_auth_backend`、`mj_auth_frontend`、`mj_portal_frontend`，均为 healthy。
- 备份和回滚镜像记录：`.runtime/notification-recipient-levels-20261104-224243/`，Auth 数据备份为同目录 `auth-database.dump`，已通过 `pg_restore --list` 验证。
- 数据迁移：隔离 PostgreSQL 备份恢复与 `0030` 迁移演练通过，生产 `migrate --check` 通过。
- 数据核对：原有 5 条通知、171 条接收记录、40 条确认记录保留；逐条核对确认审计内容、原接收人员信息和已有完成时间保持不变。
- 实际候选镜像：33 项后端测试、48 项浏览器检查通过；正式网关上的分级编辑/审核/效果弹窗检查 4 项通过。
- 公网 HTTPS 页面及 JS/CSS 资源、分级审核功能代码、门户抄送处理代码校验通过；未登录访问通知 API 返回 401。
- Auth readiness 的数据库、缓存、任务队列、同步 worker、同步 scheduler、钉钉配置均通过。
- 网关、Portal 后端、Auth workers/scheduler 及所有其它运行容器的 ID 与发布前一致。

所有 Compose 操作限定上述三个服务，沿用当前运行时配置，不重新生成注册表或网关。旧镜像保留；迁移不会自动倒退，恢复数据库需要单独评估，避免覆盖上线后的新增业务数据。
