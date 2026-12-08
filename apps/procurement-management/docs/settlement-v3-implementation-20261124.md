# 采购结算 V3 实现、验收及发布边界

2026-11-25 界面复核补充：此前能力验收不能代表界面已与原型逐项对齐。本轮重新对照最终浏览器渲染，补齐主/次导航、指标、列表列序/样式及制单/登记弹窗，实测、保留的正式业务约束及预览/发布状态见[原型界面对齐记录](settlement-prototype-ui-20261125.md)。

正式状态更新：已于 **2026-11-25 09:02:14（北京时间）** 纳入 `all-pending-20261125-003915` 配套正式发布；本页以下开发阶段的“待发布／旧后端”说明保留为当时记录。当前镜像、迁移、健康、回退过程及验收边界以[本次正式发布记录](deployment-all-pending-20261125-003915.md)为准。

日期：2026-11-24。范围：采购 App 桌面端；原型基线及逐项结论见 [128 项差异报告](settlement-prototype-v3-comparison-20261124.md) 与 [验收矩阵](settlement-v3-acceptance-matrix-20261124.md)。

## 交付状态

代码、0105～0114 增量迁移、独立结算 worker、初始化科目、桌面办理、打印和后台输出已实现。128 项逐项核对结果为：101 项已补齐、15 项按本次确认调整、10 项保留当前能力、2 项原型演示不引入。每项链接实现及验证证据，不把逐字段源码核对等同于每个字段都有独立浏览器测试。

本轮没有执行生产迁移、部署、清理、岗位授权或生产业务写入。正式读取盘点时，采购单 7 张；付款申请、辅费、发票、应付调整、退款及结算策略均为 0。没有导入原型公司、人员、银行或业务示例。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 继续使用正式登录、有效用户权限、API 和审计。正式后端尚无 `features.settlementV3`，预览会提示“结算 V3 需要配套后端能力”；不能用该预览办理尚未部署的 V3 写入。本轮完整写入验收使用隔离 PostgreSQL、真实业务服务及受控身份夹具；没有伪造生产登录、放开权限或将隔离业务写到生产。

## 业务及数据实现

### 付款、主管与财务

- 所有场景均支持服务端草稿；草稿不占额度。提交时指定具备审批资格的主管，禁止申请人自审；提交即占用来源余额。主管通过后进入财务待核对，再受理、分次付款。退回／撤回释放未支付占用，修改重提创建新申请并保留历史。
- 付款单 `MJ-FKD`、预付单 `MJ-YFD` 分别编号，保留既有 UUID、单据引用及历史编号。单据日期、核算单位、会计科目、项目、用途、来源产品、数量、金额和折扣独立留档。
- 同账套、主体及账户、币种、单据类型和正式结算条件归组，预览签名后原子提交。报销与对外付款分开；失败不产生部分申请；草稿提交同时标记已消耗，避免重复制单。
- 来源锁按模型、ID 固定顺序取得，复用账套事务、版本及操作 ID 幂等。费用、发票、分配、结算约定、应付调整和退款等旧更新端点同样拒绝省略／错误版本，避免旧请求覆盖新值。旧付款客户端不能绕过新主管流程，返回配套更新提示。
- 财务为独立岗位，不自动授予已有人员；普通应用管理员不自动获得核验、受理、付款、更正、调整或退款权限。角色可兼任，代理按有效用户授权；系统白名单沿用平台契约。财务能读取结算及必要来源／附件，不获得任务编辑权。
- 实际付款强制人民币、汇率 1，必选管理员维护的付款银行和现金类科目，并记录财务反馈来源。初始化只预置 1123、2202、2241 往来科目，不预置示例银行。

主要实现：[状态机](../backend/procurement_management_api/settlement/v3_payments.py)、[归组](../backend/procurement_management_api/settlement/v3_groups.py)、[财务岗位](../backend/procurement_management_api/access/queries.py)。

### 金额、垫付及报销

- 后端分别计算业务余额、场景可申请额、申请占用、实际已付及应收退款；预付必须维护明确比例或金额，分阶段订金也不能绕过该限制。质保金、合同到期及四类月结日期规则使用结构化配置；合同文字仅产生待确认建议。
- 员工垫付保存实际凭据和附件，冲减供应商可付余额一次，形成员工待报销余额。报销实际付款只冲员工余额，不重复增加供应商已付。
- 分次付款按申请各行剩余额度比例分配，采用稳定最大余数法处理分币。每次办理重新核对额度、来源合同版本及发票证据；更正保留原流水及替代关系。
- 产品折扣单独保存、校验来源上限并在票面双栏展示；不会仅凭票面折扣自动登记应付扣减。正式应付折让继续走独立财务调整，避免同一折扣重复记账。

### 辅费及产品成本

- 增加负责人、发生日期、资金方式、批次、期间、计划日期、成本开关和附件；服务商、开票方及实际收款人分开。可先登记待关联，按费用余额申请付款。
- 受益业务、真实产品关联与成本版本分别保存。金额、数量、重量、体积、价格、手动、平均共七种方法；来源产品去重，基数缺失或数量单位冲突时拒绝自动分摊，不虚构重量／体积。
- 管理员可维护按费用分类推荐的方法。确认成本前须有真实产品；不计成本的费用无需分摊。付款后可以新增成本归属版本，保留前后值、依据、比例和原因，不改付款金额或已冻结证据。
- 结清检查包含未报销垫付及应完成的成本分摊。

实现：[辅费与分摊](../backend/procurement_management_api/settlement/v3_expenses.py)、[新增模型](../backend/procurement_management_api/settlement/v3_models.py)。

### 发票及证据

- 维护购销方、税号、票面产品行、多税率、净额／税额／总额、大写、开票人、币种和票面有效状态。外币发票只留档，不计有效结算。
- 完整原件、未经财务核验的人民币发票可用于申请；实际付款须使用已核验、版本有效、目标一致且余量足够的证据。先付后票须有原因、责任人、补票日，经指定主管审核并由财务确认，不对预付、独立款项或报销设置隐含豁免。
- 采购关联与财务票面核验分别记录版本。可逐批关联未使用余量、补票；申请中的归属受保护，已支付证据及历史关联保存不可变快照。补充原件重新进入待核验，不改历史付款证据。
- 原件 SHA-256、票号身份进行并发防重；名称、价格、金额匹配评分只供建议，用户确认关联。待补发票单独分页、筛选和导出。
- PDF 文字、PNG／JPG 本地 OCR、XML 均在持久化任务中处理。PDF 上限 10 页；沿用附件容量限制；拒绝 XML DTD 和实体。结果必须人工核对，不自动核验；人工已修改的字段不被迟到识别结果覆盖。失败保留原件，可手填。

实现：[票面与关联](../backend/procurement_management_api/settlement/v3_invoices.py)、[任务及本地识别](../backend/procurement_management_api/settlement/v3_jobs.py)。未接外部识别、税务真伪查验、银行打款或自动催办消息。

## 桌面及接口

页签按“申请付款 → 辅费登记 → 发票管理”，移除重复页头。付款制单使用居中票面弹窗，记录、资料、成本使用共享抽屉；保留键盘、未保存保护、提交保护及焦点归还。总账套只作为查看范围，写入使用具体 UUID，操作后保持原查看范围。采购单打印和 PDF 按钮继续移除，新增的打印仅针对付款单／预付单。

所有主列表使用本地数据库搜索、表头筛选、稳定排序及服务端分页，默认 20、可选 50／100；统计、候选来自完整筛选结果。月份、账套、筛选、分页、详情写入 URL。各工作区独立处理失败，刷新保留数字及列表，按请求序号、账套及身份隔离旧响应。列表 GET 不写库、不请求仓储全量数据，不逐物料查询。

主要端点均在 `/api/procurement-management/settlement/` 下：

| 范围 | 端点与办理 |
| --- | --- |
| 统一分页 | `GET v3/{sources,requests,drafts,expenses,invoices,advances,missing-invoices}`；已有列表接受 `flowVersion=3` |
| 详情及来源 | `GET v3-details/{kind}/{id}`、`sources/{kind}/{id}`、`products` |
| 付款及审批 | `requests`、`drafts`、`requests/group-preview`、`requests/batch`、`requests/{id}/transition`、`transactions`、`correct` |
| 约定与账户 | `purchases/{id}/policy`、`terms-suggestions`、`accounts`、`expense-cost-rules` |
| 垫付与成本 | `advances`、`expenses/{id}/beneficiaries`、`product-costs` |
| 发票 | `invoices`、`associations`、`candidates`、`submit-review`、`review`、`recognition`、`recognition-upload` |
| 补票、催办及输出 | `requests/{id}/invoices`、`reminders`、`requests/{id}/ticket`、`exports`、`jobs/{id}` |

请求结构以 [serializers.py](../backend/procurement_management_api/settlement/serializers.py)、[v3_inputs.py](../backend/procurement_management_api/settlement/v3_inputs.py) 和 [urls.py](../backend/procurement_management_api/settlement/urls.py) 为准。响应保留版本、来源、审批历史和明确动作能力；能力标识为 `features.settlementV3`。

## 迁移、worker 与导出保障

0105～0114 为增量模型、科目初始化、银行／现金科目引用、跨账套约束及财务完整性触发器、月结规则、独立款项证据、发票身份和分页索引、财务反馈、成本规则及历史关联快照。不会清空现有采购合同或事实。PostgreSQL 完整新建迁移、回退至 0104、重放至 0114 均已通过；数据实际产生后不能把开发回退测试当作生产降级方案。

`app.manifest.yaml` 新增 `procurement-management-settlement-worker`，发布时必须与后端及其他采购 worker 使用同一候选后端镜像。命令：

```bash
python manage.py process_settlement_jobs --watch
```

单进程逐任务执行，不占库存同步线程。任务持久化、5 分钟租约、令牌防止旧执行者发布、最多 3 次租约恢复；显式失败保留原因，可重新发起。识别子进程限制 100／110 CPU 秒、6 GiB 地址空间、120 秒墙钟；worker 地址空间上限 7 GiB，推理线程数为 2；健康检查使用 180 秒心跳。未声明容器 CPU 配额。

CSV 全结果使用 PostgreSQL `REPEATABLE READ READ ONLY` 一致事务、200 条 keyset 批次和有界预取，单 SQL 5 秒、空闲事务 10 秒、任务 120 秒，异常删除不完整输出。字段经过 CSV 公式保护。离线财务交接包含本地 HTML 票面、审批、来源产品、付款分配、垫付、调整／退款、证据及本地附件；最多 500 条、200 MB，文件去重，下载复核权限。催办仅记对象、内容及历史。

## 验证结果及证据

隔离数据库为临时 PostgreSQL 17.4，`127.0.0.1:55467`；测试／性能／浏览器库分开。浏览器服务仅绑定本机并要求专用库显式授权重置；身份夹具只用于隔离进程，不修改正式 Auth。

| 检查 | 结果及证据 |
| --- | --- |
| PostgreSQL 结算及相关业务回归 | 99 项通过；含主管、财务、普通管理员、无岗位、代理、并发、幂等、回滚、7 类成本、垫付／报销、分币、证据及版本保护；[日志](evidence/settlement-v3/backend-regression.log) |
| PDF／图片／XML | XML 后台识别、外部实体拒绝及人工编辑保护通过；另执行真实本地 PDF 文字、图片 OCR 与 11 页拒绝测试，见 [识别日志](evidence/settlement-v3/recognition.log)；不等于真实发票识别准确率验收 |
| 前端单元 | 435 项通过；[日志](evidence/settlement-v3/frontend-unit.log) |
| 编译产物浏览器 | 10／10 通过，无跳过；768／1024／1440、总账套付款全链路、独立财务、分摊、识别、原件、交接包、深链、失败保留、旧请求隔离及未保存保护；[日志](evidence/settlement-v3/built-browser.log) |
| 编译产物首屏 | 隔离真实 API 下约 0.70 秒，目标 5 秒；[测量](evidence/settlement-v3/built-browser-performance.json)，不含生产登录和公网耗时 |
| 迁移 | 新库完整链通过、0105～0114 回退／重放通过；[完整链](evidence/settlement-v3/migration-full.log)、[回退](evidence/settlement-v3/migration-reverse.log)、[重放](evidence/settlement-v3/migration-reapply.log) |
| Django／模型 | `check`、`makemigrations --check --dry-run` 通过；[日志](evidence/settlement-v3/django-check.log) |
| 统一生产配置构建 | 显式 `server.env.docker`，冻结源码构建通过；[日志](evidence/settlement-v3/frontend-build.log) |
| Manifest | 24 个应用 manifest 通过，未检查本机 Secret；[日志](evidence/settlement-v3/manifest-check.log) |
| 遮罩静态检查 | 采购通过；全仓仍有费用 App 两处既有问题，未修改、不计为全平台通过；[日志](evidence/settlement-v3/backdrop-check.log) |

性能数据量：10,000 张采购来源、10,000 条辅费、50,000 条采购明细、50,000 条付款明细、50,000 条发票产品行。每工作区 20 次串行请求及 5 并发共 20 次请求：

| 工作区 | 串行 P95 | 5 并发 P95 | 单次最大 |
| --- | --- | --- | --- |
| 待申请来源 | 1.326 秒 | 1.598 秒 | 1.644 秒 |
| 申请记录 | 0.148 秒 | 0.378 秒 | 0.463 秒 |
| 辅费 | 0.979 秒 | 1.107 秒 | 1.184 秒 |
| 发票 | 0.122 秒 | 0.211 秒 | 0.216 秒 |

均满足 P95≤2 秒、单次≤5 秒。[原始性能结果](settlement-v3-performance.json) 及 [验证工具](../scripts/verify_settlement_v3_performance.py)。

全结果导出分别核对行数、文件哈希和只读事务释放：20,000 来源 2.72 秒；10,000 申请／50,000 明细 18.65 秒；10,000 辅费 43.11 秒；10,000 发票／50,000 产品行 16.13 秒。[导出结果](settlement-v3-export-performance.json) 及 [验证工具](../scripts/verify_settlement_v3_exports.py)。导出不适用分页 2 秒目标，任务完成后受控下载。

测试期间发现并修复了 Vue 响应式对象克隆、远程选择器分页契约、草稿重复提交、旧付款事实汇总、原件防重、全量导出超时以及旧保存接口省略版本问题。保留最后复核首次失败日志，修复后结果单独存档；未删断言、降阈值或将失败记为通过。

## 冻结源码和构建

写入前核实 `backups/` 为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。本轮验证冻结目录：

`backups/apps/procurement-management/settlement-v3-verification-20261124-105647/`

- `source/`：构建使用的采购及共享 UI 源码；`source-sha256.json` 逐文件摘要。排除 Secret、上传、数据库、缓存、依赖内容。
- `source/apps/procurement-management/frontend/dist/`：统一构建产物，只供验收，未替换正式容器。
- `final-backend/`、`final-backend-sha256.json`：最后版本保护及识别检查后的后端源码与摘要；前端运行源码与初次冻结一致。
- `app.manifest.final.json`：包含独立结算 worker 的待发布声明。

[源码一致性记录](evidence/settlement-v3/source-consistency.json)：669 个前端及共享 UI 文件与构建冻结一致，928 个最终后端文件与验证副本一致。

构建命令：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root backups/apps/procurement-management/settlement-v3-verification-20261124-105647/source
```

测试命令见验收测试文件及证据日志。后端回归模块为 `test_settlement_v3`、`test_settlement`、`test_settlement_transactions`、`test_settlement_invoice_originals`、`test_settlement_workspace`、`test_settlement_prototype`、`test_flow_settlement`，使用 `manage.py test ... --keepdb --noinput`。前端 `npm test`；构建版浏览器使用 `PROCUREMENT_V3_TEST_DIST=<冻结目录>/source/apps/procurement-management/frontend/dist` 和 `node --test tests/settlement-v3.integration.test.mjs`。

## 尚未执行及正式切换步骤

1. 用户使用真实授权会话完成统一预览确认。正式 API 尚未具备 V3 时仅核验登录及兼容提示，完整办理参考隔离截图与测试；配套后端上线后补充正式授权只读核验，不在生产创建测试单。
2. 发布时重新冻结采购全部待发布修改，与并行开发区分，重新核对记录清单；若已产生结算事实，保留并按流程版本处理，禁止自动清空。无用户分配的打包基线，本轮不编造 `package_app.py --base` 参数。
3. 再次核实指定新盘，备份数据库、附件、源码、配置及镜像基线。实际发布使用既定平台入口及配置预检，共享和仓储服务沿用线上镜像；本轮没有创建生产数据库备份冒充上线准备完成。
4. 应用兼容增量迁移，配套发布采购后端及全部采购 worker，新结算 worker 使用同一候选镜像；新旧写流程不能混用，旧客户端收到更新提示。按既定预览确认流程再切换正式前端。
5. 核验健康、实际岗位及代理、门户入口、页面资源、V3 能力、只读余额、任务租约和输出下载。管理员显式维护银行／现金科目并授权财务；没有合格主管时只能保留草稿。
6. 异常回退配套前后端、worker 和配置；保留新增兼容表、数据卷、业务事实及已产生的审计。不执行反向迁移删除新事实，不直接全库回灌覆盖新增业务。涉及新流程事实时先停止相关写入并核对兼容处理方案。

当前 PostgreSQL 是目标运行数据库；SQLite 的检查与回退分支不构成本轮完整生产等价验收。现有大分块构建提醒及其他 App 的遮罩问题保留既有债务。本轮没有延期财务权限、金额正确性、事务或证据保护；真实登录预览及正式发布是待完成的交付阶段，见 [技术债务及后续事项](../TECHNICAL_DEBT.md)。
