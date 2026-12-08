# 任务详情摘要（2026-11-08）

状态：已通过统一前端预览验证，并经用户明确“部署”后于 2026-11-08 随 `text-mindmaps-20261108-v1` 正式上线。统一预览入口仍为 <https://oa.hzmaijie.com:4433/__preview/start?app=task-management>，后续改动继续先预览确认。

## 展示规则

- 正常打开详情时，负责人、开始日期～预计完成日期、状态合成一行；已完成追加实际完成日期，已终止追加终止日期。
- 负责人为空显示“待分配”。计划日期都空显示“未设置计划日期”；只有一个日期时明确标注另一日期未设置。
- 发起人、参与人、完整日期字段及完成确认默认收起。右侧小箭头可展开查看；只读用户也可展开，但不能编辑。
- 点击“编辑”自动展开完整字段，隐藏重复摘要；保存或取消后恢复摘要，再次打开或切换任务也默认收起。
- 任务标签始终独立一行显示，不随字段折叠隐藏；编辑继续使用原标签输入器。
- 复用现有人员气泡、状态色、日期格式和详情抽屉。摘要保持单行，极长内容只在摘要区域内横向滚动，不撑宽抽屉。

运行代码仅修改 `frontend/src/components/TaskWorkspace.vue`，没有后端、数据库、任务权限、保存协议或日期安排规则变更。

## 验证

- `npm run build -- --outDir /tmp/task-detail-summary-build-20261108` 通过，仅有既有包体积提醒。
- 新增 `tests/task-detail-summary.browser.test.mjs`，在统一预览已运行的任务 Vite 上验证默认摘要、标签常显、键盘展开、编辑自动展开、取消和保存后收起、只读、空值、单日期、完成／终止日期，以及 1180／1440／1920 窗口不溢出。
- `task-labels.browser.test.mjs`、`task-people.browser.test.mjs`、`task-save-responsiveness.browser.test.mjs`、`timeline-active-dates.browser.test.mjs` 均通过。人员测试展开完整字段后检查参与人，日期测试改为断言默认可见摘要。
- 全部业务 API 使用隔离拦截，未创建或修改生产任务。展开／收起操作不写入业务数据。
- 人工检查摘要、编辑态和窄窗口截图，字段与标签没有遮挡。

本地验证日志：`/tmp/task-detail-summary-preview-20261108.log`、`/tmp/task-detail-summary-browser-20261108.log`、`/tmp/task-detail-summary-regression-20261108.log`。组合日志中的摘要初次断言问题已修正，最终摘要结果以统一预览日志为准；同一组合中的标签和参与人两项通过。

截图证据：`/tmp/task-detail-summary-W8RSMj/`（`collapsed.png`、`editing.png`、`completed-1180.png`、`completed-1440.png`、`completed-1920.png`）。

正式发布已完成：以原 `queued-tree-20261107-v1` 冻结输入为基线，将本次详情摘要与文本脑图一并发布。详情摘要本身不需要数据库迁移或后端更新；本次同步的迁移 0071 属于文本脑图。正式域名上的摘要、编辑自动展开、标签常显及空值／结束日期流程通过隔离浏览器验证，截图 `/tmp/task-detail-summary-cmtruc/`。备份、镜像及验证日志见 [文本脑图发布记录](text-mindmaps-2026-11-08.md#正式发布记录)。
