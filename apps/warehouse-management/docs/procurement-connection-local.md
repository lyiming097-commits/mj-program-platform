# 本地采购对接启用记录

日期：2026-11-05，时间均为北京时间。本记录仅说明当前本地开发环境，不代表线上配置或完整业务验收。

## 已确认范围

用户明确选择“先用迈杰 WH-001 做本地对接，优学暂不启用”。通过真实 Gateway 的管理员配置接口保存，不按名称自动认领其他公司或仓库。

| 配置 | 保存值 |
| --- | --- |
| 仓储公司 | 迈杰教育，编码 `mj`，ID `584` |
| 采购账套 | 杭州迈杰教育科技有限公司，编码 `MJ-001`，ID `a790939e-03dc-5bc1-b281-8eb05ad66d67` |
| 允许收货仓库 | 测试仓库，编码 `WH-001`，ID `2876` |
| 现有有效库位 | `A-0001`，ID `5139`；仅核对，未修改 |
| 绑定状态 | 已启用，绑定 ID `7`，配置版本 `1` |
| 优学时代 | 未创建绑定，未启用 |
| 模拟仓及验收公司 | 未纳入绑定，未新增或删除数据 |

未运行旧的六公司初始化命令；当前公司及仓库与该命令的历史预设不同。未新增公司、仓库、采购单、审批、下推、入库或回传验收数据。

## 运行及验证

- 恢复既有 `mj_warehouse_management_procurement_worker`，沿用已声明的开发挂载和服务身份；进程与容器健康检查通过，心跳持续更新。
- 首次来源核对成功时间为 `2026-11-05 10:51:52`，后续核对时间继续推进，绑定无同步错误、无阻断来源或失败回执。
- 采购接口真实返回 `MJ-001` 当前已发布来源为 0，因此未导入新来源；没有待发送回执，不把空队列视为完整回传验收。
- 未启动采购侧独立的仓储读取／预留 worker，未变更其队列、预留逻辑及其他公司的配置。全公司库存读取与本绑定仍为不同接口能力。
- 配置前后核对全部库存余额与流水：余额均为 47 条，流水均为 57 条；逐行内容 SHA-256 均保持一致。配置与空来源核对没有改变库存、人工锁定或业务预留。
- 真实浏览器经 Gateway 检查采购对接抽屉、启用状态、账套及仓库显示、刷新持久化和整页横向溢出。`1440×960` 检查通过，无仓储业务写入或页面脚本错误；`1024×768` 首轮首次打开通过，但刷新后曾一次加载失败，连续 3 次带网络观察的只读定向复验通过，无失败请求及仓储业务写入。该偶发失败尚未稳定复现或确认根因，不能将定向复验描述为整轮回归通过。未修改运行时代码，不使用强制点击。
- `manage.py check`、`migrate --check`、`appctl.py check --skip-secrets` 和仓储范围 `git diff --check` 通过。本次未修改运行时代码、模型或迁移，未执行完整前后端回归。

真实浏览器截图位于本地忽略目录：

```text
apps/warehouse-management/.runtime/screenshots/procurement-connection-20261105/mj-1440.png
apps/warehouse-management/.runtime/screenshots/procurement-connection-20261105/mj-1024.png
apps/warehouse-management/.runtime/screenshots/procurement-connection-20261105/mj-1024-attempt-2.png
```

## 备份与待验证边界

保存前分别备份仓储与采购开发库，两个 PostgreSQL 自定义格式备份均经 `pg_restore --list` 验证可读：

```text
apps/warehouse-management/.runtime/backups/procurement-connection-20261105.NEMaAE/warehouse.dump
apps/warehouse-management/.runtime/backups/procurement-connection-20261105.NEMaAE/procurement.dump
```

备份仅留本机，不提交或打包。恢复涉及覆盖数据库，不能直接作为普通重试步骤；需另行确认目标与恢复范围。

后续使用真实已审批、已下单并明确下推的采购单，验证来源进入、分批收货、质检、实际上架记账及累计事实回传。当前仅完成绑定、后台空来源核对及设置页面持久化验证，不宣称完整采购收货链路通过。`WH-001` 当前名称为“测试仓库”，本次授权仅用于本地对接，不作为生产仓库配置依据。

配置入口与排障见 [采购协同运行说明](procurement-collaboration.md)。未执行生产部署，未修改权限、根 Compose、Gateway 或其他 App 源码。
