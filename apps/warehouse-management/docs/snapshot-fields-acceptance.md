# 快照字段按单据类型精简与去重验收

日期：2026-11-02。范围为仓储来源详情、实际单据详情及单笔／批量办理的补充快照展示，同时交付本地开发库旧描述值清理命令。字段说明见[单据字段目录](document-fields.md#只读详情的补充字段)。所有改动位于仓储 App 内，未提交或部署。

## 实现规则

- [`snapshotDetailFields`](../frontend/src/data/finance/detailFields.js) 与表单可录入字段、完整快照注册、CSV、打印分别维护。实际类型和真实原单关联优先于“其他”列表分组。
- 其他入库、其他出库和调拨使用各自已确认的扩展字段集合；采购、生产、委外、销售、领料分别使用自身来源集合；退料和采购退货关联出库不套用手工单据全集；未知类型仅显示公共信息。
- 源单视图不显示实际记账或仓库审核字段。实际单据仅在有对应仓储审核流程或真实审核依据时显示仓库审核；调拨发出与接收继续独立展示。
- 基本信息、主物料表优先。调用方通过 `displayedHeaderKeys`、`displayedLineKeys` 声明已显示字段；打印次数、库存单位成本及来源办理进度据此去重。物料代码在补充表中保留，便于定位。
- 公司字段配置按底层 `sourceKey` 去重，选用排序最前的启用别名。配置不能重新启用其他业务类型不适用的字段。不同语义即使值相同也不合并。
- 适用空值保留“未提供”，零值、布尔值不丢失；没有剩余补充字段时隐藏快照区。不新增历史折叠区。

## 页面入口与截图

以下场景经过本地 Gateway、真实 Auth、真实 API 和 PostgreSQL。验收只追加 `warehouse-acceptance:e2e:snapshot-fields:AC-SNAPSHOT-*` 或原有 `description-fields:AC-DESC-*` 标识的数据；未强制点击，未通过修改组件状态完成操作。

| 入口 | 启用条件与实际核对 | 1440×960 | 1024×768 |
| --- | --- | --- | --- |
| 入库 → 实际记录 → 其他入库详情 | 具体公司；无来源审核、来源打印、摘要、用途或产品字段；打印与成本不重复；空验收人仍为“未提供”，计划单价 `0.0000` 保留 | [截图](evidence/snapshot-fields/manual-inbound-1440.png) | [截图](evidence/snapshot-fields/manual-inbound-1024.png) |
| 出库 → 实际记录 → 其他出库详情 | 具体公司；用途、部门、业务员、发料、领料人适用；仓库审核与记账为“否”；工程项目和行备注保留 | [截图](evidence/snapshot-fields/manual-outbound-1440.png) | [截图](evidence/snapshot-fields/manual-outbound-1024.png) |
| 盘点与调拨 → 调拨详情 | 具体公司；无来源审核、领料、计划模式和通用记账标志；保留真实仓库审核及辅助数量 `0.000000` | [截图](evidence/snapshot-fields/transfer-1440.png) | [截图](evidence/snapshot-fields/transfer-1024.png) |
| 入库 → 采购订单 → 订单详情 | 来源有效已审批；主信息已有审批结果与负责人，不重复来源审核标志和采购经办；源单不显示实际库存记账信息 | [截图](evidence/snapshot-fields/purchase-source-1440.png) | [截图](evidence/snapshot-fields/purchase-source-1024.png) |
| 采购来源 → 登记／继续收货 | 使用已选真实来源；主表已有累计与剩余额度，补充区仅保留尚未展示的进度及来源信息 | [截图](evidence/snapshot-fields/purchase-receipt-1440.png) | [截图](evidence/snapshot-fields/purchase-receipt-1024.png) |
| 采购来源 → 入库记录 → 实际详情 → 返回 | 冻结来源价格保留；库存单位成本不重复；返回恢复原来源及入库记录页签，关闭来源后焦点回到触发器 | [截图](evidence/snapshot-fields/purchase-actual-1440.png) | [截图](evidence/snapshot-fields/purchase-actual-1024.png) |
| 入库 → 采购 → 批量收货 | 来源有剩余额度；补充区排除主表的剩余可收量，仍显示未在主表呈现的累计及待办理信息 | [截图](evidence/snapshot-fields/purchase-batch-1440.png) | [截图](evidence/snapshot-fields/purchase-batch-1024.png) |
| 入库 → 生产任务单／委外订单 → 来源详情 | 产成品表不混入子项类型、单位用量；投料子表保留对应字段；源单不显示仓储审核和记账字段 | [生产](evidence/snapshot-fields/production-source-1440.png)、[委外](evidence/snapshot-fields/outsourced-source-1440.png) | [生产](evidence/snapshot-fields/production-source-1024.png)、[委外](evidence/snapshot-fields/outsourced-source-1024.png) |
| 出库 → 销售订单 → 来源详情 | 销售来源保留自己的字段集合，不显示实际单据的仓库审核、库存成本和本系统打印次数 | [截图](evidence/snapshot-fields/sales-source-1440.png) | [截图](evidence/snapshot-fields/sales-source-1024.png) |
| 全部公司 → 实际详情 | 可查看精简后的快照；打印登记、核对实际到货仍禁用，不能按记录归属绕过只读 | [截图](evidence/snapshot-fields/all-company-1440.png) | [截图](evidence/snapshot-fields/all-company-1024.png) |

宽表仅在自身容器内滚动；有溢出时实测方向键滚动，无溢出时保留自然布局。整页与详情正文均检查无横向溢出。原有表单回归还验证单笔／批量字段集合、领料人唯一输入、草稿离开保护、失败保留草稿和批量重新核对。

CSV 继续使用当前结果与既有字段契约；入出库均核对下载中的真实单号。独立打印预览继续包含完整模板字段，预览不登记打印次数；[入库1440](evidence/snapshot-fields/print-inbound-1440.png)、[入库1024](evidence/snapshot-fields/print-inbound-1024.png)、[出库1440](evidence/snapshot-fields/print-outbound-1440.png)、[出库1024](evidence/snapshot-fields/print-outbound-1024.png)。

## 开发库旧字段清理

命令：[`cleanup_warehouse_description_fields`](../backend/warehouse_management_api/management/commands/cleanup_warehouse_description_fields.py)。策略、计划和核对分别位于 [`policy.py`](../backend/warehouse_management_api/acceptance/description_cleanup/policy.py)、[`service.py`](../backend/warehouse_management_api/acceptance/description_cleanup/service.py)、[`audit.py`](../backend/warehouse_management_api/acceptance/description_cleanup/audit.py)。

命令仅允许本地 DEBUG PostgreSQL，默认只预览。候选仅为手工其他入库、其他出库及原生调拨，按表单保留清单清空不适用描述：文本变为空字符串，可空数值变为 `null`。真实来源驱动单据不清理；候选中存在真实来源外键、上游行标识或采购退货关联时整单跳过并报告。保留来源说明、适用字段、真实关联、备注、数量、成本、状态、时间、版本、令牌、签名和事件。

预览列出公司、单据、表、记录 ID、旧值、新值和字段数量，并生成 `planHash`。备份后用同一摘要显式应用；范围或目标旧值变化时拒绝执行。应用事务锁定仓储表，更新前后校验所有非目标字段的行数与 SHA-256、库存余额与流水核对结果以及目标新值；失败整批回滚。

```sh
# 默认预览；以下命令在平台根目录运行。
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py cleanup_warehouse_description_fields

# 先备份当前开发库并验证备份可读性，再将占位符替换为本次预览的 planHash。
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py cleanup_warehouse_description_fields \
  --apply --expected-plan HASH_FROM_CURRENT_PREVIEW
```

本次实际开发库为 `warehouse_management_db`。先生成 `.runtime/backups/snapshot-description-fields-20261102.dump`，再用 `pg_restore --list` 检查可读性；备份为本地产物，不加入交付文件。预览及应用均为 **0 条待修改记录、0 个字段值、0 条冲突跳过**，无需改写现有业务数据。**62 张仓储表**的非目标事实前后完全一致；核对时有 4,832 条库存余额和 7,452 条流水，余额与流水核对错误前后均为 0。

清理清单、各表行数及核对摘要保存在 [development-cleanup-20261102.json](evidence/snapshot-fields/development-cleanup-20261102.json)。该清单记录清理事务当时的数据，后续显式浏览器验收追加的数据不属于该时间点的清理范围。重复执行与失败回滚通过独立 PostgreSQL 测试验证。

## 测试及执行记录

字段测试覆盖各来源与实际类型、三个手工集合、退料／退货、未知类型、公司配置、别名排序和排除、空值、零值、布尔值以及不同语义不误合并。后端覆盖默认预览、范围与旧值变化拒绝应用、跨公司范围、来源冲突跳过、事务回滚、非目标数据／事件／幂等不变、库存核对及重复执行。

前端目录：

```sh
npm test
npm run build
PLAYWRIGHT_HTML_OPEN=never PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/snapshot-fields-browser-report \
  npx playwright test snapshot-fields.spec.js description-fields.spec.js --reporter=line,html
```

独立 PostgreSQL 测试使用 `WAREHOUSE_TEST_DB_NAME=test_warehouse_description_cleanup_20261102` 和 `mj_backend.test_settings`，运行 `test_description_cleanup`、`test_finance_snapshots`、`test_finance_configuration`、`test_source_snapshot_boundaries`、`test_snapshot_copy_defaults`、`test_document_printing`；开发库不作为测试库。

| 检查 | 结果 |
| --- | --- |
| 完整前端测试 | 343 通过、0 失败、0 跳过 |
| 前端构建 | 通过；保留现有 xlsx 分块超过 500 kB 的提示 |
| 相关浏览器整轮回归 | 12 通过、0 失败、0 重试，2.1 分钟；两种尺寸各 3 个快照场景和 3 个原有表单场景 |
| 独立 PostgreSQL 定向回归 | 31 通过；补充来源标识冲突检查后清理专项 11 通过 |
| DBML | 通过，覆盖 62 张仓储表、全部具体字段、公司外键和公司内唯一约束；本轮无模型或迁移变化 |
| `appctl.py check --skip-secrets` | 通过，21 个 App manifest；按命令参数未检查 Secret |
| 仓储范围 `git diff --check` | 通过，无空白错误 |

日志相对于仓储 App：`.runtime/snapshot-fields-unit-tests.log`、`.runtime/snapshot-fields-build.log`、`.runtime/snapshot-fields-backend-tests.log`、`.runtime/snapshot-fields-cleanup-tests-final.log`、`.runtime/snapshot-fields-browser-verified.log`。浏览器报告为 `.runtime/snapshot-fields-browser-report/index.html`。

测试入口：[详情字段](../frontend/tests/finance-detail-fields.test.js)、[来源投影](../frontend/tests/movement-source-detail.test.js)、[清理与保护](../backend/warehouse_management_api/tests/test_description_cleanup.py)、[浏览器快照回归](../frontend/tests/browser/snapshot-fields.spec.js)、[原有表单回归](../frontend/tests/browser/description-fields.spec.js)。

## 验收边界

早期浏览器运行曾遭遇后端热重载的 502，以及 Auth PostgreSQL `too many clients already` 导致的 500／503；失败日志保留在 `.runtime/snapshot-fields-browser-debug*.log`、`.runtime/snapshot-fields-browser.log`、`.runtime/snapshot-fields-browser-final.log`。环境恢复后，最终组合整轮 12 项通过，报告对应 `.runtime/snapshot-fields-browser-verified.log`。没有修改 Auth、网关或共享组件来绕过验证。

本轮只覆盖上述相关浏览器场景，不声称全仓储全部浏览器套件完成。普通用户完整身份矩阵、退料与退货全部关联交互、真实打印计次交互未在本轮重新做端到端验收；字段与后端专项覆盖其相关规则。实体打印机、系统打印对话框和纸张输出未验证。
