# 融合版原型批量操作验收

本轮仅补齐融合版原型已有的四项批量能力。保留真实 Gateway、API、PostgreSQL、具体公司写入限制及原有状态链；没有增加跨单据销售、生产、委外或调拨批量记账。

## 入口与办理结果

| 原型入口 | 启用条件 | 实现及预期结果 | 自动化证据 |
| --- | --- | --- | --- |
| 入库 → 全部来源／采购订单 → 来源单 → 批量收货 | 具体启用公司，采购来源有效、已审批、未关闭且有剩余额度 | 表头全选仅勾选符合条件的采购单，多物料按单计数；按订单、物料分别填写数量和位置，确认核对后整批登记；不同位置分单，全部生成单据可继续查看／质检，不增加库存 | `batch-operations.test.js`、`test_batch_operations.py`、浏览器 `all-source select-all…` |
| 入库 → 全部来源／采购订单 → 实际记录 → 批量质检 | 新流程采购收货，尚未质检、未记账且未生成退货依据 | 按收货单分组，实收只读，合格可填，不合格精确自动计算且逐行必填原因；整批保存或整批回滚，不增加库存 | 同上；包括服务端已保存但响应丢失后的同令牌重试 |
| 其他入库／其他出库 → 添加物料 | 具体公司，表单未提交 | 每次添加 1–100 行，独立行标识、物料／批次留空、默认数量 1；聚焦首个新增物料，Enter 跳转下一行、末行新增；同库存出库按合计校验 | `batch-operations.test.js`、浏览器 `other inbound and outbound…` |
| 发起调拨 → 库存搜索、多选 | 同公司不同有效仓库，库存可用且未锁定 | 当前结果全选、清空、搜索保留已选；真实库存 ID 去重，重复全选保留数量及目标库位；切换来源保护草稿；保存待审核，未发出不扣库存 | `batch-operations.test.js`、`test_batch_operations.py`、浏览器 `transfer filtered select-all…` |

筛选及刷新收敛列表选择，排序保留选择，公司、标签及视图切换清空选择。打开表单即固定单据和版本，后续刷新不重建草稿；资格变化阻止新提交。全部公司仅查看，不能通过批量选择绕过限制。

## 请求与事务

- 提交冻结内容和命令令牌。网络结果不明时锁定草稿，重试原内容、原令牌；明确业务失败保留草稿，修改后重新生成令牌。
- 批量质检复用现有事件令牌、签名及命令锁；同内容重试不重复质检、不追加重复事件，不同内容复用令牌返回冲突。
- 单据内加行及调拨沿用现有创建接口，并复用事件令牌保护创建重试。没有新增端点、模型字段或迁移。
- 操作成功但刷新失败时显示“操作已成功，但列表刷新失败，请重新加载”，禁止再次提交业务。
- 批量质检服务端同时拒绝改写实收数量，单笔核验仍保留实收修改能力。
- 来源列表批量预取明细、执行与退货事实，不缓存跨请求业务结果。复测采购、生产、销售、委外列表各 3 张真实历史单据，序列化结果与原查询一致，分别仅需 5、5、5、4 次查询；办理与额度锁定逻辑保持原样。

## 独立验收数据

仅开发模式支持。默认预览，不写数据库；显式追加需加 `--apply`。将下列 UUID 替换为本次验收标识，相同标识重复执行不补库存、不覆盖记录。

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py \
  seed_warehouse_workflow_case --company mj \
  --case-id 8522c94c-2f50-4938-82c0-4f7ab7e59613 --batch-operations
```

记录以 `AC-BATCH-<UUID>` 和 `warehouse-acceptance:e2e:` 标识。包括两组库存位置、两张可收货采购单及一张已被待质检收货占满额度的已批准采购单；库存通过真实入库服务生成。未审批采购来源不进入列表，不能用其展示列表禁选状态。浏览器只对自己创建的验收记录写入，保留现有业务数据，不创建 Auth 用户。

## 验证命令与证据

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  tests/browser/batch-operations.spec.js --output ../.runtime/batch-results --reporter=line
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
```

浏览器串行覆盖 1440×960、1024×768，不使用强制点击。证据保存在仓储 `.runtime/browser/batch-*.png`，失败诊断在 `.runtime/batch-results/`；运行产物不作为交付源码。

共享开发环境有并行 UI 工作及 Vite 热更新，本轮可通过 `WAREHOUSE_E2E_PREVIEW_URL` 指定本机固定生产构建预览。该模式只替换前端页面及静态资源，Auth 与业务请求仍通过 Gateway 写入真实开发库，不模拟业务响应；质检用例仅在真实写入后故意丢弃首次响应，验证原令牌重试。

## 2026-10-21 验证结果

| 检查 | 结果 |
| --- | --- |
| 独立 PostgreSQL 后端全量测试 | 219/219 通过，包含并发额度、并发同令牌质检、整批回滚及查询预取一致性 |
| 本轮隔离构建前端测试 | 95/95 通过 |
| 本轮隔离构建 | 通过；保留 XLSX 独立包约 500.06 kB 的既有提示 |
| 当前共享工作树构建 | 通过；前端全量测试受另一会话正在实现的按页加载影响，尚不作为本轮通过证据 |
| 模型迁移检查 | 无模型变更，无新增迁移 |
| DBML | 54 张表、具体字段、公司外键和唯一约束一致 |
| 平台检查 | 20 个 App manifest 通过，按命令跳过 Secret 检查 |
| 仓储范围差异检查 | `git diff --check` 通过 |
| 1440×960、1024×768 业务浏览器回归 | 同一整轮 6/6 通过（3.9 分钟），使用本轮隔离构建及真实 Gateway/API/PostgreSQL |
| 开发库只读审计 | `relationshipErrors: 0`、`balanceErrors: 0` |

### 浏览器结果与截图

整轮执行使用 `WAREHOUSE_E2E_PREVIEW_URL=http://127.0.0.1:18082` 和上述 `batch-operations.spec.js` 命令，最终输出 `6 passed (3.9m)`；运行状态见 `.runtime/batch-results/.last-run.json`。每种尺寸均实际验证：

- 全部来源表头全选及半选、不可办理来源禁选、排序保留选择；跨两张订单按位置生成四批待质检记录，六位小数数量及逐行位置正确。当前版本使用额度已占满的已批准采购单验证禁选，未审批采购来源直接排除。
- Escape 取消放弃后保留草稿；从收货成功页打开子详情并返回；批量质检不合格原因必填，质检完成仍未记账。
- 真实质检写入成功后丢弃首次网络响应，重试携带相同内容和令牌；每张收货单仅一条质检事件，刷新后退出批量待检范围。此用例的首次 `net::ERR_FAILED` 为主动模拟的网络结果不明。
- 其他入库、出库拒绝一次添加 101 行；添加两行后物料为空、聚焦首个新增控件；Enter 跳转及末行新增、删除均可用，三行保存后通过 API 复查持久化且未记账。
- 调拨搜索、全选去重、数量和接收库位编辑保留；切换调出仓库取消放弃后恢复草稿；保存为一张两行待审核单，库存仍为验收初始数量。
- 两种尺寸均检查页面及弹窗正文无横向溢出；宽表在自身容器滚动。修复其他入库物料选择框误用旧复选框列、被挤为 32px 的问题，并增加控件实际宽度至少 150px 的浏览器断言。

截图均位于 `.runtime/browser/`，下列每组分别有 `1440`、`1024` 两张：

| 内容 | 文件名 |
| --- | --- |
| 多订单、逐行位置收货 | `batch-receiving-{width}.png` |
| 分组质检与不合格原因 | `batch-quality-{width}.png` |
| 刷新后记录与资格 | `batch-persisted-{width}.png` |
| 其他入库三行表单 | `batch-rows-inbound-{width}.png` |
| 其他出库三行表单 | `batch-rows-outbound-{width}.png` |
| 调拨多选与逐行编辑 | `batch-transfer-{width}.png` |

本轮与另一会话同时工作，用户明确要求保留对方的 `App.vue`、`warehouseGateway.js`、`warehouseStore.js` 按页加载实现。隔离验证仅在仓储 `.runtime/batch-source.tMChpR/frontend/` 副本内将这三个文件固定为本轮开始前的 Git 基线，其余使用本轮源码；没有改回共享工作树文件。该副本前端通过 95 项测试，再构建到同目录 `dist/`，业务 API 仍使用当前真实后端。上述结果不能代替按页加载完成后的共享工作树整体验收。

中断、超时及测试定位错误的运行不计为通过。实体打印机、纸张、扫描枪不属于本次验收。
