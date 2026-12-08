# 制作装配任务单超时排查（2026-11-24）

## 结论与范围

本次超时发生在点击“制作装配任务单”后的候选读取 `GET /assembly/targets`，尚未进入保存任务单的 POST。

直接原因是候选接口同步执行预计到料计算，但未启用已有的 `production_read_scope` 请求内读取缓存。同一产品的采购分配、合同关联、库存预留及物料绑定因此逐物料重复读取。当前订单的预计到料计算单独耗时 21.019 秒，超过前端默认的 15 秒请求上限。

以下为修复前的只读排查证据；当时未修改业务代码、生产数据、配置或镜像。现已实施分阶段加载与批量读取，当前交付及发布状态见[修复与验证记录](assembly-loading-optimization-20261124.md)。下述缓存对照为当时独立管理进程测量。

## 实际失败请求

- 网关在 `2026-11-24 09:07:55 UTC`、`09:08:56 UTC` 记录同一接口两次 HTTP 499、响应字节为 0。
- 路径：`/api/procurement-management/assembly/targets`。
- 参数：`taskId=59a24bca-efab-4cc6-9de5-a340888acd62`、`ledgerId=328356a6-f981-4c81-ba1b-51993802253b`、`page=1`、`pageSize=100`。
- 前端 `TaskFlowAssembly.vue` 先等待 `gateway.all('assembly/targets', ...)` 完成，再创建制作表单。因此候选超时直接表现为制作请求失败。
- 共享客户端 `packages/platform-ui/src/api-client.js` 默认 `defaultTimeoutMs=15000`；采购未覆盖该值。499 表示客户端已断开，与客户端超时行为一致。现有网关日志没有请求耗时字段，不能将日志本身作为精确 15 秒耗时的证据。

## 当前订单规模

- 订单：`CG-F4C7BEC88804485098F0FD54340D2CD5`，标题“三年”，状态 `running`。
- 1 个产品：`9.1.12.0143` 多功能电子讲台，数量 40，产品 ID `81b8a3b9-3ceb-421f-a312-6a9dd5c16ec6`。
- 2 版已确认 BOM，每版 390 行；本次采用第 2 版。
- 第 2 版 BOM 原文按 PostgreSQL JSON 文本计为 690,508 字节。
- 装配直接用料 47 条；已有满足在途合同条件的采购分配 13 条，关联 2 张采购单。
- 当时没有装配目标或装配任务单记录；代码使用产品构造候选目标。

## 只读分段测量

使用当前运行采购后端的独立 `manage.py shell`，事务设置 `READ ONLY`，单条 SQL 超时 2 秒、锁等待超时 250 毫秒，并设置管理进程计算时限。不发送业务 POST，不修改运行服务源码。

| 计算段 | 耗时 | SQL 数量 | 说明 |
| --- | ---: | ---: | --- |
| 是否需要装配 `target_requirement` | 0.103 秒 | 3 | 返回需要装配，数量 40 |
| 齐套 `ready_quantity` | 1.101 秒 | 15 | 当前配套量 0；这是状态提示，不能作为拒绝进入生产排程的新增条件 |
| 直接用料 `direct_materials` | 0.132 秒 | 3 | 47 条直接用料 |
| 预计到料，现行路径，无 cProfile | 21.019 秒 | 973 | 完整完成，47 条，状态 waiting |
| 预计到料，仅启用现有读取缓存对照 | 1.622 秒 | 127 | 完整完成，47 条，状态 waiting |

前三项含 cProfile 调用开销，后两项仅计时和记录 SQL。以上均为计算段测量，不含完整 HTTP、登录权限校验和响应序列化；缓存对照不是已修复后的正式接口验收。两次对照均返回 47 条及 waiting 状态，本次未逐字段断言全部结果一致。

另一次 cProfile 定位在 22 秒时主动终止，期间已执行 891 条 SQL，确认主要累计时间位于 `arrival_preview → evaluate → budget → contract_sources`。

## 重复读取明细

现行预计到料计算 973 次 SQL 中：

- `purchase_merge_sources` 查询 585 次，来自循环内对每个分配关联采购单检查合单来源。
- 同产品在途采购分配及合同的大关联查询执行 45 次，数据库执行累计 8.795 秒；每次返回同一批 13 条分配，并再次构造关联模型和 JSON 对象。
- 来源类型读取 48 次；预留、生产用料关联、仓储绑定、物料绑定各读取 47 次。
- 分配大关联通过 `select_related('disposition__bom_run_line__run')` 连带完整 BOM 原文。13 条分配一次读取的 BOM 原文文本合计 8,976,604 字节，重复读取放大了数据传输和 Python JSON 解码开销。这是相关业务记录的重复加载，不需要扫描库存历史大表就足以触发本次超时。
- 启用读取缓存的对照中，在途分配大关联降为 1 次，来源类型、预留、生产用料关联、仓储绑定等均降为 1 次，合单来源检查降为 13 次。

本次观察的数据库活动中未见业务锁等待或长时间阻塞；该时点快照不能排除其他时刻的锁竞争。当前无需以锁等待解释已复现的重复计算超时。

## 代码定位

- `frontend/src/components/procurement/TaskFlowAssembly.vue:30`：候选读取完成前不创建表单。
- `backend/procurement_management_api/assembly/views.py:61`：`Targets.get` 没有读取缓存上下文，逐目标同步计算齐套及预计到料；所有产品投影结束后才在列表上分页。
- `backend/procurement_management_api/assembly/materials.py:37`：预计到料按每条直接物料调用合同覆盖计算。
- `backend/procurement_management_api/workshops/contract_coverage.py:54`：合同来源每次重新读取同产品全部分配，并循环查询合单来源。
- `backend/procurement_management_api/production/read_scope.py:22`：没有读取上下文时，`read_once` 直接重新执行查询。

已核对线上与工作树的 `assembly/views.py`、`assembly/kitting.py`、`assembly/materials.py`、`tasks/preparation_materials.py`、`workshops/contract_coverage.py`、`production/read_scope.py` SHA-256，六个文件全部一致。

## 修复前建议（实施结果见修复记录）

1. 在装配候选 GET 中复用现有只读请求缓存，统一批量加载同产品的分配、合同及关联来源；缓存只限本次读取，不用于写入校验。
2. 批量处理合单来源检查、合同签名及到货事实，避免每物料、每分配重复查；调整来源数据加载，避免重复带出整份 BOM 原文。
3. 按新的职责拆分核对候选响应：制作任务单需要的产品、数量和版本先返回；齐套与预计到料如保留展示，采用独立按需读取，避免阻塞表单打开。保留来源、权限、版本和可编制额度校验，不把缺料改为禁止下发。
4. 整理真实服务端分页。当前接口先算完再切页，但本例仅一个产品，单改分页不能消除当前单产品的重复计算。
5. 在隔离数据中验证结果逐字段一致、跨 BOM 来源、合同变更、缺料仍可编制下发，并验收真实接口耗时和查询数量；保持浏览器 15 秒上限。

本次调查不包含完整浏览器登录验证或保存/下发业务回归；这些应在修复阶段完成。
