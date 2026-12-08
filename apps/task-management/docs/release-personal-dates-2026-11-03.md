# 个人工作筛选与长期日期规则发布

用户于 2026-11-03 明确要求正式部署。本次发布包括三个个人工作入口的创建人／负责人主动归属，以及长期任务的开始门槛、空预计完成日期、逾期、补填日期当天和短期转长期当天显示规则。携带显示不改。

## 版本与恢复点

- 前端：`mj_program/task-management-frontend:personal-dates-20261103-v1`。
- 后端及后台服务：`mj_program/task-management-backend:personal-dates-20261103-v1`。
- 原前端：`mj_program/task-management-frontend:collections-memo-20261102-v1`。
- 原后端及后台服务：`mj_program/task-management-backend:personalwork-admin-20261102-v2`。
- 数据库备份：`backups/apps/task-management/personal-dates-20261103-KVUczO/task-management.dump`，已用 `pg_restore --list` 校验，并在无外部网络的临时 PostgreSQL 中完整恢复。
- 备份 SHA-256：`e4cebbadd9cbfd99dd82ea80946f240ec86ef2b8f2b7737a6de8e3d3155f82db`。
- 同目录保留原镜像 ID、运行配置与任务系统源码快照；未覆盖其他应用源码。

## 迁移与上线检查

- 仅待执行迁移为 `0066_task_estimated_completion_set_at`，新增可空字段；隔离 PostgreSQL 演练前后均为 1129 条 TaskItem，历史补填标记全部为空。
- 正式后端已执行迁移，`migrate --check` 及 Django 系统检查通过；生产字段为可空的 `timestamp with time zone`。
- 仅重建任务系统前端、后端、后台服务；部署前后容器 ID 对比确认数据库和其他应用未重建。
- 当前 Compose 版本在 `--no-deps` 下无法启动带健康依赖的目标容器；确认容器已按新镜像重建后，使用 `docker start` 启动确切的任务后端／后台容器，未启动或重建其依赖。
- 公网 `/task-management/workspace/` 返回新资源 `index-C_YfxFGW.js`、`index-CjwhrU0g.css`，沿用原入口。
- 公网 `/api/task-management/health/live`、`/health/ready` 返回正常，数据库连接正常。
- 上海时间 2026-11-03 13:35 最终检查：前端、后端及后台服务均为 `healthy`，后台心跳正常；未登录访问工作区仍返回 401，后端上线日志未见异常。
- 正式入口打包资源的两项隔离浏览器测试通过：长期日期规则、三个集合身份与携带显示。业务 API 全部模拟，未向生产写入测试任务。

本迁移为兼容性新增字段，旧版本代码可忽略；需要回退应用时使用上面的旧镜像。数据库备份保留作恢复点，不因应用回退自动回灌或覆盖发布后的业务写入。
