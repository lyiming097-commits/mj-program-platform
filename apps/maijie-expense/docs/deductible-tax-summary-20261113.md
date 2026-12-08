# 详情可抵扣税额合计

2026-11-13 11:39（北京时间）已随前端正式版本上线，工作台入口为 `/maijie-expense/release-20261113-expense-review/`。统一预览继续保留。最终构建回归、备份及上线验证见 [正式发布记录](expense-review-frontend-release-20261113.md)。

2026-11-13。状态：已正式发布，统一预览保留。

按截图在桌面单据／审批详情的报销总金额旁增加“可抵扣税额”，复用原概览样式并随概览固定。窄抽屉仍完整显示金额，手机保留原概览。

汇总整张单据的 `items[].deductibleTax`，逐笔转换成分后求和，格式化为人民币两位小数。明细税额来自服务端既有抵扣规则；不按发票金额或原始税额重新估算，也不使用可能过时的单据汇总代替当前明细合计。筛选、排序和分页不会改变合计，重新读取或切换单据时自动更新。全部为零时显示 `¥0.00`，`deductionStatusCode === "pending"` 的费用显示待确认笔数。

实现仅修改 `frontend/src/components/expense/ExpenseDetailDrawer.vue`，该功能不涉及后端、权限或数据变更；正式入口随本次前端发布更新。

## 验证

- 生产构建通过；既有大包提示保留。
- `expenseReturn.test.js`、`expenseTables.test.js` 两个相关测试文件通过。
- 扩展 `detail-filter-sort.browser.mjs`：26 条明细含第二页税额、数字字符串、小数、零值、空值和待确认项，合计为 `¥14.97`；特意提供不同的单据级合计，确认以当前完整明细计算。
- 1440×960、1024×768 验证金额位置、筛选／排序／分页后合计不变、切换零税额单据、个人详情、固定区域及 640px 抽屉。390×844 验证原手机布局；桌面／手机断点切换通过。
- 所有登录及业务 API 模拟，未读取或修改真实报销单。没有真实税务资料或原生钉钉人工验收。
- 已人工核对宽屏和窄抽屉截图，统一预览健康接口正常并运行报销应用。

日志：`.runtime/expense-deductible-summary-{build,unit,browser}.log`。

截图：`.runtime/expense-deductible-summary-test/deductible-tax-summary-1440.png`、`deductible-tax-summary-1024.png`、`resized-detail-640.png` 以及手机回归截图。

[打开统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense)，刷新已有窗口即可查看。

## 同日概览分隔线调整（已正式发布）

按用户截图在“报销总金额”和“可抵扣税额”之间补齐分隔线，颜色、完整高度和内容内边距沿用右侧概览字段。窄抽屉金额块自动上下排列时使用横向分隔。仅桌面样式生效，手机保持原概览；本次调整于 2026-11-13 12:53（北京时间）正式发布，统一预览保留。入口 `/maijie-expense/release-20261113-summary-divider/`，备份与验证见 [分隔线发布记录](summary-divider-release-20261113.md)。

生产构建通过；既有明细浏览器回归在 1440／1024／390 通过，含 640px 窄抽屉、金额合计、筛选排序及手机行为。会话和业务 API 全部模拟。已人工查看宽屏与 640px 抽屉截图；预览健康检查正常，端口 22005 的组件样式已更新。证据：根目录 `.runtime/expense-summary-divider-20261113/` 及 `.runtime/expense-summary-divider-{build,browser}-20261113.log`。
