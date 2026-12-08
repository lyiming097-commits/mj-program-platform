# 产品档案基准的采购与仓储联调数据

仅用于本机 DEBUG 开发环境，不部署。数据集为 `procurement-warehouse-development-v2`。

产品、物料和 BOM 来自产品档案正式只读接口，基准产品为 `9.1.12.0258`。Auth 使用现有员工和岗位，不创建员工、不追加岗位。采购使用 `MJ-001`，仓储使用 `mj / WH-001` 及现有库位。

## 执行

在仓库根目录执行，Gateway 使用 `127.0.0.1:18081`，本地 Docker 两个后端应已启动且迁移完整。重建期间暂停人工业务操作。

```bash
python3 apps/procurement-management/scripts/rebuild_development_data.py
python3 apps/procurement-management/scripts/rebuild_development_data.py rebuild --apply
```

默认 `preview` 只读取来源、权限、配置和清理数量，保存本地报告。`rebuild` 清除两个 App 的全部开发业务记录，包括物料、库存、单据、回执和同步缓存；保留账套、公司、仓库、库位、权限和有效配置。清理表采用明确白名单；出现未分类模型、过期预览或未知引用时停止。

写入前暂停采购物料同步、采购仓储同步、仓储采购同步三个 worker，备份两库与附件，并校验数据库归档目录和附件 tar 可读。备份及报告保存在 `.local/procurement-warehouse-rebuild/<运行时间>/`，不提交、不打包。

阶段按采购、仓储分别提交，各 App 管理命令只访问本库。物料先全量同步产品档案，再用版本 2 JSON 清单交换采购 UUID。采购合同通过生成、提交、审批、下单及发布服务进入仓储；仓储通过正式采购 API 读取，使用收货、质检、上架、入库和出库服务记账。生产及销售使用现有来源快照入口，来源行保留采购生产行或任务产品 UUID。采购仅消费仓储正式回执及读取接口。

## 断点与清理

失败时保留备份、报告和断点，三个同步 worker 保持暂停，命令会打印实际续跑路径：

```bash
python3 apps/procurement-management/scripts/rebuild_development_data.py resume --apply --run-dir .local/procurement-warehouse-rebuild/<运行时间>
python3 apps/procurement-management/scripts/rebuild_development_data.py verify --run-dir .local/procurement-warehouse-rebuild/<运行时间>
python3 apps/procurement-management/scripts/rebuild_development_data.py cleanup --run-dir .local/procurement-warehouse-rebuild/<运行时间>
python3 apps/procurement-management/scripts/rebuild_development_data.py cleanup --apply --run-dir .local/procurement-warehouse-rebuild/<运行时间>
```

续跑跳过已完成阶段，并恢复命令已提交、协调器尚未记录成功时产生的记录身份。阶段检查点和仓储业务幂等键防止重复建单、记账或覆盖已完成阶段中的人工调试。`verify` 检查来源指纹、保留配置、BOM 匹配、最近两轮同步、逐行数量、库存与流水及待归档校验；归档命令在回滚事务中验证，页面仍保留归档操作。

`cleanup` 默认仅预览，追加 `--apply` 后只删除该运行记录的新增联调记录；被其他记录引用时拒绝删除。全量产品档案物料缓存及原有配置不属案例，保留。成功后恢复 worker 原先运行状态；失败时按报告处理并续跑。

## 四组案例

| 来源单号 | 状态与用途 |
| --- | --- |
| DEV-V2-INTAKE | 10 台，待接单审批 |
| DEV-V2-BOM | 10 台，已审批接收，待 BOM 拆料 |
| DEV-V2-EXECUTION | 10 台，部分采购到货，自制部件已排产 |
| DEV-V2-CLOSEOUT | 10 台，采购、生产、成品入库、销售出库和结算完成，待归档 |

日期为执行当天至未来 30 天。客户、供应商、单据备注、发票和付款凭证均标识为开发模拟。初始库存为零，全部库存由仓储真实业务服务产生。四组案例用于持续调试，自动化测试使用隔离数据库并在结束后删除测试数据。

## 验证命令

```bash
python3 -m unittest discover -s apps/procurement-management/scripts/tests -p 'test_rebuild*.py'
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 -e PROCUREMENT_TEST_DB_NAME=test_procurement_rebuild_v2 mj_procurement_management_backend /entrypoint.sh python manage.py test procurement_management_api.business_tests.test_development_rebuild --settings=mj_backend.test_settings --noinput
docker exec -e RUN_MIGRATIONS=0 -e WAIT_FOR_DB=0 -e COLLECT_STATIC=0 -e WAREHOUSE_TEST_DB_NAME=test_warehouse_rebuild_v2 mj_warehouse_management_backend /entrypoint.sh python manage.py test warehouse_management_api.tests.test_procurement_development_rebuild --settings=mj_backend.test_settings --noinput
node apps/procurement-management/frontend/tests/live-procurement-warehouse-rebuild.mjs
python3 scripts/appctl.py check --skip-secrets
```

## 本机执行记录：2026-11-09

本轮已实际重建开发数据库，运行目录为 `.local/procurement-warehouse-rebuild/20261109-095100-436178/`；`report.json` 记录阶段、记录身份、配置指纹和验收结果，`manifest-v2.json` 保存版本化交接清单。原库及附件备份位于该目录的 `backup/`，均已校验 SHA-256、可读性；数据库归档还通过完整解压读取检查。后续检查使用 `verify`，不需要再次执行全量 `rebuild`。

旧采购业务记录清理 23,648 条、仓储业务记录清理 1,710 条；配置及迁移记录保留。产品档案、Auth 和公司主体来源指纹核对一致。产品档案物料全量同步新增 3,112 条、停用 4 条、阻断 0 条。主产品为 `9.1.12.0258`（多功能电子讲台，ELCP-P，台），BOM 来源版本 `2026-08-12T03:32:40.286510+00:00`；68 个节点全部可解析、可匹配，末级含 40 项采购与 3 项自制物料。仓储初始化 63 种不同物料，并全部绑定到采购 Item UUID。

| 来源单号 | 采购任务 ID | 实际办理结果 |
| --- | --- | --- |
| DEV-V2-INTAKE | `933a4283-7c47-4bb3-b166-bbad0bf5fc51` | 待接单审批 |
| DEV-V2-BOM | `1f42fe9a-3a80-4ead-88c1-195c54cabe31` | 已接收，尚未确认拆料，可直接调试 BOM |
| DEV-V2-EXECUTION | `420899da-0d29-476d-ae2e-fa4fe31abc95` | 40 份采购单中一行到货并实际入库一半，3 项自制任务已排产 |
| DEV-V2-CLOSEOUT | `5117ce7c-e662-4a3a-8d4b-33a56886efa2` | 40 份采购单全部到货，3 项自制完成，10 台成品实际入库和销售出库，结算完成，待归档 |

四单各需 10 台，单据日期为 2026-11-09、要求日期为 2026-12-09。完整案例十个业务节点均为 100%、归档为 0%；七项归档前检查通过，归档命令在回滚事务中验证成功，页面保留可用的“归档完成”按钮。发票和付款凭证使用明确标注“开发模拟”的真实 PDF 附件。

实际仓储办理生成 81 张采购入库单（完整案例每行分两批，执行案例一张部分收货）、3 张自制件入库单、1 张成品入库单、1 张销售出库单。全部完成记账；采购接收的 88 项事实数量、仓储的 84 行入库来源数量通过逐行核对，库存余额与流水一致。连续两轮 MJ-001 同步均成功，`failureCount=0`、`unboundRecords=[]`；原 344 条未关联提示已消除。

本机复核命令：

```bash
python3 apps/procurement-management/scripts/rebuild_development_data.py verify --run-dir .local/procurement-warehouse-rebuild/20261109-095100-436178
```

执行中遇到开发热重载打断回执请求，按断点重新投递并续跑，未重复记账。另修正仓储连接配置指纹：同步自动维护的游标、窗口、状态和更新时间不参与配置比较；公司、仓库范围、启用及版本继续严格比较。此次基准仅从原已验证备份重新计算，差异说明保存在 `configurationFingerprintUpgrade` 中。

恢复自动同步后，验收脚本曾将一轮尚在运行的同步误判为未成功；查询确认没有实际失败记录。现改为检查最近两轮已结束的同步，仍拒绝失败、部分成功或未绑定记录，新增 PostgreSQL 回归覆盖自动同步同时运行的场景。只读核验失败的提示也已调整为重试 `verify`，成功后清除报告中的旧核验错误。

三个 worker 已按原状态恢复运行。自动化测试使用隔离 PostgreSQL 库，验收后删除测试库；四组开发案例与原始备份保留。本轮未部署。

本轮验证通过：采购重建 11 项、仓储重建 7 项 PostgreSQL 测试，协调器 4 项测试，采购仓储协同/同步/旧全流程 33 项和仓储协同/流水完整性 17 项回归。两 App 的 Django check、前端 build 及 21 个平台清单检查通过（清单检查跳过本机 Secret）。预检与两边清理预览还在 PostgreSQL 强制只读连接下执行通过。相关测试覆盖清理范围、配置保留、事务回滚、不可变历史约束恢复、附件清理、断点续跑、幂等记账、事实数量不一致拦截和运行中同步的验收处理。

## 页面验收与已知显示限制

浏览器入口为 `http://127.0.0.1:18081/procurement-management/`，选择 `MJ-001`。任务名称均包含“开发模拟”；可通过“全部执行中”打开对应任务。完整案例可直接访问：

```text
http://127.0.0.1:18081/procurement-management/?ledgerId=a790939e-03dc-5bc1-b281-8eb05ad66d67&view=workflow&task=5117ce7c-e662-4a3a-8d4b-33a56886efa2&node=archive
```

四类任务、关联合同打开、待拆料案例的 68 行实时 BOM 及可用的分流预览入口、采购库存页、归档按钮、刷新恢复、真实结算 PDF、仓储入库/出库/库存页均已通过浏览器检查。1440×900、1024×768 下归档页无页面横向溢出；未点击生成或归档，不改动四组案例。截图及 `browser-verification.json`、`backend-verification.json` 位于本机 `/tmp/procurement-warehouse-rebuild/`。

现有列表状态映射仍将已接收且未归档的后端任务统一映射为 `purchase`，列表标签及页签统计可能显示“备料中”，无法据此区分完整案例的待归档状态。核对位置为 `frontend/src/data/server/tasks.js` 的 `projectTasks` 和 `frontend/src/domain/task-status.js`；这是原有列表投影限制，不是缺失业务记录。节点详情已按真实仓储和结算事实核对，归档操作可用。本轮数据工具不伪造任务阶段或原型快照来掩盖这一显示问题。
