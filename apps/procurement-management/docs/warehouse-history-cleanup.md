# 仓储同步历史清理

本次只处理采购数据库中的展示快照和同步分页暂存原文。正式库存事实、预留、业务单据、物料映射、同步任务摘要、错误信息和审计不在删除范围内。清理机制已正式发布并完成一轮生产存量清理；截至 2026-11-18 11:01（Asia/Shanghai）已按运维要求暂停后续自动清理，库存同步和其他 worker 任务继续运行。

2026-11-19 09:02（Asia/Shanghai）按用户指令恢复自动历史清理，当前持久配置为 `PROCUREMENT_HISTORY_CLEANUP_PAUSED=0`。每 300 秒执行一轮，沿用原保留规则和分批预算。

## 2026-11-18 生产清理记录

清理前已将数据库、运行配置和镜像基线保存到
`backups/apps/procurement-management/warehouse-history-cleanup-20261118-020519/`。备份盘已核对为 `/dev/sda` 的 XFS，UUID 为
`b6a8a116-d267-4755-b300-758729d7750b`；数据库归档约 1.75 GB，`pg_restore --list` 校验通过。

存量处理使用 `cleanup_warehouse_history --apply` 分批完成 13 轮，单轮限时并独立提交；清理期间发生的超时批次均回滚，其他已提交批次保留。已记录的累计删除量如下：

| 资源 | 已删除数量 | 说明 |
| --- | ---: | --- |
| `warehouse_stock_rows` | 约 3,968,932 条 | 只删除过期、无保留版本或内容根引用的库存展示明细 |
| `warehouse_sync_pages` | 约 429,831 条 | 只删除达到成功/失败保留期限的终态同步分页原文 |
| `warehouse_stock_snapshots` | 约 159 个 | 当前指针、最近两版及被引用内容根均保留 |
| 完成分页清理的同步任务 | 约 2,627 个 | 任务摘要、错误、审计和可重试状态保留 |
| `warehouse_stock_positions` | 0 条 | 本次库中没有对应位置数据 |

清理后复核的保留数据约为 31,716 条库存明细、107,818 条同步分页、26 个快照元数据和 3,424 个同步任务元数据。表文件仍约为库存明细 2.67 GB、同步分页 2.96 GB；已执行 `VACUUM (ANALYZE)`，空间留给 PostgreSQL 复用，未执行 `VACUUM FULL`。后续若需物理收缩，另行安排维护窗口。

发布完成后的只读检查（2026-11-18 11:24，北京时间）显示已有 8 个达到期限的库存快照候选、8 个同步任务候选；这些候选因暂停锁未删除，恢复清理时从候选检查开始。候选数量会随同步任务产生而变化。

### 持久暂停配置（已上线）

采购后端和两个 worker 的清单统一声明 `PROCUREMENT_HISTORY_CLEANUP_PAUSED`，默认 `1`。只有显式配置为 `0` 才允许清理；缺省、空值和非法值均保持暂停。自动队列与手动 `--apply` 共用检查，暂停返回 `skips.cleanup_paused=1`、零删除、零批次，不访问历史数据。默认不带 `--apply` 的候选检查仍可使用。

2026-11-18 17:40（北京时间），采购后端及两个 worker 已随新版上线，核实三者均以 `PROCUREMENT_HISTORY_CLEANUP_PAUSED=1` 运行，旧暂停连接仍保留。恢复历史删除需另行安排窗口，修改持久配置并配套重启，不能通过单次命令临时覆盖生产暂停值。[正式发布记录](deployment-all-pending-20261118-173153.md)

2026-11-19 08:47 已核实并释放旧暂停维护连接 PID `1123448`；数据库自动回收随后推进，库存全量刷新恢复成功。09:02 按用户指令，将 `server.env.docker` 中暂停值持久设为 `0`，并用配置覆盖文件更新采购后端、物料 worker 和仓储 worker；三者核实为 `0` 且健康，镜像 ID 与操作前一致，未构建或发布业务源码。

首轮自动清理在 09:02:29 完成：删除 175 个过期快照元数据、3,852 条同步分页，完成 138 个任务的分页清理；库存明细和位置删除均为 0。末尾一个分页批次触及预算后回滚，已提交的 349 个批次保留，剩余候选按原周期继续处理。恢复前已完成约 920 MB 的 PostgreSQL 自定义格式备份并通过 `pg_restore --list` 校验；配置、原运行基线、恢复覆盖文件和核验证据保存于 `backups/apps/procurement-management/auto-cleanup-resume-20261119-085313/`。后续使用当前线上冻结清单重建服务时，继续携带该目录的 `cleanup-resume.override.json`；从应用 manifest 重新生成配置时，显式使用 `server.env.docker` 的持久值。

旧暂停维护连接曾在同一请求内持锁并执行一年等待，持有长期快照，阻碍 PostgreSQL 回收。禁止继续使用该方式。释放前只读核对：

```sql
SELECT a.pid,a.application_name,a.backend_start,a.xact_start,a.backend_xmin,a.state,a.query
FROM pg_stat_activity a
WHERE EXISTS (SELECT 1 FROM pg_locks l WHERE l.pid=a.pid AND l.locktype='advisory'
              AND l.objid=732091482 AND l.granted);
```

保存核对证据，确认它是既有暂停维护进程，且新配置在全部进程生效；仅对已核实的具体 PID 执行 `pg_terminate_backend`，不得批量终止同类锁持有者。释放后检查长快照及锁等待，再于低峰对库存展示和同步分页表执行本页普通 `VACUUM (ANALYZE)`，不执行 `VACUUM FULL`，也不恢复历史删除。维护是正式发布后的步骤，本次隔离验证不代执行。

### 回退旧 worker 的暂停保护

旧镜像不认识新环境开关。回退前须先用旧后端容器建立清理专用**会话锁**，每条 SQL 自动提交；由持久进程保持连接，空闲时不持事务或快照。以下脚本须使用受控进程运行并监控，先确认 `application_name` 对应连接持锁且 `xact_start/backend_xmin` 均为空，再启动旧 worker：

```python
# 在原后端运行环境中执行；连接使用既有配置，不复制凭据。
import os, time, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mj_backend.settings')
django.setup()
from django.db import connection
connection.ensure_connection()
connection.set_autocommit(True)
with connection.cursor() as cursor:
    cursor.execute("SET application_name = 'procurement-history-pause-legacy'")
    cursor.execute('SELECT pg_advisory_lock(%s)', [732091482])
    while True:
        time.sleep(30)  # 客户端等待；数据库会话空闲，无长期 SQL/事务。
        cursor.execute('SELECT 1')
```

进程或数据库重启会释放旧版会话锁，必须由受控进程重新建立；恢复保护前不要启动旧版清理队列。新版本的持久暂停配置不依赖该连接。不得在一个 SQL 请求中拼接持锁和长期数据库等待。

恢复前应先确认没有正在进行的备份、导出或库存发布；恢复后保留本节记录并追加新的批次结果，不重复执行全表删除或 `TRUNCATE`。证据文件见本次备份目录下的 `evidence/bulk-cleanup.log`、`evidence/post-cleanup-logical-check.json`、`evidence/vacuum-analyze.log` 和 `evidence/post-cleanup-indexes.txt`。

## 保留规则

| 数据 | 保留条件 |
| --- | --- |
| 展示快照 | 最近一小时、来源时间最新的两版、当前指针；来源时间相同按生成时间、ID 排序 |
| 快照内容根 | 只要仍有保留版本引用，就保留全部明细；先清理过期引用，再处理无引用根 |
| 成功同步分页 | `finished_at` 后一小时 |
| 失败、部分成功分页 | `finished_at` 后 24 小时 |
| 排队、运行、等待重试分页 | 全部保留；租约失效交由现有恢复流程处理 |
| 缺少结束时间的终态任务 | 保留，避免将不确定状态作为删除依据 |

导出沿用生成器持有的 PostgreSQL `REPEATABLE READ, READ ONLY` 事务。已经开始的导出可继续读取删除前的版本；正常结束、异常和客户端断开均关闭生成器并释放事务。未开始的新请求读取已过期版本时，继续返回 `409 STOCK_SNAPSHOT_EXPIRED`。

## 执行方式

仓储 worker 使用独立的单线程清理队列，每 300 秒运行一次。它与库存刷新、业务同步使用不同执行线程；刷新函数不再执行历史清理。默认每轮 20 秒，包含元数据摘要预算，每批最多 1,000 条库存明细或 100 条同步分页，交替推进两类资源。

每批事务最多两秒，锁等待最多 250 毫秒。清理实例通过独立 PostgreSQL advisory lock 互斥；库存批次在发布所用事务锁内重新核对当前指针和引用，忙时跳过。只提取 ID，不加载历史 JSON；库存先删位置、再删明细，最后解除刷新任务引用并删空快照。成功提交后才计入删除统计。

以下命令在配套后端发布并完成迁移后执行。默认命令只查询小型元数据表，不统计全部历史明细或反序列化原文：

```bash
docker exec mj_procurement_management_backend python manage.py cleanup_warehouse_history
```

显式执行一轮，单轮预算可设为大于零且不超过 60 秒：

```bash
docker exec mj_procurement_management_backend python manage.py cleanup_warehouse_history --apply --budget-seconds 20
```

人工消化积压与定时任务共用互斥锁、保留规则和清理实现。可分轮执行并观察负载；到预算退出后，下轮从剩余数据继续，不提交部分批次，不使用全表大事务。出现批次错误时，命令先输出 JSON 结果，再以非零状态退出，已提交批次保留。

JSON 包含已提交删除数量、批次数、超时数、错误类型和 SQLSTATE、跳过原因、最老可清理时间及总耗时。`stockSnapshots`、`syncRuns` 是当前可清理元数据数量，不是实物库存数量或剩余物料明细的精确计数。

`stock_publication_busy` 表示发布占用了短事务锁；`pages_empty_or_locked` 表示没有可锁定的到期终态任务；`cleanup_busy` 表示已有清理实例或旧版维护会话锁；`cleanup_paused` 表示持久配置明确禁止删除；`time_budget` 表示等待后续轮次继续。连续三轮有候选但没有任何提交进展时，输出 `warehouse_history_cleanup_stalled` 警告。数据库错误有独立异常日志，原来的静默吞错已移除。

## 手动重试

清理第一次删除分页时，在同一任务行锁和事务中设置 `pages_purge_started_at`；全部分页清理完成后设置 `pages_purged_at`。任务状态、计数、错误和来源范围不因清理改变。这两个维护字段不加入现有 Web API 响应。

```bash
docker exec mj_procurement_management_backend python manage.py sync_warehouse --retry <失败任务UUID>
```

完整分页仍在时，重试保持原任务 ID、游标和资源进度。分页已开始或完成清理时，创建新的同步任务，从第一页完整读取；输出中的 `id` 是实际执行任务，`sourceRunId` 是原失败任务。新建任务继续受同账套唯一活跃任务约束。旧失败任务及其摘要保留，剩余历史分页仍可继续清理。

## 迁移及发布核验

- `0084_warehouse_history_cleanup` 原子新增两个可空元数据字段，旧应用可继续读取业务数据。
- `0085_warehouse_history_indexes` 非原子新增 `stock_cleanup_order(snapshot_id,id)`、`sync_page_cleanup_order(run_id,id)`。PostgreSQL 并发创建，SQLite 普通创建；索引定义与模型状态一致。
- 中断后重跑会跳过已完成的同名同列有效索引；同列无效索引会被并发删除后重建。发现同名索引属于其他表或列时中止，不擅自替换。索引迁移可以撤销后重建。
- 正式发布按采购应用流程处理全部待发布修改，后端与两个 worker 使用配套镜像；保持线上前端、仓储及共享服务镜像。先完成迁移，后端和两个 worker 继续以持久配置暂停清理；核实全部生效后再处理旧暂停连接。发布时核对当前快照、库存读取、导出、同步及清理日志。
- 回退前停止新清理调度，保留新增兼容字段。已经删除的分页和过期展示副本不会因镜像回退恢复；不要使用旧版 `--retry` 恢复已被清理的任务，应使用新版重试逻辑创建完整重读任务。

存量处理完成后，低峰执行普通维护；以下操作不放进每五分钟的任务：

```bash
docker exec mj_procurement_management_postgres psql -U procurement_management_user -d procurement_management_db -v ON_ERROR_STOP=1 -c 'VACUUM (ANALYZE) warehouse_stock_rows'
docker exec mj_procurement_management_postgres psql -U procurement_management_user -d procurement_management_db -v ON_ERROR_STOP=1 -c 'VACUUM (ANALYZE) warehouse_stock_positions'
docker exec mj_procurement_management_postgres psql -U procurement_management_user -d procurement_management_db -v ON_ERROR_STOP=1 -c 'VACUUM (ANALYZE) warehouse_sync_pages'
```

空间首先供 PostgreSQL 内部复用，不承诺磁盘文件立即缩小。物理收缩另行安排窗口，不默认执行 `VACUUM FULL`。

## 验证入口

使用专用 PostgreSQL 和 `mj_backend.test_settings`，不得连接业务数据库。常规回归覆盖 `test_warehouse_history_cleanup.WarehouseHistoryCleanupTests`、`test_stock_loading`、`test_stock_content`、`test_stock_snapshots`、`test_warehouse_sync`、`test_warehouse_sync_concurrency`。规模测试显式设置 `PROCUREMENT_HISTORY_SCALE_TEST=1`，仅选择 `WarehouseHistoryScaleTests.test_scale_index_plans_and_committed_progress`。

规模测试包含 32,284 个物料、两个到期完整副本、当前完整内容及复用版本、40 个任务共 5,000 个分页，每页 500 条原文项。核对索引执行计划、64,568 条过期明细及 5,000 个分页清理结果，并比对当前内容、来源事实和审计。该数据集验证机制和取批性能，不代表生产全部历史数据的清理总时长。

执行证据保存在本次备份目录及 [2026-11-18 验证目录](evidence/warehouse-history-cleanup-20261118/)。PM-INV-010 的代码、迁移、索引和生产存量清理已完成；后续只保留按窗口继续清理和物理空间收缩两项运维工作。
