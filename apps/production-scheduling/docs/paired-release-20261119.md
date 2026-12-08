# 生产排程配套正式发布

2026-11-19 12:58:52（Asia/Shanghai）已随采购正式发布，使用已验证的 `production-bridge-20261119-candidate` 前后端镜像及同 backend 镜像的 production-worker。0005–0009 已应用，三个服务健康。

采购来源、单据及执行归属、工艺默认配置与材料／进度回传已接入；既有桌面导航、布局和任务列表调整一并包含。新任务保留白名单，缺工艺、领料规则、组长、小组、日期、覆盖和产能确认时继续阻断相应办理；不搬迁历史任务或伪造配置、实领和库存。

worker 使用平台登记的 `production-scheduling-backend` 身份。允许 Host 只为本 App 追加 `production-scheduling-backend`，双向正式 Auth 及无业务写入 HTTP 探测、页面资源、未登录浏览器和 API 检查通过。正式库副本已隔离验证 0004→0009；90 项相关后端、7 项任务列表及先前联动隔离验证保留。

备份在 `backups/apps/procurement-management/all-pending-20261119-040951/paired-production/`，底层为指定 `/dev/sda` XFS。首次脚本容器命名误判自动回退后，已按 Compose ID 定位并成功重试，未回灌数据库。共享 Auth、门户、网关容器未重启，仓储沿用线上版本。已有外部批次后禁止回退不兼容后端或反删对接表。

完整范围、备份校验、验证边界和回退见[配套发布记录](../../procurement-management/docs/deployment-all-pending-20261119-040951.md)。本轮发布与正式服务验收已完成；真实工艺、领料规则、组长、小组及产能仍由业务维护。无新增业务实现债务，旧夹具维护项保留。
