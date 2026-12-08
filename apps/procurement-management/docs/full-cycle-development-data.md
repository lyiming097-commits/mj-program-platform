# 采购完整流程联调数据

## 数据范围

显式命令 `seed_procurement_full_cycle` 准备独立账套 **采购闭环联调（模拟）**，编码 `DEV-PROC-CYCLE`，数据集标识 `procurement-full-cycle-v1`。不会重写已有原型任务或自动在服务启动时导入。

产品和 BOM 通过产品档案正式只读 API 获取，物料通过现有同步服务进入采购库；不修改产品档案。默认产品为 `9.1.12.0258`（多功能电子讲台，`ELCP-P`，单位台）。准备时必须确认来源 API 可用、BOM 新鲜、物料完整且 Auth 人员有效，任何阻断都会使本次准备回滚。

当前来源 BOM 有 68 个节点、43 个末级物料（40 个外购、3 个自制），四张来源单各需产品 10 台。自制卡扣按真实 BOM 用量生产，不用虚构物料替代。

| 来源单 | 初始状态 | 用途 |
| --- | --- | --- |
| `DEV-SALES-INTAKE` | 待接单审批 | 从审批、接收开始手动联调 |
| `DEV-SALES-BOM` | 已审批接收、待拆料 | 检查真实 BOM 预览、物料匹配和分流 |
| `DEV-SALES-EXECUTION` | 已拆料、采购已下单、一个明细部分到货、自制已排产 | 采购跟进、生产执行和装配联调 |
| `DEV-SALES-CLOSEOUT` | 生产、装配、检验、入出库和结算完成，待归档 | 查看全流程关联事实，手动完成归档 |

来源单标题带 `【开发模拟】`，产品、物料编码和 BOM 来自权威档案。来源快照带独立数据集标识。采购系列、供应商、采购侧银行账户说明和凭证号均明确标记为模拟。

审批、接收、BOM 分流、采购合同生成/提交/审核/下单、排产/锁定/报工/交接、装配下发/交付/工资/检验、辅费、发票分摊/核验、付款申请/受理/实际付款均调用现有采购业务服务。完结案例提供一份带 `SIMULATED INVOICE - DEVELOPMENT ONLY` 水印的 PDF 原件，可实际预览下载；这不是税务发票。

## 仓储边界

本数据集的库存及仓储回执是**采购开发库中的模拟快照**，`source_app=procurement-full-cycle-v1`，不冒充 `warehouse-management`，不向真实仓储发布模拟采购单，不修改仓储实账。模拟初始库存为零；完成案例补齐物料到货、成品入库和出库事实。

这可支持采购 App 内部的完整流程和只读仓储节点联调。真实采购下推、仓储收货/检验/过账及正式回传，需要另外配置真实仓储账套绑定后验收。前两个手动案例走到仓储节点时，仍需要实际仓储回传或显式准备新的开发模拟回执；不会自动将用户新建的采购标记为到货。

## 人员与配置

所有人员必须已存在于 Auth；不创建虚拟员工。默认人员可通过命令参数替换：

| 岗位 | 默认 Auth userId | 参数 |
| --- | --- | --- |
| 采购 | `local_test` | `--purchaser-user-id` |
| 管理/合同审批 | `demo-user-chief` | `--manager-user-id` |
| 跟单 | `demo-user-zhou` | `--handler-user-id` |
| 财务 | `demo-user-li` | `--finance-user-id` |
| 生产 | `demo-user-liusiyuan` | `--production-user-id` |

命令只在采购 App 中补充所需的员工岗位规则，不修改 Auth、平台白名单或应用管理员。采购人与合同审批人可使用同一有效员工，分别配置所需岗位。

账套使用 Auth 公司主体 `1`，可用 `--subject-id` 指定现有主体。新增独立联调产品系列和公共采购分工映射，保留其他公共设置，并记录审计。只初始化新账套的车间资源及产能。付款使用明确的合同到期结算政策，不伪造仓储的合格金额。

## 操作命令

仅 `DEBUG=True` 可用。在采购后端目录、已加载服务环境的情况下运行：

```bash
# 完整执行所有业务步骤后回滚；数据库和本次附件不留存
python manage.py seed_procurement_full_cycle

# 正式写入开发库
python manage.py seed_procurement_full_cycle --apply

# 读取实际档案，验证待拆料案例与全流程完结条件
python manage.py seed_procurement_full_cycle --stage verify

# 查看将清理的记录范围
python manage.py seed_procurement_full_cycle --stage cleanup

# 显式清理本数据集；保留其他账套和权威物料同步缓存
python manage.py seed_procurement_full_cycle --stage cleanup --apply
```

当前开发容器通过入口脚本加载 Secret 文件；示例：

```bash
docker exec -e WAIT_FOR_DB=0 -e RUN_MIGRATIONS=0 \
  mj_procurement_management_backend /entrypoint.sh \
  python manage.py seed_procurement_full_cycle --apply
```

真实 BOM 需要生成多张合同及关联结算记录，准备可能耗时数分钟，进度输出至 stderr，最终 JSON 输出至 stdout。返回值包含实际账套、任务 ID、可直达的 `ledgerId/view/task` 链接和记录计数。

存在同数据集时重复执行仅报告现状，不覆盖人工调试进度；参数与已有数据集不同则拒绝。重置必须显式清理后再准备。清理时若其他业务记录已引用联调系列、供应商等资料，会拒绝，避免误删。PostgreSQL 清理仅在 DEBUG 命令中、同一事务内暂时关闭三张不可变历史表的保护触发器，按已校验归属的 ID 删除，检查外键后恢复触发器。

## 验证与旧开发库修复

完结案例逐项校验归档条件，要求除归档外的十个节点全部完成，并实际调用归档命令成功后回滚该子事务，保留页面“归档完成”按钮供调试。

自动化测试覆盖完整业务链、预览无残留、重复导入保留人工修改、参数冲突、失败时数据/文件回滚、清理范围、非联调引用阻断、生产环境禁用与人员缺失。测试运行在隔离数据库和临时附件目录中，不向开发库注入验收样本。

旧开发库曾出现 `warehouse_feedbacks.order_line_id` 仍为非空，而当前模型早已允许生产、任务和产品级回执的情况。增量迁移 `0031_repair_feedback_order_line_nullability` 将其恢复为模型定义的可空字段，保留数量约束与 `warehouse_target_valid` 目标约束，不修改任何业务记录。新库也可幂等执行。

```bash
python manage.py check
python manage.py test procurement_management_api.business_tests.test_full_cycle_data --noinput
node tests/live-full-cycle-data.mjs
```

最后一项在 `frontend/` 运行，通过 `18081` 的真实开发登录/API 读取本数据集，检查四类任务、结算原件、节点完成情况、刷新与布局，不执行业务提交或自动归档。

## 2026-11-04 开发库验证结果

已实际执行 `--apply` 并保留数据供调试：4 张销售来源/采购任务、80 张采购合同、7 张车间任务、4 次报工、1 笔辅费、1 张已核验发票及原件、41 笔付款申请与付款。再次执行返回 `replayed=true`，任务 ID 和记录数量保持不变。

`--stage verify` 确认待拆料案例的 68 行真实 BOM 可以确认；完结案例的 7 项归档检查全部通过，除归档外十个节点均为 100%，实际归档服务调用成功并回滚该子事务。清理预览识别出 2357 条本数据集记录；未执行开发库清理，数据仍在。删除和失败回滚在隔离 PostgreSQL 中验证，临时数据库和附件已清理。

后端 `check`、`makemigrations --check --dry-run` 通过；新联调数据及 BOM、车间、装配、结算、任务执行相关 **65 项测试通过**。`0031` 已在采购开发库应用。

真实浏览器在 `18081` 通过开发登录，检查四张任务详情、十个完成节点、已核验发票 PDF 下载、归档按钮可用、刷新，以及 1440×900 和 1024×768 无页面横向溢出；无浏览器异常或采购 API 错误。截图位于 `/tmp/procurement-full-cycle-1440.png` 和 `/tmp/procurement-full-cycle-1024.png`。

**现有列表显示限制：** 未带原型快照的新任务在主列表使用简化阶段投影，已接收任务仍可能标为“备料中”，不会随真实后续节点同步变为“待归档”。节点详情中的进度、结算记录、归档检查与操作读取真实事实；本轮数据以详情验证。该限制属于列表阶段投影，增加模拟字段或伪造原型快照不能修复它。
