# 确认拆单后自动下发采购

正式状态更新：2026-12-02 10:51:14（北京时间）已随 `all-pending-20261202-022611` 发布商务前后端、0058迁移、维护与商务worker，并配套采购精确目录后端；双向正式服务鉴权通过。历史补发未执行，真实授权会话验收仍待后续只读核验。见[正式发布记录](deployment-procurement-commerce-all-pending-20261202-022611.md)。以下开发阶段状态由本条更新。

2026-12-02：已完成开发和隔离验证，交付统一前端预览。未正式部署，未向正式数据库写入新任务，未执行正式历史补发。本记录替代旧交付说明中“普通采购需求必须手动发布”的开发口径；采购退回仍须明确重提。

## 行为与边界

首次 `lock_split_products`、重启后的 `confirm_stage(split)` 在同一订单事务保存拆单及持久化发布任务；确认接口不调用跨系统 HTTP。操作人与代理实际身份来自已授权请求，任务执行不伪造管理员或用户令牌。

交期校验已于 2026-12-02 11:34:16（北京时间）[正式发布](deployment-split-procurement-date-20261202-032541.md)，在完成确认前执行。确认弹窗读取 `GET /crm-parity/contracts/{id}?checkSplitProcurementDates=1`，列出缺少有效要求交期的采购明细，并定位到「采购备料 → 采购对接」对应日期。两个确认接口在订单事务内复核；有缺项时返回 `SPLIT_PROCUREMENT_DUE_DATE_REQUIRED`，保留草稿且不创建下发任务。沿用已保存的逐行要求交期或正式交货日期，明确无需采购的明细无需填写。此前已确认的订单可在采购对接补齐资料，由已有任务继续处理。

现有 `run_commerce_procurement` worker 依次处理自动发布与原回执／进度核对。任务按订单串行、持有五分钟租约，失效后可被接管；旧租约不能提交。失败指数退避、最长300秒；缺资料转入待补状态，补齐保存自动恢复。每次提交复核有效拆单状态、完整来源／资料摘要和租约。取消、归档、拆单重启使未完成任务失效；GET只读取状态。

默认包含全部执行行，保留逐行“不采购”和整单 `not_required`。全部排除时标记无需采购，不创建空需求。业务交期仅使用已保存逐行交期或正式明确日期，不从天数、预计周期或当前日期推算。需求单日期沿用已存资料或订单登记日期。

产品精确编码查询一次返回全部候选；编码唯一，名称、规格、单位完全一致且档案有效时才自动匹配。CRM 产品ID不作产品档案ID使用。缺编码、重复、差异及淘汰档案须人工选择／确认。定制属性取正式拆单／合同产品来源，数量保持六位及稳定执行行ID。

已保存采购资料优先；首次带入订单负责人、主体、明确日期、原件和备注。主体沿用平台身份；历史不同ID的主体映射须有服务端核对CRM税号后保存的证据，后台只复用该证据并再次核对平台税号，不伪造用户会话查询CRM。未知或失效映射等待人工核实。

自动带入会更新采购资料和订单乐观版本，防止旧页面覆盖后台新资料。附件归档、产品和人员目录请求均在订单事务锁外进行。原发布服务负责独立版本、业务内容去重、归档、命令幂等和采购任务复用。已有正式发布内容变更仍要求采购退回或正式撤回回执；已执行事实保护保持。

“已发布待接入”与“已接入”分开，只有当前发布版本收到采购 `applied/replayed` 回执才显示已接入。采购退回后普通保存只保存修改，不替代处理说明和明确重提。手动重提成功同步完成关联自动任务，避免旧任务继续处理。

## 数据和接口

商务迁移：`0058_procurement_auto_publication`。新增 `ProcurementPublicationJob`，保留每一处理代次、来源摘要、实际操作人、状态、缺失项、尝试次数、租约、版本及关联发布结果。采购无新增业务表／迁移。

原 `GET /sales-orders/{id}/procurement-preparation` 响应增加：

- `features.automaticProcurementRelease: true`。
- `automaticRelease`：`enabled/jobId/generation/state/issues/lastError/updatedAt/canRetry`。
- 状态：`not_confirmed/not_enqueued/pending/running/retry/waiting_data/waiting_return/not_required/published/integrated/intake_failed/cancelled/superseded`。

原资料 `PUT` 兼容增加 `allowIncomplete: true`：允许缺少尚待补齐的字段，但仍校验结构、来源行、字段类型、日期、附件权限及现有公司冻结规则。不填写该标记的旧请求保持完整资料校验。

新增 `POST /sales-orders/{id}/procurement-auto-release-retry`，请求 `expectedUpdatedAt/operationId`。沿用订单写权限、具体版本及操作UUID；重复操作返回原任务，不重复下发。同操作号改变请求内容或跨订单复用拒绝。返回最新采购资料及自动状态。

采购内部目录沿用 `GET /api/internal/procurement-management/commerce/catalog-products`，增加 `codes`：最多500个精确编码的JSON数组。例如 `codes=["A001","A002"]`（URL编码）。响应 `exactCodes: true` 和全部匹配 `items`，不按普通分页截断重复候选；候选超过5000明确拒绝，不把截断结果当作唯一。旧 `q/ids` 兼容，原V1发布协议保持。

## 历史补发维护命令

默认只读，不保存采购资料、不入队：

```bash
python manage.py backfill_procurement_publications > /受控备份目录/reviewed-publications.json
```

输出冻结订单UUID、编号、来源／资料摘要、更新时间、明细数量、实际确认身份和待补项，以及整批 `digest`。候选须仍有效确认拆单、未关闭、未归档且从未发布。此前盘点的5单18行仅为当时快照，正式操作重新读取，不按旧数量硬编码。当前缺采购交期的历史行等待补充。

正式上线启用时使用已核对原清单：

```bash
python manage.py backfill_procurement_publications --apply \
  --manifest /受控备份目录/reviewed-publications.json \
  --expected-digest 'sha256:清单实际摘要' --operation-id '本次操作UUID'
```

清单摘要不匹配、来源或版本变化时整批回滚。按固定订单UUID顺序锁定；同一操作及清单的任务身份固定，进程中断可重放。已入队任务重复执行不重建；原件、业务事实及其他App不清理。

## 验证与证据

证据目录：仓库 `.codex-artifacts/commerce-auto-20261202/`。隔离网络 `commerce-auto-validation`，独立 PostgreSQL `commerce-auto-pg`、两端测试服务和鉴权替身，不访问正式业务数据库。

- 商务任务／阶段／发布专项：59项 PostgreSQL 通过，包括并发确认和竞争消费、租约恢复、超时重试、中断后发布命令重放、来源变更、缺交期补齐、全部排除、版本、代理、历史冻结清单及公司映射。日志 `related-tests.log`。
- 采购目录及V1回归：22项 PostgreSQL 通过；超过20行同编码候选完整返回，旧ID查询兼容。日志 `procurement-tests.log`。
- HTTP联调：确认拆单→异步发布→采购1张待审批任务→正式退回事件→商务处理说明重提→复用原任务开启第二轮审批。日志 `http-flow.log`，结果 `http-result.json`。
- 浏览器：待补项、保存失败留稿、部分保存、稳定重试UUID、发布／接入区分、退回说明必填、旧后端能力提示，以及768/1024/1440px。截图 `browser/automatic-*.png`；另保留退回重提和工作区保存回归。
- 两端 Django 检查、迁移一致性检查通过；增量迁移在隔离 PostgreSQL 实际应用。平台25个应用清单检查通过（按规范跳过Secret）。
- 前端通过 `python3 scripts/frontend-release.py build --app production-order-new --env-file server.env.docker --source-root .codex-artifacts/commerce-auto-20261202/source` 构建；既有大包提示保持，未修改分块策略。

商务全量587项回归通过（`backend-tests.log`）；公司映射等最后补充项另在59项专项中验证。最终冻结复核见 `final-related-tests.log`。正式用户会话与正式切换验证未在本轮进行，不将隔离鉴权替身等同于真实岗位验收。

## 预览、发布与后续

统一预览：[商务管理系统](https://oa.hzmaijie.com:4433/__preview/start?app=production-order-new)。沿用正式登录、岗位、代理和API；正式后端尚未具备新能力时显示配套更新提示，不能从预览模拟业务写入。新能力写入链路已在隔离环境验证。

正式发布另行执行：冻结两端待发布清单，运行 `python3 scripts/check-backup-storage.py backups` 核验 disk1～4 mergerfs 备份池，在池内保存数据库、原件、源码、配置和镜像基线；先发布采购精确目录兼容能力，再发布商务后端、0058及配套 commerce worker。确认正式登录、真实服务鉴权及预览后切换前端，重新读取并核对历史清单后启用补发。已有库存历史清理继续暂停。

本轮无新增核心业务、权限或事务妥协；真实授权岗位只读验收与正式历史启用继续沿用既有P1交付项。未备份或切换正式环境，未清理历史业务。
