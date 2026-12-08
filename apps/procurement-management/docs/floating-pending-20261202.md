# 全局可拖动待办通知：实现与验证

正式状态更新：2026-12-02 10:51:14（北京时间）已随 `all-pending-20261202-022611` 配套发布采购前后端及worker，后端能力已上线；统一预览继续连接正式API。见[正式发布记录](deployment-procurement-commerce-all-pending-20261202-022611.md)。以下开发阶段记录保留原验证上下文，旧“未发布／待配套”描述由本条替代。

日期：2026-12-02。状态：开发及隔离验证完成，统一前端预览已更新，未切换生产。

## 实现范围

- App 根外壳只有一个悬浮入口，原采购任务管理页头铃铛及专用历史消息／已读计数逻辑已移除。原接单、采购审批入口及历史审计保留。
- 按当前有效身份汇总全部授权且启用账套，独立于顶部查看范围。接单审批为共享待办，合同按指定审批人，付款主管审批排除自审，财务付款／发票按独立财务岗位，催办按本人收到且尚未办结的记录。
- 每张正式单据计一次；合同多物料、合单多来源不会重复计数。催办独立计数；查看、关闭不扣数，受理及部分付款继续保留，正式业务状态变化后重新读取。
- 按钮 48px，初始距右、下各 24px；支持拖动、方向键移动、Shift 加速及 Home／弹窗按钮恢复默认位置。按有效账号和代理身份在浏览器保存位置，刷新恢复、缩放校正，拖动结束不触发打开。
- 红色角标超过 99 显示 `99+`，可访问名称保留完整数量；零数只隐藏角标。无闪动、呼吸动画，刷新保留已有数字和列表，失败保留原结果并提供重试。
- 待办居中弹窗含全部／审批／财务／催办、搜索、刷新及服务端 20／50／100 分页。分类、搜索只影响列表，角标及分类数量始终为全局统计。
- 复用 `ProcurementFormHost` 的接单、合同审批和催办表单，以及 `SettlementDialogHost` 的付款、发票、主管及财务办理；先读正式详情、实际账套和最新版本。关闭办理返回待办列表，底层页面、URL、分页、顶部账套及原输入保留。
- 底层工作区和待办办理分别维护未保存／提交状态，共用导航、身份、账套及关闭保护。生产排程嵌入页沿用公开暂停／恢复协议。

## 后端及刷新

新增只读 `GET /api/procurement-management/pending-items/summary`、`GET /api/procurement-management/pending-items`，能力标识 `features.floatingPendingInbox`。返回稳定待办 ID、类型、正式记录 ID、账套、状态、时间、版本和办理目标。无新增业务表、迁移、已读状态或完成接口；写入仍走原权限、版本、幂等、事务和审计接口。

查询复用现有授权范围，在 PostgreSQL 只读一致事务内完成全局计数及分页投影。合同只投影办理所需的第一条明细 ID；不读取整单详情、完整 BOM、仓储全量或历史大 JSON，不逐条加载业务详情。失败发票只有当前票面版本重新提交核验后才重入待办。

根外壳只有一个调度器：登录完成即读、可见时每 30 秒、恢复焦点／可见、打开弹窗及业务写入成功后刷新。旧身份／权限响应隔离，刷新失败只重读，不重复提交已成功的业务。

## 验证结果

| 检查 | 结果与证据 |
| --- | --- |
| PostgreSQL 专项及相关回归 | 100/100，通过待办、原合同审批、催办、结算及催办并发测试；[日志](evidence/floating-pending-20261202/postgresql.log) |
| 待办后端专项 | 10 项，含多账套、多物料整单计数、指定审批人、独立财务、无岗位／代理、发票重提、查询数量不随记录数增长及并发一致读取 |
| 前端单元 | 453/453；[日志](evidence/floating-pending-20261202/frontend-unit.log) |
| 新入口浏览器 | 7 项通过，覆盖 768／1024／1440px、拖动／键盘／位置恢复、计数／零值、保留旧结果、失败／迟到身份响应、旧后端及九个实际根路由；[日志](evidence/floating-pending-20261202/browser.log) |
| 分页及窗口缩放补验 | 1 项通过，验证服务端翻页、每页 50、全局角标不变和窗口缩小后位置校正；[日志](evidence/floating-pending-20261202/browser-pagination.log) |
| 真实 PostgreSQL HTTP 浏览器 | 1 项通过，接单／合同审批、催办办结及付款主管审批在设置页原位办理；审批意见关闭确认后继续编辑保留；主管审批转入财务后总数不变；发票详情提供核验入口；[日志](evidence/floating-pending-20261202/browser-postgresql-http.log) |
| 既有结算浏览器回归 | 28/28，节点共用表单及付款审批计数入口；[日志](evidence/floating-pending-20261202/browser-regression.log) |
| Django／迁移 | `check` 无问题，`makemigrations --check --dry-run` 无变化；使用隔离 PostgreSQL 执行，不连接生产业务库 |
| 统一构建 | 显式 `server.env.docker`，隔离源码根构建通过；[日志](evidence/floating-pending-20261202/frontend-build.log) |
| 统一预览 | 代理健康 200、采购预览已加载新根组件；未登录正式入口返回 401，保留登录及预览授权 |

浏览器九个根路由为采购任务、库存、到货跟进、委外跟进、结算、供应商往来、任务系统、设置、车间排单。嵌入排程使用公开协议隔离夹具，未对正式排程进行写入。业务接口测试均在本次专用 PostgreSQL／HTTP 数据中执行，无正式测试单据。

界面截图：[768px](evidence/floating-pending-20261202/pending-768.png)、[1024px](evidence/floating-pending-20261202/pending-1024.png)、[1440px](evidence/floating-pending-20261202/pending-1440.png)。源码摘要见 [SHA-256 清单](evidence/floating-pending-20261202/source-sha256.json)。

构建冻结本轮源码后，其他会话继续修改库存相关组件；本轮新增组件及根外壳仍与已验证构建一致。构建结果针对所记录的隔离源码，不将随后其他任务的修改记为本轮已验收。统一预览按现行机制读取工作树。

本轮顺带维护两个过时测试夹具：固定未来交期改为相对未来日期，未授权附件的断言按既有防枚举行为由 403 改为 404；未修改相应业务校验或权限。

## 复验命令

```bash
# 专用隔离 PostgreSQL；不得替换为正式业务库
python manage.py test \
  procurement_management_api.business_tests.test_pending_items \
  procurement_management_api.business_tests.test_purchase_approval_inbox \
  procurement_management_api.business_tests.test_reminders \
  procurement_management_api.business_tests.test_settlement_v3 \
  procurement_management_api.business_tests.test_reminder_concurrency --keepdb --noinput

# frontend 目录，浏览器路径按本机安装设置
npm test
node --test tests/floating-pending.browser.test.mjs
PROCUREMENT_PENDING_API=http://127.0.0.1:18592 node --test tests/pending-items.integration.test.mjs

# 仓库根目录；隔离源码不含生产环境文件或 Secret
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root .codex-artifacts/procurement-floating-pending-20261202/source
```

HTTP 夹具 `frontend/tests/pending-items-server.py` 限定专用容器、数据库名及显式测试开关，不进入应用正式路由。生产后端能力尚未上线时，完整办理以隔离验证为准。

## 预览、待办及交付边界

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。沿用正式登录、预览授权、业务权限和 API；不提供模拟保存，也不放宽权限。当前正式后端未发布新能力，入口会明确提示“配套后端更新”，不以旧历史消息充当待办。配套发布后使用同一入口验收正式查询及表单。

本轮不切换生产、不修改权限配置、不清理历史库存。后续 P1：用户预览确认、配套后端／前端及现有 worker 发布，使用真实授权岗位和代理会话进行只读核验；共享待办由其他人员办理后在下一次焦点／可见轮询中更新。

无新增业务技术债务、临时权限豁免或数据完整性妥协。构建仍有既有大分块提示，沿用原 P2 优化记录；真实生产授权会话验收属于现有 P1 交付边界，不将隔离测试声明为正式验收。其他工作树修改保留。
