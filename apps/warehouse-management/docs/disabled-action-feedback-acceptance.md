# 不可操作入口提示验收

日期：2026-10-26。范围限定在仓储 App 的前端与文档，包含当前全类型批量入库组件。修复前证据保存在 [入口盘点](disabled-action-feedback-audit.md) 和 [历史位置清单](disabled-action-feedback-sites.md)，历史数量不是本轮覆盖上限。

## 交互与实现

- 原生按钮、输入和候选选项继续保留 `disabled`。外层可聚焦的说明入口只解释原因，不提交、不切换记录、不改变选择。
- 点击或按 Enter／空格时调用统一的 `notifyDisabled`，复用现有 Toast，警告持续 4200ms，相同消息去重。悬停和聚焦提供标题、名称及原因关联，不自动通知。
- `WarehouseDisabledHint` 接收 `disabled`、`reason`、`label`，区域模式保留内部 `inert`。原 `WarehouseSelectionHint` 接口保留并使用同一提示核心。
- 表格和权限正文的 `v-disabled-region` 只在本区域处理命中与键盘事件；可用表头和筛选器照常工作，没有全局点击拦截器。
- 弹窗的确认按钮与表单提交共用 `confirmDisabledReason` 判断；回车或 `requestSubmit()` 不能绕过限制。加载、提交、成功后刷新失败及已提交分别说明。
- 分页区分加载、第一页、最后一页和父级业务阻断；设置将公司只读原因独立传入子面板，不再混入 `busy`。公司管理和权限分配保持 App 级例外。
- 候选提示仅绑定所属菜单，按真实选项值查找原因；禁用候选点击不选择，键盘仍使用平台跳过规则。公司或请求变化丢弃旧说明，恢复可用后清除临时禁用名称。提示缓存复制响应数组，避免干扰共享选择器分页。
- 只有最上层弹窗／抽屉接收提示、焦点循环与 Escape。打印预览在自己的文档显示说明；准备或登记期间禁用打印，登记失败重试保留原令牌。

## 盘点项覆盖

| 盘点组 | 已接入入口与原因来源 | 验证方式 |
| --- | --- | --- |
| G、O | 侧栏公司选择、总览快捷操作、待办、动态和导出；加载／切换／提交与汇总只读分别说明 | 六页实际点击、权限页、静态契约检查 |
| M、I | 来源办理、收货、质检、上架、入库、退料及退货；复用资格结果及 `actionDisabledReasons` | 来源与生产明细选择回归、抽屉点击回归、静态契约检查 |
| 新批量入库 | 同类型选择、阶段提交、批量应用库位、单据与明细增删；200 张单据／2000 行上限及末行限制 | 批量资格与上限单元测试、末单末行提示、五类真实批量流程 |
| R、U | 采购退货下推／退回、销售与生产领料阶段、关联记录、请求结果待核对 | 打印、记录行及既有业务断言回归；各入口原因静态检查 |
| S、P | 库存调整、锁定、封存、待处理、流水、盘点保存及调拨推进 | 库存与作业实际点击、分页候选、记录行、静态契约检查 |
| C | 主数据增改启停删除、字段排序、恢复默认、期初预览与导入 | 两尺寸设置布局、设置读写、排序边界和错误导入提示 |
| A | 权限保存、重新加载、正文锁定、强制部门及包含子部门选择 | 两尺寸强制来源和 409 冲突提示；权限写请求在浏览器内截获 |
| B | 公共弹窗、分页、锁定区域、确认框、记录行、打印窗口及导航阻断 | 事件隔离、键盘、嵌套浮层、焦点切换、加载行和打印准备／重试 |

模板检查遍历当前全部 Vue 文件，要求每个显式禁用入口、弹窗确认和记录行声明原因；`inert` 内容须由区域提示覆盖，主动挂起在上层弹窗之下的内容除外。此检查证明提示契约完整，不代替所有业务状态的浏览器验证。

## 回归证据

通过本地 Gateway `127.0.0.1:18081` 和真实开发 Auth 会话验证，视口为 1440×960、1024×768；不使用强制点击。专用禁用测试记录业务请求，确认禁用尝试不产生业务写入。有效批量与设置回归仅操作现有命令生成的验收数据。

权限冲突与强制部门使用浏览器拦截的响应，未修改真实权限；期初测试只生成带验收标识的错误预览，未确认库存导入。打印反馈测试使用隔离预览和登记回调；实际单据模板、PDF、条码与登记失败恢复由现有打印套件另行验证。

批量退料回归通过当前页面的原领料物料查询限定该轮验收标识，数据由真实 API 返回；避免多轮追加的历史验收记录将目标原领料单移出默认第一页。未使用查询的一轮为 67／68 通过，唯一失败是该测试定位问题，最终结果以下表为准。

| 验证 | 结果／证据 |
| --- | --- |
| 前端单元与模板测试 | 226／226 通过，包含全模板禁用契约和 4200ms 去重／关闭测试 |
| 前端生产构建 | 通过；保留原有约 500kB Excel 解析包提示 |
| 本轮相关浏览器整轮 | 66／68 通过；1440px 批量退料遇到库位接口 502，1024px 六页筛选在设置加载时显示请求失败。保留报告 `.runtime/disabled-feedback-stable-report/`，不记为整轮全绿 |
| 受影响浏览器用例复验 | 上述两项定向复验 2／2 通过（31.2s），报告 `.runtime/disabled-feedback-recheck-report/`；68 项均有通过记录，未取得无环境失败的单轮 68／68 报告 |
| 平台检查 | `python3 scripts/appctl.py check --skip-secrets` 通过，21 个 manifest |
| 范围差异检查 | `git diff --check -- apps/warehouse-management` 通过 |
| 额外全仓遮罩扫描 | 仓储 5 处公共绑定符合要求；全仓命令因任务管理 `MindMapNode.vue:1332` 的既有直接关闭处理失败，该文件在本轮范围外，未修改 |

开发服务器一轮测试在 03:58:18 UTC 遇到其他在途编辑触发的 HMR／整页重载，批量弹窗被重载清空；该轮已中止，不算通过。最终回归固定生产构建快照，业务请求和页面地址继续经过 Gateway，隔离热更新干扰。本地预览仅监听 `127.0.0.1:18192`，不修改 Gateway 配置，不部署。

另一轮在途查询入口修改导致旧快照与新用例不一致，并遇到 Gateway 会话接口短暂 502，已中止；随后重新执行当前源码的单元测试、构建，并更新独立构建快照再跑整轮。

最终整轮期间，后端日志记录 `operations/urls.py`、`operations/outbound_batch/candidates.py` 修改引发 `StatReloader` 重启；1440px 退料用例的库位候选请求返回 502，设置加载用例停留在“请求失败”。恢复后仅对这两项定向复验，均通过。没有放宽断言、强制点击或在生产调用链中增加自动写入重试。

普通复现可从 `apps/warehouse-management/frontend/` 执行 `npm run build`，随后执行 `./node_modules/.bin/vite preview --host 127.0.0.1 --port 18192 --strictPort`。同时有人编辑／构建时应复制 `dist` 到仓储 `.runtime/` 的独立临时目录，通过 `--outDir` 指定该快照。

启动预览后，在仓库根目录执行：

```sh
WAREHOUSE_E2E_PREVIEW_URL=http://127.0.0.1:18192 PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/disabled-feedback-stable-report npm --prefix apps/warehouse-management/frontend run test:e2e -- disabled-action-feedback.spec.js disabled-settings-feedback.spec.js selection-feedback.spec.js record-row-activation.spec.js search-select.spec.js settings-controls.spec.js settings-layout.spec.js pagination-actions.spec.js all-inbound-batches.spec.js printing.spec.js --output ../.runtime/disabled-feedback-stable-results
```

受影响用例的独立复验命令：

```sh
WAREHOUSE_E2E_PREVIEW_URL=http://127.0.0.1:18192 PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/disabled-feedback-recheck-report npm --prefix apps/warehouse-management/frontend run test:e2e -- all-inbound-batches.spec.js search-select.spec.js --grep '(all-type inbound batches 1440.*returns split|six pages use searchable company and table filters at 1024)' --output ../.runtime/disabled-feedback-recheck-results
```

截图由测试保存在仓储本地 `.runtime/screenshots/`，包括：

- [总览 1440](../.runtime/screenshots/disabled-overview-1440.png)、[总览 1024](../.runtime/screenshots/disabled-overview-1024.png)。
- [锁定列表 1440](../.runtime/screenshots/disabled-loading-1440.png)、[锁定列表 1024](../.runtime/screenshots/disabled-loading-1024.png)。
- [弹窗 1440](../.runtime/screenshots/disabled-dialog-1440.png)、[弹窗 1024](../.runtime/screenshots/disabled-dialog-1024.png)。
- [批量入库 1440](../.runtime/screenshots/disabled-batch-1440.png)、[批量入库 1024](../.runtime/screenshots/disabled-batch-1024.png)。
- [错误导入 1440](../.runtime/screenshots/disabled-settings-import-1440.png)、[错误导入 1024](../.runtime/screenshots/disabled-settings-import-1024.png)。
- [权限冲突 1440](../.runtime/screenshots/disabled-permissions-1440.png)、[权限冲突 1024](../.runtime/screenshots/disabled-permissions-1024.png)、[打印预览](../.runtime/screenshots/disabled-print.png)。

报告及截图是本地生成产物，不包含登录凭据，不打包进生产资源。

## 验证边界

本轮未增加后端端点或迁移，未调整权限、审批、库存、幂等与状态规则，未部署。页面所有禁用入口完成模板覆盖，浏览器按上述代表场景及相关套件回归；未声称穷举每种服务端错误组合、屏幕阅读器或其他浏览器。实体打印机、纸张输出及生产环境未验证。
