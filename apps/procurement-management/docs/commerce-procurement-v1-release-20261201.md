# 商务订单与采购 V1 正式发布

2026-12-01 09:36:20（北京时间）完成 `production-order-new` 与 `procurement-management` 配套正式发布。前端、后端、原有后台进程及两个新增同步进程共 11 个服务正常，运行配置和应用清单已同步到本次镜像。自动采购同步仍关闭，未导入历史订单、未清理历史库存、未用生产业务写入做测试。

## 本次行为与操作入口

- 订单管理 → 订单详情 → **采购备料**：填写并统一保存采购资料，明确发布版本；查看采购接入、接单、退回、采购单和实际齐套等只读字段。底部仍是“保存 / 完成确认”；重启只影响订单自己的阶段并保留数据。
- 采购管理 → 设置 → **商务对接**：管理员维护我方公司到账套的映射、启停同步、查看接入失败及重试。销售任务保留原接单、审批和接收流程，并支持明确退回及订单处理后重新提交。
- 按用户确认，两端各自管理状态：采购事实不会自动完成或重启订单阶段，订单完成确认也不会伪造采购齐套或撤销采购任务。
- 现在正式入口和统一预览均可调用本次已发布接口，继续使用原登录与业务权限。启用同步前仍须核对主体、账套、人员、产品目录和历史来源映射。

完整字段解释与 C01—C26 覆盖边界见 [V1 交付记录](commerce-procurement-v1-handoff-20261130.md)。

## 发布范围

本次冻结 2429 个源码文件。订单后端相对原运行镜像更新 22 个文件；采购更新 25 个文件，包含冻结时尚未发布的付款摘要必填修正及其回归。两端前端均以显式 `server.env.docker`、隔离源码根目录通过统一构建入口生成，所有新产物与已验收预览构建逐文件一致。

数据库已应用订单 `0057_procurement_bridge_v1`（0056 原已上线）和采购 `0121`、`0122`、`0123`。迁移只增加本次对接结构，无历史业务回填。两端使用各自真实服务身份与正式 HTTP API，未修改共享 Auth、Portal、网关或根 Compose。

发布期间另外 16 个采购结算文件出现并行开发修改；这些晚于冻结的修改保留于工作区，未混入本次候选镜像。具体路径及冻结／现行摘要见 `concurrent-worktree-changes.json`。后续改动须使用自己的预览、验证和发布流程。

| 应用 | 镜像 | 标签 | 镜像 ID |
| --- | --- | --- | --- |
| production-order-new | backend | `mj_program/production-order-new-backend:commerce-v1-20261201-011642` | `sha256:0f8a345c64347621befc06ecec9b2bb3e7a7297a1778fd14b113230a0477bbde` |
| production-order-new | frontend | `mj_program/production-order-new-frontend:commerce-v1-20261201-011642` | `sha256:e3bb06569da06f70cfa2d247a13765566d55ba55e432046b3c17e020f85fe15a` |
| procurement-management | backend | `mj_program/procurement-management-backend:commerce-v1-20261201-011642` | `sha256:562be3af83d32687709f3d60658df52a33e56a329a394dd635a90b13e161654d` |
| procurement-management | frontend | `mj_program/procurement-management-frontend:commerce-v1-20261201-011642` | `sha256:0ea32c170c888a082081ced136ab6fe8a9915ab3bfa73276014bd059c20dd09c` |

## 验证与数据保留

- 候选 PostgreSQL 测试共 **204 项通过**：订单 83 项，采购 121 项；覆盖桥接、独立阶段、权限、产品同步、接单及本次付款相关变更。此前隔离两端真实 HTTP 的 21 单完整生命周期与并发验证证据继续保留。
- 原订单逻辑备份及采购完整物理备份均已在隔离 PostgreSQL 恢复；候选增量迁移、模型一致性、数据库检查通过。采购备份中的原有 7 张采购单核实存在。
- 切换窗口内订单 74 张表摘要、采购 67 张受保护业务表摘要一致，包含原有 7 张采购单；订单 3 个附件、采购 4 个媒体文件摘要一致。采购高频仓储同步缓存不纳入业务冻结摘要，完整物理备份包含它们。
- 公网和正式网关的入口、主脚本及本地正式服务全部 82 个静态文件与候选产物一致；所有后台服务源码与候选摘要一致。11 个服务健康，原有地址、挂载、资源限制保留，其他应用容器未被本次重建。
- 两端使用真实 Auth 服务凭据互调 `capabilities` 成功；匿名业务接口返回 401，采购公网匿名浏览器到达登录边界。两个新 worker 健康且启动后无错误日志；采购启用行数为 0、导入来源行数为 0。
- 最终正式订单页面验证统一保存及新版本连续编辑、保存不完成、人工完成与采购状态独立、独立重启保留资料；合同模板工作区保存回归通过。所有浏览器业务 API 用隔离 mock 和网络守卫拦截，未向生产写测试交易。
- 统一预览 Vite 入口正常，正式预览入口及业务会话继续拒绝匿名访问。没有真实用户登录会话，未冒充真实员工进行完整岗位页面验收。
- 最终 `appctl check` 通过，包含本机 Secret 存在性；持久运行配置与清单的镜像均与实际运行一致。

## 发布期间修正

前三次切换均自动恢复原服务后继续处理：先确认 Django 自动增加的 8 个模型类型及 32 个权限定义是预期元数据，原权限定义、人员授权和业务内容均未变化；随后将原进程与新增进程分开启动以避免 IP 分配冲突；最后修正发布脚本从应用后端统一读取对端 URL，消除旧后台进程未声明该环境项时的配置落盘错误。最终运行配置已提前执行只读预检，发布成功日志为 `release-retry4.log`。原始失败和恢复证据保留，未通过删除业务校验绕过。

## 备份、回退与证据

证据目录：`/usr/local/mj_program_platform/.codex-artifacts/commerce-v1-release-20261201-011642`。

备份目录：`/usr/local/mj_program_platform/backups/apps/procurement-management/commerce-v1-release-20261201-011642`。已核对底层 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。其中包括旧镜像、源码、前端、附件、配置、订单逻辑备份与采购完整原生物理备份。采购物理备份原始约 12.44 GiB，原生 manifest、WAL 校验及隔离恢复均通过。

为减少本次备份占用，完整物理备份保存在 `previous/postgres-base-parts/` 的 14 个独立压缩分片，合计 1.97 GiB；全部 2762 个文件逐个校验 SHA-256 后才移除对应的未压缩副本。未删除任何之前的备份。`evidence/physical-parts.json` 保存分片摘要与文件清单，`physical-files-sha256.json` 保存原文件摘要；目录权限和空目录另存于 `postgres-base-directories.tar`。

恢复该物理备份时，先核对分片摘要，在新盘上的新隔离目录解包目录归档和所有分片，再用原数据库镜像执行 `pg_verifybackup`。不要直接向在线 PostgreSQL 数据目录解包。各次 `procurement-management-cutover-*.dump` 排除了 4 个大型同步缓存表的数据，只是切换时补充备份，**不能替代完整物理备份**。

应用回退使用 `candidate/rollback.private.json` 和 `previous/` 的旧镜像／配置，先停止并移除新增 commerce worker，再恢复原 9 个服务以及清单／运行配置；保留新增兼容数据库结构和任何后续真实业务，不自动倒退迁移或全库回灌。回退前仍需核实当时的同步、任务和真实业务状态。

主要记录：`published.json`、`verification.json`、`final-runtime-verification.json`、`data-verification.json`、`rehearsal.json`、`build-equivalence.json`、`browser/`、`preview-verification.json`。隔离测试数据库、恢复克隆及测试网络均已清理，备份保留。

## 尚待处理与技术债务

正式部署已完成；生产同步启用、历史来源逐单映射／首次导入、真实授权用户完整岗位验收及复杂 BOM 合单规模核对尚未执行。这些边界不影响两端独立管理状态的既定规则。

既有 P1 `COMMERCE-V1-VERIFY-001` 缩小为剩余场景及真实用户验收；P2 `COMMERCE-V1-OPS-001` 仍为硬中断后未引用原件／临时文件的保留期和清理方案。本次没有新增被延期的实现债务，不声明 C01—C26 的所有排列或生产规模已验收。
