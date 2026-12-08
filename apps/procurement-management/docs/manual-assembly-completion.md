# 人工登记装配完成

桌面入口：采购任务管理 → 任务详情 → 装配 → 产品行的「人工装配完成」。未制作装配任务单也可办理，支持按产品及历史拆分项分别登记；输入截至本次的累计实际完成数量，并主动填写实际完成日期、Auth 员工确认人、完成说明及实物完成确认。

此方式用于第一版上线的人工办理，不依赖车间排单、逐工序报工、领料归属或齐料记录。确认时必须选择当前账套绑定公司允许的目标仓库、填写库存单位成本；零成本须明确勾选确认。日期、人员、仓库、成本均不代填。

装配完成与入库下推请求在同一事务中保存。后台通过 `assembly-completion-inbounds` 服务接口，以本次真实人工完成登记作为生产来源，建立仓储 `ProductionTask`、产出行，以及关联二者的「生产完工入库」草稿。仓库核对实物、上架过账后才增加库存和入库进度。无需再制作装配任务单或手动下推。此操作不生成排单、材料预留、领料、检验或车间交接事实。

每批来源号为 `ZP-{完成登记 UUID}`，登记日期采用真实完成日期，不虚构车间或计划日期；仓储迁移 `warehouse_source_documents.0019_manual_assembly_source_due_date` 允许无计划纳期的完工来源保留空值。真实交接合格量保持零，独立收货额度为本批实际完成量，入库草稿占用该额度。普通备料成品登记继续使用原 `finished-inbounds` 接口。

例如先登记累计完成 4 件，再登记累计完成 10 件，下推数量分别为 4 件、6 件。相同操作 ID 重试保留原请求，超时先查询原单后重试，不重复建单。页面「人工装配入库单」展示每批数量、公司、仓库、下推状态、入库单号、生产来源号和实际入库量；明确失败可在原记录「重试下推」，修复仓储配置后继续，保留原始内容和来源身份。

已有装配单的下推入口继续保留；两条链路与成品入库登记共用产品／拆分项额度。已发布来源、已下推单据占用额度时，拒绝再次建单并提示核对原单据。人工下推失败仍保留已确认实物产出的额度，避免其他入口重复下推。

服务端沿用装配节点授权：主管、生产、经办人，以及本任务指定采购人可以办理；任务与产品必须已接收，账套有效且任务未结束、未归档。确认人来自 Auth 员工目录。无需装配的成品交付和辅料不提供入口。手机原有入口与布局保持不变。

`POST /api/procurement-management/tasks/{taskId}/flow/assembly-completion`：

```json
{
  "operationId": "本次操作 UUID",
  "expectedVersion": 3,
  "productId": "任务产品 UUID",
  "splitKey": "",
  "completedQuantity": "10",
  "completedDate": "2026-11-13",
  "workerUserId": "Auth 员工 ID",
  "note": "核实的实物装配完成情况",
  "confirmed": true,
  "warehouseId": "12",
  "unitCost": "12.3456",
  "zeroCostConfirmed": false
}
```

累计数量必须高于已有有效完成量且不超过应装配数量。人工数量与历史／车间实际数量取较大值，避免同一产出被重复相加；后续车间检验不合格会扣回相应人工有效完成量并重新打开装配进度。所有需要装配的产品及拆分项均完成后，整单装配才达到 100%。已完工数量占用装配额度，禁止再次下发同一数量。

迁移 `0066_manual_assembly_completion` 为 `AssemblyTarget` 增加人工累计数量及最近一次登记快照；每次登记另存 `assembly-manual-completion` 节点记录和业务审计。命令在任务事务内执行，沿用版本冲突、幂等重试、库存命令互斥和导航草稿保护。409 保留输入，重新加载并核对后再办理。

迁移 `0067_assembly_completion_inbounds` 扩展既有 `FinishedInboundDispatch`，使准备登记和人工装配完成记录互斥关联，同一完成记录只允许一个下推请求。旧数据保持原含义，不自动给历史人工完成记录补建入库单。

功能生效前已登记完成的记录，在装配节点「人工装配入库单」显示「待补下推入库单」。点击「补下推入库单」，主动选择目标仓库、填写库存单位成本，并确认该批实物未另行办理入库；零成本须明确确认。补单沿用原完成记录的日期、确认人及本批增量，不再登记完成数量，也不改变装配进度。原完成记录只关联一个下推请求；同一命令重放恢复原结果，已有下推请求时禁止再次补单，失败通过原记录重试。历史完成量已调减、原记录缺字段、产品／拆分项不匹配或仓储额度不足时拒绝补单。

- `GET /tasks/{taskId}/assembly-completion-options`：使用装配节点授权查询允许仓库，生产岗位无需额外采购写权限。
- `POST /tasks/{taskId}/assembly-completions/{recordId}/retry-inbound`：`expectedVersion` 为下推记录版本；重试沿用原快照。
- `POST /tasks/{taskId}/flow/assembly-completion-inbound`：补下推历史完成记录；请求含 `operationId`、任务 `expectedVersion`、`productId`、`splitKey`、`recordId`、`warehouseId`、字符串 `unitCost`、`zeroCostConfirmed` 和 `confirmed`。仍在任务命令的账套／任务锁及事务内创建下推意图，仓储请求在后台执行。
- 完成命令返回 `inbound`；执行详情 `assemblyExecutions[].completionInbounds` 展示下推状态。仓储回执按原完成记录 UUID 去重，绑定公司／账套／产品／仓库及内容签名核对，实际入库量不超过本批完成量。
- `assemblyExecutions[].pendingCompletionInbounds` 展示没有下推请求的历史完成记录，供上述补单入口使用；查询不写数据库。

早期误生成「其他入库」的人工装配下推可通过原重试接口重新排队。仓储仅在原签名一致且草稿尚未收货、质检、分配上架、过账，数量、成本、公司、仓库、物料和日期未变化时，原单补正生产来源及产出行，保留单号、行 ID 和审计；已办理单据阻断自动补正。采购必须校验 `inboundType=生产完工入库`、`productionTaskId/productionTaskNumber` 和各行 `productionOutputLineId`，不能将其他入库回执视为成功。已知历史草稿的零收货／零过账旧回执只记录消息去重，不推进数量或覆盖补正后的生产关联，避免阻塞后续正确回执。

验证使用隔离测试库及临时上传目录，测试结束自动清理。相关采购回归见 `business_tests/test_manual_assembly_completion.py` 和 `test_assembly_completion_recovery.py`；仓储真实来源、原单补正、并发、过账回归见 `tests/test_manual_assembly_inbounds.py`；两条内部入口通过完整中间件链路的认证回归见仓储 `tests/test_finished_inbound_auth.py`。

真实 API 浏览器回归见 `frontend/tests/manual-assembly-completion.integration.test.mjs`。验收分别启动采购和仓储临时数据库，仅通过 HTTP 契约交换 JSON，覆盖无装配单时生成 4／6 件两张生产入库草稿、实际过账、回执重放、旧人工完成补单、错误其他入库原单补正及迟到旧回执；检查 1440／1024／390 尺寸。测试不连接开发业务库。

2026-11-13 修复记录：早期人工装配误用了普通成品登记接口，导致生成「其他入库」且没有生产来源。现改为专用人工装配接口，服务认证只精确豁免新内部路由的浏览器令牌检查，仍由 Auth 独立验证服务凭据及 App 身份；普通业务路由和未注册子路径继续要求用户登录。

经用户批准跨 App 修复及原单补正，开发任务 `CG-194F7FBB33E54C448DC825EA4122BF52` 的 10 台多功能电子讲台原草稿 `RK-20261113-6AE0B056E9EC470C`（仓储 ID `6331`）已原单补正为「生产完工入库」。生产来源 `ZP-1B0DCFA2FFCD447AA7C87A34E946D604`（ID `2769`），产出行 `4467`，原入库行 `7542` 保留。沿用已确认的 `0.0000` 成本、迈杰教育／测试仓库及原实际完成日期，没有新增完成登记，没有新增入库单，没有过账。正式采购／仓储 API 和采购页面刷新均已核对，实际入库仍为 `0.000000`，截图为 `docs/evidence/manual-assembly-completion/live-production-inbound-1440.png`。

相关 PostgreSQL 后端回归、343 项前端单元测试、5 个跨 App 浏览器场景及前端构建通过；两边 Django 检查、迁移一致性和差异格式检查通过。App 清单检查通过并明确跳过 Secret 校验。开发库已应用仓储 `0019` 并重启两个协同 worker，未部署。
