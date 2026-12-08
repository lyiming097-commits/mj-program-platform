# 采购与仓储配套发布 · 2026-11-18

2026-11-18 17:40:16（北京时间），采购本轮全部待发布改动及配套仓储后端已正式上线，版本 `all-pending-20261118-173153`。

- 桌面采购制单使用弹窗，必填标记集中到明细表头。优先带入列表选定的供应商，只有一家供应商能覆盖所选物料时自动带入，按所选供应商填入可编辑的含税参考价。制作采购单后，在制作合同时选择合同审批人。
- 委外按登记、制单、合同分阶段办理。采购数据库已应用 `0090_pre_outsource_document_making`。
- 零部件采购计算、预采购登记及详情刷新优化已上线。仓储 `inventory-summary` 支持服务鉴权的 POST 批量库存读取，原 GET 兼容。

采购前端、后端及两个 worker，仓储后端及两个 worker 均通过健康检查。仓储前端比较仅发现两处测试文件变更，继续运行原镜像。采购运行源码与冻结版一致。

采购前端使用显式 `server.env.docker` 的统一入口构建，389 项前端单元、27 项浏览器、63 项 PostgreSQL 测试通过，16 项按条件跳过。仓储 30 项 PostgreSQL 测试通过。Django 检查、模型一致性和隔离库 0090 正向、回退、再次迁移通过。

公网正式入口和门户深链加载本次 JS/CSS，浏览器进入统一登录且无 JavaScript 错误。采购和仓储 readiness 返回 200，未认证的采购 API 返回 401。新版采购后端通过正式鉴权调用仓储库存 POST。正式核验使用只读链路，业务写入由隔离测试覆盖。

历史库存清理继续暂停，采购后端及两个 worker 核实 `PROCUREMENT_HISTORY_CLEANUP_PAUSED=1`，原有暂停锁仍生效。物料同步 worker 健康，产品同步仍有既有的 1 条身份冲突。

截至 17:50:56（北京时间），上线后的两轮全公司库存刷新分别在 17:45:30 和 17:50:54 因五分钟租约到期回滚。当前库存页继续读取来源时间 17:37:47、共 31,716 条物料的完整快照。正式仓储读取已通过，后台事务的慢点出现在采购库 `warehouse_material_thresholds` 的锁定、更新及失效检查。该表约 2.2 GiB，PostgreSQL 统计约 3.2 万个有效行、1,174 万个旧行版本。旧暂停会话自 11:03 持有事务快照，限制 PostgreSQL 回收这些旧版本。保留旧暂停会话，库存刷新新鲜度仍待恢复。只读证据见 `evidence/stock-post-publication.txt` 和 `evidence/stock-post-publication-final.txt`。

备份位于 `backups/apps/procurement-management/all-pending-20261118-173153/`。写入前核实 `/dev/sda` XFS 和 UUID `b6a8a116-d267-4755-b300-758729d7750b`。该目录保留采购和仓储的数据库归档、采购附件、旧镜像、配置、冻结源码、校验和及发布日志。`evidence/published.json`、`evidence/public-http.json`、`evidence/runtime-final.txt` 和 `logs/production-publish.log` 记录实际切换和核验结果。

如需回退，使用 `runtime-before-switch/` 和旧镜像，配套恢复采购前后端、worker 与仓储后端。先核对 0090 后的数据。若已有新委外登记，原迁移的反向保护将阻止降级，应选择兼容新数据的修复版本并保留新增业务。
