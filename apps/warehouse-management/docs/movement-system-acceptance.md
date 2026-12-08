# 出入库体系完善验收（2026-10-23）

基准为 `prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html` 的固定子模块版本及本轮确认的业务规则。实现继续使用真实 Auth、Gateway、API 和 PostgreSQL；六页导航、全部公司只读及公司独立配置保持。修改仅在仓储 App 内，没有新增模型字段、迁移或端点。

## 来源与办理边界

| 入口或分支 | 启用条件及结果 | 自动化证据 |
| --- | --- | --- |
| 采购来源列表、候选、汇总、完整结果导出 | 首次准入须明确审批为真；假、空值且无仓储历史的来源在分页和汇总前排除，历史来源保留 | `test_source_admission.py`、`test_source_admission_reads.py`、`source-admission.test.js` |
| 历史采购来源及实际收货 | 继续在来源列表保留并按真实 ID 追溯；假审批提示未审批通过，空值提示审批信息缺失，停止正常办理，不自动补批准 | 同上及 `source-admission.spec.js` |
| 收货后来源撤回、关闭、取消审批或版本变化 | 禁止新增收货、质检、作业分配和完成入库；真实采购退货按原单、可退量办理。恢复来源仍核对原收货版本，刷新不重新绑定 | `test_source_continuations.py`、`test_source_revocation_concurrency.py`、`source-admission.spec.js` |
| 生产及委外来源 | 生产须有效下达且未关闭；明确撤销覆盖旧下达日期。委外须明确批准、有效、未关闭且有剩余额度 | `test_source_feeding_boundaries.py`、`test_source_admission_reads.py`、`receiving-alignment.spec.js` |
| 全部公司、停用公司 | 业务响应不暴露可写动作，写入接口再次校验。公司筛选不改变 App 权限 | `test_workflow_integrity.py`、`test_source_admission.py`、`companies.spec.js`、`auth.spec.js` |

来源接口返回 `warehouseEligibility` 及 `canWork`、`disabledReason`、`reasonCode`；单据返回 `availableActions` 和不可办理原因。服务端最终检查不依赖前端禁用状态。

## 入库分支

| 业务入口 | 分支与库存结果 | 自动化证据 |
| --- | --- | --- |
| 采购登记、批量采购收货 | 分批、逐物料数量、不同仓库和库位拆单；待质检和待上架均占来源额度，登记不增加库存 | `test_batch_operations.py`、`test_stock_concurrency.py`、`batch-operations.spec.js` |
| 采购质检、批量质检 | 全合格、部分合格、全不合格；逐行原因必填，合格加不合格等于实收。批量实收只读；记账或生成退货依据后不能改写 | `test_receiving_workflow.py`、`test_batch_operations.py`、`latest-quality-returns.spec.js` |
| 未入库不合格退货 | 下推只保留退货依据，不扣库存、不释放补货额度；确认实际退回才释放额度 | `test_receiving_workflow.py`、`test_source_admission.py` |
| 入库后采购退货 | 关联原入库行和可用批次；实际退回才扣库，形成关联出库和流水 | `test_receiving_workflow.py`、`latest-quality-returns.spec.js` |
| 生产完工、委外收货 | 逐行真实位置、有效默认仓库、表头批量赋值后可单独修改；原子拆单，登记不增加库存，上架一次完整记账 | `test_production_receipt.py`、`test_receiving_workflow.py`、`receiving-alignment.spec.js` |
| 生产退料 | 关联真实已出库领料行，保留原批次；待上架也占可退额度，原任务关闭后仍可退料 | `test_receiving_workflow.py`、`test_source_feeding_boundaries.py` |
| 其他入库 | 草稿、到货核验、分配、完成；实收可超原登记，不套采购额度。空单、负数及全零不能记账 | `test_putaway.py`、`test_drf_workflows.py`、`batch-operations.spec.js` |
| 重核数量或批次 | 取消原库位和分配，重新分配后才能记账；生产退料不能改为无关批次 | `test_putaway.py`、`test_receiving_workflow.py` |

生产来源进度按实际已入库、待上架和计划量判断，登记额度用完不代表完成。采购、生产、销售和领料进度保持六位小数字符串；摘要及明细按基本单位分别累计，不混加不同单位。

## 出库、领料与调拨

| 业务入口 | 分支与库存结果 | 自动化证据 |
| --- | --- | --- |
| 销售下推 | 待审核、待出库（含备货）、已出库、归档；需求只读，备货不锁库存。确认时重验当前审批、下推版本、批次、锁定量和累计可用量 | `test_preparation_workflows.py`、`test_workflow_integrity.py`、`latest-outbound.spec.js` |
| 生产领料 | 草稿、备货、待实领；领足完成，少领填原因待补领，无货可保存待补领，允许返回调整备货。只有实领确认扣库 | `test_preparation_workflows.py`、`test_requisition_atomic_edit.py`、`feeding-linked-detail.spec.js` |
| 同公司调拨 | 待审核、待备货、待发出、运输中、待接收确认、已完成；发出扣源，整单接收增目标。实际出库投影按类型及真实 ID 去重 | `test_transfers.py`、`movementSources.test.js`、`latest-outbound.spec.js`、`prototype-gaps.spec.js` |
| 其他出库 | 待审核、待拣货、已出库、已完成；同库存位置多行按合计校验，确认时锁定并重验可用库存 | `test_batch_operations.py`、`test_stock_concurrency.py`、`operations.spec.js` |
| 委外实际耗用 | 关联完成的原委外收货，按填写数量、多仓分单原子记账；禁止全部为零及重复登记，不按公式自动耗用 | `test_outsourced_consumption.py`、`feeding-linked-detail.spec.js` |

已记账单据不直接改数量或撤销，使用既有关联退料和退货路径。备货后库存被其他业务使用或锁定时，确认失败保留备货，不产生部分出库或流水。

## 批量、重试与交互

- 全选仅作用当前页可办理单据；翻页、筛选和公司切换清空选择，排序保留有效选择。不增加跨销售、领料或调拨单的批量记账。
- 一项失败整批回滚。收货及质检错误携带单号和物料；不会静默跳过错误项。
- 批量收货、质检及单笔采购、委外、生产登记、退料、退货、实际耗用使用冻结提交快照。网络结果不明时禁止改内容，同令牌原样重试；明确业务失败允许修正，内容冲突被拒绝。
- 业务提交成功但刷新失败时保留界面和草稿，明确提示重新加载，禁止再次提交。生产实领确认同样保护数量和令牌。
- 来源、子单据返回、Escape、未保存提示、焦点归还及路由离开保护继续使用现有容器；两种桌面尺寸均检查内部滚动及整页无横向溢出。
- 来源与实际记录分页各自保留页码及每页条数；旧视图响应仅更新自己的缓存，不能重写当前视图页码。`server-pagination.spec.js` 使用可控延迟复现并覆盖这一交错顺序。

测试只追加自己生成的 `warehouse-acceptance:e2e:`／`AC-` 标识记录，不清理开发库或创建 Auth 用户。期初导入验收先明确创建可用库位，不能靠导入绕过位置校验。实体打印机、纸张输出和硬件扫描枪未验证；浏览器打印登记不代表实体输出成功。

## 验证结果与复现

2026-10-23 最终验证结果如下。浏览器在稳定工作树上串行完成整轮，无重试及跳过；回归期间后端、前端源码和测试文件校验和保持一致。

| 检查 | 结果 |
| --- | --- |
| 独立 PostgreSQL 后端全套 | 301 项通过，无跳过；包含来源撤回并发、批量回滚、多仓耗用和备货后库存不足 |
| 前端单元及静态契约测试 | 180 项通过 |
| 前端构建 | 通过；保留现有 SheetJS 约 500 kB 分包提示 |
| Gateway 完整浏览器套件 | 205 项通过，13.5 分钟，覆盖 1440×960 和 1024×768；不是定向结果拼接 |
| 分页、表格、公司、出库及实际记录定向复验 | 45 项通过；包含可控延迟的跨视图分页回归 |
| 浏览器完成后的开发库只读审计 | `relationshipErrors: 0`、`balanceErrors: 0`，库存余额与流水汇总一致 |
| 迁移检查 | 无待生成迁移，现有迁移全部应用 |
| DBML | 55 张业务表、具体字段、公司关联及唯一约束一致 |
| 平台及差异检查 | 21 个 App manifest 通过（跳过 Secret），仓储范围 `git diff --check` 通过 |

来源撤回后历史保留、停止质检与正常推进、真实退货办理、提交结果不明时冻结原令牌重试、版本变化保留草稿、成功后刷新失败，以及两种尺寸下的内部滚动与焦点归还均由自动化覆盖。实体打印机、纸张及硬件扫描枪仍未验证。

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
PLAYWRIGHT_HTML_OUTPUT_DIR="$PWD/apps/warehouse-management/.runtime/flow-browser-report" \
  npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  --output ../.runtime/flow-browser-results
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_flow_final \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py audit_warehouse_companies
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py makemigrations --check --dry-run
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py migrate --check
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

本轮整套浏览器报告位于 `.runtime/flow-browser-report/index.html`，`.runtime/flow-browser-results/.last-run.json` 为 `passed` 且失败列表为空。用例附件在 `.runtime/flow-browser-results/`，业务截图位于 `.runtime/browser/`：`batch-*-{1440,1024}.png`、`receiving-*-{1440,1024}.png`、`source-admission-*-{1440,1024}.png`、`single-receiving-retry-{1440,1024}.png`。运行产物不替代源码测试和本验收记录，不自动提交或部署。
