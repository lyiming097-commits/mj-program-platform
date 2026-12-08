# 费用归属合并为单个控件（2026-11-16，统一预览）

**后续发布：** 本文所述前端改动已于 2026-11-16 16:13:25（北京时间）随当前预览版正式上线，统一预览继续保留。详见 [正式发布记录](preview-frontend-release-20261116.md)。文中开发阶段记录保留；涉及仍待发布的后端规则，其状态不随本次前端发布改变。


根据用户后续截图说明，桌面费用明细只保留「费用归属」一个标签、一个控件，移除独立的「部门名称」「项目名称」字段。

- 部门费用显示为「部门费用 · 申报人所属部门」。部门仍使用报销单已有的所在部门值，不提供手工编辑或另选部门；可正常切换费用归属。无部门时显示「部门费用 · 未分配部门」。
- 选择「项目费用」后，同一个控件立即展开 CRM 项目选项并进入搜索状态。选定后显示「项目费用 · 项目名称」。项目按原接口搜索和分页，保留权限错误、重试、无结果和过期请求保护。
- 在同一列表可切换部门费用、售后费用或项目费用。切换其他归属清除项目关联；重复点击项目费用保留原项目并展开列表；清空项目只清项目值，保留项目费用，提交时仍要求选择项目。
- 部门值继续来自 `form.department`，项目继续保存原始 `projectId`、`projectName`，控件内部用于区分选项的前缀不写入业务数据。保存、提交、CRM 权限及旧后端能力保护保持原契约，本次无需后端发布或迁移。
- 手机不新增归属控件，编辑已有单据继续保留已有项目关联。

实现集中在 `ExpenseAttributionFields.vue`，复用共享 `PlatformTableFilterMenu` 的搜索、浮层、键盘、焦点归还与分页能力；未修改平台共享组件。菜单 Escape 只关闭列表并归还焦点，费用抽屉保持打开。

验证：Vite 构建、10 项申请组件测试通过；费用归属浏览器检查 1440、1024、390 及旧后端能力四个场景，覆盖唯一控件、部门不可输入、项目搜索、权限失败重试、无结果、过期请求、分页、键盘、清空／切换、Escape 焦点、窄抽屉、保存重开、提交必填及手机保留关联；双板块浏览器三种宽度回归通过。全部业务 API 为隔离模拟，未写生产数据。

脚本：`frontend/scripts/expense-attribution.browser.mjs`、`frontend/scripts/item-sections.browser.mjs`。日志：`/tmp/expense-combined-attribution-{build,unit,browser,sections}.log`。截图：`/tmp/expense-combined-attribution-20261116/` 和 `/tmp/expense-combined-attribution-sections-20261116/`。

修改前备份：`backups/apps/maijie-expense/combined-attribution-preview-20261116-071026/`，写入前已确认 `/dev/sda` XFS 及指定 UUID。此前预览修改保留。

统一预览已提供当前源码，未正式发布。入口：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。
