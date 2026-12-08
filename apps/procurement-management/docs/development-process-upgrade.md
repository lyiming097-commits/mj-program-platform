# 开发库逐工序工时修复

仅用于 DEBUG 开发环境。命令只处理来源明确为 `procurement-warehouse-development-v2` 或 `procurement-operation-scenarios-v1` 的旧车间任务，不修改产品档案、仓储或其他来源的任务。

## 执行

采购后端容器运行时，先预检：

```bash
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 mj_procurement_management_backend /entrypoint.sh python manage.py upgrade_development_processes --estimated-unit-hours 0.2
```

预检只读，返回任务、工序、保留报工和交接数量，以及 `signature`。执行前备份采购开发数据库，并暂停采购同步 worker，避免同时操作相关任务。将预检的实际指纹传入：

```bash
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 mj_procurement_management_backend /entrypoint.sh python manage.py upgrade_development_processes --estimated-unit-hours 0.2 --expected-signature 预检返回的指纹 --apply
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 mj_procurement_management_backend /entrypoint.sh python manage.py upgrade_development_processes --verify
```

执行在采购单库事务内加锁并重新预检；来源或版本变化时拒绝执行。验证通过后恢复 worker。重复执行不重复创建工序；执行中失败会回滚本次全部变更。

## 数据口径

- 保留任务 UUID、采购来源、前后道、原工序名称及顺序、任务状态、完成与交接数量、人员、报工、交接、返工轮次和工序数量累计。
- 使用原开发场景已经选择的工艺，不根据物料名称猜测或声称这些路线已经由工艺人员确认。存在未知工序、单位冲突、非开发来源的前道或正式仓储任务／领料关联时停止修复。普通业务转换接口的历史保护规则保持原样。
- 工时优先采用路线可用的标准值；缺失时使用命令明确指定的每工序、每基本单位小时数。本次 `0.2` 是开发估算，写入执行工序的 `estimate_hours / estimate_cycle`，不写入公共标准工艺。
- 当前统计只汇总返工起点之后的必需工序：每步优先标准工时，再采用当前轮次估算。缺少任一步工时则返回未维护；包含估算时标记 `hoursSource=estimate`。旧轮次估算不自动沿用。
- 总工时为 `任务数量 × 必需工序单位工时之和`，不把理论工时当作实际生产耗时。
- 修复前快照保存在 `ImportedSnapshot` 的 `procurement-process-upgrade-v1` 中；每个任务追加开发修复审计。修复后核对执行事实指纹、工序顺序、账套归属和当前轮次工时，失败整笔回滚。

按用户后续确认，设备预约功能由另一项改动移除。本命令已适配当前的工艺与工时模型，不再调用被移除的预约模块，也不重建设备预约。计划日期由当前排单页面维护。原执行报告中的预约数量仅描述执行当时的状态。

这些工艺与工时用于持续开发调试，未经生产现场测时确认，不能视作生产标准。

## 2026-11-10 开发库结果

| 核对项 | 结果 |
| --- | ---: |
| 已升级任务 | 27 |
| 执行工序 | 72 |
| 当前必需范围使用估算的工序 | 67 |
| 保留报工 | 26 |
| 保留交接 | 6 |
| 总工时仍为空的任务 | 0 |
| 尚待升级的旧开发任务 | 0 |

已逐项比较修复前快照，确认任务身份、工序、状态、数量、报工、交接和返工事实保留；快照内容指纹未变。后续核验只读，未重复修复数据库。

执行前 PostgreSQL 自定义格式备份与报告保存在本机 `.local/procurement-process-upgrade/20261110-131238-842891/`，不提交、不打包：

- `procurement-before.dump`：修复前数据库备份，已验证可读取。
- `applied.json / verified.json`：原执行及验证结果。
- `current-verified.json`：适配当前模型后的只读核验。

## 验证

独立 PostgreSQL 测试库运行 `business_tests.test_development_process_upgrade` 与 `business_tests.test_development_process_hours`，共 10 项通过，测试库结束后自动删除。覆盖只读预检、非开发来源隔离、完成／返工事实保留、工时统计接口、标准值优先、估算标识、旧轮次隔离、返工范围、幂等、过期指纹、环境限制和失败回滚。

Django check 与前端构建通过。开发场景是用户持续调试数据；自动测试数据只写隔离测试库。

浏览器通过临时接口响应验证工序估算与汇总标识，1440×900、1024×768 均无横向溢出，截图保存在上述运行目录的 `browser/estimates-1440.png` 与 `browser/estimates-1024.png`。临时测试脚本和数据库已清理。真实后端的工时接口由 PostgreSQL 回归覆盖。

额外运行的计划日期／无预约报工用例未通过：日期保存后读取 `task.plan.plannedStart` 时 `task.plan` 缺失。该用例及接口正在随设备预约移除调整，本轮按用户要求不处理该范围，因此不宣称完整排单浏览器回归通过。
