# 采购协同运行说明

2026-10-28。采购与仓储只通过服务 HTTP API 协作，库存写入仍由仓储原有服务完成。接口契约见采购 App `docs/warehouse-collaboration-api.md`；采购主动读取仓储的补充接口见 [只读接口](procurement-read-api.md)。

2026-11-10：采购 BOM 材料预留随真实车间任务接入生产领料。`production-sources?purpose=feeding` 使用独立快照、游标和错误状态，只授予领料资格；预留本身不生成其他出库。关联、实际实领和旧单转换说明见 [生产领料接入](../../procurement-management/docs/production-feeding.md)。

2026-11-13：人工装配完成通过内部 `GET/POST /api/internal/warehouse-management/v1/procurement/assembly-completion-inbounds` 查询／创建生产入库草稿，输入和签名沿用 `finished-inbounds` 的冻结完成登记快照。仓储按完成登记 UUID 建立真实生产来源、产出行和「生产完工入库」草稿，返回 `inboundType/productionTaskId/productionTaskNumber` 及行 `productionOutputLineId`；既有 `finished_inbound` 推拉回执保持单一数量事实。生产来源不虚构车间、报工、领料或质检；独立收货额度仅为本批已确认完成量，草稿即占用额度。没有计划纳期时保留空值，开发环境应用 `warehouse_source_documents.0019_manual_assembly_source_due_date`。

该接口可将相同签名的早期「其他入库」原草稿补正为真实生产来源关联，保留原单号、行和审计。仅允许未收货、未质检、未上架、未过账且冻结字段一致的草稿；已办理或被修改的单据拒绝自动补正。普通备料成品登记继续通过 `finished-inbounds` 办理「其他入库」。采购只在仓储实际过账后推进入库数量。详细规则见 [人工登记装配完成](../../procurement-management/docs/manual-assembly-completion.md)。

## 明确绑定

管理员在具体公司下进入“设置 → 通用设置 → 公司管理 → 采购与仓储对接”，选择真实有效的采购账套及至少一个允许收货仓库，保存绑定即启用对接，不再提供独立启用勾选框。公司与账套一对一；已有来源不能换账套；仓库必须属于同一公司且在用。保存携带 `expectedVersion`，409 保留草稿，不自动覆盖。普通用户只能查看状态，全部公司只能汇总查看；公司管理本身仍保留原管理员全局权限。

历史停用绑定仍按真实状态展示，打开或读取不自动启用；管理员可在账套及仓库有效时直接保存原配置以启用。服务端保存强制启用并安排后台同步，兼容忽略旧请求中的 `enabled` 值；空仓库范围不能通过旧 `enabled:false` 请求保存。数据库中的启停状态继续供同步与内部接口校验，不批量更新历史绑定，不新增迁移。

绑定接口均位于 `/api/warehouse-management/integrations/procurement/`：

| 方法与路径 | 用途 |
| --- | --- |
| GET 根路径 | 按 `companyId` 返回绑定、版本、来源/回执计数、问题及最近成功时间；`all` 汇总 |
| POST 根路径 | 管理员保存具体 `companyId,ledgerId,warehouseIds,expectedVersion`，成功后启用对接 |
| GET `ledgers` | 管理员读取采购候选账套 |
| POST `retry` | 管理员提交具体 `companyId`，安排重新核对来源与阻断回执 |

初始六组绑定使用核对后的编码对，不在运行时按公司名称认领：`mj↔MJ-001`、`baonuo↔BN-001`、`zhixue↔ZX-001`、`youxue↔YX-001`、`dechang↔DC-001`、`defeng↔DF-001`。重复初始化只追加缺失绑定，不覆盖用户配置。

在已配置仓储数据库及内部服务凭据的容器中执行：

```bash
# 默认仅预览；显式 --apply 才追加配置。
python manage.py initialize_procurement_bindings
python manage.py initialize_procurement_bindings --apply
# 单次核对，或持续运行。company-id 限制来源核对范围，回执仍按全局持久队列发送。
python manage.py sync_procurement --company-id 1
python manage.py sync_procurement --watch
```

当前本地迈杰使用已有 `WH-01..WH-06` 六仓；其余五家公司没有有效仓库，初始绑定保持停用。必须由管理员维护真实仓库后选择并保存绑定以启用，不能借用其他公司的仓库。

## 同步与记账

普通采购需真实审批、确认下单、人工下推选中行；委外审批及下单后自动发布。采购订单 UUID、明细 UUID 和 `Item UUID＋仓储公司` 为关联依据，不按名称或任意同号记录定位。

首次物料可复用同公司、同码、同单位、没有绑定冲突的仓储物料，否则安全建档。不修改已有安全库存、默认仓库和用户资料。缺 Item、单位/编码变化、停用及归属冲突逐单阻断，不静默截断字段。物料编码支持 128 字符、规格 500、采购/委外来源单号 100，相关条码扩为 512。

登记、质检、上架分配和实际入库前，HTTP 层在数据库事务之外核对最新上游资格；业务事务内再锁定本地来源并校验合同履约版本、公司、仓库和额度。已持久化命令的原样幂等重试由原命令服务校验与重放，不因后来网络中断重复记账。

收货/质检/入库/退货事件与待发送累计事实在同一事务中保存。回滚不得留下回执；后台网络失败不回滚已经成功的业务，也不把失败显示为空列表。来源、收货详情及退货详情展示同步状态、错误和时间。

回执区分登记、实收、已检、合格、不合格、实际入库及两类实际退回；全部按真实单据事实计算，不使用当前库存余额。委外不生成质检事实。仓储退货只有下推后创建采购跟进；实际退回、供应商处理、退款分别展示。

## Worker 与恢复

`app.manifest.yaml` 声明 `warehouse-management-procurement-worker`，使用仓储后台镜像和仓储专用 Auth Secret。通过 `additionalServices` 注入服务认证能力，开发挂载在 App 本地 `compose.dev.yaml` 中声明；不修改根 Compose、Gateway 或 Auth 源码。独立仓储仍可启动；采购不可用时状态明确失败并保留数据。

- 首次全量；随后每 60 秒增量，回看 5 分钟；每 24 小时全量核对。
- 固定同步窗口、签名游标、租约和错误状态存数据库；页面缺失不代表来源删除。
- 每 5 秒检查回执队列；临时错误 5 至 300 秒退避，4xx 业务冲突阻断，管理员处理资料后重试。
- 同一订单按事实顺序发送，不同订单可独立推进；多 worker 使用行锁与 `SKIP LOCKED`，发送网络请求时不持有业务事务。
- 健康检查读取 `/tmp/warehouse-procurement.heartbeat`。容器健康仅表示循环运行，业务失败要查看设置中的来源/回执问题。

开发环境先按 README 生成 App 运行时，在原有开发服务和 Secrets 就绪后仅启动专用 worker：

```bash
python3 apps/warehouse-management/scripts/prepare_dev_runtime.py
docker compose -f compose.yaml \
  -f apps/warehouse-management/.runtime/compose.apps.yaml \
  -f apps/warehouse-management/compose.dev.yaml \
  -f apps/procurement-management/compose.dev.yaml \
  --env-file local.env.docker.example \
  up -d --no-deps warehouse-management-procurement-worker
```

默认采购地址为 `http://procurement-management-backend:8000/api/internal/warehouse-collaboration`，可通过 `PROCUREMENT_COLLABORATION_URL` 配置。Secret 只从服务环境及挂载文件读取，不使用员工 Cookie，不输出到日志。

同步失败时先看具体问题：无绑定/无有效仓库由管理员明确配置；物料或合同冲突先核对采购真实资料，不自动改绑；网络错误自动重试。配置版本冲突需重新读取并人工核对；重载或切换公司若有草稿，先走“是否放弃修改”。

## 数据与验证

迁移前备份本地两库，按增量迁移应用，禁止清库、fake 或重记账。仓储七个业务领域的 55 表保留，另有采购协同 6 表：连接、物料绑定、来源绑定、事务回执、只读事实版本、分页快照。DBML 包含 61 表。

定向 PostgreSQL 测试：

```bash
python manage.py test warehouse_management_api.tests.test_procurement_collaboration \
  warehouse_management_api.tests.test_procurement_concurrency \
  warehouse_management_api.tests.test_procurement_read_api \
  --settings=mj_backend.test_settings --noinput
```

测试库与开发库隔离；HTTP 测试中的上游故障、审批身份只存在于测试环境。浏览器命令 `npm --prefix apps/warehouse-management/frontend run test:e2e -- procurement-collaboration.spec.js` 通过本地 Gateway 验证真实登录、绑定查看、拒绝越权、未审批拒绝及两个桌面尺寸；不创建 Auth 用户、不调整真实岗位。

交付验证、证据和真实审批受限项见 [本轮验收](procurement-collaboration-acceptance.md)。

## 车间生产来源接入（2026-11-09）

末车间执行任务通过采购 `production-sources` 服务接口进入既有仓储生产来源，按明确公司、采购账套和已绑定物料校验；来源 UUID 稳定。合格交接量为零时允许查看来源，禁止登记收货。可登记累计上限为真实合格交接量，扣除已入库及在途；继续使用既有收货、分配上架和实际记账。

普通进度更新不提升生产来源 revision，不作废已登记单据。来源失效阻止新业务，恢复时核对冻结身份；无效更新不覆盖物料、数量基准。`production_ack/production_fact` 通过原 outbox 和只读反馈回流，重放不重复累计。生产同步独立保存游标及错误，与合同同步共用租约，每次处理一页；既有设置展示生产来源计数、阻断和最近同步时间。

新增协同绑定表 `procurement_production_bindings`，生产行增加 nullable `qualified_output_quantity`；普通独立生产来源为空时保留原额度逻辑。无新增导航。装配产出与原成品入库下推在采购侧共用额度。

完整字段与隔离联调命令见 [采购车间生产协同契约](../../procurement-management/docs/workshop-production-bridge.md)，逐项页面及截图见 [采购车间验收](../../procurement-management/docs/workshops-v23-acceptance.md)。
