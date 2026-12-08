# 生产下发布局

2026-11-23 后续调整：独立“任务下发”表单及专用前后端代码已移除。当前从已保存生产任务单人工下达，以下是历史实现及验证记录；现行范围见[移除独立任务下发](remove-independent-production-issue-20261123.md)。

2026-11-11，桌面“下达生产任务”参照接单审批表单调整。使用现有 `BusinessDialog`，宽度限制为 980px 并随可用视口收缩；页头展示生产单号、当前明细数量和办理提示。正文为灰底滚动区域，生产工艺、生产领料分别放在白底紧凑分区，取消和确认固定在底部，失败信息独立显示于确认栏上方。

工艺按生产明细分组，物料名称与工艺维护入口同排；序号、工序选框、标准工时、上移／下移／移除操作分别对齐。原始标准工时只做显示格式化，不修改数值；增加工序、调整顺序和工艺单位异常阻断保持原逻辑。

领料使用完整表格，产品、材料、BOM 层级与编码分层显示，需求、已预留、已分配分别占列；耗用任务与总用料需求继续由用户明确确认。已选择数量随草稿更新，六位小数用料输入和原始来源签名保留。未选择材料时保留“不领用”说明；无候选时保留可正常下发的空状态。768px 桌面宽表在表格内部滚动，支持触控板、鼠标拖动和左右键，不拦截勾选及输入操作。

`WorkshopCommandDialog` 仅在桌面 `issue` 模式启用 `workshop-issue-dialog.css` 中的局部布局；`WorkshopIssueRoutes` 与 `WorkshopFeedingFields` 通过 `compact` 参数呈现紧凑字段。样式随组件明确加载，从采购直接下发也不依赖提前访问车间排单。其他办理模式和手机保持原有布局及入口。

本轮验证：

- `frontend/tests/workshop-issue-layout.browser.test.mjs` 5 项通过：1440×900、1024×768 的分区、列对齐和提交内容；工序增删排序、领料归属失效清除、选择数量；大量候选与长名称的正文滚动、错误及固定底栏、忙碌保护；768px 宽表键盘／拖动及复选框；390px 原五列表头和关闭操作。
- `frontend/tests/production-issue.integration.test.mjs` 7 项真实后端流程通过：批量登记后下发、逐项下发、正文直达、附件失败重试、取消保留草稿、提交失败／幂等重试与忙碌保护，以及桌面尺寸和手机原入口。
- `frontend/tests/task-production-orders.browser.test.mjs` 11 项入口与备料展示回归通过，`npm run build` 通过，仍有既有大包提示。
- 开发容器 18081 已确认返回新的组件、领料表和样式。浏览器验收采用内存 fixture 或自动清理的临时数据库和媒体目录，没有写入开发业务库。

截图位于 `docs/evidence/production-issue-layout/`：`default-1440.png`、`default-1024.png`、`selected-1440.png`、`selected-1024.png`、`long-1024.png` 和 `narrow-768.png`。真实后端入口截图为 `docs/evidence/production-direct-issue/confirmation-1440.png` 和 `confirmation-1024.png`。
