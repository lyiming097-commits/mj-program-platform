# 采购管理联合发布记录

2026-12-02 14:49:05（北京时间），采购管理与商务管理正式切换到 `all-pending-20261202-063141`。候选包含截至冻结时两端全部待发布运行代码，切换前已再次核对工作区。范围为两个前端、两个后端、六个同步或业务 worker 和商务维护进程。没有新增数据库迁移。

待接收和备料中的销售产品按当前负责人隔离，列表、筛选、导出、直接详情和关联资料使用同一有效身份范围。通知悬浮按钮在取得有效页面尺寸后恢复，首次从右下角开始。候选回归发现按钮会遮挡流程列表分页，本次将默认位置上移并复验翻页。

| 核验项目 | 结果 |
| --- | --- |
| 平台及 Django | 应用清单、Django 检查、隔离 PostgreSQL 迁移及模型一致性检查通过 |
| 采购回归 | PostgreSQL 174/176，前端单元 461 项，浏览器真实 API 集成 15 项及通知按钮 10 项 |
| 商务回归 | PostgreSQL 593 项通过，拆单、退回重提及自动发布浏览器用例通过 |
| 两端联调 | 隔离 HTTP 验证两个发布版本对应一个采购任务、两轮审批及一个已解决退回 |
| 正式入口 | 两端页面及静态资源与候选构建一致，匿名业务 API 返回 401，后台心跳及双向服务鉴权通过 |

采购另有 2 项既有生产任务单导出断言失败，已在同一线上基线镜像的隔离回归中复现。

- `test_save_replay_snapshot_edit_and_export_do_not_advance_execution`
- `test_saved_arrival_date_is_preserved_in_export`

商务历史采购退回在切换前有 0 张候选，切换后复核有 0 张。实际处理 0 张。本次上线验证未提交生产测试单据。切换前后抽检的采购业务记录行数和摘要一致。 历史库存清理继续暂停。

备份已写入四盘备份池的 `backups/apps/procurement-management/commerce-all-pending-20261202-063141/`。采购物理备份的清单和 WAL 验证通过，商务逻辑备份完整解析。旧镜像、源码、附件、运行配置与校验摘要同目录保存。恢复代码及配置时使用 `candidate/rollback.private.json`，已有业务事实由数据库继续保留。

[上线证据](evidence/procurement-commerce-all-pending-20261202-063141/published.json) · [隔离验证](evidence/procurement-commerce-all-pending-20261202-063141/validated-candidate.json) · [另一端发布记录](../../production-order-new/docs/deployment-procurement-commerce-all-pending-20261202-063141.md)
