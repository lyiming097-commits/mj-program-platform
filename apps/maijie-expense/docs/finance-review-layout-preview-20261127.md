# 财务复审与部门审核布局统一（预览）

2026-11-27。按 mj-platform-standards 的桌面表格规范，统一预览已更新，尚未正式发布。

## 问题与修改

此前仅共享了列定义，复审另有单元格内边距、字号、边框和右侧固定列样式。窄金额列被额外内边距挤压，合计数字换行；右侧已阅/详情覆盖费用承担人等内容。

- 桌面部门负责人审核与财务复审共用 `expenseApprovalTable.css`：同列宽、12px 表头、13px 正文、相同边框和紧凑间距、单元格垂直居中。
- 金额表头、合计和汇总值保持单行，继续按原列配置分配宽度。
- 已阅和详情与部门审核一样参与整表横向浏览，移除复审专用的右侧覆盖层；横向拖动、键盘浏览及内层发票独立滚动保留。
- 表头跟随抽屉滚动使用同一个 `useExpenseTableHeading`，切换节点或关闭详情时清理监听与观察器。
- 同费用类型合并、所有原审核字段、原承担金额、展开明细及权限约束保持原行为。共同样式只应用桌面审核主表，并用直接子元素选择器隔离内层发票表。

## 验证

- 14 项前端单测通过。
- 统一预览 22 个、标准隔离构建产物 22 个浏览器场景通过，共 44 个。
- 新布局检查覆盖截图宽度 1732、1440、1024：逐列比较两种审核界面的列宽、字体、行高规则、边距、对齐、边框及定位；合计 ¥3,078.82 / ¥3,018.13 / ¥60.69 / ¥3,220.24 均为单行；横向滚动后相邻列没有覆盖。
- 600px 高度验证抽屉滚动时表头跟随可见区域；节点切换后恢复原审核布局。
- 回归包括发票详情、已阅/问题原 ID、批量、保存失败重试、跨事项/科目/部门/项目、附件、管理员节点只读与未保存保护，以及手机原界面。
- API/WebSocket 全部 mock，未写入生产报销数据。预览长回归中遇到页面模块首载超时；补充首载截图、页面错误与请求诊断后重跑通过。构建产物全部场景通过。
- 显式 `server.env.docker` 的标准构建通过，保留既有大分块提示。

## 候选与证据

- 继承：`backups/apps/maijie-expense/finance-review-columns-preview-20261127-014150/source`。
- 本轮：`backups/apps/maijie-expense/finance-review-layout-preview-20261127-015317/`，位于已确认的 `/dev/sda` XFS 新盘。
- `source/` 为完整待发布候选，`dist/` 为构建产物；`scope.json`、`preview.patch`、`source-hashes.json`、`preservation-check.json` 和 `verification.json` 记录范围与证据。
- `browser-layout-preview/` 与 `browser-layout-build/` 保存部门审核、复审、横向滚动后的截图和布局检查结果。此前测试失败截图归档到 `superseded-test-artifacts/`。
- 预览入口：https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense
