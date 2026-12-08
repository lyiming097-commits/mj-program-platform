# 采购自维护工艺与工时联调数据

> 2026-11-18 更新：采购侧工艺工时配置维护及模拟配置命令已删除，本页对应维护入口/命令仅作历史记录。现行范围、迁移及未发布状态见[设置移除记录](remove-product-process-settings-20261118.md)。历史生产执行和真实报工继续保留。

本工具只在 `DEBUG` 开发环境运行，给已明确标识为开发数据的采购来源补充本地公共路线。使用 `procurement-warehouse-development-v2`、`procurement-operation-scenarios-v1` 两个数据集的 BOM 自制材料、生产明细、自制产品和装配目标确定范围。混合其他来源的任务不纳入；不会批量修改整个物料目录。

入口为“设置 → 产品与采购分工 → 工艺与工时”。路线对全部账套共用。模型、接口和计算规则保持原样，不读取产品档案的工艺和工时，不重建设备预约。

## 执行

先预检，默认不写库：

```bash
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 mj_procurement_management_backend /entrypoint.sh python manage.py seed_development_processes
```

预检返回范围、将创建的路线、需补充的执行估算及指纹。执行前备份采购开发 PostgreSQL，使用实际指纹执行：

```bash
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 mj_procurement_management_backend /entrypoint.sh python manage.py seed_development_processes --apply --expected-signature 预检返回的指纹
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 mj_procurement_management_backend /entrypoint.sh python manage.py seed_development_processes --verify
```

命令与车间执行共用账套锁，与工艺设置共用物料锁，事务中重新预检；版本或数据变化时拒绝旧指纹。创建、补值、审计、前置快照及验证一起提交，失败全部回滚。重复执行不增加重复路线、工序或快照；遇到新开发任务可再次预检补充。

已有路线完整保留，包括后续人工改动。停用、缺少必需的装配工序、缺失工时或单位冲突的配置会阻止执行，须先通过采购设置核对。没有显式配方的材料不按名称自动猜测工艺；可先人工维护，再执行补数。

## 模拟口径

每道工序分别维护计时、计件单位工时，单位为小时 / 物料基本单位；运行时优先计件值，计件为空时才采用计时值。

| 工序 | 计时 | 计件 |
| --- | ---: | ---: |
| 钣金下料 | 0.05 | 0.04 |
| 钣金折弯 | 0.04 | 0.03 |
| 钣金五金 | 0.03 | 0.025 |
| 钣金焊接 | 0.12 | 0.10 |
| 钣金抛光 | 0.06 | 0.05 |
| 钣金喷塑 | 0.08 | 0.06 |
| 木工 | 0.30 | 0.25 |
| 装配 | 0.75 | 0.60 |

显式物料配方在 `backend/procurement_management_api/development_data/process_seed/recipes.py`：

- `3.1.03.0013` 使用六道钣金后转木工；`3.1.03.0014 / 0015` 使用木工，延续既有场景的车间覆盖。**卡扣的这些路线仅用于联调分支，不能用作真实制造指令。**
- `4.2.05.3331 / 3367`、`4.2.08.4311 / 4312 / 4634` 使用六道钣金模拟路线。
- `4.2.05.3585 / 3596–3601 / 3611` 使用木工。
- `4.2.10.2522 / 2523 / 2820` 使用喷塑。
- `9.1.12.0258` 使用装配，0.6 小时 / 台；10 台的新装配单理论工时为 6 小时。

这批值是显式开发模拟参数，未经生产测时。新下达任务按正常规则冻结公共配置，因此接口中的 `hoursSource=procurement`、统计中的 `standard` 表示采用已维护的配置，**不能据此把模拟数值视为现场标准**。路线及配置工序的创建者为 `procurement-local-process-demo-v1`，并有 `seed_development_process` 审计和同名 `ImportedSnapshot` 前置快照可追溯。

已下达任务保留原路线快照及工序身份，不把新公共配置强行套到历史任务上。仅为缺失当前轮次工时的必需执行工序补 `estimate_hours / estimate_cycle`，标记 `developmentSimulation`、记录开发审计；已有标准工时或当前有效估算均保留，旧轮次估算不自动复用。普通任务的返工继续要求核对本轮估算，命令不会自动运行或填充。

任务状态、完成数、交接数、工序顺序、返工起点、计划日期、报工、工资和仓储事实保留并核对指纹。不回填历史实际报工小时数，不把理论值伪装成实际耗时。此次持久模拟数据用于后续联调，自动测试数据仅使用隔离 PostgreSQL 测试库并在结束后销毁。

## 验证范围

`business_tests.test_development_process_seed` 覆盖只读预检、幂等、人工配置保护、非开发及混合来源隔离、单位冲突、环境限制、过期指纹、当前轮次估算、历史事实保留、审计和数据同时回滚，以及实际采购接口的下达 → 报工 → 跨车间交接 → 装配下发和工资计算。

仓储调用在隔离测试中使用既有测试桩；开发库执行仅补充采购配置与缺失估算。完整跨 App 库存、领料、质检和出入库仍按真实业务操作推进，不能仅凭工艺补齐就认定所有订单已完成跨系统验收。

## 2026-11-10 开发库执行结果

| 项目 | 结果 |
| --- | ---: |
| 开发采购来源任务 | 73 |
| 新增公共路线 | 20 |
| 新增配置工序 | 51 |
| 补充缺失的执行工序估算 | 1 |
| 已核对的车间任务 | 28 |
| 已核对的执行工序 | 73 |
| 工时仍缺失的开发车间任务 | 0 |

执行前已备份 PostgreSQL 自定义格式文件并验证可读取。执行后再次预检及重放均无待补项目，未创建重复数据。备份、预检、执行、只读核验与幂等报告保存在本机 `.local/procurement-local-process-demo/20261110-145849-620747/`，不提交、不打包。

Django check 通过；隔离 PostgreSQL 的本工具、旧工序修复、工时统计、采购本地来源、路线、车间及装配回归共 **46 项通过**，测试库自动销毁。本轮没有前端改动。
