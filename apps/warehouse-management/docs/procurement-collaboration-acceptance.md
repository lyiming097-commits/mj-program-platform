# 采购与仓储协同验收

日期：2026-10-28。本轮代码范围为 `apps/procurement-management/` 与 `apps/warehouse-management/`，未修改 Auth、门户、共享组件、根 Compose 或 Gateway；未提交或生产部署。运行命令见[采购协同运行说明](procurement-collaboration.md)，报文见[采购端接口契约](../../procurement-management/docs/warehouse-collaboration-api.md)。

## 已实现的业务链路

| 入口或事实 | 启用条件 | 实际行为与验证 |
| --- | --- | --- |
| 普通采购单笔／批量下推 | 真实指定审批通过、有效合同已确认下单、具体账套及采购写权限 | 仅发布选中 UUID 明细；保存合同、版本、操作者及幂等结果；跨账套、重复行、未审批拒绝，整批失败回滚 |
| 委外来源 | 真实审批及确认下单 | 自动发布真实合同与明细；仓储登记后待上架，不伪造质检事实 |
| 公司绑定 | 仓储管理员、具体公司 | 明确绑定采购账套与同公司在用仓库；一对一、版本冲突、禁用和汇总只读由服务端校验 |
| 物料关联 | 采购 Item UUID、同公司编码与单位一致 | 复用无冲突物料或安全建档；不按名称匹配，不覆盖用户设置，变码及变单位阻断 |
| 登记、质检、上架与实际入库 | 有效来源及允许仓库，原有数量与流程规则通过 | 网络资格核对在业务事务外；事务内再次校验本地来源；实际入库沿用仓储唯一记账链路 |
| 仓储累计回执 | 原业务事件成功提交 | 同事务写入持久队列，异步发送；登记、实收、已检、合格、不合格、实际入库及两类实际退回分别累计，使用六位小数字符串 |
| 采购退货协同 | 仓储关联原收货单并下推采购 | 按退货行唯一创建采购跟进，草稿不提前创建；两类退货分别核验额度；采购物流与供应商处理使用原真实 API，不改写仓储数量和库存 |
| 同步失败及重试 | 网络或资料异常 | 记录错误并保留数据；后台退避，逐单阻断；管理员可重试；旧版本忽略、同版本异内容冲突 |
| 同步配置变更时的旧请求 | 请求发出后绑定版本变化或停用 | 旧租约被撤销，旧响应不得导入来源或推进新游标；公司及绑定按固定顺序加锁 |

来源合同履约版本与发布版本独立。跟进备注、其他行下推和回执更新不使已登记收货无故过期。分页空结果、缺页及超时不被用作关闭或删除依据。实际退回不代表供应商收货、处理完结或财务退款。

## 本地环境与数据

- 迁移前已备份：仓储 `.runtime/backups/before-procurement-link-20261028.dump`，采购 `.runtime/backups/before-warehouse-link-20261028.dump`。备份属于本地运行资料，不纳入源码交付。
- 已应用本轮协同所需增量迁移：采购 `0016–0018`；仓储 `warehouse_procurement.0001–0002` 及主数据、库存、来源、业务单据的相关长度迁移。未清库、重置迁移或重新记账。
- 当前工作树另含独立提醒模块 `0019_reminder_tasks`，本轮未向开发业务库应用该迁移；其模型已纳入物理 DBML 导出，隔离测试库按当前完整迁移链初始化。
- 已显式初始化六组核对绑定。迈杰启用，允许已有 `WH-01..WH-06`；宝诺、智学、优学、德昌、德丰缺少有效仓库，保持停用，未借用其他公司的仓库。
- 专用 `mj_warehouse_management_procurement_worker` 已在本地启动并健康运行，装载了本轮并发保护修正。首次／每日全量、60 秒增量、5 分钟回看、5 秒队列轮询由持久游标、租约及重试时间驱动。
- 使用真实 Auth 服务身份从仓储后台读取采购成功：账套 6 个，符合发布条件的来源 0 个。公开 Gateway 不暴露内部来源接口，员工会话不能替代服务凭据。

## 已完成的检查

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 仓储前端单元测试 | 271 通过 | `/tmp/warehouse-procurement-frontend-final5.log` |
| 采购前端单元测试 | 147 通过 | `/tmp/procurement-warehouse-frontend-final3.log` |
| 两端生产构建 | 通过，保留既有大包体积提示 | `/tmp/warehouse-procurement-build-final5.log`、`/tmp/procurement-warehouse-build-final3.log` |
| 仓储独立 PostgreSQL 全量测试 | 388 通过，无跳过 | `/tmp/warehouse-procurement-backend-final2.log` |
| 采购独立 PostgreSQL 全量测试 | 214 通过，无跳过；包含当前工作树独立提醒模块 | `/tmp/procurement-warehouse-backend-final3.log` |
| 本轮协同及并发后端定向测试 | 仓储 26 通过；采购协同 10 通过 | `/tmp/warehouse-procurement-fence.log`、`/tmp/procurement-collaboration-diagnose.log` |
| 两端模型与迁移定义一致性 | `makemigrations --check --dry-run` 均通过 | `/tmp/warehouse-procurement-migrations-final4.log`、`/tmp/procurement-warehouse-migrations-final4.log` |
| 仓储 DBML | 61 张业务表及字段、公司外键与唯一性检查通过 | `/tmp/warehouse-procurement-dbml-final4.log` |
| 采购物理 DBML | 按当前 Django 模型重新导出 89 张表，含工作树提醒模块 | `docs/procurement-tasks-implemented.dbml` |
| 平台 manifest | 21 个 manifest 检查通过，未在此检查 Secrets | `/tmp/procurement-warehouse-appctl-final4.log` |
| 两 App 范围空白错误检查 | 通过 | `git diff --check -- apps/procurement-management apps/warehouse-management` |
| 仓储真实 Gateway 协同浏览器回归 | 4 通过，覆盖两个桌面尺寸、真实管理员与代理身份 | `/tmp/warehouse-procurement-collaboration-final5.log` |
| 仓储公司列表及设置布局 | 两尺寸公司行正常点击，13 类设置正常切换；6 项通过 | `/tmp/warehouse-procurement-final-browser.log` 中对应公司行、设置布局及两项弹窗样式用例 |
| 采购协同详情浏览器回归 | 2 通过，采购及委外各覆盖两个尺寸 | `/tmp/procurement-warehouse-all-browser-final.log` 中 `warehouse-collaboration.browser.test.mjs` |
| 采购整轮超时项串行复验 | 导航、分屏、工具栏及手机断点共 4 项通过，无取消 | `/tmp/procurement-warehouse-browser-final5.log` |

完整浏览器回归已执行，尚未取得两端各自整轮全绿的报告：

- 仓储整轮 324 项：308 通过、16 失败，报告在 `.runtime/browser-report/`，日志 `/tmp/warehouse-procurement-all-browser.log`。失败包含服务短暂 502／503、旧版高级字段入口、公司列表遮挡、额外分页导致旧断言不适用及操作超时。已修复公司设置内部滚动、对接复选框尺寸、旧入口和分页断言。后续 19 项定向复验中 18 通过，唯一失败为弹窗在测试途中消失；随后两个尺寸的弹窗样式均复验通过。日志分别为 `/tmp/warehouse-procurement-failures-recheck.log`、`/tmp/warehouse-procurement-final-browser.log`。
- 仓储最后一轮 10 项中 9 通过，剩余为测试向不可聚焦的公司选框外层发送 Escape 的竞态。改为等待公司加载后向实际搜索输入框发送按键，最终协同 4 项通过；没有修改共享选框或绕过真实点击。
- 采购整轮 68 项：64 通过、3 失败、1 取消，日志 `/tmp/procurement-warehouse-all-browser-final.log`。失败为导航、分屏和工具栏操作／重载超时；本轮协同两项通过。超时项最终在同一轮串行复验中 4 项全部通过，日志 `/tmp/procurement-warehouse-browser-final5.log`。不得据此声称 68 项在同一次运行中全部通过。

本轮没有通过强制点击、放宽业务资格或修改真实岗位消除失败。定向回归用独立输出目录保留整轮报告；日志和跟踪属于本地运行资料，源码交付保留本文件结果及下列截图。

## 页面证据

仓储定向浏览器用真实 Gateway、真实管理员登录及既有非管理员代理验证绑定查看、未保存保护、全部公司只读、管理员／服务身份拒绝、未审批示例订单拒绝，以及读取失败保留明确错误且重试不写业务。采购协同详情使用真实模式 API 适配和隔离报文，验证采购／委外事实的区分及六位小数；这部分没有向开发库发布虚构来源。

| 界面 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 仓储具体公司采购绑定 | [截图](evidence/procurement-collaboration-binding-1440.png) | [截图](evidence/procurement-collaboration-binding-1024.png) |
| 仓储全部公司只读 | [截图](evidence/procurement-collaboration-all-1440.png) | [截图](evidence/procurement-collaboration-all-1024.png) |
| 采购收货、质检与实际入库事实 | [截图](../../procurement-management/docs/evidence/warehouse-collaboration-purchase-1440.png) | [截图](../../procurement-management/docs/evidence/warehouse-collaboration-purchase-1024.png) |
| 委外收货事实及质检不适用 | [截图](../../procurement-management/docs/evidence/warehouse-collaboration-outsource-1440.png) | [截图](../../procurement-management/docs/evidence/warehouse-collaboration-outsource-1024.png) |

## 历史核对与验收边界

从迁移前备份恢复了两个隔离审计库，只读核对原始字段、ID 和历史记录。迁移完成且整轮浏览器写入前，仓储业务历史无差异，只有登录用户的公司范围偏好更新；采购只有既有产品档案 worker 的同步状态更新。浏览器验收后严格比较发现以下变化，未进行回写恢复或重记账：

- 仓储 `inventory_balances:1,20` 为原有明确标识验收批次 `AC-HL260805D`、物料 `RM-1008` 在 `WH-01/02` 的余额，分别由 997／213 变为 988／218；业务测试对应产生真实流水，ID 保留。
- 仓储配置修订 `3,4,5` 的版本和时间更新；条码标签 `1` 的打印时间更新；用户公司范围偏好 `2` 更新。这些属于整轮设置／打印／导航回归的运行变化，不能将配置版本宣称为验收后仍与备份逐字段一致。
- 采购 `material_sync_states:product-archive` 由现有产品档案 worker 更新；`user_workspace_preferences` 的现有一条偏好由界面导航更新。未发现采购合同、审批、数量、结算等历史业务记录被修改。

最终仓储关系异常数和余额／流水差异均为 **0**，见 `/tmp/warehouse-procurement-final-audit5.log`。严格历史比较日志为 `/tmp/warehouse-procurement-history-final5.log`、`/tmp/procurement-warehouse-history-final5.log`，两者因上述明确差异返回非零，不能列作零差异通过。

真实 Auth 现有身份中，只有开发管理员具备当前采购办理权限，而采购人和指定审批人必须不同。本轮没有新增 Auth 用户、改变岗位或绕过审批，也没有放行缺少真实审批依据的示例单。因此“真实员工在本地审批、下单、下推、收货及回流”的完整链路尚未实测；正向业务、事务、幂等、乱序及并发通过隔离 PostgreSQL 测试验证。其余五家公司补齐真实仓库、再配置有效的采购人与审批人后，才能追加对应的真实身份端到端验收。

未验证生产网络、生产部署及实体打印机。本轮不新增委外质检、委外退货、跨公司交易或自动退款。
