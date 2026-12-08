# 零部件采购实时库存计算验收

本文件保留 2026-11-04 的历史验收。2026-11-05 已升级为全公司共享库存，库存读取不再需要下文的公司绑定；当前契约、迁移和真实联调结果以 [全公司库存汇总验收](global-inventory-acceptance.md) 为准。

日期：2026-11-04。修改范围仅为采购 App；无新增模型或数据库迁移，未部署，未改写开发业务库、真实仓储单据或真实物料映射。

## 业务结果

零部件采购打开、手动刷新及保存时经采购后端调用仓储正式内部 API，读取当前账套授权仓库的最新库存，不依赖后台同步周期或浏览器缓存。建议及实际采购数量统一为 `max(0, BOM需求 − 可分配库存) + 额外备库量`。

仓储锁定、其他任务的采购占用及调拨计划均从可分配库存中扣除；同一物料跨 BOM 行共享预算。当前选中行未执行的旧计划在同一事务中替换。库存足额时只保存库存使用计划；有额外备库时仍生成对应备库采购量。单行可从多个允许仓库安排计划，仓储原始库存保留六位小数，按每仓向下取四位小数分配。

保存时再次校验仓储版本、范围及采购本地计划；变化返回冲突，要求刷新核对，保持原草稿。仓储不可用、缺失库存行、物料未绑定或稳定身份冲突时阻断，不退回旧缓存或假定零库存。已成功命令幂等重试与历史执行登记更正继续可用。

库存使用计划只防止采购侧重复安排，不是仓储硬锁定，也不代表领料、到货或备料完成；仓储实际办理仍为权威事实。读取与仓储记账之间不存在跨 App 数据库事务。

## 隔离验证

结果：Django `check` 通过；SQLite 74 项、独立 PostgreSQL 75 项（包含并发竞争）全部通过；前端 202 项单元测试、6 项浏览器测试及生产构建通过。构建保留既有的大体积 chunk 提示。

- 后端 `test_parts_planning` 覆盖实时库存替代旧事实、仓储锁定、部分/全部/零库存、额外备库、多仓精度、相同物料跨行、其他任务占用、旧计划替换及库存变化回滚、缺失绑定/库存行、范围/稳定身份冲突、越权、篡改数量、旧客户端缺少签名、离线幂等重放、已执行采购保护与相同四位采购量的库存版本刷新。
- `test_parts_planning_postgresql` 在独立临时 PostgreSQL 容器验证两个任务竞争同一库存：只有一个成功，另一个返回库存变化冲突。
- 回归既有 BOM 分流、仓储同步及流程办理，前端单元测试与构建。
- 真实 Django + 临时 SQLite/附件目录 + 测试仓储 API 契约响应的浏览器验证：初次读取失败可重试、BOM需求 10/库存 6/额外备库 2 得到采购 6、金额 21、刷新失败保留输入、库存变化拦截、刷新后保存的真实后端数量；原有弹窗布局、附件重试、历史登记和离开保护回归。
- 桌面 1440×900、1024×768 和 390×844 窄屏回归无页面溢出。布局截图沿用 [零部件采购表单验收](parts-purchase-form-acceptance.md)，新增 [实时库存抵扣截图](evidence/parts-live-stock/desktop-1440.png)。

浏览器仓储与 Auth 使用显式测试契约响应，未以真实业务数据联调作为验收。临时数据库、附件及 PostgreSQL 容器在结束后清理。

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test procurement_management_api.business_tests.test_parts_planning procurement_management_api.business_tests.test_bom_inventory procurement_management_api.business_tests.test_warehouse_sync procurement_management_api.business_tests.test_task_flow_alignment
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test --test-concurrency=1 apps/procurement-management/frontend/tests/parts-live-stock.integration.test.mjs apps/procurement-management/frontend/tests/parts-purchase-form.integration.test.mjs apps/procurement-management/frontend/tests/stock-call-form.integration.test.mjs
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
```

PostgreSQL 使用独立测试实例，设置其 `DB_ENGINE=postgres/DB_HOST/DB_PORT/DB_USER/DB_NAME` 后执行上述后端模块及 `procurement_management_api.business_tests.test_parts_planning_postgresql`，不能指向业务数据库。

## 开发环境绑定排查（2026-11-05）

在 `127.0.0.1:18081` 对应的采购后端复现：账套 `MJ-001／杭州迈杰教育科技有限公司` 调用仓储 `bindings` 接口时返回 `409 BINDING_REQUIRED`，仓储原因是“未找到有效账套与公司绑定”；采购本地也没有该账套已同步的仓储关联。读取在绑定校验阶段终止，尚未计算物料库存，不代表库存为零。

需要在仓储 App 的“基础参数设置 → 公司管理 → 采购对接”中，为对应的启用公司选择采购账套、启用对接并设置允许仓库，然后回到采购刷新库存。本次排查未修改公司、账套、仓库范围或业务数据，绑定配置仍待完成。

采购端现在将 `BINDING_REQUIRED` 转为明确的配置指引，同时保留错误码和状态码；其他未知错误继续使用安全通用提示。表单不再将所有未就绪状态统一描述为“请重试”，仍禁止在库存未读取成功时保存，保留草稿。客户端回归测试使用仓储真实错误格式；浏览器回归覆盖缺少绑定时显示配置原因、保存禁用，以及解除测试错误后刷新并继续办理。

本次验证：客户端、实时采购计算及仓储同步共 38 项后端测试通过；1 项完整浏览器流程回归通过；前端生产构建通过（保留既有 chunk 大小提示）。真实开发容器复测仍返回绑定缺失，但已展示上述具体原因；这不等同于真实库存链路已打通。
