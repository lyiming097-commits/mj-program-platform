# 采购 App 全部待发布更改正式发布

发布时间：2026-11-18 11:20（北京时间）。用户授权发布当前采购 App 工作树中的全部待发布更改；采购前端、后端、物料 worker、仓储 worker 及门户注册已完成配套切换。历史库存清理按用户要求保持暂停。

## 发布范围

- 采购负责人按产品档案一级、二级、三级分类配置及兼容回退。
- 预采购登记的批量日期、表头筛选、全选布局、卡片精简和服务端元数据清理。
- 供应商往来按物料展示及退役导入/批次接口清理。
- 采购流程、总账套、采购制单/合同、库存分页和既有仓储同步清理机制等当前工作树中的后端、前端和 worker 改动。
- 本次不删除业务主档、库存事实、业务单据、权限或审计；不恢复或继续执行历史大表清理。

## 备份与候选

发布前检查 `backups/` 位于 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。数据库、源码、运行配置和旧镜像保存在：

`backups/apps/procurement-management/all-pending-20261118-111022/`

数据库归档约 331 MB，`pg_restore --list` 输出 1,519 个归档条目；源码归档、镜像归档和 SHA-256 清单均已保存。发布使用 `server.env.docker`，23 个 App manifest、Compose 配置和 Secret 预检通过。前端由标准 `app-deploy.sh` 流程构建，Vite 生产构建成功。

## 运行结果

| 服务 | 最终镜像 | 结果 |
| --- | --- | --- |
| `procurement-management-backend` | `mj_program/procurement-management-backend:warehouse-history-cleanup-20261118`（`sha256:c89ea790c7f3018260d08e4c980d2c06eacf43e417a5056902ff9d55f74aef91`） | healthy |
| `procurement-management-material-worker` | 同后端镜像 | healthy |
| `procurement-management-warehouse-worker` | 同后端镜像 | healthy |
| `procurement-management-frontend` | `mj_program/procurement-management-frontend:all-pending-20261117-075236-r2`（`sha256:68ff8aee77f88a2c885ee079fbb089c182fe1f35af4103133bc413e8e1f54f61`） | healthy |

迁移 `0084_warehouse_history_cleanup` 和 `0085_warehouse_history_indexes` 均为已应用状态。Auth、Gateway 和 Portal 已按新注册表重载；门户应用 `procurement-management` 保持 `visible=true`、入口 `/procurement-management/`。

公网入口核验结果：

- `/procurement-management/`：HTTP 200，返回采购前端页面。
- `/?app=procurement-management`：HTTP 200，深链可刷新。
- `/api/procurement-management/access/me`、`/api/procurement-management/inventory/warehouse-summary`：未带登录凭据时均返回 401 `MISSING_AUTH_TOKEN`，登录和权限保护保留。

完整核验摘要在本次目录的 `evidence/public-verification.json`，容器、旧镜像、运行配置和数据库归档清单也在同目录。

## 历史清理暂停

清理专用 PostgreSQL advisory lock `732091482` 在 worker 重建后仍由维护连接持有。验证 `cleanup_warehouse_history --apply --budget-seconds 1` 返回 `cleanup_busy` 且删除数量为 0；库存同步和物料同步仍健康。恢复时按[仓储同步历史清理](warehouse-history-cleanup.md)中的终止锁连接、只读检查和分批命令执行。若 PostgreSQL 重启，连接级锁会释放，需要重新建立暂停连接。

## 回退

如需回退，先停止本次采购服务并核对数据库迁移及清理暂停状态，再使用备份目录中的旧运行配置、旧镜像归档和数据库归档按平台回退流程恢复。数据库回退不会自动恢复已清理的过期展示副本；不要使用全库回灌覆盖发布后的新增业务。
