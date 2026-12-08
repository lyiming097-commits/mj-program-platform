# 零部件采购执行登记响应优化

验证日期：2026-11-05。范围为备料节点“零部件采购”的保存、历史登记修改及附件补传。

## 原因与测量

保存多行零部件时，生成采购合同后会逐份调用采购草稿保存。每份采购单的审计事件都同步计算关联任务的全部进度、归档条件及节点时效，最后的任务登记审计又计算一次。10 行场景共执行 11 次整单进度计算。

前端 `command()` 还等待一轮全量工作台加载，表单保存后再通过 `reload` 事件触发第二轮。全量加载包括所有任务、BOM、档案和设置，与本次登记无关的数据也阻塞按钮返回；每个附件原先也会触发全量加载。

使用隔离 SQLite、真实 Django API 路径、明确的 BOM 和仓储接口 fixture 测量；以下后端数据启用了 cProfile，包含分析开销，不等同于开发网关的实际网络延迟。

| 10 行登记 | 修复前 | 修复后 |
| --- | --- | --- |
| API 耗时 | 2.788 秒 | 1.178 秒 |
| SQL 查询 | 2401 次 | 1003 次 |
| 整单进度计算 | 11 次 | 1 次 |
| 提交时仓储实时库存查询 | 1 次 | 1 次 |

隔离浏览器回归会挂起全量任务列表 GET：修复前 POST 成功后 1.5 秒仍无法关闭表单；修复后无需该请求，单行登记点击至关闭约 0.35–0.56 秒，其中 POST 后等待约 0.13–0.21 秒。两组数据对应不同场景，不作同规模对比。

## 实现边界

- 在执行登记原有数据库事务内合并当前任务的时效计算，在提交事务前按完整业务事实计算一次。采购合同自己的节点时效及每份业务审计继续即时保存；其他任务、显式历史时间不参与合并。异常时不执行合并结果，原事务整体回滚，批次上下文同步清理。
- 零部件保存后读取当前任务、相关采购/生产单、当前 BOM、当前账套库存策略及全公司库存。关联单据去重，最多四路并发，原有合同即使变成取消状态也重新读取。保留其他任务、目录、表格设置、公共设置和并发目录读取结果。
- 表单完成后只读取一次当前任务的执行详情。附件沿用原登记结果逐个上传，失败只补传剩余文件，不重新创建登记，也不逐文件加载整个工作台。
- 提交前的实时库存与占用签名、任务和 BOM 版本、人员权限、采购校验、预留状态确认及幂等键保持生效。保存后的读取失败提示“已保存、请刷新核对”，不将已提交写入作为失败重做。库存读取失败保留旧值并展示读取错误，不伪造零库存。
- 没有修改页面布局、数据库模型或跨 App 接口；没有部署或向开发库写入验收业务记录。

## 回归入口

- 后端 `business_tests/test_preparation_performance.py`：真实多行保存的计算次数和查询预算，库存仍实时读取，审计完整，重复提交无重复采购单，以及最终时效计算失败时整体回滚、原请求可重试。
- 前端 `tests/preparation-refresh.test.js`：相关数据合并、并发状态保留、合同去重与取消状态、库存读取失败。
- 浏览器 `tests/parts-save-performance.integration.test.mjs`：慢列表隔离、保存回显、连续编辑、刷新持久化、保存失败保留草稿，以及附件部分失败后仅补传剩余文件。

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python \
  apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_preparation_performance \
  procurement_management_api.business_tests.test_parts_planning \
  procurement_management_api.business_tests.test_parts_reservations \
  procurement_management_api.business_tests.test_task_flow_timing \
  procurement_management_api.business_tests.test_production_preparation --noinput

PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  node --test --test-concurrency=1 \
  apps/procurement-management/frontend/tests/parts-save-performance.integration.test.mjs
```

后端上述 42 项回归、Django check 和前端构建通过。新增浏览器 3 项通过，覆盖 1440×900 和 1024×768、保存后的读取失败与附件重试；原有车间生产 2 项及图纸/BOM 局部刷新 3 项浏览器回归通过。新增刷新状态及既有任务响应状态共 5 项单元回归通过。

全量前端单元测试 222 项通过、1 项失败：既有 `disabled-feedback.test.js` 检出本次未修改的 `ReservationCancellationDialog.vue` 及 `ProcurementPermissionChoices.vue` 缺少禁用原因封装，本轮未改动这些组件。
