# 处理记录／历史记录专项深查

2026-11-21 后续处理：下述六项已修复，通过隔离 PostgreSQL 与浏览器专项验证，并按用户授权随 `task-acceptance-20261121-v1` 正式发布，见 [发布记录](task-acceptance-release-2026-11-21.md)。新增文档结构审计不追溯伪造旧操作；旧阶段无证据时仍保留未知。修复与最终全量证据见 [任务系统深查与修复](task-system-deep-audit-2026-11-21.md)。下文保留 11 月 20 日原审查事实和证据。

审查日期：2026-11-20。范围是当前工作区的处理记录、完整历史、文档节点入口、阶段展示、分页、图片交互、权限及未读。本轮仅审查与隔离复现，未修改业务代码、未发布、未写生产数据。

## 已确认问题

共六项：🔴 High 两项，🟡 Medium 四项。包括本次历史改版暴露出来的既有文档存储兼容问题，不把所有问题都归因于最后一次样式改动。

### 1. 🔴 High：文档节点的历史入口不兼容，直接返回 400

- 公司、部门、自定义树的任务位置已使用 `map:<document UUID>:<node ID>`。详情 `openNodeHistory` 原样提交这个位置；历史接口仍按整数解析 `nodeId`，并读取已退出实时权威的 `TaskTreeNode`。
- 隔离库中新建任务及引用后，两者用真实文档位置打开历史均返回 `400 INVALID_REQUEST / 任务节点ID格式错误`；同一任务不传位置可返回 200。日期位置走 `timeline` 分支，不属于这次复现的报错路径。
- 影响：用户能打开任务详情，却打不开其历史。现有组件测试只使用数字任务 ID，未覆盖真实文档位置。
- 代码：`frontend/src/components/TaskWorkspace.vue:11380`、`frontend/src/taskMapDocument.js:2`、`backend/task_management_api/task_views.py:9310`。
- 修复方向：增加文档位置解析及文档／节点／任务三者的权限和关联校验，再读取相应历史；不能仅丢掉 nodeId 来绕过位置权限。

### 2. 🔴 High：新文档中的移动没有进入历史记录

- 通过当前文档命令成功创建任务、创建目标文本节点，再把任务移动到该节点下，结构已保存、操作回执已生成，但任务历史总数仍为 1，未新增移动记录。
- 当前读取只合并 `TaskHistoryLog` 与 `TaskProcessRecord`；移动命令写入文档及 `TaskMindMapOperation`，没有对应可展示的审计条目。即使修好上一项入口，移动历史仍然缺失。
- 影响：无法从历史追溯谁把任务移到哪里，不符合“完整操作历史”的展示承诺。
- 代码：`backend/task_management_api/task_document_service.py:400`、`backend/task_management_api/task_history_feed.py:21`。
- 修复方向：在文档命令的同一事务中记录带文档和节点身份的结构审计，保留操作人、时间、来源和目标；查询时按当前位置权限过滤。不要直接把内部 undo 数据当历史公开。

### 3. 🟡 Medium：历史阶段不准确或错误显示“阶段未记录”

- 实际新建开始日期为空的任务，接口当前状态为 `not_started`；登记准备说明后，任务仍是待开始，但流程记录的 `toState` 返回 `processing`，两个记录面板都会显示“进行中”。写入只保存内部 `workflow_stage`，未保存当时按开始日期计算的实际展示状态。
- 另外，复制任务审计已在 `details.workflowStage` 保存阶段，但 `taskHistoryStage` 只读取流程记录、changes、details.before/after，漏读顶层字段。已完成任务的复制事件会显示“阶段未记录”。已用实际前端函数验证。
- 影响：历史阶段与当时任务状态矛盾，或者明明有证据却显示未记录。
- 代码：`backend/task_management_api/task_views.py:9580`、`backend/task_management_api/task_views.py:5812`、`frontend/src/taskRecordContent.js:37`。
- 修复方向：新增流程记录时保存当时实际状态快照；读取兼容已存在的顶层阶段字段。旧数据缺证据时保留未知，不能用今天的任务状态反填历史。

### 4. 🟡 Medium：并发新增记录时，历史分页可能提前结束

- 后端每页重新确定数据范围并用 offset 翻页；前端追加时按 ID 去重。如果打开历史后新增了一整页记录，第二页会重复第一页，前端因没有增加行数直接将 hasMore 设为 false。
- 后端以每页两条复现：第一次返回 `[6,5]`，新增两条后第二页仍返回 `[6,5]`，但后端 `hasMore=true`、总数为 7。浏览器按真实每页 50 条复现，重复页后“加载更多”消失，后面的旧历史无法继续读取。
- 少量新增不必然触发完全停止；明确触发条件是追加页没有带回新 ID。刷新后可重新读取，不是数据库记录丢失。
- 代码：`backend/task_management_api/task_views.py:9349`、`backend/task_management_api/task_history_feed.py:42`、`frontend/src/components/TaskHistoryDrawer.vue:340`。
- 修复方向：首屏固定审计／流程上界并在后续页传回，或使用稳定游标；不能把“本页全重复”直接认定为已经读完。

### 5. 🟡 Medium：处理记录第二页失败，会隐藏已加载的第一页

- 第一次加载成功后，模拟“加载更多”返回 503。记录仍在组件内存中，但共享的 errorMessage 使模板只渲染错误区域，前面已经显示的人工记录全部消失。
- 重试按钮重新加载第一页，而不是只重试失败页。用户会误以为已有记录丢失，阅读位置也被打断。
- 代码：`frontend/src/components/TaskProcessPanel.vue:154`、`frontend/src/components/TaskProcessPanel.vue:238`。
- 修复方向：初次加载错误与追加页错误分开保存；追加失败时保留现有列表，在列表底部重试当前失败页。历史抽屉已有相同模式，可保持一致。

### 6. 🟡 Medium：处理记录图片预览的焦点会被底层详情抢走

- 在真实使用的 `PlatformDetailDrawer → TaskProcessPanel → TaskRecordContent` 组合打开图片后按 Tab，焦点跳回详情里的“打开历史”按钮，没有留在图片预览。
- 此时再按 Escape，会关闭任务详情和图片，而不是只关闭图片。历史抽屉单独的图片测试通过，不能覆盖处理记录嵌在任务详情中的场景。
- 原因：处理记录没有把 `preview-change` 向任务详情传递，底层详情的全局 Tab 焦点限制仍在运行。
- 代码：`frontend/src/components/TaskProcessPanel.vue:253`、`frontend/src/components/TaskWorkspace.vue:14826`、`packages/platform-ui/src/PlatformDetailDrawer.vue:43`。
- 修复方向：图片预览打开时暂停父详情的焦点／Escape 处理，关闭后恢复到原图片；补真实嵌套情况下的 Tab、Shift+Tab、Escape 测试。

## 验证与边界

- 隔离 PostgreSQL：25 项现有相关回归和 4 项缺陷复现场景通过。复现测试通过表示确认了上述缺陷，**不表示缺陷已修复**。
- 浏览器：原历史和未读的两条完整场景通过；另外三个专项场景验证了图片焦点、追加失败隐藏、重复页截断。
- 前端现有相关单元测试：5 项通过。复制事件阶段由实际函数另行执行确认。
- 核查范围内，现有跨任务流程 ID 防泄露、无权访问拒绝、只读代看、个人显式全部已读、无内容完成时间以及富文本净化回归未见失败。这不等于全系统零漏洞。
- 使用隔离临时数据库、模拟组织身份与浏览器 API 拦截，没有修改生产任务或已读状态。临时 PostgreSQL 容器及内存测试数据已清理。
- 没有修改业务代码，因此没有重复生产构建或部署。本轮新增的仓库文件仅为本审计报告。

证据：

- `/tmp/task-history-deep-audit-postgres-20261120.log`
- `/tmp/task-history-deep-audit-browser-20261120.log`
- `/tmp/task-history-deep-audit-regression-browser-20261120.log`
- `/tmp/task-history-deep-audit-unit-20261120.log`
- 复现脚本：`/tmp/task_history_audit_20261120.py`、`/tmp/task-history-browser-audit-20261120.mjs`

建议修复顺序：文档历史入口 → 补结构审计 → 阶段准确性 → 分页连续性 → 网络失败状态 → 图片嵌套焦点。
