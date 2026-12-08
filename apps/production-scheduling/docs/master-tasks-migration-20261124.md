# 总任务增量迁移及回退

已按用户“发布并回填历史数据”授权执行正式迁移及历史 apply，见[发布与回填记录](master-tasks-release-20261124.md)。以下保留迁移及回退设计，实际依赖已调整为正式基线，避免夹带并行功能。

## 新增结构

- 生产 `0013_master_tasks`：总任务、来源需求、修订、来单明细关联、执行关联。只新增表及外键，不重建原任务、修改报工或复制产能预约。
- 采购 `0103_production_master_sources`：持久来源刷新标记及只读进度投影。
- 两端原 production worker 增加相应刷新／汇总 tick，继续复用原 outbox／inbox、服务鉴权和仓储协议。

发布前停止对应投递 worker，在新盘完成源码、镜像及两库备份；确认两个新增 action 的路由、服务身份和对端 URL，应用两端增量迁移，再配套启动后端和 worker。采购 worker 需要最新生产后端接受 master-tasks，生产 worker 需要采购接受 master-progress。不得仅更新前端后宣称链路已启用。

备份必须写 `backups/`，且 `findmnt -T backups` 为 `/dev/sda` XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。本任务源码基线：`backups/apps/production-scheduling/master-tasks-20261124-055002/`。

## 历史清单与应用

正式已有数据本轮仅使用 PostgreSQL READ ONLY 事务读取；没有建总任务或重新下发。清单见 `evidence/master-tasks-20261124/history/`：生产端 1 条可核验有效来单；采购端 4 个有已确认 BOM 的有效接收产品。清单只说明身份和有效性可核验，最终需求及输出资格仍以同步内容校验为准，发布前须重新生成，不能把此刻清单直接当冻结执行依据。

两端命令均默认只读：

```bash
# 在各自已安装候选后端的隔离/正式运行环境执行；先确认数据库归属
python manage.py backfill_production_masters --limit 200
# 生产另有历史 batch 清单
python manage.py backfill_production_masters --kind batches --limit 200
```

复核清单后才执行 `--apply`，用输出 `nextAfter` 作为下一批 `--after UUID`。生产先补来单关联，再 `--kind batches` 补执行关联；采购 apply 仅排队正式需求同步，不重新下发任务单。两端都幂等，可分批重跑；锁后重读来源状态，已撤回、失效或身份缺失的记录跳过并报告原因。来源需求尚未知时关联为待核对，不以编号或品名猜测归属。无可信来源关联的旧本地任务保留原有排单入口。

未获用户授权不得对生产运行 `--apply`。本次已获“发布并回填历史数据”授权并完成执行；根任务、子单、执行及仓储事实核对结果见正式发布记录，原执行数量和预约没有增加。

## 回退

正常回退保留新增表、修订及 outbox／inbox，不逆向迁移删除审计。先停止新增 action 投递及新页面入口，等待或保留可靠队列，再回退已备份的两端后端、worker 和前端版本。不能用回退覆盖报工、交接、入库或已撤回事实；重新启用须继续原 operationId 和版本。

隔离 PostgreSQL 已验证新增迁移、撤回新增结构再正向重跑和重复 migrate，两个 App 各 1 条原执行记录在过程中保持不变；此测试证明结构增量兼容，不是建议在正式回退时删表。证据 `evidence/master-tasks-20261124/migrations.json`。

开发阶段原候选源与镜像为完整 App 快照，同时存在其他会话修改，因此没有直接部署原候选。实际发布已基于正式运行源码重新拆出本任务差异，排除了并行物料目录／供应商退货能力，范围及最终镜像以正式发布记录为准。
