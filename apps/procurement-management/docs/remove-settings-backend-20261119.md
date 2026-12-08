# 三类采购设置的后端清理

2026-11-19。根据后续要求，同步移除“单据与模板”“采购结算”“到货与验收”的后端配置能力。已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，**尚未正式部署或执行生产迁移**。本记录取代首次入口移除时保留后端和手机维护能力的决定。

## 实现范围

- 公共设置的默认值、元数据、读写和校验不再包含 `orders`、`finance`、`warehouse` 及 `purchaseExpenseCategories/paymentMethods/paymentTerms/invoiceTypes` 四项财务字典。没有三类设置的独立路由；公共设置 API 继续服务其余有效设置。
- 旧存储内容读取时投影为当前配置，不能重新生效。旧客户端回写已移除字段返回 `400 SETTINGS_SECTION_REMOVED`；不静默保存。当前客户端编辑和保存只携带现行字段，打开页面不产生脏草稿。
- 清除前端剩余手机入口、模板导入/编辑/导出方法、专用校验及模板样式，以及手机费用分摊中已失效的设置开关、禁用分支和提示；手机其余设置保留原布局。旧链接沿用无效分类回退，桌面回到需求类型，手机回到全部设置。
- 保留两套固定标准模板及固定财务业务选项，放入业务定义，停止从公共设置读取；费用继续允许分批分摊、发票允许部分匹配，核验供应商始终必需。余额、用途、权限、附件及事务校验继续执行。
- 新采购和需求使用固定模板；历史自定义模板、单据快照和审批内容仍按原快照编辑和查看。采购单、实际结算、到货和验收业务及其历史数据均保留。
- 开发场景和业务测试改为读取固定业务选项，不再读取已删除的设置字段。旧 `modules/migrated` 仅由原始模块回归夹具引用，生产 Vue 页面不加载；本次未改动该参考实现。

## 数据迁移与兼容

新增 `0095_remove_retired_settings_sections`，顺接当前工作树的 `0094_inactive_external_resource_zero_capacity`。仅清理当前公共设置 JSON，不新增或删除业务表。

迁移锁定配置，删除退役字段，递增设置版本，并在同一事务写入 `settings_sections_removed` 审计，完整保存被移除的原始配置。重复执行不重复变更；审计失败时设置及版本一并回滚。旧草稿在迁移后提交会收到版本冲突。迁移反向为 noop，正式回退使用发布前数据库及源码备份。

只读核对生产采购配置：两套标准模板，结算开关为当前固定口径，仓库显示标签为空；四项财务字典分别为 8、5、5、4 项，均与标准定义一致，见[字典核对](evidence/remove-settings-backend-20261119/production-readonly-options.log)。未修改生产配置或业务数据。

预览继续连接旧生产 API，设置页明确提示“后端待发布：已移除设置的服务端清理尚未上线。”；其余有效设置仍可保存，退役字段不回写。服务端清理需随正式发布生效。

## 验证结果

| 检查 | 结果与证据 |
| --- | --- |
| 隔离 PostgreSQL 设置、业务规则、并发及迁移 | 36/36 通过，涵盖审计、事务回滚、版本冲突、历史模板和快照、旧配置忽略、费用分批及发票部分匹配；[日志](evidence/remove-settings-backend-20261119/backend.log) |
| 扩展采购、合并、需求、结算、原始发票、任务流程 | 85 项中 81 通过，4 项旧委外夹具在创建阶段被原有 `PRE_OUTSOURCE_REQUIRED` 拒绝；未计为通过、未放宽校验；[日志](evidence/remove-settings-backend-20261119/regression.log) |
| Django 检查与迁移一致性 | `check` 无问题，`makemigrations --check --dry-run` 无变更；在隔离测试数据库核对，实际 PostgreSQL 迁移由上述测试运行；[检查](evidence/remove-settings-backend-20261119/check.log)、[迁移](evidence/remove-settings-backend-20261119/migrations.log) |
| 定向前端单元 | 47/47 通过，覆盖设置导航、草稿、固定业务定义及表单校验；[日志](evidence/remove-settings-backend-20261119/unit-focused.log) |
| 前端全部单元 | 390 项中 389 通过；当前其他开发中的 `ProductionReleaseFields.vue` 有 5 处禁用控件缺少提示，导致 1 项全局扫描失败，未修改该组件或放宽扫描；[日志](evidence/remove-settings-backend-20261119/unit-final.log) |
| 设置页浏览器 | 8 项通过，覆盖 1440×900、1024×768、390×844、旧链接/刷新/前进后退、剩余分类、键盘、保存冲突和草稿；[日志](evidence/remove-settings-backend-20261119/browser.log) |
| 旧后端浏览器 | 1 项通过：提示待发布、无初始脏状态、有效设置保存不回写退役字段；[日志](evidence/remove-settings-backend-20261119/browser-old-backend.log) |
| 真实隔离 API 与页面 | 3 项通过：公共配置跨账套、真实保存和版本冲突、旧字段拒绝且不改变版本；使用临时 SQLite 和测试 Auth，非生产；[日志](evidence/remove-settings-backend-20261119/integration.log) |
| 生产配置隔离构建 | 显式使用 `server.env.docker` 构建通过，保留已有大分块提示；[日志](evidence/remove-settings-backend-20261119/build.log) |

4 项旧委外失败在调用本次模板逻辑前即被拒绝；修改前源码已有同一规则，本次 `draft_services.py` 仅调整模板函数导入路径。后续应按现有登记制单流程维护夹具，不能恢复绕过入口。上述 1 项前端扫描失败属于并行工作树中的其他模块，正式发布前须统一解决，未宣称全量回归通过。

截图已人工核对：[1440 桌面](evidence/remove-settings-backend-20261119/public-desktop.png)、[1024 桌面](evidence/remove-settings-backend-20261119/public-compact-desktop.png)、[390 手机](evidence/remove-settings-backend-20261119/mobile.png)、[旧后端提示](evidence/remove-settings-backend-20261119/old-backend-pending-1440.png)。导航和正文无横向溢出。统一预览端口 22007 的设置组件返回 HTTP 200。

## 交付与剩余事项

修改前源码、隔离源码和构建产物位于 `backups/apps/procurement-management/remove-settings-backend-20261119-031534/`。写入前核实 `backups/` 底层为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。没有复制生产环境或 Secret 至前端。

本轮设置相关源码与构建快照一致；构建后其他开发继续修改 `ProductionReleaseFields.vue`，此冻结包仅用于本轮构建验证，不直接作为整应用正式发布候选。无关工作树修改均保留。

功能实现及本轮验证已完成，无新增实现技术债务或临时权限、数据完整性妥协。P1 剩余为用户确认后的统一正式发布、0095 数据清理、健康检查和上线核验；发布前重新冻结全部待发布改动并按规定完成新盘数据库、镜像及源码备份。既有测试维护项按 P2 跟进，不作为本次验收通过项。
