# 平台接入记录（2026-11-03）

用户已确认预览并授权正式发布。仓储前端与门户入口于 2026-11-03 09:01 UTC 正式上线；桌面门户“订单管理 → 库存状况管理”可点击进入，手机端不显示。

正式入口：<https://oa.hzmaijie.com:4433/warehouse-management/>。预览会话可先访问 <https://oa.hzmaijie.com:4433/__preview/exit> 返回正式门户。

## 来源与范围

- 源码包：`warehouse-management-source-20261103-151026.zip`
- SHA-256：`3078bf70e2938e7283d3f05d3259f1c36ab8046318af7872f5eb15b88ad8b146`
- 业务数据库：独立 PostgreSQL `warehouse_management_db`，卷 `mj_program_warehouse_management_postgres_data`。
- 已启用后台 API、采购同步 worker 和正式仓储前端，并发布门户入口。安装及发布没有导入原型公司、物料、库存或单据，没有分配业务权限，也没有建立采购绑定。
- 采购订单上游当前未部署，worker 保持空闲等待连接配置。

## 预览验收记录

用户已在统一预览 <https://oa.hzmaijie.com:4433/__preview/> 验收成功。预览继续连接正式 Auth、API、权限和审计；真实环境内的写操作会提交到仓储正式数据库。

预览阶段的待发布入口曾通过 `/__preview/modules` 在预览门户读取。正式发布已将清单 `portal.visible` 设为 `true`，从 `.runtime/frontend-preview.json` 的 `pendingApps` 中移除仓储应用，并重新加载预览清单。网关同时提供 `/warehouse-management/` 和 `/api/warehouse-management/`。

人工验收截图目录：仓库根目录 `.codex-artifacts/warehouse-preview-20261103/`。其中 Portal 预览入口和六页空状态图由隔离浏览器会话生成，使用模拟登录和只读空响应，没有伪装成正式账号登录验收；文件名包含 `warehouse-portal-preview` 与 `warehouse-empty`。

## 运行与验证

- 后台镜像：`mj_program/warehouse-management-backend:preview-20261103`；正式仓储与门户前端镜像分别为 `mj_program/warehouse-management-frontend:warehouse-release-20261103-085246` 和 `mj_program/portal-frontend:warehouse-release-20261103-085246`，两者已同步 `server` 标签。
- 后台、独立 PostgreSQL 和采购 worker 均健康；Auth 中仅注册一个 `warehouse-management-backend` 服务身份，由后台和 worker 使用同一应用 Secret。
- PostgreSQL 上运行仓储 Django 套件 461 项，全部通过；数据库模型迁移无待应用项。
- 仓储前端 352 项单元测试、门户 25 项导航测试、共享选择器/日期 10 项浏览器测试和平台 48 项检查通过。
- `/api/warehouse-management/health/ready` 返回数据库健康；未登录业务 API 返回 401。
- 安装后核验：公司、仓库、物料、库存余额、入库单、采购单、采购绑定和 `app_permission_rules` 均为 0。
- 预览入口服务 `/__preview/modules` 的隔离鉴权测试覆盖未登录 401、普通会话 403、系统管理员 200。
- Node.js 22 隔离环境下，六页空状态浏览器测试通过：1440×960 和 1024×768 均完成直达、刷新、无横向溢出和无业务写入检查；生成 12 张 `warehouse-empty-*.png` 截图。截图使用模拟会话与空响应，不能替代真实管理员登录验收。
- 预览阶段门户入口截图包含两种桌面尺寸；当时正式 Portal 保留原镜像与占位。未登录访问预览应用跳转登录，待发布模块接口返回 401。
- 代表应用遮罩回归中，CRM 测试替身补齐共享控件导出后桌面、工作日志和手机 4/4 项通过；其余 13 个代表应用及商城回归通过。
- 已清理仅用于隔离验证的 PostgreSQL 容器、测试网络和临时环境文件；正式仓储数据库及其卷保留。

正式发布后，以无预览 Cookie 的隔离浏览器读取正式静态资源，并模拟登录和只读空 API 响应：1440×960 与 1024×768 的门户分类、入口、侧栏、重复打开、刷新恢复、六页直达和无横向溢出均通过；390×844 手机门户无仓储入口。正式构建未请求预览接口。截图位于 `.codex-artifacts/warehouse-release-20261103/`，验证报告位于发布快照目录的 `browser-verification.json`。此检查未冒用真实账号，也未写入业务数据。

真实未登录浏览器访问仓储会跳转平台登录；正式业务 Session API 返回 401，仓储 readiness 返回 200 且数据库正常；仓储前端、后台、数据库、worker、门户前后端与网关均健康。

## 备份与回滚

安装前运行配置和镜像记录位于 `.runtime/warehouse-install-20261103-073932/`。Auth 与 Portal PostgreSQL 备份分别为 `backups/apps/auth/auth-db-20261103-075557.dump` 和 `backups/apps/portal/portal-db-20261103-075736.dump`，均可由 `pg_restore --list` 读取。

正式发布快照、原运行配置、镜像标识、阶段配置、构建与发布日志位于 `.runtime/warehouse-release-20261103-085246/`。发布前新增数据库备份并完成归档校验：

- Auth：`backups/apps/auth/auth-db-20261103-085256.dump`
- Portal：`backups/apps/portal/portal-db-20261103-085306.dump`
- 仓储：`backups/apps/warehouse-management/warehouse-management-db-20261103-085314.dump`

原门户镜像保留为 `mj_program/portal-frontend:before-warehouse-release-20261103-085246`。发布只替换仓储与门户前端，刷新门户后台注册表和网关；仓储后台、worker、数据库及 Auth 后台容器未重建。任务专用兼容覆盖适配现有 Compose 2.5，未升级宿主工具或部署其他业务应用。

发布脚本包含配置、门户镜像和前端容器恢复逻辑，保留数据库卷；数据库恢复依据备份单独处理，不随前端回滚自动恢复。
