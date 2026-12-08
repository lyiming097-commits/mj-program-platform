# 方案异常审核

> 012 已于 2026-11-12 17:43:48（北京时间）正式发布 010 的“岗位说明独立保留、无需重新确认”规则，替代 007 的历史说明/重新确认规则。[发布与回滚](operation-log/records/MJ-20261112-012.md)。

商城负责计算和审核整个方案版本的三类异常：`A1_MISSING`（A1 缺失）、`PRODUCT_UNMATCHED`（商品未匹配）、`GROSS_MARGIN_ABNORMAL`（毛利异常）。产品销售和项目销售均按整单 A1 综合毛利率 `(业务员报价合计 - A1 成本合计 - 订单承担的辅助费用) / 业务员报价合计 × 100%` 判断，不再以单产品毛利触发异常。产品销售高于 20% 或低于 0% 异常，恰好 0% 和 20% 正常；项目销售高于 35% 或低于 20% 异常，恰好 20% 和 35% 正常。数量、教室间数及辅助费用沿用现有汇总口径；产品销售按清单数量，项目销售再乘教室间数，辅助费用整单扣除一次。商城页面与外部服务共用判断和审核记录，特价审批关联不在本次规则内。

两种销售类型的毛利异常均在现有明细结构中返回一条“整单 A1 综合毛利”，`itemId`、`totalQuantity`、`a1UnitPrice`、`quoteUnitPrice` 为 `null`，`quoteTotal` 和 `grossMarginRate` 为整单值；该汇总不计入 `anomalyItemCount`。A1 缺失和商品未匹配仍按产品返回。参与整单金额的产品缺少 A1 时只保留已有缺失异常，不把空成本当作 0 推算毛利；报价合计不大于 0 时不计算毛利异常。既有四栏说明、审核生效和历史记录规则保持不变。新规则下已无异常的订单退出待审核队列，即使保留了未填齐的历史说明，也不继续待审核。

CRM 金额汇总接口另返回可选 `pricingAnomalyReviewHistory`，仅包含当前生效方案同仓库、同项目的历史版本说明，字段为 `solutionId`、`solutionName`（含版本）、`projectName`、`reason`、`roleNotes`、`status`（`invalidated` 或 `revoked`）。历史说明不参与当前异常豁免；当前版本审核仍在 `pricingAnomalyReviews` 中返回。批量查询历史说明，不增加逐卡片请求。

## 数据校正导入的审核承接

用户明确指定导入属于同一业务的数据校正、要求沿用原审核时，使用维护命令 `python manage.py carry_over_anomaly_reviews plan.json` 预览，备份及演练后加 `--apply` 执行。该流程将原审核承接至同项目、同仓库版本链上的当前方案，保留原说明、审核人、审核时间和撤销状态；历史审核及原操作记录原样保留。

计划使用 `kind: import_correction_review_carryover`，记录授权说明及逐条源审核、源/目标方案、CRM 关联、原审核指纹和两个方案内容版本。执行时锁定版本和审核记录，整批校验、整批提交；存在新人工审核、内容变化、关联变化或中间版本其他审核时拒绝覆盖。同一计划重复执行零新增。

承接记录绑定当前方案内容，异常快照采用当前明细；原快照及原内容版本保留在历史审核和迁移审计中。四栏说明及各自作者、时间完整承接，只有四栏填齐才恢复非异常；部分填写保持待审核，原撤销结论继续保持撤销。公共费用等后续校正数据保持原值。审计快照默认保存于持久卷 `/app/images/admin-repairs/anomaly-review-carryover-<plan-key>.json`。

此为明确授权的数据校正流程，不改变日常新版本或日常内容修改导致审核失效的规则。

## 页面与规则

- 桌面入口：我的项目 → 异常审核；已保存方案详情也有“异常审核”按钮。
- 异常说明分为销售经理（`sales_manager`）、销售主管（`sales_supervisor`）、商务（`business`）、财务（`finance`）四栏，每栏 1–2000 字。四栏全部填写后才确认该版本非异常，覆盖该版本全部三类异常；部分填写仍是 `pending`，异常水印保留。
- 迁移 `0072` 将旧单栏说明及原作者、时间归入财务，其余三栏为空，需要补齐后才消除异常；不清空历史说明。
- 仅操作已保存且当前生效的版本。每版本保存一份当前审核状态，可由多名授权人员接续处理；每次确认、修改和撤销追加操作历史。
- 岗位说明支持在当前版本单独填写和修改，无需保存新版本，不改变其他栏位及其作者、时间，也不改变对应的产品和价格。当前有效说明即使已不再命中系统异常规则，仍允许授权岗位修改。撤销需要填写原因并二次确认，撤销后商城和 CRM 恢复系统异常判断，原记录保留；失效或撤销不清空各岗位正文和已填写状态，不再开启说明轮次；已有栏位通过修改接口更新，其他岗位无需再次确认，操作历史继续保留。
- 审核绑定商城返回的 `contentRevision`，它标识当时的方案内容。价格、产品、数量、配置、备注等已保存内容变化后，旧结论不再生效。内容标识仍用于防止旧页面覆盖最新保存内容，不代表说明需要重填；非当前历史版本不可操作。审核结论失效与说明保留分开。
- 保存新版本会将旧审核结论标记为失效，新版本重新按原规则计算，同时沿用同项目、同方案库各岗位最近保存的正文/作者/时间。旧版本快照和审计保留，不同方案库不会串用说明，也不把旧审核结论当成新版本豁免。
- 未保存的个人工作草稿不改变已生效版本。桌面方案详情有工作草稿时仍可打开异常审核，弹窗明确提示审核对应已保存的版本；修改说明不保存、清除或发布方案草稿。
- 审核不改价格、成本和匹配标记，也不解除方案保存所要求的商品/参数匹配校验。
- `solution.anomaly.note.<role>` 允许查看异常并填写、修改对应岗位的说明；四个独立角色为 `anomaly_sales_manager`、`anomaly_sales_supervisor`、`anomaly_business`、`anomaly_finance`，可在商城权限设置按人员或部门分配。服务端独立校验岗位，不采信浏览器声明的作者。
- 既有 `solution.anomaly.review`、`solution.anomaly.review.edit` 保留跨四栏协作权限；`solution.anomaly.review.revoke` 单独控制撤销。“异常审核员”保留全部操作。迁移不擅自指定员工任职，不附带项目管理员或商品成本管理权限。普通项目可见人员可以查看所属方案的审核详情，不能提交。

### 各岗位独立保存（010 候选，待发布）

财务填写 → 修改报价使审核失效 → 商务保存：财务正文、填写人和填写时间保持原值，仍为“已填写”；两栏合计 2/4，无需财务再次确认。销售经理、销售主管同样独立维护，没有强制填写先后顺序。

- 去掉“历史说明，待岗位重新确认”及重新确认按钮，已填写栏只提供“修改”。审核有效性不影响 `completedRoles` 或 `roleNotesComplete` 的说明填写统计；这两个字段不再代表最新报价已被重新审核。
- 每次保存只更新授权岗位；旧内容仍在审计中，行锁、`contentRevision`、`reviewRevision`、幂等及未保存保护继续防止覆盖。相同岗位重复 confirm 返回 `NOTE_ROLE_ALREADY_FILLED`，应使用 edit；失效/撤销后的已有说明也可 edit。
- 0074 已保存于 `historical_role_notes` 的正文读取时立即并入 `roleNotes`，同岗位以当前正文优先，原作者/时间不变，不需要生产数据迁移或批量改写。该记录下次保存时归并到 `role_notes` 并清空兼容历史字段；更早审计原文不变。
- 后续新建同一方案库版本时，逐岗位选取最近保存的说明并沿用，记 `inherit_anomaly_notes` 审计；内容变化后只延续说明，不自动延续旧异常豁免。原版本不可编辑，不按同名项目或 CRM 商机混用说明。此规则不从审计中猜测或批量恢复 0074 之前已被清空的正文。
- 审核失效仍显示系统异常；其他岗位随后保存最新说明时，原有四栏填写状态一并保留。四栏齐全后沿用既有非异常结论规则，无需原岗位逐一确认；本次不改毛利算法、权限或报价。全部填写后又发生方案变化时，仍保留四栏和 4/4，审核结论可失效，两种状态分开展示。
- 统一前端预览连接生产 API；若尚不支持独立保留，失效/撤销或已有历史正文时仅供查看，避免调用旧轮次保存路径。完整新行为在隔离后端和 mock 浏览器验证，不能把预览当作正式部署。

010 的跨版本范围按同一方案库处理，后续新版本沿用；当前已有记录中的历史正文直接兼容。升级前当前版本根本没有记录、仅更早版本有说明的情况，不在本轮自动补写生产记录；如需追溯恢复，须基于审计另行核对来源，不能伪造旧作者的最新审批。

此前 006/007 的“保留历史、待重新确认”是旧规则；历史结论保留在 [006](operation-log/records/MJ-20261112-006.md) 和 [007](operation-log/records/MJ-20261112-007.md)，实现见 [010](operation-log/records/MJ-20261112-010.md)，正式发布见 [012](operation-log/records/MJ-20261112-012.md)。

## 商城会话 API

使用现有平台登录态与同源写保护：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/maijie-mall/solution-anomaly-reviews` | 分页查询异常审核列表 |
| GET | `/api/maijie-mall/solutions/{solutionId}/anomaly-review` | 当前状态、异常明细、该版本审核记录 |
| POST | `/api/maijie-mall/solutions/{solutionId}/anomaly-review/confirm` | 填写一个空岗位，四栏填齐后确认非异常 |
| POST | `/api/maijie-mall/solutions/{solutionId}/anomaly-review/edit` | 修改一个已填写岗位的说明（包括审核失效/撤销后） |
| POST | `/api/maijie-mall/solutions/{solutionId}/anomaly-review/revoke` | 撤销当前审核 |

三种操作提交体：`{"contentRevision":"详情返回的64位值","reviewRevision":1,"noteRole":"finance","reason":"岗位说明或撤销原因","requestKey":"本次操作的唯一标识"}`。填写和修改必传 `noteRole`，撤销可省略；`reviewRevision` 来自详情 `review.revision`，没有审核时为 0。审核人取平台登录身份，忽略浏览器提交的审核人信息；代理时另存实际操作者。成功使用商城标准 `{success:true,data:...}` 格式。

## 外部服务 API

外部接口由服务端调用，不向浏览器暴露服务凭据。

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/internal/maijie-mall/v1/solution-anomaly-reviews` | 分页查询 |
| GET | `/api/internal/maijie-mall/v1/solutions/{solutionId}/anomaly-review` | 查询明细和审核记录 |
| POST | `/api/internal/maijie-mall/v1/solutions/{solutionId}/anomaly-review/confirm` | 提交审核 |
| POST | `/api/internal/maijie-mall/v1/solutions/{solutionId}/anomaly-review/edit` | 修改审核说明 |
| POST | `/api/internal/maijie-mall/v1/solutions/{solutionId}/anomaly-review/revoke` | 撤销审核 |

请求头：

```http
X-Internal-Service: crm-backend
X-Internal-Auth-Secret: <调用方服务凭据>
X-Request-Id: <链路追踪标识>
```

三种写接口还必须携带 `Idempotency-Key: <本次操作的唯一标识>`，网络重试沿用原值。

默认允许 `crm-backend` 服务。可通过部署环境变量 `MAIJIE_MALL_ANOMALY_REVIEW_SERVICES` 指定逗号分隔的授权服务名（注入后端 `MALL_ANOMALY_REVIEW_SERVICES`）；空名单拒绝全部外部调用。调用方必须通过 Auth 服务凭据校验，同时审核人必须是商城有效用户且拥有对应操作的业务权限。服务凭据、调用方声明的管理员标志以及商城缓存的用户平台超管标志都不能替代审核人的业务权限。

查询接口提供 `userId=<平台用户ID>`；提交接口提供 `reviewerUserId`。调用方负责校验该身份确为当前操作人，商城再次检查其业务权限，并使用商城用户姓名记录审核人。需要外部代理操作时，应使用被代理人的 `userId`，不得用操作者身份越权。

提交示例：

```json
{
  "reviewerUserId": "平台用户ID",
  "contentRevision": "先读取异常详情后取得的64位内容标识",
  "reviewRevision": 0,
  "noteRole": "finance",
  "reason": "已核实该版本的报价和成本，本次毛利符合业务约定。"
}
```

列表查询参数：

- `status`：`pending`（默认，包含审核失效或撤销后仍有异常、需要重新审核的当前生效版本）、`confirmed_normal`、`invalidated`、`revoked`、`all`。待审核队列中的失效或撤销记录保留其实际 `status` 和历史说明；无剩余异常或非当前生效版本不因此进入待审核队列。
- `anomalyCode`：三类异常编码之一；`q`：项目、方案、客户、负责人关键词。
- `projectId`：商城项目 ID；`solutionId`：商城方案版本 ID；`crmOpportunityId`：关联 CRM 商机 ID，支持一个 CRM 商机关联多张商城单据。
- `limit`：1–100，默认 25；`offset`：从 0 开始。

成功响应使用 `{ok:true,data:...,requestId:...}`。列表 `data` 包含 `items,total,limit,offset`；详情及提交结果包含：

| 字段 | 含义 |
| --- | --- |
| `solutionId` / `versionNo` | 被审核方案版本的唯一 ID / 版本号 |
| `contentRevision` | 提交时必须原样带回的内容标识 |
| `status` | `pending` 待审核、`confirmed_normal` 已确认非异常、`invalidated` 审核失效、`revoked` 已撤销、`normal` 当前无异常、`unavailable` 非当前生效版本 |
| `canConfirm` / `canEdit` / `canRevoke` | 当前身份和版本状态是否允许确认、修改说明、撤销；前后端均校验 |
| `canWriteNoteRoles` | 四岗位布尔映射，当前身份可填写或修改的栏位 |
| `supportsHistoricalRoleNotes` | 保留旧能力字段用于兼容，仍返回 true |
| `supportsIndependentRoleNotes` | true 表示各岗位正文独立于审核轮次保留，无需重新确认；旧 API 不返回 |
| `hasPricingAnomaly` / `pricingAnomalyCodes` / `pricingAnomalyReasons` | 审核处理后的异常结果 |
| `rawAnomalyCodes` / `rawAnomalyReasons` | 原规则计算的异常，审核后保留 |
| `anomalies` | 详情中的异常产品、教室、A1、报价、毛利率和异常原因 |
| `review` | 包含 `roleNotes`、`historicalRoleNotes`、`completedRoles`、`roleNotesComplete`、`versionMatches`、最近操作者、摘要、时间、来源、是否生效、失效/撤销时间、异常快照及 revision；未填写为 null |
| `history` | 仅详情和写操作返回：按时间倒序的操作、人员、代理人、时间、来源及修改前后说明；列表不加载历史 |
| `idempotent` | 提交结果中标识是否是相同请求的重放 |

异常明细新增 `totalQuantity`（该行在整个订单中的总数量）和 `quoteTotal`（业务员报价金额），均以十进制字符串返回。项目销售总数量为单间数量乘以教室间数，产品销售为清单数量；报价金额为 `quoteUnitPrice × totalQuantity`，保留两位小数。桌面审核表格同时显示总数量、报价单价和报价金额。这两个展示字段不改变异常判断和内容校验值，历史审核继续生效。

`roleNotes` 为岗位编码到 `{content,userId,userName,writtenAt}` 的映射，只包含已填写栏；时间携带时区。`reason` 保留四栏带岗位名的汇总，兼容旧读取方。CRM 每栏显示具体内容、作者和北京时间，确认非异常后也保留。

独立保留合同（012 已发布）：`roleNotes` 包含所有已填写岗位，包含旧兼容历史正文；`completedRoles` 和 `roleNotesComplete` 只表示哪些岗位已经填写，失效、撤销时不清空。`historicalRoleNotes` 兼容字段返回空对象，不再生成待确认队列。审核是否有效仍由 `effective`、`versionMatches` 和状态表达，不能仅按已填四栏断言新报价已获得审核豁免。商城 CRM 金额 API 的 `roleNotes`、兼容 `reason` 同步保留正文；未修改 CRM 自身代码。

商城与外部同时提交时，数据库锁和 `reviewRevision` 保证旧请求不能覆盖其他人的操作。相同操作、岗位、来源、人员、请求标识、内容标识、记录版本和原因的原请求重试返回已有结果，不重复写历史；撤销后重放更早的确认请求不能恢复审核。已填写岗位应使用修改接口，不能重复填写覆盖。普通金额重算不会使未填齐的当前说明失效。

主要错误码：`REASON_REQUIRED` / `CONTENT_REVISION_REQUIRED` / `REVIEW_REVISION_REQUIRED` / `REQUEST_KEY_REQUIRED` / `NOTE_ROLE_REQUIRED` 为 422；`REVIEW_CHANGED` / `SOLUTION_CHANGED` / `NOTE_ROLE_ALREADY_FILLED` / `NO_PRICING_ANOMALY` / `REVIEW_NOT_EFFECTIVE` / `REVIEW_NOT_REVOCABLE` 为 409；`NOTE_ROLE_FORBIDDEN`、调用方或审核人无权限为 403；版本不可见或不存在为 404。409 后保留草稿并提示重新读取，不自动覆盖其他人的内容。

## 现有 CRM 金额接口

`POST /api/internal/maijie-mall/v1/crm-opportunity-amounts` 保持响应字段兼容，`hasPricingAnomaly`、`pricingAnomalyCodes`、`pricingAnomalyReasons` 改为审核处理后的结果。仅扣除审核有效的版本；同一 CRM 商机关联的其他商城项目仍有异常时，继续返回异常。金额计算不因审核而变化。

金额接口同时返回只读 `pricingAnomalyReviews` 摘要，字段见 [CRM 金额接口](crm-opportunity-amounts.md)。CRM 桌面所有阶段卡片在人员/销售类型下方显示异常说明：优先显示人工填写内容，确认非异常后保留；当前有异常但未填写时显示 `pricingAnomalyReasons`，商城没有返回具体原因时仍保留说明行；无异常且无人工说明时不占行。修改、撤销和失效在下一次批量刷新时反映；撤销或失效说明带状态文字，旧方案不混入当前卡片。该摘要沿用 CRM 商机可见范围，不赋予审核操作权限，也不需要冒用审核人身份。

## 历史内容校验兼容

内容校验使用显式的业务字段集合，不能随模型新增字段自动改变。新增参与审核的业务字段时，需要同时确定旧审核的兼容规则。

迁移 `0061` 新增方案产品 A0/BOM 单价；此前审核的校验内容没有这两个字段。仅当所有产品的这两个字段都为 NULL、原有全部内容仍与旧校验值一致、且版本仍生效并未明确标记审核失效时，继续认可原审核。零金额属于实际填写，不视为空值。0061 之后产生的校验值也保持兼容。

兼容判断只读，不覆盖历史审核的校验值、人员、原因、时间或异常快照；真实内容修改、新版本或已记录的失效仍按原规则处理。此兼容仅针对内容校验值，仍须满足四栏全部填写的现行规则。

## 验证

后端：`python manage.py test maijie_mall_api.test_solution_anomaly_reviews maijie_mall_api.test_anomaly_review_carryover maijie_mall_api.test_internal_crm_amounts`。涉及行锁的并发测试使用隔离 PostgreSQL；不要连接生产数据库运行测试。

前端：`node apps/maijie-mall/frontend/scripts/solution-anomaly-review.browser.mjs`，可通过 `PLAYWRIGHT_MODULE` 和 `CHROMIUM_PATH` 指定本机浏览器测试依赖，`SCREENSHOT_DIR` 指定合成测试截图路径。回归包含失效→商务填写→财务正文和已填状态保留、多轮失效、重开弹窗、原作者/时间、不要求重新确认、旧 API 写保护，以及既有权限/冲突/未保存保护。
