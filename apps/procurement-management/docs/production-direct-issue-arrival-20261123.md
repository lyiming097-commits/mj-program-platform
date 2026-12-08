# 生产任务直接下发与自动到料日期

> 正式发布更新：2026-11-23 15:24:18（北京时间）已随 `all-pending-20261123-070316` 配套上线；下方为开发阶段原始记录，当前发布状态及验收边界以[正式发布记录](deployment-all-pending-20261123-070316.md)为准。

2026-11-23 开发交付；尚未正式部署，不执行生产迁移或历史初始化，不修改正式业务数据。

## 行为

钣金、木工的本地生产订单使用同一手动下发入口，覆盖销售、内部及备库来源。库存、合同、仓储公司绑定和到料日期不再作为下发条件，下发事务不请求仓储。整单、单笔、任务单分组仍使用完整原生产单，保留账套、权限、未归档、有效确认 BOM、启用物料及单位、工序、全量用料归属、版本、幂等和整批回滚校验。

新领料计划采用 `coverage_mode=deferred`，保存完整需求、稳定来源和实际耗用工序，未安排数量不生成虚假预留或合同覆盖证据。真实仓储预留生效后按原任务、产品、拆分、BOM 来源和物料身份绑定；公司冲突时不激活领料发布。实际领料、报工继续依赖真实预留及实领事实。装配的下发门槛和既有整计划预算保留。

新增 `ProductionArrival`（每条生产明细一条可更新投影）与 `ProductionArrivalRefresh`（每个采购任务一个去重任务）。投影与历史 `ProductionIssueCoverage`、原手填日期、下发快照分开保存。只初始化和刷新未完成、非取消、无外部进度的本地生产；已有已完成或排程接管记录保持原结果。

分配优先采用原任务有效实际预留，已经耗用的数量只归原领料行；然后使用同账套、任务、产品、稳定 BOM 来源、物料/规格/单位一致的已确认下单合同未到货分配量，额外备库及其他订单数量不计入。保留仍有效的原覆盖来源，其余按下发时间与稳定 ID 分配；真实库存替换在途量，不重复计量。全部需求覆盖且必要日期齐全时取最晚日期，全部由真实预留覆盖时显示“已齐备”。缺量、缺日期或来源异常时保持空日期及明确原因。

合同行日期优先取最新有效到货跟进，回退采购行交期，只有单行采购才回退整单交期。合同仅制作或仅审批通过不计为在途，须经过现有确认下单节点。

## 接口与 worker

Bootstrap 增加 `productionDirectIssueAutomaticArrival`。生产下发上下文增加 `materialAvailability.automaticArrival/deferredMaterials`，候选增加 `deferredDemand`。原日期请求字段兼容接收，不覆盖自动结果。

详情、生产任务单列表、车间列表及 Excel 读取本地投影，返回 `automaticArrival`、`arrivalState`（pending/waiting/expected/ready）、`arrivalDate`、`arrivalReasons`、`arrivalBasis`、`arrivalVersion`、`arrivalUpdatedAt`。未初始化时显示准备计算。生产 GET 不刷新仓储、不重算日期或写库；完成/外部历史读取原证据。桌面编制及下发窗口改为只读日期，装配的共用日期组件保留原分支。

`arrival_events` 在本地合同、跟进、收货、退货、预留、BOM、物料和生产事实写入的原事务内登记任务。现有 `sync_production_bridge --watch` 每轮独立处理日期刷新；错误不阻止其他同步。任务持久化，五分钟租约、30 秒失败重试；恢复过期租约，发布前核对租约令牌与源 generation，旧结果不能覆盖新结果。计算及投影提交复用政策/账套锁边界，异常整体回滚投影并保留重试任务。

## 迁移与初始化

新增迁移 `0098_production_automatic_arrival`，仅增加两表及任务索引，不改历史业务数量或下发证据。

正式发布时仍须走平台发布流程：确认指定新盘挂载、备份、冻结版本、配套后端和 worker、健康检查、统一预览确认以及前端发布。本次未执行这些正式切换动作。

迁移后使用运行后端执行：

```bash
python manage.py migrate --noinput
python manage.py initialize_production_arrivals --batch-size 100
python manage.py initialize_production_arrivals --apply --batch-size 100 --process
```

默认命令只输出 JSON 候选，不写库。按照 `nextAfter` 作为下一批 `--after <UUID>`，直到 `hasMore=false`；每批登记去重任务，失败可重跑。`--process` 有限处理队列，worker 负责剩余任务。历史任务未明确完整用料归属时返回待核对，不猜测工序或补造用料。初始化不覆盖旧手填日期、数量、实领或审计。

回退代码时保留新增兼容表及业务数据，不以全库恢复覆盖新的生产事实。

## 验证

- 隔离 PostgreSQL：24 项新增日期/直接下发/租约/事务/迁移检查通过，包括 0097 → 0098、带旧下发证据初始化、并发相同命令、刷新中途失败回滚、租约恢复和旧结果拒绝。
- 59 项生产领料、门槛、分组、工序、装配需求及手工完成回归通过；23 项历史覆盖、约束/并发及任务单保存回归通过。历史证据通过明确历史夹具创建，不保留已废弃的生产手填日期放行测试。
- Django 检查、迁移一致性及源码空白检查通过。
- 前端单元 409/409；原合同覆盖兼容组件相关检查通过；新增 768、1024、1440px 浏览器确认零库存仍可手动勾选需求与工序，且不提交到料日期或合同确认签名。
- 真实隔离接口浏览器扩展套件 7 项通过，涵盖分组一次下发、内部生产、正文下发、附件重试、取消、重复提交与布局/手机入口。1 项在生产下发成功后继续办理委外时等待旧“委外测试部件采购单位”选择器超时，未计为通过，未为此恢复旧选择器。
- 扩展旧 BOM 测试仍按预采购登记立即生成采购单，出现 `0 != 35`；修改前源码独立 PostgreSQL 复测同样失败。未将该旧夹具列为通过，也未恢复废弃的直接制单行为。
- 前端通过 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root <隔离源码根> --out-dir <候选目录>` 构建，未替换正式镜像。

## 交付与预览边界

统一前端预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。继续使用正式登录、岗位、权限及正式 API，不注入测试用户或模拟能力。无登录访问返回 401。

当前正式 API 尚未部署本轮能力，因此统一预览中下发窗口仍遵循旧 API 的材料覆盖/日期契约；新的完整直接下发及自动日期链路在隔离环境验证。本次没有把开发后端接到生产业务库。后续配套发布后才会真实启用自动日期。

开发前源码、工作树差异、隔离候选构建及原始日志在 `backups/apps/procurement-management/direct-issue-development-20261123-011033/`，写入前已确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。生产历史清理保持此前暂停状态。

本次无新的业务权限或数据完整性妥协。剩余工作是正式发布及生产验证；既有扩展测试夹具的维护列入 PM-TEST-003，未隐瞒为全套通过。

桌面隔离组件截图：[768px](evidence/production-direct-issue-20261123/direct-issue-768.png)、[1024px](evidence/production-direct-issue-20261123/direct-issue-1024.png)、[1440px](evidence/production-direct-issue-20261123/direct-issue-1440.png)。最终合并回归共 106 项通过；最后的任务单上下文调整另行通过 10 项分组回归。
