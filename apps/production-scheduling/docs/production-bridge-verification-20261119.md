# 采购自动下达与生产排程接入：候选交付

2026-11-19 12:58:52（北京时间）已完成配套正式发布，当前状态以[正式发布记录](paired-release-20261119.md)为准。以下为候选阶段原始交付及验证边界。

日期：2026-11-19。仅隔离验证和候选构建，未正式发布，生产库未写测试任务。

## 实现范围

采购保留负责人本人接收、产品交期确认、正式 BOM 和备料流程。备料确认会从净自制需求建立生产需求，不再要求额外手工登记一遍车间生产；产品 BOM 汇总根、整件外购／委外分支及历史本地已下达任务不重复下达。

正式预留和已下达采购合同分别提供材料覆盖。按多材料可支持数量拆批，采购草稿、缺预计日期或已被其他批次占用的额度不参与下达。最晚覆盖日期作为该批预计齐料日。装配直接下达剩余需求，实际办理仍检查齐料、实领和前道交接。部分满足后继续保留待下达需求；后台重新评估只补足剩余量。

生产排程维护工艺、工时、默认领料工序、组长及装配小组。采购确认本次路线、领料段、类型和用途后冻结下达。缺路线、单位不符或缺少配置时保留待下达原因；缺工时明确显示未计量。

新单据在生产排程按 X 单据分页展示，SCRW 明细和重复车间工序段独立排程。产品交期与预计齐料日期分开保存。自动排程不早于预计齐料日，到料延期只更新风险。采购保存稳定仓储代理和只读进度，新接入任务不能在采购重复报工；历史采购任务保持原办理链路。

两端使用各自的数据库、内部接口、事务 outbox/inbox、稳定操作号、版本、摘要、租约和重试。撤销采用冻结执行、仓储确认、最终释放额度三步。接口完整定义见[协议说明](production-bridge-api-20261119.md)。

## 功能覆盖

| 范围 | 已验证内容 | 证据 |
| --- | --- | --- |
| 采购备料／覆盖 | 自动建立净生产需求，包装根／外购委外排除，正式预留、正式合同、多材料最晚齐料、数量额度、配置查询不覆盖确认值；正式领料协议保留输出及材料 ID | 采购 `backend-tests-final.log`：67 项通过；最终 `backend-bridge-final.log`：20 项通过（原 19 项及新增协议回归），合计 68 项不同用例 |
| 生产排程 | 来源与路线冻结，已下达需求保护，用料完整性和六位尾差，原子接收、并发去重、办理、APS、单据与兼容行为 | `backend-tests-final.log`：90 项通过 |
| 两 App HTTP 联调 | 缺工艺待下达，真实备料确认建需，生产及装配接收，重复评估，未实领拒绝，事实失败拒绝，跨车间及重复车间、返工、分批报工、采购进度、仓储命令持久投递 | `http-integration.json`：9 组检查，37 次在线 HTTP 服务身份检查 |
| 三 App 真实仓储业务 | 三独立 PostgreSQL；正式预留 3.000001、分两次真实出库、实领上限、六位尾差、跨车间与返工、4＋6 分批收货入库、装配齐料及入库、重复协议与反馈回流 | `warehouse-protocol/result.json`：4 组通过，42 次在线 HTTP 服务身份检查；`warehouse-protocol.log` |
| 新页面联调 | 构建版 X 列表／详情、备料确认、用途变化重新确认、共享单外框 36px／单层边框、1440／1024／390px 无横向溢出 | `bridge-browser.log`：2 项通过；请求记录见 `bridge-browser-requests.json` |
| 采购前端检查 | 全量现行单元检查；新下达、撤销、恢复和确认控件接入公有禁用原因提示 | 采购 `frontend-unit-final.log`：390／390；`disabled-feedback-final.log`：通过 |
| 原任务列表 | 单据分页、筛选、详情、旧后端提示、权限撤销清空结果等 | `browser-regression.log`：7 项通过 |
| 采购扩展 | 既有详情／物料相关浏览器回归；当前产品档案销售任务真实接口回归，含手机上传 | 采购 `browser-regression.log`；`sales-product-catalog-regression.log`：5 项通过 |
| 迁移 | 两端全新独立 PostgreSQL、采购增量升级、空库反向到原边界后正向重跑、无模型漂移 | 两端 `migration-final.log`、`migration-reversal.log`；采购 `migration-upgrade.log` |
| 构建／镜像 | 两端显式正式配置构建，后端 `check` 和 worker 单轮启动，前端无网络启动及入口文件哈希匹配；最终采购镜像再次核对源码摘要及不含测试服务 | `frontend-build-final.log`、`image-smoke.log`、`backend-image-final-smoke.log`、`backend-image-fixture-check.json`、`frontend-image-smoke.json` |
| manifest | 应用、内部路由、服务、worker、凭据挂载声明 | `manifest-check.log`，23 App 检查通过 |

日志默认位于各 App 的 `docs/evidence/production-bridge-20261119/`。机器结果和截图可直接查看；日志文件由本地验证生成并保留。

后端合计 158 项不同用例通过（采购 68、生产排程 90）。前端最终改动后重新使用正式配置构建采购，并复测两端集成页面；候选清单和镜像 HTTP 静态文件摘要已同步更新。

### 验证边界与待完成项

两 App HTTP 联调使用两个独立 PostgreSQL 数据库、独立后端进程和环回 HTTP；Auth 服务身份在线验证采用协议夹具，用户及组织目录亦为隔离身份。材料读取失败和仓储命令在该套件使用受控事实／协议夹具。

随后以第三个独立仓储进程及数据库补验新任务：仓储执行实际预留、领料准备、出库记账、收货、上架和入库记账；采购正式领料／入库来源及 feedback 协议通过测试驱动中转 JSON，两端回传仍为 HTTP。制造及装配闭环均已通过，并未伪造实领或入库成功。仓储在线 facts 在夹具中提供其真实业务输出；物料映射来自仓储实际目录。复现驱动保存在 `warehouse-protocol/`，仅用于隔离验收，不打入业务镜像。

该过程修正了新领料来源缺少 `itemId` 的协议缺项：输出和材料均按既有正式协议冻结采购物料 ID、编码、名称、单位和规格，并补测实际发布载荷及重复同步。缺少有效物料身份时明确阻断。

正式发布前仍须在受控环境核对真实服务凭据、服务撤权／轮换、员工与代理身份变化，以及实际部署中仓储连接器的 HTTP 传输。上述正式服务和部署验收不属于本轮隔离通过范围，不能据此宣称正式 Auth／组织／仓储网络全链路已验收；不向生产写测试任务。

既有 `sales-upload.browser.test.mjs` 与当前 bootstrap、全局设置及产品档案确认契约不一致，本轮失败保留，未计为通过。已使用现行 `sales-product-catalog.integration.test.mjs` 的真实后端手机上传场景完成替代回归；旧夹具维护补记到采购 `PM-TEST-003`。

另尝试将既有 feeding 仓储合同驱动切到本轮隔离 PostgreSQL 运行，旧驱动在预留依据核对返回 `RESERVATION_FACT_MISMATCH`，未通过；没有放宽校验，也没有把后续未执行的旧入库／装配驱动算作通过。原始结果保留在采购 `warehouse-protocol-regression.log`。新三 App 验证已通过实际物理库存目录补齐测试映射，完成本轮新链路；旧驱动及旧上传夹具仍属于既有测试维护债务。

## 代表截图

- [任务列表 1440×900](evidence/production-bridge-20261119/integrated-tasks-1440.png)
- [单据详情 1440×900](evidence/production-bridge-20261119/integrated-sheet-1440.png)
- [单据详情 1024×768](evidence/production-bridge-20261119/integrated-sheet-1024.png)
- [备料确认 1440×900](evidence/production-bridge-20261119/preparation-release-1440.png)
- [备料确认 1024×768](evidence/production-bridge-20261119/preparation-release-1024.png)
- [手机生产办理 390×844](evidence/production-bridge-20261119/integrated-mobile-390.png)
- [手机销售任务上传](../../procurement-management/docs/evidence/production-bridge-20261119/mobile-upload-390.png)

## 候选镜像

标签统一为 `production-bridge-20261119-candidate`；两个 production-worker 分别使用对应 backend 镜像。镜像 ID 和创建时间以[候选清单](evidence/production-bridge-20261119/candidate-images.json)为准。

| 镜像 | 内容 |
| --- | --- |
| `mj_program/procurement-management-frontend` | 采购备料和只读进度 |
| `mj_program/procurement-management-backend` | 采购 API、迁移、自动下达及投递 worker |
| `mj_program/production-scheduling-frontend` | 单据、工艺默认配置及办理提示 |
| `mj_program/production-scheduling-backend` | 接收 API、迁移、执行回传及投递 worker |

前端由隔离源码 `.local/candidates/production-bridge-20261119` 构建，显式使用 `--env-file server.env.docker`。打包只复制已验证 dist，不向前端目录复制环境或 Secret；重新封装前清空旧静态文件，镜像 HTTP 返回与已验收 dist 的入口及脚本哈希一致。

候选是本轮源码快照，不能覆盖之后其他会话的工作。最终发布前重新核对差异、迁移依赖及未发布修改，再冻结所需镜像；本次未替换生产容器。

## 初始化配置清单

1. 生产排程核对需要的物料编码、名称和单位；来源同步仅创建来源目录，不代填工艺或伪造库存。
2. 为自制物料维护有序工艺路线和工时；重复车间工序分别标识。维护材料默认领料工序，备料时明确确认。
3. 在生产排程车间设置维护当前有效默认组长，以及装配的有效小组。工艺单位须与来源单位一致。
4. 核对共享车间人数、每日工时、工作日历并人工确认。未确认产能不能自动排程或发布相关方案。
5. 采购核对真实产品负责人接收、产品交期、正式 BOM、备料方案和领料归属。缺项保持待下达。
6. 核对采购账套与仓储公司的正式绑定、物料映射、预留服务和仓储 worker。采购电子／装配映射资源只是外部仓储身份，零人数且禁用，不计入共享产能。
7. 通过平台正式 manifest 流程登记两个 production-worker 的服务身份和现有 Secret 挂载。不要手工复制凭据或改 Auth 白名单语义。
8. 确认双向 `PRODUCTION_BRIDGE_URL`、Auth 服务校验地址、服务名称及 Secret 文件可用，再进行受控联调。生产排程页面仍只对白名单有效用户开放。

## 增量迁移与回退

采购新增 `0092_production_scheduling_integration`、`0093_external_electronics_mapping`、`0094_inactive_external_resource_zero_capacity`；生产排程新增 `0006_procurement_production_integration` 至 `0009_frozen_route_conditions`。迁移增加对接表、执行归属和冻结来源，不搬迁历史生产任务，不批量把历史任务改为外部执行。工作树另有采购 `0095` 等修改，属于其他任务，未删除或擅自回滚。

隔离空库已验证升级、回退边界和再次正向迁移。实际业务库出现新批次后，不得反向删除对接表，也不得直接回退到不识别外部执行归属的旧采购镜像，否则会丢失幂等身份或重开本地办理。

发布前确认新盘挂载为指定 `/dev/sda` XFS，所有数据库、附件、源码和镜像备份写入 `backups/`（实际 `/data/disk1/backups/mj_program_platform`）。本轮源码备份为 `backups/production-integration-20261119/source-before.tar.gz`。

配套发布应先冻结新备料／办理入口并停相关 worker，完成备份、迁移和服务身份登记；再共同更新两个 backend、frontend 及对应 worker，核对双向服务认证、outbox/inbox、数量和仓储归属后恢复办理。不要在旧 receiver 上启用新自动下达 worker。

若需回退，先停新确认和新投递。无新批次时可按已验证的原边界恢复；有新批次时保留兼容对接表和能识别外部任务的 backend，修复后继续投递。未知投递结果先查原操作号，不重新下达；需要业务撤销时走两阶段撤销，不能手工删表释放额度。恢复整库备份须停两端写入，并同时核对仓储实际事实及来源，避免回滚数据库后重复出库或重复下达。

## 预览

- [采购统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)
- [生产排程统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)

预览继续连接正式 API，遵守原登录、权限与审计。正式后端尚未发布新接口时，新下达能力不会在预览中完整执行；完整验收以隔离联调为准。本次不自动正式发布。
