# 仓储候选选框重复加载提示修复

公司范围的下拉菜单曾同时显示两条“加载候选中…”。仓储的 `WarehouseSearchSelect`、`WarehouseTableFilter` 会向菜单追加带延时与长等待说明的 `WarehouseLoadingState`；平台选择器也会显示自己的加载状态。仓储原来的隐藏规则仍匹配旧的状态类名，未匹配当前的 `platform-picker-status` / `platform-picker-spinner`，因此两条提示同时出现。

本次只修正两个仓储封装内的选择器。当菜单直属节点中存在仓储专用的 `wm-candidate-loading` 时，隐藏平台自带的加载行，保留仓储的一条加载状态。规则只隐藏带加载图标的状态，错误、重试和空结果不受影响；未修改共享组件、API、权限或业务数据。

## 验证与预览

- 隔离浏览器已复现修复前的两个图标，修复后仅显示一个图标和一条可访问的加载状态。
- Node.js 22 下前端 356 项单元测试通过，前端镜像构建通过。
- `frontend/tests/platform-feedback.browser.test.mjs` 在 1440×960、1024×768 检查远程搜索选择器和多选表格筛选：首次加载、失败重试、下一页、连续多选、再次打开、空结果、本地选项及 Escape 关闭。测试使用隔离候选数据。
- 六页直接进入、刷新、侧栏鼠标及键盘导航回归通过；确认弹窗的焦点捕获、键盘循环、关闭归还、原触发器被移除时的后备焦点和卸载回归通过。均使用本地隔离页面，不写正式业务数据。
- 验证日志、修复前后截图及候选镜像记录见 `.runtime/warehouse-feedback-20261113T080240Z/`；备份归档见 `backups/apps/warehouse-management/feedback-fix-20261113T080240Z/`。
- 前端候选镜像：`mj_program/warehouse-management-frontend:warehouse-feedback-20261113-080240`，同时包含已经合入的确认弹窗焦点归还修复。此前的升级候选和焦点修复候选不包含本次加载提示修复。

统一预览直接读取工作区源码，地址为 <https://oa.hzmaijie.com:4433/__preview/start?app=warehouse-management>，沿用正式登录、业务权限和审计。用户确认后，本修复已于北京时间 2026-11-13 16:23:44 随新版前端正式发布，见[正式发布记录](frontend-publication-2026-11-13.md)。
