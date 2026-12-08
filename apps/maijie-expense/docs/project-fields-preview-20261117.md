# 项目费用恢复两个字段（2026-11-17，已正式发布）

按用户截图，桌面费用明细中的项目费用恢复为「费用归属」与「项目名称」两个独立字段。费用归属只选择部门费用、售后费用或项目费用；选择项目费用后，右侧显示必填项目搜索框，窄抽屉上下排布。部门费用仍在原框内显示申报人所在部门。

项目名称单独搜索当前账号可见的 CRM 项目。权限错误、重试、无结果和分页显示在项目名称菜单中，不影响切换费用归属。清空项目保留「项目费用」，提交时在项目名称字段提示必填；切换其他费用归属清除项目关联，重复选择项目费用保留已有项目。保存仍使用原有 `expenseAttribution`、`projectId`、`projectName` 字段，无后端或数据库变更。

审批查看的费用明细同样分开显示费用归属和项目名称，读取保存的项目快照，不发起项目查询或修改记录。手机沿用原布局，编辑时保留已有项目关联。

实现复用 `ExpenseAttributionFields.vue` 和平台选择器，`ExpenseLineItem.vue` 在填写和只读查看时使用同一归属组件。组件采用现有字段尺寸、12px 间距及 540px 容器断点。

验证记录：

- 前端 158 项测试及 Vite 构建通过。
- `expense-attribution.browser.mjs` 覆盖 1440／1024 桌面、390 手机及旧后端能力保护：两个字段位置、CRM 权限失败重试、搜索／分页／过期响应、键盘和 Escape 焦点、切换／清空、保存后重开、必填提示及只读详情。
- 构建、单元与浏览器日志：`/tmp/expense-project-fields-{build,unit,browser}-20261117.log`。
- 浏览器截图：`/tmp/expense-project-fields-20261117/`。
- 修改前源码备份：`backups/apps/maijie-expense/project-fields-preview-20261117-014022/`；写入前已核对 `/dev/sda` XFS 和指定 UUID。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。已于 2026-11-17 10:02:55（北京时间）正式发布，见 [发布记录](preview-release-20261117.md)。
