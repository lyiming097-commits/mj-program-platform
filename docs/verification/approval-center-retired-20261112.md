# 旧版审批中心退役记录（2026-11-12）

按用户“旧版的给我根除了”的要求，正式卸载独立旧应用 `approval-center`。新版 `form-designer` 继续运行，原设置页调整仍在统一前端预览中，本次未发布新版或门户前端镜像。

后续状态：同日用户确认“新版的部署吧”后，新版设置页与门户旧入口清理已正式发布，见 [发布记录](../../apps/form-designer/docs/settings-template-release-20261112.md)。以下内容保留旧版卸载时的操作记录。

## 已移除

- 工作区 `apps/approval-center/`（51 个跟踪文件及本机依赖、构建产物）、旧版 Python 虚拟环境、部署 manifest、活动 Secret 目录。
- `mj_approval_center_backend`、`mj_approval_center_frontend`、`mj_approval_center_postgres` 三个容器，以及旧版前后端全部 6 个镜像标签。
- 专用数据库卷 `mj_program_approval_center_postgres_data` 和 `mj_program_approval_center_edge`、`mj_program_approval_center_db` 两个网络；共享 PostgreSQL 镜像保留。
- 运行注册表、Compose 配置、网关上游、Portal 模块记录及 Auth 内部服务凭据；Auth 不再挂载旧版 Secret。
- 统一预览中的旧版入口与 Vite 子进程、建议页批量验证脚本中的旧版任务、平台规范中仅适用于旧版的权限限制。

网关模板保留退役拒绝规则：`/approval-center`、`/approval-center/…`、`/api/approval-center`、`/api/approval-center/…` 均返回 410，避免落入门户 SPA 或预览代理。生成配置与当前 manifest 完全一致，后续 `appctl prepare` 不会重新注册旧应用。

门户源码移除了旧入口候选和新版不可用时的旧版回退，仅保留 `/?app=approval-center`、旧会话页签映射到新版的书签兼容。回归测试保留旧模块 fixture，用于验证即使收到旧注册信息也不会重新显示旧版。此门户前端清理只进入统一预览，线上旧应用的卸载与拒绝规则已正式生效。

## 备份与运行服务

离线备份目录（权限 0700）：`/home/h3c/platform-retired-backups/approval-center-20261112T025218Z/`。备份在仓库外，不参与 manifest 发现、构建或预览。

- `source-and-secrets.tar.gz`：完整旧源码及旧 Secret，包含卸载前已有的 Dockerfile、Vite 配置修改；原目录另归档为 `source/`、`secrets/`、`python-venv/`。
- `approval-center-db.dump`：停止旧版写入服务后取得的最终数据库快照。已在无外部网络的临时 PostgreSQL 中完整恢复，19 张表的记录数全部一致；其中包含 1 条审批申请、1 个模板、1 条审批任务、3 条审批事件。临时验证数据库已删除。
- `database-verified-counts.txt`、`baseline/`、容器快照、旧 Portal/Auth 单条记录及 `SHA256SUMS`：恢复和审计证据。目录含凭据与旧业务数据，不作为前端附件或公开下载提供。

Auth 仅按运行时快照重建以移除旧 Secret 挂载，镜像、环境变量及其他挂载保留原值。网关因单文件 bind mount 指向旧 inode，最终以原容器、原镜像重启刷新挂载，并核对容器内文件与主机配置逐字一致。其他容器未替换，所有保留服务的镜像 ID 均未改变；新版三个容器 ID 均保持不变。

## 验证

- `appctl check`：21 个 manifest 及 Secret 校验通过。
- 平台注册与预览测试：40 项通过；1 项仅适用于 Windows ACL 的测试跳过。
- `npm --prefix apps/portal/frontend run build:portal` 通过。
- 7 项相关浏览器测试通过，覆盖桌面统一入口、手机新版入口、旧收藏跳新版，以及新版不可用时桌面/手机均不回退旧版；其余 49 项按名称筛选跳过。日志：`.codex-artifacts/approval-center-retirement-browser.log`。
- 公开地址实测：旧页面（含设置深链）及旧 API 返回 410；旧预览启动入口返回 404；`/form-designer/`、`/auth/`、`/healthz` 返回 200。新版预览入口未登录时仍返回 401，保留原鉴权。
- 新版后端就绪端点返回 200；新版前后端、数据库、Auth、Portal、网关健康检查正常。数据库中旧 Portal 模块及旧 Auth 凭据均不存在，新版模块有效且新版凭据启用。
- Docker 容器、镜像、网络、卷和所有活动容器挂载均无旧版资源；两个在线注册表挂载与更新后的主机注册表一致。

未对新版业务数据执行写操作，也未使用真实账号执行审批操作；旧版数据已随专用卷卸载，本次备份保存在上述离线目录。
