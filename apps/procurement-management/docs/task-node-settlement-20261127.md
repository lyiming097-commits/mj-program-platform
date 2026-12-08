# 流程节点内直接办理采购结算

> **发布状态更新：2026-11-30 10:20:32（北京时间）已配套正式发布**，0120迁移及新后端能力已上线；下文“本次没有发布／后端尚未更新／待发布”指开发阶段。当前以[正式发布记录](deployment-all-pending-20261130-013807.md)为准。

日期：2026-11-27。范围仅采购 App 桌面端，保留其他工作树修改。本次为开发及隔离验证交付，**没有正式发布、生产迁移或生产业务写入**，历史库存清理继续暂停。

统一前端预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。预览服务从当前工作区加载源码，仍使用正式登录、岗位、代理、API 和审计。正式后端尚未提供 `features.taskNodeSettlementDialogs` 时，节点明确提示配套更新并阻止办理，不回退旧版写入；完整写入使用隔离 PostgreSQL 验收。

## 实现与业务边界

- 辅费新增、编辑及详情，采购／辅费发票登记、核验与作废，付款申请、主管审批及财务操作均在当前节点弹出共用表单。“打开管理台账”和结算页面跳转已移除，不修改顶部账套、节点、分页或 URL。
- 抽取 `useSettlementContext` 和 `SettlementDialogHost`，独立结算工作区与节点共用辅费、发票、付款票面／确认页、财务操作、垫付与产品分摊组件。节点只加载办理依赖及正式详情，不初始化结算台账。
- 操作账套来自当前任务；缺失、`all`、任务详情错配或来源跨账套均阻断。付款额度、合单来源及最新版本重新从正式单据读取，不采用节点汇总金额替代额度。
- 登记发票传采购单／辅费来源 ID；核验、编辑和作废已有发票使用发票 ID。辅费详情衔接登记发票时同步带入辅费用途和类别。
- 辅费候选默认只显示当前任务的正式业务产品，可取消限定补充同账套来源；选择由用户完成，不自动分摊。无来源时可依原规则保存待关联，页面提示补齐关联后才计入任务。
- 保存成功刷新任务详情、节点统计及相关记录；保存失败保留输入。保存后刷新失败单独提示，重试仅重新读取。附件失败保留已保存 ID 和上传进度，不重复登记。
- 未保存、提交中及浮层状态传递至任务详情和工作区，接入现有导航及身份切换保护；异步读取按身份／任务隔离。关闭后恢复触发按钮焦点，避免异步准备期间禁用按钮导致焦点丢失。
- 归档与补充归档附件继续使用独立弹窗及原 `archiveTask`／附件接口；附件查看、下载及付款票面打印沿用现有能力。未恢复采购单打印或 PDF 入口。

## 接口与兼容

`GET /settlement/expense-business-products` 新增可选 `taskId`：校验 UUID，并按正式采购来源分配的任务及任务产品共同过滤。省略保持现有行为；继续执行账套及权限过滤、稳定分页、本地批量读取。新增 `features.taskNodeSettlementDialogs=true` 用于识别配套后端。本次无模型修改或新增数据库迁移，其余结算写接口沿用现有权限、版本、幂等及事务保护。

删除无调用的旧节点组件 `TaskFlowSettlementForm.vue`、`TaskFlowSettlementHistory.vue` 和 `TaskFlowFinanceDetail.vue`，重写旧节点办理专用逻辑。`TaskFlowExpenseEditor`、`TaskFlowInvoiceEditor`、`TaskFlowPaymentApplication`、`TaskFlowSettlementTerms`、`TaskFlowPaymentExpenses` 及 `domain/task-flow-settlement.js` 仍被兼容结算工作区调用，因此保留；不删除其真实业务、兼容接口或历史审计。

## 验证与证据

最终结果及命令日志放在 [evidence/task-node-settlement-20261127](evidence/task-node-settlement-20261127/)。所有写入均为隔离数据。

| 项目 | 结果与边界 |
| --- | --- |
| PostgreSQL 辅费工作区、付款表单、结算 V3 | 78 项通过；包含任务候选、跨账套、正式来源、金额与权限回归 |
| 扩展流程结算／任务对齐 | 27 项中26通过；1项装配旧夹具缺 `routeSignature`，撤销本次后端修改的隔离副本同样失败 |
| 前端单元 | 449 项通过，含公共表格、金额、禁用提示及兼容工作区 |
| 节点浏览器专项 | 20 项主专项通过；含三宽辅费、两账套、发票 ID、正式额度、主管／财务、归档、版本冲突、附件续传、刷新失败、代理切换、焦点与跨账套阻断；另1项归档附件失败续传专项通过（不重复创建归档记录） |
| 真实业务 API 浏览器 | 总账套在节点登记后仍停留当前任务，同一业务记录可由结算台账回读，金额 `12.345678`，显式选中正式产品且未生成成本分摊 |
| 独立结算工作区回归 | 最终构建的 6 项真实 API 浏览器回归全部通过：节点登记、辅费付款经主管／财务办理、权限、附件续传、XML 识别与刷新隔离 |
| Django 与迁移一致性 | `check` 无问题；`makemigrations --check --dry-run` 无变化 |
| 显式配置统一构建 | 指定 `server.env.docker`，隔离源码构建通过；现有大分块提示保留 |

三宽节点辅费截图：[768px](evidence/task-node-settlement-20261127/node-expense-768.png)、[1024px](evidence/task-node-settlement-20261127/node-expense-1024.png)、[1440px](evidence/task-node-settlement-20261127/node-expense-1440.png)。真实 API 保存后截图：[节点结果](evidence/task-node-settlement-20261127/node-saved-real-api-1440.png)。

```bash
DB_ENGINE=postgresql DB_HOST=127.0.0.1 DB_PORT=55467 DB_NAME=settlement_v3_browser DB_USER=postgres \
  .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_expense_workspace \
  procurement_management_api.business_tests.test_payment_form \
  procurement_management_api.business_tests.test_settlement_v3 --keepdb --noinput

CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_VITE_CACHE_DIR=/tmp/procurement-node-vite \
  node --test --test-concurrency=1 apps/procurement-management/frontend/tests/task-node-settlement.browser.test.mjs

python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker --source-root .runtime/task-node-settlement-20261127/source
```

浏览器 API 夹具只允许 loopback、指定隔离数据库及显式测试开关。用例中的模拟 API 仅用于故障、身份和交互场景，不将其等同真实权限服务；真实业务 API 与 PostgreSQL 测试独立验证业务边界。

## 后续与风险

待用户预览确认后，按既有流程发布兼容后端及配套 worker，再切换前端；不在本次开发中自动部署。正式授权用户及代理会话的只读验收仍待实际账号补充，不冒充生产验收。

无新增核心实现技术债务或临时权限／资金／事务妥协。旧装配夹具失败补充到既有 `PM-TEST-003`（P2）；既有构建大分块提醒保持。上线优先核对后端能力标识、当前节点原地办理和读取刷新，再核对主管与财务可用动作。保留此前辅费工作区未发布迁移及其他工作树修改，发布时统一盘点。
