# 批量出库接口与验收

实现用户批准的批量出库计划，范围限 `apps/warehouse-management/`。沿用真实 Auth、Gateway、PostgreSQL、现有权限及具体公司写入限制。业务规则与单笔共用领域命令，不增加表、迁移或新业务状态。

## 入口与操作

| 类型 | 阶段值 | 业务对象与库存变化 |
| --- | --- | --- |
| `sales` | `approve`、`prepare`、`post`、`archive` | 真实销售下推出库单；审核和备货不扣库，仅 `post` 扣库 |
| `production` | `create`、`save`、`prepare`、`post`、`defer`、`reopen` | 新建选择生产任务，其余选择领料单；仅确认实领 `post` 生成实际出库并扣库；待补领复用原领料单 |
| `transfer` | `create`、`approve`、`prepare`、`dispatch`、`arrive`、`receive` | 独立调拨单组；同公司或跨公司不同仓库，整单接收；调出方创建至发出，调入方到达及接收；旧流程仅显示其允许动作 |
| `other` | `create`、`approve`、`post`、`archive` | 独立出库单组，不隐式合并；仅 `post` 扣库 |

出库批量界面以入库为基准：类型、办理阶段、已选数量和“批量＋阶段名称”主按钮位于当前列表上方；主表直接显示逐单复选框、全选及半选。全部来源必须先选类型；具体业务标签预填类型。先按阶段核对办理资格，再选择当前页单据，点击主按钮直接进入编辑确认，不再提供独立“批量单据”视图或第二次勾选。

阶段资格仍通过现有候选 API 获取，限定当前页真实来源 ID 或实际单据 ID；来源与办理单据使用独立 ID。同一来源有多张符合阶段的办理单据时展示关联张数，编辑区逐单核对，不自动推进其他阶段。没有本阶段候选或来源失效时不可勾选，并解释原因。生产实际实领记录只供追溯，原领料单的后续办理从来源单进入。调拨和其他出库的新建动作以独立“批量创建”按钮进入单据组编辑，不使用当前已选记录，处理阶段菜单不混入新建。

从出库主列表打开的编辑弹窗通过标题说明类型与阶段，不重复显示不可编辑的类型和阶段选择器；取消或关闭经过未保存保护，返回原列表及焦点。盘点与调拨的调拨页签保留“批量办理调拨”，该入口固定为调拨类型，继续在同一弹窗内选择及编辑。全部公司保留表格和批量工具区，选择与提交说明需先选具体公司，不借记录归属绕过汇总只读。查询、字段、排序、导出和分页继续使用原列表，宽表在自身容器滚动。

出库主表沿用原表头筛选，不另设批量查询面板；盘点与调拨弹窗中的候选查询仍点击查询后应用。全选限当前页可办理对象；公司、类型、阶段、筛选、排序、页码或每页条数变化清空选择，重新加载剔除失效对象。进入编辑前重新读取所选真实 ID，版本或资格变化要求重新选择。旧请求不能覆盖新公司或新阶段。阶段不符、来源失效和公司停用均有可见、可用键盘获取的禁用原因。

主列表继续注册现有 Gateway 分页刷新，提交后与其他受影响数据一起刷新，并重新读取当前阶段资格。刷新失败沿用“操作已成功，但列表刷新失败”反馈与重新加载保护，保留本批真实结果，不重复提交；处理后末页不足时跟随服务端回到有效页码。资格读取失败时保留列表、禁止选择并提供重试，过期公司或阶段响应不能启用旧选择。弹窗进入编辑前按真实 ID 独立复核版本和资格。

编辑按单据分组。生产需求只读；累计备货、本次实领、未领原因和实际领料人分别填写。库存位置逐行选择，同物料显式批量赋值后仍可逐行覆盖。调拨和其他出库支持独立添加、移除单据组及明细。每组必须勾选已核对，摘要分别统计单据、明细和各单位数量。数量一直使用十进制字符串，校验按六位小数整数计算。

## API

前缀 `/api/warehouse-management/operations/outbound-batches`，不带尾斜杠。

`GET candidates` 参数：`companyId`、`type`、`stage`、`q`、`status`、`warehouseId`、`dateStart`、`dateEnd`、`page`、`pageSize`。`ids` 可用逗号传最多 200 个真实办理单据 ID，用于实际记录范围及编辑前复核。`sourceIds` 可传最多 200 个真实来源 ID，销售按销售申请、生产新建按任务、生产后续阶段按领料单所属任务、调拨与其他按自身单据过滤；同时传 `ids` 时取交集。公司、阶段与来源资格校验照常执行。分页最大 200，批量出库候选可选每页 20／50／100／200 条，其他页面沿用原分页选项。全部公司可查询，但候选 `canWork=false`。

返回 `items`、`pagination: {page,pageSize,total}`。每项含 `id`、`recordKey`（类型＋ID）、`recordType`、`companyId`、`sourceId`、可读 `number`、`status`、`version`、`canWork`、`disabledReason`、完整原单 `record`。生产领料候选的行另含真实物料与单位及 `remainingQuantity`，按同一投料需求合计实领，不把拆分批次分别当作完整需求。

`POST {stage}` 示例：

```json
{
  "companyId": "1",
  "type": "sales",
  "key": "3b04aebd-9816-4841-800c-391271835032",
  "items": [{
    "id": "123",
    "version": "2026-10-26T08:00:00+08:00",
    "key": "11210a15-308d-4992-914e-3af5104acbfb",
    "lines": [{"id": "456", "balanceId": "789"}]
  }]
}
```

上例用于销售 `prepare`，只关联原单行和库存，不修改销售数量。每批 1–200 张单据、实际明细合计最多 2000 行，前后端都校验；只传确认命令时也计算数据库原单行数。批次及各项必须使用独立 UUID，禁止重复已有单据或客户端分组。

| 类型与阶段 | `items` 中的附加字段 |
| --- | --- |
| 生产 `create`／`save` | `taskId`、任务版本（新建）或领料修订版本（保存）、`warehouseId`、`receiverName`、`date`、`ownerName`、`note`；`lines: [{id?,feedingLineId,balanceId?,preparedQuantity,unissuedReason}]`；新建还需 `clientKey` |
| 生产 `post` | `receiverName`、全部原领料行 `lines: [{id,actualQuantity,unissuedReason}]`；零实领行也必须保留；不能全部为零，零领取使用 `defer` |
| 销售 `prepare` | 全部原单行 `lines: [{id,balanceId}]` |
| 调拨 `create` | 稳定 `clientKey`、`fromWarehouseId`、`toWarehouseId`、`toCompanyId`、`date`、`ownerName`、`note`；`lines: [{sourceBalanceId,toMaterialId,toLocationId,quantity}]`；同公司旧请求可省略目标公司及物料，跨公司必须明确提供 |
| 其他 `create` | 稳定 `clientKey`、`warehouseId`、`targetName`、`receiverName`、`date`、`ownerName`、`note`；`lines: [{balanceId,quantity}]` |
| 其他已有单据命令 | `id`、当前 `version`、独立 `key`，不携带无关明细字段 |

响应沿用 `{ok,items,type,stage,message}`。每项返回真实单号、ID、状态、版本及 `recordType`、`recordKey`、`clientKey`。生产 `post` 另返回本次命令生成的 `actualOutboundIds`，重试历史实领请求仍返回该次实际出库单，不误指向后续补领记录。

错误沿用业务 `code`、`error`、`requestId`。单据错误 `details` 定位 `index`（从 0 开始）、真实 `id` 或 `clientKey`、`recordType`；共享余额超量提供 `balanceId`、合计 `quantity` 及引用的 `items`，其中 `lineIndex` 和 `lineId` 定位具体明细；投料超量提供 `feedingLineId` 及所涉明细。前端据此显示可读单号或新建分组名和行号，保留原输入。字段错误沿用原有严格输入校验。常见代码包括 `INVALID_BATCH_SIZE`、`INVALID_BATCH_ITEM`、`BATCH_TYPE_MISMATCH`、`VERSION_REQUIRED`、`REVISION_CONFLICT`、`INVALID_STATE`、`COMPANY_REQUIRED`、`COMPANY_MISMATCH`、`INSUFFICIENT_STOCK`、`SOURCE_QUANTITY_EXCEEDED`、`DUPLICATE_IDEMPOTENCY_KEY`。

## 事务与恢复

`application/batch_outbound/` 分开管理阶段目录、请求编排、库存合计、令牌回执和四类处理器；`operations/outbound_batch/` 负责 HTTP 输入、候选及响应。单笔与批量共用 `application/workflow.py` 的动作资格判断，应用层不依赖 HTTP 序列化层。前端经 Store → Gateway → API actions → API，无页面直接写请求或模拟记账。

整批单一事务。先按令牌稳定顺序锁定原有单笔与批量命令命名空间，再锁公司、来源、业务单据和库存余额；与原有公司写锁和单笔服务协作。备货不预占库存；每批合计检查共享余额、锁定量与投料剩余需求，实际出库仍在锁内复验。任一单失败撤销本批全部库存、流水、进度、状态、事件及新建单据。接收通过原调拨服务创建或锁定目标库存，不产生重复余额。

跨公司调拨批量仍限定同一办理公司、类型和阶段，允许同批包含不同对方公司。请求顶层 `companyId` 是本次办理方，不得机械使用原单的调出公司：`create/approve/prepare/dispatch` 要求调出方，`arrive/receive` 要求调入方。候选按办理侧及对应仓库筛选；保存后不能更换参与公司或目标映射。新建表单逐组选择调入公司和仓库，逐行选择目标公司已有、启用且基本单位一致的物料和有效库位；切换目标公司需确认丢弃目标选择，保留来源明细及数量。候选缓存与当前工作区隔离。所有参与公司按 ID 升序先加锁，再处理原单及库存，避免双向或多对方调拨锁顺序相反。详见 [跨公司调拨规则及验收](cross-company-transfers.md)；下文为各历史阶段当时的测试证据。

批次与单项回执复用既有事件令牌及签名，包含公司、类型、阶段、成员、内容和操作身份。成功重放先于过期版本和状态判断；同内容不重复记账，不同内容、不同单据或不同批次复用单项令牌返回冲突。打印回执与其他类型原令牌也不能被批量复用。

网络中断、结果不确定时锁定原请求和草稿，禁止关闭、公司／路由切换及更改内容，使用原始全部令牌重试。明确业务失败保留草稿并允许修改；成功但刷新失败保留所有真实单据入口，提示重新加载并阻止再次提交。关闭、返回、类型与阶段切换使用已有 dirty/busy、Escape 和焦点保护。

## 本地验收与验证

默认只预览，追加 `--apply` 才写入 DEBUG 开发库；同一 UUID 不覆盖现有单据、不重置库存。案例带 `warehouse-acceptance:e2e:` 标记和 `AC-BATCH-<UUID>` 编码，含独立仓库、物料、真实种子库存、销售下推及已下达生产投料，不创建 Auth 用户。

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py \
  seed_warehouse_outbound_batch_case --company mj \
  --case-id 6395db18-35cc-42c8-9cfb-46df858e6f15

npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_outbound_batches \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
node apps/warehouse-management/scripts/run_browser_regression.mjs -- \
  outbound-batches.spec.js outbound-batch-entry.spec.js all-inbound-batches.spec.js
```

| 原型／计划入口 | 启用条件 | 预期结果与测试证据 |
| --- | --- | --- |
| 销售批量审核、备货、出库、归档 | 有效下推、审批与原版本 | 两单共用批次备货不扣库，实出只扣一次；浏览器 `outbound-batches.spec.js` 的销售用例含响应中断重试 |
| 生产批量草稿、备货、实领及补领 | 有效下达、需求只读、原单允许动作 | 原领料单继续补领、实际出库真实关联；生产浏览器用例涵盖保存、返回修改、转待补领及两次实领 |
| 调拨两处批量入口、全部阶段 | 同公司、不同仓库、当前流程版本 | 发出扣来源，接收增目标，中间步骤不记账；调拨浏览器用例及 PostgreSQL 并发接收测试 |
| 其他出库批量创建、审核、出库、归档 | 有效位置、独立单据组 | 共享余额合计超量整批失败，修正后原草稿可提交；成功刷新失败仅恢复读操作 |
| 失败与重复提交 | 200 单／2000 行、版本、资格和库存限制 | `test_outbound_batches.py` 覆盖事务后半段失败整批回滚、跨单令牌冲突、后续阶段后的原请求重放、单笔与批量并发 |
| 页内选择与编辑 | 当前页可办理、进入编辑前版本一致 | `outbound-batch-entry.spec.js` 验证页面内类型、阶段、多选框、查询样式、汇总只读与键盘提示；四类流程从页内选择直接进入编辑；`outbound-batch-candidates.test.js` 覆盖跨候选页的所选 ID 复核、分页、查询、失效选择与过期响应 |

## 初版验收（2026-10-26）

| 检查 | 结果 |
| --- | --- |
| 前端全量单元／组件逻辑测试 | 240／240 通过，无跳过 |
| 前端生产构建 | 通过；SheetJS 现有约 500kB 分块提示仍保留 |
| 独立 PostgreSQL 后端全量测试 | 338／338 通过，无跳过；使用 `test_warehouse_outbound_final`，运行后由 Django 销毁测试库 |
| 其中批量出库后端测试 | 22 项，覆盖四类阶段、合计超量、整批回滚、幂等、单笔与批量并发、并发调拨接收及初始化重复执行 |
| 两尺寸批量入库＋出库浏览器回归 | 12／12 通过，约 5 分钟；含出库 8 项与入库 4 项，覆盖 1440×960、1024×768 |
| 开发库归属及余额／流水核对 | 浏览器写入完成后执行 `audit_warehouse_companies`，`relationshipErrors=0`、`balanceErrors=0` |
| 模型迁移一致性 | `makemigrations --check --dry-run`：无变化；本次未增加表或迁移 |
| DBML | 55 张业务表的字段、公司外键及作用域唯一约束检查通过 |
| App 清单 | `appctl.py check --skip-secrets` 通过，21 个 App；未检查 Secret 文件 |
| 仓储差异空白检查 | `git diff --check -- apps/warehouse-management` 通过 |

浏览器仅使用明确标记的追加验收数据，真实 API 经本地 Gateway 写入 PostgreSQL，不强制点击。销售覆盖响应中断后的同请求重试；生产覆盖部分实领和原单补领；调拨覆盖两个页面入口及发出／接收库存事实；其他出库覆盖共享库存不足整批回滚、失败保留草稿、未保存关闭保护与提交成功后的刷新失败。明细表检查选择器不溢出单元格，远程选择等待真实候选出现。

固定快照于 `2026-10-26T04:55:55Z` 开始、`05:01:00Z` 完成，测试与当前前端指纹均为 `2baf8eb590ed19934e085a4917cff4516d5cdecb7ffdb6cc5dc763ba6e5d9585`。归档 [运行状态与代码指纹](evidence/outbound-batches/2026-10-26/browser-full-2026-10-26T04-55-55-754Z.json) 及 [12 项逐项日志](evidence/outbound-batches/2026-10-26/browser-results.txt)。日志中的库存不足 409 和人为注入的刷新 503 属于预期失败恢复场景，相应用例均通过。

| 场景截图 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 销售备货 | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-sales-prepare-1440.png) | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-sales-prepare-1024.png) |
| 生产领料草稿 | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-production-create-1440.png) | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-production-create-1024.png) |
| 生产部分实领 | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-production-partial-1440.png) | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-production-partial-1024.png) |
| 调拨独立单据组 | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-transfer-create-1440.png) | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-transfer-create-1024.png) |
| 调拨接收确认 | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-transfer-receive-1440.png) | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-transfer-receive-1024.png) |
| 其他出库失败后修正原草稿 | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-other-corrected-1440.png) | [查看](evidence/outbound-batches/2026-10-26/outbound-batch-other-corrected-1024.png) |

额外执行的全平台遮罩静态检查未通过：`apps/task-management/frontend/src/components/MindMapNode.vue:1332` 仍使用直接事件关闭遮罩。检查未报告仓储违规，该文件不在本次修改范围。

本次完整执行的是上述两个批量浏览器文件，未重新运行仓储其他全部浏览器用例。实体打印机、扫描枪及纸张输出不在本次批量出库验收范围。

## 页内多选入口补齐验收（2026-10-26）

首次补齐了点击“批量办理”或“批量单据”后的页内候选视图。该轮尚未覆盖默认来源单与实际记录表格的选择框，用户截图确认默认来源单仍为空白选择列；后续默认列表修复见下节。

新增页内候选视图复用原候选 API、查询、分页与禁用说明。全选显示半选状态，查询框边框及勾选列宽度适配页内布局；宽表内部滚动，分页始终保留。进入编辑仍独立复核真实 ID、版本及办理资格，失败不提交。候选列表接入 Gateway 提交后刷新，刷新失败保留成功结果并提示重新加载；处理完末页记录后使用服务端返回的有效页码。

| 检查 | 结果 |
| --- | --- |
| 前端全量测试 | 242／242 通过，无跳过；增加跨候选页 ID 复核、候选提交后刷新与末页回退验证 |
| 前端生产构建 | 通过；保留现有 SheetJS 分块大小提示 |
| 两尺寸批量浏览器整轮回归 | 14／14 通过，约 4.8 分钟；页内入口 2 项、四类出库 8 项、全类型入库 4 项 |
| 不可办理提示 | 全部公司可查看，下一步禁用；键盘 Enter 可获取需先选择具体公司的反馈 |
| 实际 Gateway 页面补充检查 | 未拦截前端资源；两尺寸均可勾选、显示半选、进入编辑、返回恢复焦点，阶段切换清空选择，无整页横向溢出 |
| 真实数据库复核 | 浏览器测试后执行 `audit_warehouse_companies`，`relationshipErrors=0`、`balanceErrors=0` |
| App 清单及差异检查 | 21 个 App 清单通过，Secret 未检查；仓储 `git diff --check` 通过 |

整轮运行于北京时间 2026-10-26 13:26:39 至 13:31:28，测试快照与当前前端指纹一致：`dbabbe7c25a691ed65ee396a7b5fb993c91cd0931ad29c7ce7a4b99fbca38e4e`。证据包括 [运行状态与指纹](evidence/outbound-batches/2026-10-26-list-selection/browser-run.json)、[14 项日志](evidence/outbound-batches/2026-10-26-list-selection/browser-results.txt)、[真实页面补充检查](evidence/outbound-batches/2026-10-26-list-selection/live-entry.json) 和 [数据库复核摘要](evidence/outbound-batches/2026-10-26-list-selection/database-audit.json)。日志中的 409 为合计超量拒绝，503 为主动注入的刷新失败，两种失败恢复用例均通过。

| 页内入口截图 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 实际 Gateway 多选列表 | [查看](evidence/outbound-batches/2026-10-26-list-selection/outbound-list-live-1440.png) | [查看](evidence/outbound-batches/2026-10-26-list-selection/outbound-list-live-1024.png) |
| 已选两单及表头半选 | [查看](evidence/outbound-batches/2026-10-26-list-selection/outbound-list-selected-1440.png) | [查看](evidence/outbound-batches/2026-10-26-list-selection/outbound-list-selected-1024.png) |
| 固定快照入口回归 | [查看](evidence/outbound-batches/2026-10-26-list-selection/outbound-list-batch-entry-1440.png) | [查看](evidence/outbound-batches/2026-10-26-list-selection/outbound-list-batch-entry-1024.png) |

本次没有后端、模型或迁移变更；338 项后端测试结果沿用上节初版验收，未重复执行。当前整轮范围是上述三个批量浏览器文件，不代表重新执行仓储全部浏览器套件。其余平台应用、共享组件、原型、生产部署及实体设备不在本次修改与验证范围。

## 默认列表多选修复（2026-10-26）

用户截图对应默认“全部来源 → 来源单”表格。复现命令直接进入该页并断言表格内复选框可见，修复前得到 `element(s) not found`。根因为共用表格保留了 45px 选择列，而页面仅以 `useInboundBatch.enabled` 控制复选框，出库页永远为 false；首次补齐的独立批量视图未覆盖这个默认视图。

默认来源单与实际记录现已接入出库专用的列表选择状态，显示逐单复选框、当前页全选、半选和已选数量。全部来源先选类型或勾选一张确定类型，其他类型显示不可混选原因。公司、业务标签、来源／实际视图、查询、排序和分页变化清除旧选择。全部公司、停用公司、忙碌或需要重新加载时显示不可选原因，保留鼠标及键盘提示。源列表选择只限定后续查询，不越过阶段资格校验。

来源多选传 `sourceIds`，实际记录多选传真实业务 `ids`；销售订单与下推出库单、生产任务与领料单分别定位。候选接口在原公司范围、阶段和资格条件上增加精确来源过滤，两个 ID 参数同时传入取交集。选择键使用类型和 ID，避免不同来源或单据类型的同 ID 串选。实际实领记录不承担原领料单的后续办理入口，明确提示从来源单进入。

| 检查 | 结果 |
| --- | --- |
| 前端测试 | 247／247 通过，含同 ID 不同类型、逐单／全选、查询与范围切换清空、禁用原因及过期候选响应 |
| PostgreSQL 批量出库定向测试 | 23／23 通过，独立库 `test_warehouse_outbound_selection`，运行后自动销毁；包含四种来源过滤、HTTP 参数、来源 ID 与办理 ID 不同及两种过滤取交集 |
| 前端构建 | 通过，保留已有 SheetJS 分块大小提示 |
| 实际 Gateway 页面 | 1440×960 与 1024×768 下，来源与实际记录各 51 个选择框（50 单＋全选），空格键可勾选，无整页横向溢出 |
| 两尺寸批量浏览器整轮 | 16／16 通过，含默认列表 4 项、出库 8 项、入库 4 项；销售从默认来源列表多选进入批量审核，随后完成备货、出库、归档及刷新验证 |
| 入口边界补充复验 | 4／4 通过；所选调拨／其他单据的阶段不含新建，避免忽略已选范围去创建无关单据；未限定范围时继续允许新建 |
| 数据库复核 | 全部业务回归结束后，归属错误 0、余额／流水差异 0 |
| App 清单及差异 | 21 个 App 清单通过，Secret 未检查；仓储 `git diff --check` 通过 |

实际 Gateway 检查没有拦截前端资源，也没有业务写入，记录见 [检查摘要](evidence/outbound-batches/2026-10-26-default-list/live-entry.json)。默认列表截图：[1440×960](evidence/outbound-batches/2026-10-26-default-list/live-default-1440.png)、[1024×768](evidence/outbound-batches/2026-10-26-default-list/live-default-1024.png)。

整轮浏览器报告：[状态及代码指纹](evidence/outbound-batches/2026-10-26-default-list/browser-run.json)、[16 项日志](evidence/outbound-batches/2026-10-26-default-list/browser-run-results.txt)。之后仅收紧已选范围下的新增阶段，重新通过 [4 项入口复验](evidence/outbound-batches/2026-10-26-default-list/entry-run.json) 与 [复验日志](evidence/outbound-batches/2026-10-26-default-list/entry-run-results.txt)，前端 247 项及构建也再次通过。每轮报告的测试代码与结束时前端指纹相同；本节两个浏览器报告代表各自版本，不混称一次运行。[数据库复核摘要](evidence/outbound-batches/2026-10-26-default-list/database-audit.json) 保留余额及流水计数。

本轮仅扩展查询参数及前端选择，没有模型、迁移、库存记账或权限策略变更。浏览器业务验收仍只操作显式标记的本地验收记录。

## 以入库批量界面为基准对齐（2026-10-26）

当前界面取代上节的独立候选视图：在来源单／实际记录列表上方选择类型与办理阶段，勾选当前页可办理记录后点击“批量＋阶段”直接进入编辑。取消返回原列表并恢复焦点，不再进入第二次候选选择。调拨与其他出库保留独立的批量创建按钮，已选记录不参与新建。工具条、复选框、全选半选、禁用提示及 7px 间距均复用入库的现有样式。

来源选择按真实来源 ID 展开本阶段业务单据，编辑前独立复核真实 ID、版本与资格。一个来源对应多张可办单据时显示关联张数，仍逐单核对；200 张／2000 行上限在展开后检查。类型、阶段、公司、筛选、排序或分页变化清除选择；资格请求失败保留列表并提供重试，迟到响应不能覆盖新范围。实际领料历史仅追溯，后续领料阶段从生产来源进入。盘点与调拨页保留原有弹窗选单入口。

| 验证 | 本轮实际结果 |
| --- | --- |
| 批量出库前端定向测试 | 25／25 通过，覆盖候选与选择、跨页关联、阶段变化、过期响应、失败与幂等提交 |
| 前端全量测试 | 249／251 通过；工作区库存报表的 inert 区域缺少禁用说明契约，以及来源详情的“未提供”与旧断言“—”不一致，分别导致 `disabled-action-feedback.test.js`、`movement-source-detail.test.js` 各一项失败；未改写其他会话实现或放宽断言 |
| 前端生产构建 | 通过；保留已有 SheetJS 分块大小提示 |
| PostgreSQL 定向测试 | 35／35 通过，含批量出库、收货及快照空值回归；独立数据库 `test_warehouse_outbound_ui_20261026_0700` 运行后自动销毁 |
| 两尺寸批量浏览器整轮 | 16／16 通过，无跳过、重试或强制点击；入库 4 项、出库主表入口 4 项、四类出库流程 8 项 |
| 真实 Gateway 前端补充检查 | 1440×960、1024×768 均能主表选择两单、直接编辑、取消和归还焦点，无整页横向溢出；未拦截前端资源，未发出业务 POST |
| 测试后数据库核对 | `relationshipErrors=0`、`balanceErrors=0`，见 [审计摘要](evidence/outbound-batches/2026-10-26-inbound-alignment/database-audit.json) |
| 迁移一致性 | `makemigrations --check --dry-run`：无变化；本轮未增加字段或迁移 |
| App 清单与差异 | `appctl.py check --skip-secrets` 通过，21 个 App；仓储 `git diff --check` 通过 |

整轮浏览器运行于北京时间 2026-10-26 15:03:47 至 15:09:05，开始与结束的前端指纹均为 `b14db4b23f67851c13228f5bd6e1aecdd2bee057abb4576cb26d697a414fcf22`。见 [运行状态](evidence/outbound-batches/2026-10-26-inbound-alignment/browser-run.json)、[16 项日志](evidence/outbound-batches/2026-10-26-inbound-alignment/browser-results.txt) 和 [真实页面检查摘要](evidence/outbound-batches/2026-10-26-inbound-alignment/live-entry.json)。日志中的 409 为共享库存合计超量拒绝，503 为主动注入的刷新失败，相关恢复用例均通过。

| 页面证据 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 当前 Gateway 主表多选 | [查看](evidence/outbound-batches/2026-10-26-inbound-alignment/outbound-live-list-1440.png) | [查看](evidence/outbound-batches/2026-10-26-inbound-alignment/outbound-live-list-1024.png) |
| 直接进入编辑确认 | [查看](evidence/outbound-batches/2026-10-26-inbound-alignment/outbound-live-editor-1440.png) | [查看](evidence/outbound-batches/2026-10-26-inbound-alignment/outbound-live-editor-1024.png) |
| 全部公司只读工具条 | [查看](evidence/outbound-batches/2026-10-26-inbound-alignment/outbound-aligned-readonly-1440.png) | [查看](evidence/outbound-batches/2026-10-26-inbound-alignment/outbound-aligned-readonly-1024.png) |

验证期间先遇到工作区新增后端字段尚未迁移，再遇到来源项目字段为 NULL 覆盖入库非空默认值。迁移状态恢复一致后，使用最小模型复制断言及真实验收初始化复现后者，修复快照复制以保留目标默认值，同时保持允许空值的字段和显式零值；新增两项回归，并通过真实收货与批量出库定向测试。更早的失败轮次未作为通过证据；最终完整一轮使用以上固定快照及真实 Gateway、API、PostgreSQL。

本轮没有变更出库阶段、记账规则或权限；全部公司继续只读，所有业务写入仅使用带显式验收标识的数据。本节结果限三个批量浏览器文件及所列定向后端范围，不代表仓储全部浏览器或后端测试通过；实体设备未验证。
