# 仓储正式 API 与采购同步验收

日期：2026-10-28。范围为采购、仓储 App 的服务只读接口、采购事实同步、原刷新入口和运行配置。

## 已交付

- 仓储提供服务鉴权的 `bindings`、`inventory`、`receipts`、`issues`、`returns` 五个内部 GET 接口。有效公司及允许仓库校验、稳定身份分页、签名版本和十分钟读取快照已实现。
- 采购提供主动同步、状态查询和最近任务读取接口。任务采用每账套唯一活跃任务、数据库租约、分页暂存、断点重试和逐记录保存点；读取失败保留旧数据。
- 拉取与已有回传复用版本及收件箱。重复消息复用、旧版本忽略、同版本内容不同报告冲突。读取生成的元数据不会自行触发回传。
- 区分到货、质检、待上架、已记账及两类退货；委外不产生虚构质检。生产入库不修改车间完工，交付逐产品判断并支持撤销重算。
- 仓储数量及直接落库字段保留六位小数，前端采用十进制整数加减及字符串展示/导出。BOM 原始库存保留六位，业务分流仍按四位向下安排库存。
- 历史映射命令默认预览，只有 `--apply` 保存；验证远端范围、物料、单位和目标，拒绝猜测及冲突覆盖。示例涵盖物料、采购行、生产行、装配产品、出库产品及退货。
- 具体账套刷新先同步再重载；全部账套只读汇总。身份或账套变化取消旧轮询，失败与部分成功有提示。页面布局保持现有结构。
- 新 worker 由采购 App 清单声明，每秒检查主动请求，每 60 秒安排同步。未修改根 Compose、网关、Auth 或门户。

详细契约、业务口径和运行命令见 [warehouse-read-api.md](warehouse-read-api.md)，映射文件见 [warehouse-bindings.example.json](warehouse-bindings.example.json)。

## 隔离验证

后端使用临时 PostgreSQL 17 容器、独立 `test_procurement_*` / `test_warehouse_*` 数据库，数据目录为 tmpfs。采购最后一轮相关回归使用另一个独立数据库，执行完整的测试库建表及迁移。未连接或迁移现有开发业务数据库。

| 检查 | 结果 |
| --- | --- |
| 采购同步、并发、BOM 库存及已有回传回归 | 43 项通过 |
| 仓储读取、已有协同及并发回归 | 25 项通过 |
| 采购前端单元回归 | 140 项通过 |
| 最后前端定向复测 | 6 项单元测试、3 项浏览器测试通过 |
| 采购前端构建 | 通过；存在既有的大 chunk 提示 |
| 两端 Django `check` | 通过 |
| 两端 `makemigrations --check --dry-run` | 无待生成迁移 |
| 平台 `appctl check --skip-secrets` | 21 个清单通过；未校验本机 Secret |
| 当前工作树全量采购后端回归 | 196 项中有 3 项错误；新隔离库复核后，两项迁移通过，附件测试仍报错 |

覆盖的关键场景：

- 服务凭据校验及 Cookie 拒绝、账套/公司/仓库范围、分页完整性和绑定变化。
- 同版本重放/冲突、旧版本、同账套并发请求及租约互斥、读取中断后续传、失败保留旧事实。
- 分批到货、质检后未上架、部分入库、两类退货、退货撤销及补货、库存归零、多仓合并。
- 仓库移出再加入允许范围时复用最新原快照，不重复记录也不遗漏库存。
- 生产及装配入库不伪造车间完工，逐产品/逐单位交付完成及撤销重开；旧汇总快照不能替代多产品判断。
- 六位小数在数据库、接口、可用量计算、BOM 缓存、页面及导出中保留。
- 历史映射预览无本地写入、应用幂等、冲突拒绝、来源 UUID 校验及分页循环拒绝。
- 具体账套刷新顺序、全部账套只读、同步失败保留原列表；1440×900 与 390×844 无页面横向溢出。

## 全量回归边界

扩大至当前工作树全量测试时，其他进行中的附件拆分使
`test_attachment_failure_after_file_write_rolls_back_and_cleans_file` 的 mock 仍指向
`attachments.services.AttachmentLink`；该符号已移至 `attachments.storage`，测试以 `AttributeError` 退出。
本轮保留该模块及测试原有修改，不改写其他任务。

另两项错误位于历史迁移回退测试，提示旧测试库缺少
`0019_reminder_tasks` 对应的 `reminder_tasks_task_id_ledger_fk`。该提醒任务迁移属于工作树其他改动。
在新隔离库复核这三项后，两项历史迁移回退均通过，表明旧测试库的迁移状态与新增迁移定义不一致；未复现仓储同步迁移错误。附件测试仍以相同 mock 路径错误退出。不能宣称当前工作树全量测试通过。

主要复现命令如下，后端命令须分别在对应 App 的 backend 目录、对应虚拟环境执行，`DB_*` 必须指向隔离 PostgreSQL：

```bash
# 采购后端
python manage.py test \
  procurement_management_api.business_tests.test_warehouse_sync \
  procurement_management_api.business_tests.test_warehouse_sync_concurrency \
  procurement_management_api.business_tests.test_bom_inventory \
  procurement_management_api.business_tests.test_warehouse_collaboration \
  --settings=mj_backend.test_settings --noinput
# 仓储后端
python manage.py test \
  warehouse_management_api.tests.test_procurement_read_api \
  warehouse_management_api.tests.test_procurement_collaboration \
  warehouse_management_api.tests.test_procurement_concurrency \
  --settings=mj_backend.test_settings --noinput
# 两端分别执行
python manage.py check
python manage.py makemigrations --check --dry-run
# 采购 frontend 目录
npm test
node --test tests/warehouse-sync.test.js tests/warehouse-sync.browser.test.mjs
npm run build
# 仓库根目录
python3 scripts/appctl.py check --skip-secrets
```

相关日志保存在本机临时目录：

- `/tmp/procurement-warehouse-boundary-tests.log`：采购 43 项相关回归。
- `/tmp/warehouse-procurement-completion-tests.log`：仓储 25 项回归。
- `/tmp/procurement-warehouse-frontend-tests.log`：前端 140 项单元测试。
- `/tmp/procurement-warehouse-completion-frontend-tests.log`：前端 9 项最终定向复测。
- `/tmp/procurement-warehouse-completion-build.log`：最终构建。
- `/tmp/procurement-warehouse-completion-full-tests.log`：全量采购后端回归。
- `/tmp/procurement-warehouse-full-errors-recheck.log`：新隔离库中的失败项复核。

## 运行与未执行事项

采购新增迁移 `0017_warehouse_read_sync`、`0018_warehouse_bom_precision`，依赖既有协同迁移 `0016`；仓储新增 `warehouse_procurement.0002_procurement_read_api`。上述迁移已随隔离测试库运行，未应用至业务库。

按接口文档配置服务凭据并完成业务环境的迁移后，可运行：

```bash
python manage.py sync_warehouse --ledger-id LEDGER_UUID
python manage.py sync_warehouse --watch
python manage.py import_warehouse_bindings /path/warehouse-bindings.json
# 人工核对预览后才应用；本次未执行真实映射应用
python manage.py import_warehouse_bindings /path/warehouse-bindings.json --apply
```

平台当前为每个 App 注册一个服务身份，worker 复用该 App 的凭据，以
`procurement-management-backend` 调用并经 Auth 验证。未新增 Auth 注册逻辑。

未部署、未启动真实同步 worker、未迁移业务数据库、未应用真实历史映射，未验证真实账号和服务凭据的跨服务联通。浏览器回归使用隔离上下文和 mock API；不能据此认定生产连通已经完成。

已发布采购的历史事实若超出当前允许仓库，读取明确拒绝并保留原事实，需要核对仓库绑定；不截去历史后改写共享回传版本。
