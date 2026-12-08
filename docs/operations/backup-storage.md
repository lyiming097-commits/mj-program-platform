# 服务器备份存储

## 当前布局（2026-12-01）

用户已授权将 disk1～4 合并用于备份，并清除 disk2～4 的旧 MinIO 文件。现使用 mergerfs 提供统一目录，总容量约 2.4 TB（系统显示约 2.2 TiB）。disk1 原有备份保留，disk5 未加入。

| 用途 | 路径 |
| --- | --- |
| 统一存储池 | `/data/backup-pool`，文件系统 `fuse.mergerfs`，名称 `mj-backups` |
| 平台备份入口 | `/usr/local/mj_program_platform/backups` → 池内 `mj_program_platform` |
| 历史路径兼容 | `/data/disk1/backups` → 整个存储池 |
| 其他系统备份 | 池内 `system-paths/<原绝对路径去掉开头的斜杠>`，原有 33 个 bind 入口保留 |
| disk1 实际分支 | `/data/disk1/.backup-branch`，原备份目录原地改名，未重建文件系统 |
| disk2～4 实际分支 | `/data/disk2/backups`、`/data/disk3/backups`、`/data/disk4/backups` |

| 磁盘 | XFS UUID |
| --- | --- |
| disk1 | `b6a8a116-d267-4755-b300-758729d7750b` |
| disk2 | `5ec7105b-6e7b-4d0f-8f2d-47dfbba01786` |
| disk3 | `7101bec0-c813-47b7-a7ee-3023f45bbef2` |
| disk4 | `9f6b5c9f-376e-404e-8889-ff14bb9357db` |

新建数据库、附件、镜像及源码回滚备份仍放 `backups/apps/<app-id>/<操作名-时间>/`。不要直接写分支目录；统一入口按空闲空间最多的磁盘创建新文件，每个分支保留至少 20 GiB 的新文件分配余量。单个文件完整存储在一块盘上，不跨盘切片；此方案不增加磁盘冗余。

## 写入前校验

```bash
python3 scripts/check-backup-storage.py backups
df -hT backups
```

校验入口为 `platform_runtime/backup_storage.py`，主机独立副本为 `/usr/local/sbin/mj-backup-storage-check`，配置为 root 管理的 `/etc/mj-backup-pool.json`。检查四块盘均以预期 UUID 挂载为可写 XFS、分支位于对应磁盘、实际 mergerfs 分支与配置一致，以及写入目标确实位于 `mj-backups`。缺盘、缺挂载、系统盘路径或未知分支均拒绝。**不能再用“backups 必须是 /dev/sda 的 XFS”作为当前校验。**

原有命令的输出目录不变，例如 `python3 scripts/backup_app_db.py <app-id> --env-file server.env.docker`。BOM 快照导出与历史售后准备脚本已接入新校验。临时构建、日志按原规则处理；备份主体不得回落到系统盘。

## 开机挂载和保护

四块物理盘仍由 `/etc/fstab` 按 UUID 挂载。`mj-backup-pool-preflight.service` 在挂池前验证磁盘；`data-backup\x2dpool.mount` 依赖四块物理盘与预检服务，并已启用开机挂载。预检关闭默认服务依赖，避免与 `local-fs.target` 形成启动循环。

`/data/disk1/backups` 兼容 bind 依赖存储池；其他 33 个备份 bind 入口依赖兼容挂载。原 Docker、系统数据库备份的挂载顺序保持有效。底层系统盘上的 disk1～4 挂载点、存储池空目录、原备份入口，以及兼容挂载下的空目录均有 immutable 保护。挂载丢失时，即使 root 也不能在这些空目录建立替代备份。

验证在独立挂载命名空间中模拟缺 disk3、缺存储池和缺备份入口；校验器拒绝写入，底层目录写入被拒绝，生产挂载未受影响。没有为验收重启服务器。

## 已有容器及数据库例外

`pq_pg`、`sq_pg` 的 `/pgdata_bk` 已在运行中切换至池内对应目录，并验证容器写入实际落到新增磁盘；数据库进程未重启，原定时备份时间不变。容器重建时仍沿用原主机备份路径。

检查发现历史售后数据库原本位于 `backups/apps/after-sales-history/candidate-20261117/database`。该目录继续直接绑定 disk1 的 XFS 分支，并写入 `/etc/fstab`，避免容器重建后将运行中的 PostgreSQL 数据目录改放 FUSE。其挂载依赖平台备份入口；这项例外不改变其他备份路径的存储池校验。现存其他容器的只读配置和文件绑定保留原 inode。

## 本次操作记录

私有审计目录：`backups/operations/backup-pool-20261201-074717/`。包含旧 fstab、挂载表、定时任务及容器挂载清单、disk2～4 删除清单、读写权限测试、33 个入口切换记录、容器写入落盘验证、缺盘保护、开机配置检查，以及旧归档搬迁的 SHA-256。

为给 disk1 保留运行余量，将已关闭的旧归档分散到新增磁盘；每个归档先复制、fsync 并校验 SHA-256，相同后才移除原分支上的那份。统一备份路径保持不变。后续容量与验收证据见 `docs/operations/evidence/backup-pool-20261201/`。

## 2026-12-01 合并验收

UTC 08:02（北京时间 16:02）验收完成。存储池总容量 2,399,336,955,904 字节（约 2.4 TB / 2.18 TiB），可用 1,787,382,415,360 字节（约 1.79 TB / 1.63 TiB）。33 个原备份入口均通过校验；disk2～4 的原文件已清除，目前各盘根目录只保留 `backups/`。三份旧归档共 26,139,702,060 字节迁至 disk2～4，完整 SHA-256 一致，disk1 可用空间恢复至约 24.84 GiB。

以日常用户（UID 1000）直接只读导出物料管理 PostgreSQL 数据库，得到 `backups/apps/material-management/backup-pool-validation-20261201-080144/material-management.dump`（3,887,351 字节，权限 `0600`），实际落在 disk4。`pg_restore --list` 和完整归档读取（`pg_restore --file=/dev/null`）均通过，逻辑路径和实际分支内容的 SHA-256 一致。验收未向生产数据库恢复数据，未重建平台运行配置。

存储池挂载处于 active、enabled；缺盘与缺池保护检查通过。`pq_pg`、`sq_pg`、历史售后数据库的 PID 均与操作前一致，检查时运行容器没有 unhealthy 状态。五个涉及挂载校验的 Python 文件通过语法检查。服务器未为验收重启；开机恢复依据挂载依赖和 systemd 配置检查，未做整机重启实测。

下面保留 2026-11-12 单盘迁移的历史记录，其中原 `/dev/sda` 校验及当时容量不再代表当前存储池状态。

## 校验和恢复资料

完整迁移清单、校验日志、原 fstab、副本切换记录及容器写入验证保存在：

`/data/disk1/backup-migration-20261112/`（root 私有目录）。

迁移顺序为复制、内容及元数据校验、最终同步、切换原路径、验证实际落盘位置，最后清理系统盘上的旧副本。恢复仍可使用原记录里的备份路径。增量备份所依赖的全量备份必须一起保留；例如商城 `project-stage-20261112-044848` 的附件增量仍依赖 `company-attachments-20261112-004424/media.tar.gz`。

以上均为本服务器上的备份存储，不改变已有备份周期和保留策略。

## 2026-11-12 迁移验收

北京时间 13:38 完成检查：迁移了 33 个备份目录和 286 个散落的备份文件；31 个长期目录配置为开机 bind 挂载，其余原路径由符号链接保留。平台主备份目录的 25,334 个普通文件通过逐文件内容校验，其他迁移项同样完成内容及元数据比较。

系统盘可用空间由约 0.94 GiB 增至 102.28 GiB，使用率由 100% 降至 76%。数据盘 `/data/disk1` 尚有约 453 GiB 可用（`df -h` 显示值）。

验证时按平台默认输出路径规则新增了商城数据库备份：`backups/apps/maijie-mall/maijie-mall-db-20261112-053734.dump`，大小 46,055,179 字节，权限 `0600`，实际落在新盘，并通过 `pg_restore --list` 检查。对应的 `.storage-validation.json` 保留 SHA-256 和落盘验证记录。该验证直接执行只读数据库导出，没有重新生成平台 Compose 配置，也没有向生产数据库执行恢复。

两套旧数据库均在保持原进程运行的情况下完成容器备份挂载切换，并通过容器内写入检查。检查时 105 个业务容器保持运行，没有 unhealthy 容器。fstab 校验没有错误，仅保留原有 swap 文件类型提示；开机挂载及服务启动顺序已检查，未为验收重启服务器。

北京时间 13:46 补查后，又迁移了 109 个数据库、配置及发布回滚备份文件和 2 个 LVM 元数据备份目录，约 5.51 MiB，均完成内容及元数据校验。累计迁移 35 个目录、395 个散落文件，33 个目录配置为开机 bind 挂载，397 个原路径由符号链接保留。系统盘上被备份挂载覆盖的底层目录已核实为空，没有隐藏的旧备份副本。补迁移明细记录在 `residual-cutover-complete.json`。

标准发布脚本的 11 项既有测试通过，覆盖发布成功、回滚、信号中断、并发锁及清理失败；Shell 语法检查通过。以日常用户实际写入平台备份入口，确认对应文件位于新盘同一设备和 inode。
