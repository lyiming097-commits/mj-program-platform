# 按采购合同覆盖量提前下发生产（2026-11-20）

本轮完成采购 App 内销售来源生产的合同覆盖下发、待到料领料计划和到料日期展示。仅更新统一前端预览；没有切换正式后端、worker，没有在正式数据库执行迁移或业务写入。

## 业务口径

- 钣金、木工直接用料及装配外购直接用料，按“本销售任务有效预留＋本任务已确认下单合同的可用未到货分配量”核对。内部需求、备库、无可靠销售来源仍走原库存齐备校验。
- 精确核对账套、销售任务、产品、BOM 位置、物料 UUID、型号和单位。不同任务、同名物料、额外备库、未下单、失效合同版本及已合并来源不能借用。
- 优先采用有效预留，再按预计日期和稳定分配 ID 选取合同，只占本次需求量。已冻结分配优先从原合同扣减；到货跟进日期改变排序时，不会让已占合同再次用于另一批生产。
- 已到货数量从在途退出；真实预留确认后可替换合同覆盖。未确认的补货承诺不计入。退货数量沿现有退货占用事实按来源比例保守扣减；仅金额退款没有可推导的物料数量，不按金额猜测实物数量。
- 装配自制件仍检查实际可装配量，委外件仍检查实际回库。工艺、BOM、单位、权限、额度、版本与批次校验保留。
- 编制、保存、打印可以先形成草稿。提前下发只放宽下发时的覆盖依据，实际领料与报工仍受真实仓储数量约束。

## 数据、事务与历史

- `ProductionFeedingPlan` 可先没有预留 owner，保留实际仓储公司绑定、BOM 来源及耗用工序；待到料明细不伪装成已预留、入库或领料。
- `ProductionFeedingTaskLine` 保存确认到料日期、原始下发依据及覆盖修订号。`ProductionIssueCoverage` 追加记录具体预留／采购分配、有效下单合同版本、数量、日期及操作者。
- 新增迁移 `0096_production_contract_coverage`、`0097_production_coverage_integrity`。后者增加 PostgreSQL 跨账套关联保护及覆盖证据不可修改／删除的触发器。历史领料计划使用 `legacy`，不回填虚构合同覆盖。
- 写入采用设置 → 按 ID 排序的账套 → 任务／业务单据 → 预留命令及 owner 的锁顺序；到货跟进也先锁账套，再锁采购单。生产批量下发先校验整批，执行时重算共享余额，任一来源不足整批回滚。
- 幂等下发不重复创建计划或占量；真实到料替换覆盖时追加修订，原下发签名、日期和操作者快照保持不变。
- 本地预留释放和退货申请若破坏已下发覆盖，返回受影响生产任务及缺口。已补足其他有效来源时，在同一事务中重分配并追加证据。仓储实际到货、退货及库存变化保留事实，覆盖不足作为缺料风险展示，不拒绝真实事实。
- 已下单采购的编辑、改派、缩量及取消继续受原有禁止修改规则约束。本轮没有新增采购取消或生产撤销入口；既有取消状态退出有效占量，历史证据保留。
- 修复 JSON 预留回执写入后 FK 仍为字符串、与 BOM UUID 直接比较导致不能激活领料的衔接问题。真实回执经模型类型归一后，沿用原生产来源 ID 和领料行 ID。

## 到料日期及界面

- 编制、详情、预览、打印及 Excel 统一使用“到料日期”，钣金、木工与装配均显示。
- 自动日期来自本次实际采用合同的最新到货跟进，回退采购行交期；仅单行采购单可回退整单交期。各所需用料取最晚日期。
- 允许人工修正，保存人工日期及计算来源；采购覆盖缺少日期时，下发前必须补填。全部由有效预留覆盖显示“已齐备”。晚于生产交期、已逾期、早于采购预计日期均提示核对，数量满足时不额外阻止。
- 新任务显示“已下发·待到料”；详情分别显示原确认日期、最新采购预计日期与当前风险，后续变化不覆盖原确认依据。
- 下发窗口显示需求、有效预留、合同在途、缺口和可展开的具体来源。失败保留日期、工艺与领料草稿，键盘可展开依据并操作日期。
- 统一预览继续连接正式 API。正式后端没有新能力时，显示“合同覆盖下发：后端待发布”，保留原库存齐备办理能力，不模拟提前下发成功。

## 接口增量

`GET` 生产来源、生产任务单分组下发上下文及装配单详情，在 `materialAvailability` 中增量返回：

```json
{
  "contractCoverageSupported": true,
  "contractCoverage": true,
  "canIssue": true,
  "coverageSignature": "来源及数量签名",
  "materials": [
    {
      "targetId": "本次生产行 ID",
      "runLineId": "BOM 行 ID",
      "quantity": "8",
      "reservedQuantity": "3",
      "contractQuantity": "5",
      "shortageQuantity": "0",
      "arrivalDate": "2026-12-03",
      "allocations": []
    }
  ]
}
```

单笔、整单／分组及装配原下发接口增量接受可选 `coverageSignature` 和 `arrivalDates[{targetId,arrivalDate}]`；领料选择中的 `ownerId` 可为空，仍须明确 `runLineId`、BOM 签名及耗用工序。原工艺签名、版本、幂等字段继续使用。

合同覆盖必须携带完整签名和逐行日期；旧客户端在纯有效预留覆盖时仍可按原格式提交。来源变化返回 409 `PRODUCTION_COVERAGE_CHANGED`；缺少确认或日期分别返回 `PRODUCTION_COVERAGE_CONFIRMATION_REQUIRED`、`PRODUCTION_ARRIVAL_DATE_REQUIRED`。缺量、缺绑定及装配实际不足继续返回具体原因。`bootstrap.features.productionIssueContractCoverage` 公布能力。

## 验证与证据

证据目录：[production-contract-coverage](evidence/production-contract-coverage/)。

- 隔离 PostgreSQL 完整迁移后，生产覆盖、并发事务、采购、领料、整单下发、生产任务单及装配共 79 项通过；补充本地退货的保护与事务替换后，覆盖／并发／采购子集再次运行 47/47 通过（与前述套件重叠，不累加计数）。详见 `backend-final.log`、`backend-returns-final.log`。
- 预留、历史、精度及强制预留额外 17 项通过，见 `reservation-final.log`。覆盖纯预留、纯在途、混合、多合同、不同 BOM 位置、来源隔离、单位、批次、到货替换、六位精度、日期变化、整批回滚、并发超占和证据不可变。
- 六位小数累计分摊中的早期零用料批次不发布空领料单，尾批精确承担余量；最终补充检查见 `feeding-tail-final.log`。
- **真实采购与仓储隔离桥接通过**，耗时约 175 秒。采购经真实接口生成合同、提交、审批并确认下单；无库存时下发但不生成虚构领料；仓储实际收货 8、质检、上架；同步真实库存及预留后激活原来源；实际领料 3＋5，幂等重试不重复扣库；实领前报工被阻止，实领 3 时限报 3.75，全部实领后累计完成 10；覆盖修订为 2，实际量与占量均为 8。见 `bridge.json`、`bridge.log`。
- 浏览器覆盖窗口与装配预览 14 项通过；整单分组及真实隔离 API 下发 4 项通过。覆盖 1440×900、1024×768、来源展开、自动日期、缺失补填、风险提示、错误留稿、键盘操作、打印及刷新后关联保留。一次整单浏览器调用误用系统 Python，启动时报缺少 Django；指定本应用虚拟环境后完整重跑 4/4 通过，没有修改业务断言。见 `browser-final.log`、`group-final.log`。
- 截图：[1440px](evidence/production-contract-coverage/issue-1440.png)、[1024px](evidence/production-contract-coverage/issue-1024.png)。浏览器界面检查与真实仓储桥接分别运行，不将组件夹具测试表述为生产业务端到端验收。
- Django `check` 通过；`makemigrations --check --dry-run` 无遗漏；0096／0097 已在隔离 PostgreSQL 应用。生产配置隔离源码构建通过，仅有既有大分块提示，未替换生产产物。
- 统一预览四个相关模块返回 200、正确 JavaScript 类型并包含新功能，见 `preview.json`。
- 全量前端单元 **391/402 通过，11 项失败**。其中禁用原因检查的 1 项在修改前副本复现；其余 10 项涉及本轮并行会话修改的合同需方必填与默认条款，原始副本相同子集通过。保留失败记录，不能据此宣布采购全量单元通过。见 `unit-final.log`、`unit-before.log`，沿用 PM-TEST-003／PM-TEST-005 跟进，未删除检查或放宽业务规则。

桥接可重复运行，先准备独立临时 PostgreSQL（如该名字已存在，先核对其归属）：

```bash
docker run --rm -d --name pm-production-coverage-verify \
  -e POSTGRES_HOST_AUTH_METHOD=trust \
  -p 127.0.0.1:55443:5432 --tmpfs /var/lib/postgresql/data \
  postgres:17.4-alpine3.21
```

待 PostgreSQL 就绪后：

```bash
python3 apps/procurement-management/scripts/verify_production_contract_coverage.py \
  --db-port 55443 \
  --report apps/procurement-management/docs/evidence/production-contract-coverage/bridge.json
```

工具只接受专用本地 PostgreSQL 测试端口（拒绝 5432／5433），两端分别使用新建、自动销毁的测试数据库；不读取生产服务凭据。仓储 peer 位于本 App 验收工具中，仓储内部代码只在独立仓储测试进程执行，采购运行时代码仍仅使用公开接口 JSON，不跨应用导入。

本轮临时数据库容器已在验收后清理；验证日志、迁移结果和业务结果保留在证据目录。复验结束后同样移除自己创建的临时容器。

最终构建：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/.runtime/production-coverage-final-build-02fbsoc_
```

## 发布边界与后续

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。本次没有正式部署；完整合同覆盖链路使用隔离采购、仓储后端验收，正式 API 尚不支持时如实显示待发布。

修改前副本位于 `backups/apps/procurement-management/production-contract-coverage-20261120-054003/before-app`，写入前已确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。无关工作树修改及历史业务数据保留。

无新增延期的业务实现债务或权限、数据完整性妥协。P1 后续为用户确认预览后的统一备份、采购前后端与 worker 配套发布、0096／0097 正式迁移及上线核验；发布前复核全部未发布改动和全量测试失败项。既有测试维护与大分块债务不在本轮清理范围。
