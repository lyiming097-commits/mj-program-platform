# 业务类型与日期拆列及回归验收（2026-10-21）

本文件记录本轮最终实现和验证结果。业务基准为固定子模块版本 `76e41644534b51c6a3285c5ff98c55fad0d7d266` 的 [融合版原型](../../../prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html)；其他专项记录继续保留各自的历史结果。

## 实现范围

| 位置 | 最终展示 | 保留的行为 |
| --- | --- | --- |
| 入库、出库来源单和实际记录 | 单据号／公司、业务类型、日期、状态、操作及原业务列；类型仅显示 `type`，日期读取 `date`／`planDate` | 双层表头、逐列即时筛选、页签独立条件、整单排序、跨行结构、冻结列和当前结果导出 |
| 实际入库记录 | 日期列另外显示真实 `postedAt` 入库日期，未记账时明确显示未记账 | 登记日期与入库日期排序分别保留，不将类型混入日期 |
| 总览今日单据 | 单据号、业务类型、日期、往来方／去向分别占列 | 服务端业务日、分页、打开对应真实单据 |
| 库存流水 | 时间、业务类型、来源单据分别占列 | 原单追溯、日期筛选、完整结果 CSV 字段顺序 |
| 盘点、调拨、库存及库龄 | 保留已有独立日期结构 | 不新增没有业务意义的类型列 |

没有新增 API、模型字段或迁移。公司字段配置、全部公司只读、真实 ID、7px 间距、圆角和既有焦点规范继续保留。类型和日期筛选分别作用于各自字段，日期双输入继续在固定列宽内收缩；筛选菜单挂到 body，避免被表格滚动层裁切。

## 回归中修复的问题

- 具体公司详情查询补传当前 `companyId`，恢复服务端可办理动作；全部公司仍按汇总只读查询，不按记录归属绕过限制。
- 状态推进后按业务类型和真实 ID 重新加载详情，避免分页缓存只包含局部数据时继续展示旧状态；委外耗用打开前按需读取来源及关联出库。
- 生产入库切换逐行或表头仓库时，先清除旧库位并加载目标仓库有效库位；加载中禁止重复更改，失败保留草稿和提示。上架分配使用远程库位选择器，能够搜索未缓存库位。
- 库龄待处理动作补齐目标仓库默认库位加载，避免将可办理库存错误禁用。
- 手工出入库和实际记录保留自己的业务状态；只有真正的上游来源按来源失效或结案覆盖展示状态，状态筛选与展示保持一致。
- 悬停样式不再覆盖输入框已聚焦时的浅蓝边框。

浏览器测试适配分页、按需加载、表头即时筛选和真实记录 ID；读取所有分页的辅助查询不再假设验收记录位于第一页。排序检查等待对应请求完成后再读取整单顺序，保留数量和库存断言。测试快照的资源拦截不吞掉其他路由处理，关闭上下文时等待遗留请求完成。

## 验证结果

| 检查 | 本轮结果 |
| --- | --- |
| 前端 Node 测试 | 145/145 通过 |
| 独立 PostgreSQL 后端测试 | 241/241 通过，无跳过，86.043 秒；测试库 `test_warehouse_paged_regression` 执行后正常销毁 |
| 生产构建 | 通过；入口 JS 194.54kB，gzip 66.94kB |
| 模型及迁移 | Django `check`、`migrate --check` 通过；`makemigrations --check --dry-run` 无变化 |
| DBML | 54 张仓储业务表检查通过 |
| 开发库只读一致性 | `audit_warehouse_companies` 通过，`relationshipErrors: 0`、`balanceErrors: 0`；53 张非公司表的记录摘要保存在 `.runtime/table-columns-integrity-20261021.log` |
| 平台及差异 | 20 个 App 清单检查通过，按要求跳过 Secret；仓储范围 `git diff --check` 通过 |
| 完整浏览器回归 | **143/143 一次整轮通过**，9.9 分钟，无失败、跳过或中断；状态 `passed`，退出码 0，`fullSuite: true` |

构建保留文件导入时加载的 XLSX 独立包约 500.06kB 提示，没有提高警告阈值。该提示不影响构建成功。

前端和后端测试覆盖列顺序、类型／日期取值、来源与实际记录 CSV、流水 CSV、状态筛选、分页及业务办理。浏览器在 1440×960、1024×768 通过 Gateway 使用真实 Auth 和仓储 API，业务写入仅使用明确标识的本地验收记录，不清空或覆盖既有业务数据。

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_paged_regression \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
node apps/warehouse-management/scripts/run_browser_regression.mjs
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

完整浏览器任务使用固定前端快照，避免开发服务器更新导致一轮验证混用不同版本；API 始终使用真实 Gateway。最终日志、状态 JSON、HTML 报告和截图保存在仓储 `.runtime/`，不加入源码交付。

最终整轮于北京时间 2026-10-21 20:28:00 开始、20:37:57 结束。运行前后前端指纹均为 `fbaea8fc94f9748f46f92da194ed318f04d64983cb0fee4b884c52c1c1b6ef24`。此前一轮的生产入库用例仍假设新来源位于第一页，结果为 142 通过、1 失败；补齐按单号筛选后，相关 4 项定向复验通过，再得到上述完整 143 项通过结果，没有把不同轮次相加。日志内部分 400、409、503 及网络中断为错误校验和失败重试用例主动制造的情形，对应断言均通过。

| 本地证据 | 路径 |
| --- | --- |
| 整轮日志及退出状态 | [日志](../.runtime/browser-full-2026-10-21T12-28-00-464Z.log)、[状态 JSON](../.runtime/browser-full-2026-10-21T12-28-00-464Z.json) |
| 完整浏览器报告 | [HTML 报告](../.runtime/browser-full-2026-10-21T12-28-00-464Z/report/index.html) |
| 1440px 入库独立类型／日期列 | [截图](../.runtime/browser-full-2026-10-21T12-28-00-464Z/results/table-header-filters-inbou-f72f1--persist-per-view-at-1440px/inbound-clear-filters-1440.png) |
| 1024px 出库独立类型／日期列 | [截图](../.runtime/browser-full-2026-10-21T12-28-00-464Z/results/table-header-filters-outbo-dc1dd--persist-per-view-at-1024px/outbound-clear-filters-1024.png) |
| 采购来源抽屉 | [截图](../.runtime/browser-full-2026-10-21T12-28-00-464Z/results/source-detail-inbound-采购订单-grouped-source-detail-at-1440px/inbound-采购订单-1440.png) |
| 调拨打印预览 | [截图](../.runtime/browser-full-2026-10-21T12-28-00-464Z/.runtime/browser/gaps-transfer-print-1024.png) |
| 本轮多页 PDF | [入库纵向](../.runtime/browser-full-2026-10-21T12-28-00-464Z/.runtime/printing/inbound-multiple.pdf)、[调拨横向](../.runtime/browser-full-2026-10-21T12-28-00-464Z/.runtime/printing/transfer-multiple.pdf)；同目录包含另外三类单据及标签样张 |

已人工核对上表两种尺寸的列表截图和本轮调拨打印预览：业务类型与日期分别占列，表格保持内部横向滚动，单据字段、按单位合计及空白签字区完整。下拉菜单裁切、键盘焦点归还、即时筛选、排序、导出及分页由整轮浏览器断言验证。

## 验收边界

本轮没有提交、打包或部署，也没有修改原型、其他 App、共享组件或 Gateway。已有未跟踪的必要模块继续保留在工作树；交付必须同时包含这些实现，不能只收集已跟踪文件。

## 列表行激活回归（2026-10-22）

普通单元格、跨物料行和设置数据行现在都可以打开所属详情；Enter／Space 仅在行自身获得焦点时触发。按钮、链接、复选框、输入框和选择器继续执行自身动作，不重复打开行详情；同 ID 的不同业务类型按类型和真实 ID 分流。库存台账、来源列表和设置编辑均保留抽屉／弹窗关闭后的焦点归还、全部公司查看限制、dirty/busy 保护及无业务写入行为。

`WarehouseTableScroll` 只有横向移动超过 `5px` 且确认是空白区域拖动后才捕获指针。可选文字起点交给浏览器原生文本选择，拖选不会打开详情；表格横向拖动仍可滚动，输入控件中的方向键不会改变表格滚动位置。

| 检查 | 结果 |
| --- | --- |
| 行激活浏览器回归 | **16/16 通过**，覆盖 1440×960、1024×768、来源第二物料行、实际记录及采购退货、盘点和调拨、Enter／Space、库存及库龄详情、设置编辑、按钮排除、横向拖动和从文字字符起点选取 |
| 浏览器证据 | `.runtime/browser-full-2026-10-22T04-19-21-459Z/`，状态 `passed`、退出码 0；截图位于该目录的 `results/` |
| 业务写入 | 查看、取消、拖动和文字选择均未产生仓储写请求 |
| 前端测试与构建 | Node 测试 **150/150 通过**；生产构建通过，入口 JS 196.67kB（gzip 67.66kB） |
| 差异检查 | `git diff --check -- apps/warehouse-management` 通过 |

本轮文字选择测试将拖动起点锚定到实际渲染字符；此前从单元格空白边距开始的测试不能区分原生选字与空白区域横向拖动，因此不作为最终验收证据。最终整轮包含文字选择和拖动两类手势，均通过。

实际记录焦点回归此前点中了保留的“查看”按钮，验证的是按钮自身焦点行为而非行点击。本轮改为点击普通业务单元格，实际记录及采购退货详情打开、关闭后的行焦点恢复均在 1440px 和 1024px 通过。

| 1440px 来源第二物料行 | [截图](../.runtime/browser-full-2026-10-22T03-51-43-153Z/results/record-row-activation-clic-67723-nd-restores-focus-at-1440px/source-second-line-1440.png) |
| 1024px 来源第二物料行 | [截图](../.runtime/browser-full-2026-10-22T03-51-43-153Z/results/record-row-activation-clic-7d43b-nd-restores-focus-at-1024px/source-second-line-1024.png) |
| 1440px 库存详情 | [截图](../.runtime/browser-full-2026-10-22T03-51-43-153Z/results/record-row-activation-inve-ecbf1-e-button-behavior-at-1440px/inventory-row-detail-1440.png) |
| 1024px 库存详情 | [截图](../.runtime/browser-full-2026-10-22T03-51-43-153Z/results/record-row-activation-inve-342de-e-button-behavior-at-1024px/inventory-row-detail-1024.png) |
| 设置编辑（1440px／1024px） | [1440px](../.runtime/browser-full-2026-10-22T03-51-43-153Z/results/record-row-activation-sett-03537-og-without-saving-at-1440px/settings-row-edit-1440.png)、[1024px](../.runtime/browser-full-2026-10-22T03-51-43-153Z/results/record-row-activation-sett-0623a-og-without-saving-at-1024px/settings-row-edit-1024.png) |

本轮未新增后端接口、数据库字段或业务功能；条码打印历史和未确认期初预览仍按既定边界保持原用途。

实体打印机、真实纸张、驱动和扫描枪仍未验证。[打印专项记录](printing-engineering-acceptance.md) 中的 PDF、分页和软件解码证据继续有效，不等同于设备验收。

## 筛选控件垂直居中收尾（2026-10-23）

通用表格和库龄样式原有的 `margin-top: 4px` 会使控件整体向下偏移，形成约 `2px` 的中心偏差；产品式表格筛选单元格还保留顶部对齐。现已清除上下 margin，统一筛选单元格为垂直居中，并将表头输入、日期、选择器统一为 `28px` 高、`border-box`。日期组合和搜索选择器的外层同样不保留单侧 margin；业务表单继续使用原有控件高度。

同时补齐普通搜索选择器的共享样式优先级，避免弹窗内的表单规则覆盖统一的边框、圆角和底色。没有修改查询、权限、业务动作或 API。

| 检查 | 本轮结果 |
| --- | --- |
| 几何检查 | 在 1440×960、1024×768 验证入库／出库来源与实际记录、采购退货、库存台账、库龄、库存流水、盘点、调拨；可见筛选控件上下 margin 为 `0px`，实际垂直中心偏差不超过 `1px`，无整页横向溢出 |
| 相关浏览器回归 | **26/26 一轮通过**，包含几何、控件状态、表格列对齐、菜单防裁切、独立筛选状态、远程候选、库存追溯和弹窗；耗时约 1.4 分钟 |
| 前端测试 | **163/163 通过**，无跳过 |
| 生产构建 | 通过；保留既有 XLSX 独立包约 500.06kB 的提示 |
| 平台及差异 | `appctl.py check --skip-secrets` 验证 21 个 App 通过；仓储范围 `git diff --check` 通过 |
| 数据边界 | 使用既有本地记录，只读查看、筛选和取消不产生仓储业务写请求；未新增或清理业务数据 |

调拨页签测试改用实际的 `tab` 角色，几何测试补齐当前搜索选择器外层及库存流水日期框。弹窗检查区分普通输入框和统一选择器，并等待颜色过渡完成后断言；没有通过放宽几何误差或强制点击规避问题。早期库存流水的 Vite 遮罩／焦点失败在本轮未复现；日期倒置时出现的 `400 INVALID_DATE` 是回归主动验证的业务拒绝。

本轮只运行上述相关浏览器套件，不代表完整业务回归。未涉及后端、迁移、原型、其他 App、共享组件或部署。

- [本轮浏览器报告](../.runtime/filter-centering-final-20261023/report/index.html)，包含各列表几何附件。
- [1440px 入库筛选](../.runtime/filter-centering-final-20261023/results/filter-control-height-ware-7eeaa-and-stay-centered-at-1440px/inbound-sources.png)。
- [1024px 库龄筛选](../.runtime/filter-centering-final-20261023/results/filter-control-height-ware-582e9-and-stay-centered-at-1024px/inventory-aging.png)。
- [1024px 调拨筛选](../.runtime/filter-centering-final-20261023/results/filter-control-height-ware-582e9-and-stay-centered-at-1024px/warehouse-transfers.png)。
- [1024px 弹窗选择器](../.runtime/filter-centering-final-20261023/results/filter-control-styles-ware-31a67-ble-filter-states-at-1024px/unified-selects-1024.png)。

复验命令（仓库根目录）：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  tests/browser/filter-control-height.spec.js \
  tests/browser/filter-control-styles.spec.js \
  tests/browser/movement-table-alignment.spec.js \
  tests/browser/table-header-filters.spec.js \
  tests/browser/search-select.spec.js \
  tests/browser/inventory-trace.spec.js \
  tests/browser/dialog-styles.spec.js
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```
