# 删除旧系列采购负责人规则

发布状态更新：已随 `all-pending-20261118-151602` 正式发布并完成上线核验，迁移截至 0089。下文“尚未发布／待确认”为实施时点记录；以[最新正式发布记录](deployment-all-pending-20261118-151602.md)为准。

2026-11-18 按用户要求，在移除“历史系列配置”页面后继续删除原有规则。

## 最终行为

- 设置只接受 `productRules.categoryPurchasers[{categoryId,level,userId}]`，负责人按三级、二级、一级分类查找。无配置仍阻止产品流程的新接单审批；辅料直接采购保持原来的逐行指定方式。
- 删除旧 `seriesPurchasers` 默认值、元数据、前端校验、列表计算、组件参数、保存及后端解析和校验。原 URL 的 `tab=seriesPurchasers` 仅作为已有设置链接的兼容标识，不代表旧规则仍存在。
- 两端均不再显示历史系列配置；历史分类配置仍保留，失效人员及停用分类的处理沿用分类规则。
- 接口增加 `catalog.assignmentPurchaserPolicy: "category_only"`。统一预览连接尚未发布新策略的后端时，显示“后端待发布”，禁止编辑负责人。权限、版本冲突和草稿保留机制不变。
- `SeriesInput` 不再接受旧默认负责人字段，系列目录不再返回该值。模型列暂保留给开发样例的人员提示，迁移清空已有值，正式业务不读取它作为负责人；开发生成器改写分类规则，模拟分类生成限于 DEBUG 开发环境。

## 数据清理及发布边界

新增迁移 `0086_remove_series_purchaser_rules`，依赖 `0085`：

1. 清空系列的旧默认负责人值。
2. 锁定公共设置，删除 `seriesPurchasers` 键，保留分类规则及所有其他设置。
3. 提升设置版本并记录清理数量审计，旧页面提交遇到版本冲突；包含旧规则键的新提交也会被拒绝。
4. 不修改任务、已审批分工、审批来源签名及历史审计快照。重复清理无额外修改；失败随事务回滚。回退迁移不复活已删除的规则，恢复配置须使用发布前备份。

本轮仅只读核查生产设置：旧系列规则 **23 条**、分类规则 **0 条**、非空系列默认值 **0 条**。未将旧规则自动转为分类规则。正式清理后须按分类重新设置负责人；缺少负责人时阻止新审批属于预期行为。

本轮未正式部署、未清理生产设置。仅更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。发布时按既有流程在新盘备份后执行迁移、配套发布采购前后端及 worker，并核对清理数量、分类规则、旧页面冲突和历史任务可接收。

## 验证

- 前端单元 383 项通过；调整通用表单夹具后另行定向复测通过。
- 定向浏览器 7 项通过：1440×900、1024×768、390×844，覆盖旧规则不显示或提交、分类展开折叠、键盘操作、冲突重试、草稿保留、保存中禁用，以及缺少分类资料或新策略标识的旧后端提示。
- 真实隔离 API 浏览器链路 1 项通过：保存分类负责人、销售选品建单、审批带出负责人、清空阻止新审批、旧审批分工和后续接收保留。使用一次性 SQLite 和隔离 Auth 夹具，不写入生产。
- Django `check` 无问题，`makemigrations --check --dry-run` 无遗漏。
- 使用显式 `server.env.docker`、隔离源码及统一发布构建工具构建通过；候选为 `backups/build-candidates/procurement-remove-series-rules-20261118T051516Z/`，未替换生产产物。写入前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留已有大分块提示。
- 统一预览健康，已实际读取到新策略判断及待发布提示。
- 隔离 PostgreSQL 最终定向回归 **111 项通过、0 跳过**，覆盖公共设置、规则解析、清理迁移幂等与事务回滚、版本冲突、分类改名移动、开发分类规则生成、产品同步、销售产品、接单审批、流程分组、接收确认及负责人调整。[最终日志](evidence/assignment-series-rules-removal/backend-final.log)。

日志：[前端单元](evidence/assignment-series-rules-removal/frontend-unit.log)、[通用表单复测](evidence/assignment-series-rules-removal/validation-unit.log)、[浏览器](evidence/assignment-series-rules-removal/browser.log)、[真实 API 浏览器](evidence/assignment-series-rules-removal/real-api-browser.log)、[Django 检查](evidence/assignment-series-rules-removal/django-check.log)、[迁移一致性](evidence/assignment-series-rules-removal/migrations.log)、[初轮扩展验证及已修复夹具错误](evidence/assignment-series-rules-removal/backend-expanded-initial.log)。

后端复现：在一次性 PostgreSQL 配置下，运行 `manage.py test --settings=mj_backend.test_settings --noinput`，测试模块为 `procurement_management_api.business_tests` 下的 `test_settings`、`test_remove_series_rules`、`test_settings_rules`、`test_development_category_rules`、`test_intake_alignment`、`test_sales_products`、`test_product_sync`、`test_workflow_groups`、`test_receipt_confirmation`、`test_receipt_own_products`、`test_receipt_purchaser_override` 和 `test_product_receipts`。不得将测试设置指向业务数据库。

截图：[桌面移除旧配置](evidence/settings-ui-level3/assignment-tree-history-removed-1440.png)、[1024px](evidence/settings-ui-level3/assignment-tree-history-removed-1024.png)、[后端新策略待发布](evidence/settings-ui-level3/assignment-rule-backend-pending-1440.png)、[真实 API 设置后](evidence/assignment-categories-level3/saved-1440.png)、[真实 API 清空后](evidence/assignment-categories-level3/cleared-1440.png)。

## 尚未完成及既有问题

待办 P1：用户确认后的统一正式发布、执行生产迁移及上线验证。本轮无新增权限或数据完整性妥协。

扩展开发样例套件仍遇到已有 PM-DEV-001 / PM-DEV-002：重置工具拒绝未声明的新模型；旧闭环样例在新版预采购保护处返回 `PRE_PURCHASE_REQUIRED`。这些不属于正式设置／审批调用链，未修改其保护或伪造仓储事实。已将本轮发现补充到 `TECHNICAL_DEBT.md`，保留失败日志，不宣布完整后端套件全绿。
