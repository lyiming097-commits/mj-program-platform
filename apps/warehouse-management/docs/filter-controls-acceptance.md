# 筛选共享组件与再次点击收起验收

日期：2026-10-26。

## 实现范围

- 仓储搜索、实体选择、公司范围、表头筛选、排序、分页、日期及日历年月选择使用平台共享控件。仓储 Vue 模板中已无原生 `select` 或日期输入；静态测试防止重新引入原生 `select`。
- 仓储筛选下拉统一使用即时选择，不显示“应用／取消”：单选点击后生效并收起，多选勾选或取消勾选后立即生效并保留菜单以便连续选择；全选、清空同样立即生效。自由文本仍在输入时更新条件，候选点击后生效并收起；查询面板原有“查询”动作保持不变。
- 已打开的控件再次点击或按 Escape 时关闭菜单，保留已选结果并归还焦点。日期选择器内的年份、月份也支持再次点击收起。共享组件未启用即时选择时继续保留原有草稿、应用及取消行为，不改变其他应用默认行为。
- 搜索控件通过指针按下时的状态区分首次点击和再次点击，避免首次聚焦打开后被同一次点击关闭。收起后忽略未完成的候选响应，再次打开重新读取当前范围。
- `PlatformSearchSelect`、`PlatformTableFilterMenu` 的新增重复点击行为默认关闭，仓储适配器显式启用，保留其他应用既有调用行为。普通 `PlatformSelect` 使用共享按钮选择菜单，支持空值、数字零、禁用项和紧凑尺寸。
- 浮层通过触发器 ID 关联所属容器。日历年月菜单、弹窗及抽屉依次处理 Escape；Tab 仍受最上层业务弹窗约束。仓储日期、表头菜单层级高于本地业务弹窗，位置按视口可用空间调整。
- 公司范围、真实 ID、远程分页、资格判断、未保存保护及 API 均保持原业务约束。重复开关专项监听业务写请求，要求为零。

## 专项验证

证据保存在本地 `apps/warehouse-management/.runtime/filter-controls-20261026/`，该目录不作为业务数据或源码提交。

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 仓储前端单元及静态测试 | 最终版本 212/212 通过 | `warehouse-tests-final.log` |
| 平台搜索与筛选浏览器测试 | 7/7 通过，含 1440、1024、390px | `shared-browser.log` |
| 仓储控件专项 | 最终构建的重复点击、表头高度、颜色、日历年月及搜索共 15/15 通过 | `recheck-browser.log`、`recheck-results/` |
| 仓储生产构建 | 最终版本通过；分页去除旧外层边框 | `warehouse-build-final.log`、`dist-final/` |
| Auth、采购、反馈、帮助、生产、奖励、原型管理构建 | 七个应用通过 | `auth-build.log`、`procurement-build.log`、`feedback-build.log`、`help-build.log`、`production-build.log`、`reward-build.log`、`prototype-build.log` |
| 采购单元及浏览器回归 | 48/48、10/10 通过 | `procurement-tests.log`、`procurement-browser.log` |
| Auth 业务登记浏览器回归 | 3/3 通过 | `auth-browser.log` |
| 共享遮罩回归 | 9/9 通过 | `backdrop-shared.log` |
| 平台配置与仓储/共享范围差异检查 | 通过 | `static-check.log`、`diff-check.log` |

截图：`recheck-results/` 中每种桌面尺寸分别保留 `calendar-shared-menu-*.png` 和 `dialog-shared-menu-*.png`，展示查询日历和业务弹窗内的共享控件。分页同时检查共享选择器外层总高度为 28px，防止旧样式再次增加一圈边框。

## 完整回归与限制

完整仓储浏览器回归使用真实 Gateway/Auth/API，页面资源固定为本轮生产构建，避免开发热更新污染证据。本轮整轮为 **214/250 通过、36 失败**，耗时 22.5 分钟，结果保留在 `full-browser.log`、`full-report/`、`full-results/`，不能标记为整体验收通过。

其中，自定义选择器替代原生 select 后的旧断言涉及排序、退货排序、分页和公司选择；已按实际触发器及 Teleport 菜单适配，保留原有排序、分页和公司隔离断言。另有时间/打印独立组件夹具读取 Vite 源码、抽屉延迟脚本拦截跳过构建预览等测试路径问题，已修正。源码夹具继续走本地开发服务器，实际页面仍固定读取生产构建。补充复验保存到 `recheck-browser.log`、`recheck-report/`、`recheck-results/`，不覆盖整轮报告。

补充复验为 **53/54 通过**。其中唯一失败的时间组件夹具，在补齐 Vite 客户端路径后单独 **1/1 通过**，见 `time-fixture.log`、`time-fixture-report/`。本轮修正涉及的控件、排序、分页、公司切换、抽屉动画、五类单据打印和条码纸张检查均已取得通过证据；这不是重新运行全部 250 项得到的整轮通过报告。

尚未取得修复/复验通过证据的整轮项目共 13 项：领料禁用原因旧常驻文字断言（2）、收货详情中的多个 alert 匹配（1）、加载时保留表格与办理容器断言（4）、总览趋势加载（2）、长文本高度断言（1），以及一次抽屉请求连接中断、一次采购退货办理超时、一次期初导入请求响应已释放。它们没有被当作共享控件专项通过，也没有通过删除业务限制或放宽业务断言处理。实体打印机及纸张输出未验证，浏览器 PDF 检查不能替代实体打印验收。

其他调用方已有测试限制：Auth 有一项组织同步时间静态断言失败；反馈最近选择测试对既有 `div[role=combobox]` 调用 `inputValue()`；原型管理后端契约测试缺少自身 `.venv/bin/python`；生产应用下拉 smoke 未取得通过结果。未修改这些应用的业务源码或降低其断言，不将构建通过记为浏览器回归通过。

## 即时选择追加验收

按最新要求移除仓储筛选下拉的“应用／取消”，复用共享组件的 `commitOnSelect`；普通共享调用方仍默认使用草稿模式。即时多选的 Enter 与点击一致，连续勾选且每次只发送一次更新，避免键盘选择后再次提交相同值。

- 仓储前端测试 214/214、共享搜索及筛选浏览器测试 9/9 通过，生产构建、`appctl.py check --skip-secrets` 和范围内 `git diff --check` 通过。
- 真实 Gateway 下的控件与表头专项在 1440×960、1024×768 完整复验 12/12 通过。覆盖候选点击即生效、菜单无确认按钮、再次点击收起、Escape 保留结果、查询隔离及内部滚动；专项未发起仓储业务写请求。
- 首次专项运行 11/12 通过，一项因本地预览资源请求 `socket hang up` 中断；同一构建重新运行全部 12 项后通过，未放宽断言。此结果仅代表上述专项，不替代前述完整业务回归。
- 构建与截图保存在 `apps/warehouse-management/.runtime/filter-immediate-20261026/`；最终截图位于 `browser-recheck-results/`，包括 `immediate-filter-inbound-*.png`、`immediate-filter-outbound-*.png`、日历及业务弹窗截图。共享组件另覆盖即时单选、文本候选、多选、全选、清空、禁用项、键盘单次更新和旧草稿模式兼容。

## 重复清空按钮修复

表头搜索框的浏览器原生 `::-webkit-search-cancel-button` 与组件清空按钮同时出现。共享 `PlatformTableFilterMenu` 已隐藏触发器的原生清除装饰，为带清空按钮的输入框预留 28px 右侧空间；仓储表格原有样式不会覆盖该预留。弹层内部只有原生清除入口的搜索框保持原行为。

- 新增浏览器回归直接检查 Chromium 用户代理 Shadow DOM，防止只统计页面按钮而漏掉原生“×”。1440、1024、390px 的三个用例在修复前均失败，修复后通过；同时验证清空只更新一次、输入内容不遮挡按钮、禁用后不出现可操作清空入口。
- 共享搜索及筛选浏览器测试 12/12、仓储前端测试 214/214、真实 Gateway 控件与表头专项 12/12 通过，仓储构建、平台配置检查及范围内差异检查通过。专项覆盖 1440×960、1024×768；没有执行完整业务回归。
- 原始排查脚本在固定修复构建上复验，不注入临时样式：两种桌面尺寸均为一个组件按钮、原生按钮不可见、右侧预留 28px，点击清空有效，仓储业务写请求为零。证据位于 `apps/warehouse-management/.runtime/filter-clear-fix-20261026/`，局部截图为 `single-clear-1440.png`、`single-clear-1024.png`，专项完整截图在 `browser-results/`。

## 下拉箭头动态反馈

共享普通选择器与库存物料、库位筛选的箭头跟随触发器实际 `aria-expanded` 状态：收起朝下，展开旋转朝上。桌面使用 160ms 过渡，并遵循系统减少动态效果设置；不新增菜单状态或改变筛选事件。

- 仓储前端测试 214/214、共享搜索及筛选浏览器测试 12/12、真实 Gateway 控件专项 4/4 通过，生产构建、平台配置检查通过。
- 固定构建在 1440×960、1024×768 直接检查箭头计算样式，覆盖排序、分页、日历年月和库存物料／库位筛选；重复点击、Escape、候选选择和外部点击关闭后的方向正确，焦点归还正常，减少动态效果生效，无整页横向溢出，仓储业务写请求为零。本轮为控件专项，未重新执行完整业务回归。
- 构建及截图位于 `apps/warehouse-management/.runtime/filter-chevron-20261026/`；`sort-open-*.png`、`inventory-open-*.png` 展示两种桌面尺寸的展开箭头，`browser-results/` 保存日历和弹窗专项截图。

## 复验命令

```bash
node --test packages/platform-ui/tests/platform-filter-controls.browser.test.mjs packages/platform-ui/tests/platform-search-select.browser.test.mjs
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e -- tests/browser/picker-toggle.spec.js tests/browser/filter-control-height.spec.js tests/browser/filter-control-styles.spec.js tests/browser/search-select.spec.js
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management packages/platform-ui
```
