# 任务节点状态位置

2026-11-23：统一前端预览，尚未正式部署。

按截图将标题右侧的状态气泡移到下方，和短期／长期、日期处于同一行：状态贴左，周期与日期保持靠右。负责人和来源位置保持。共享 `MindMapNode` 的普通态、编辑态、任务池及宽度测量一起调整；公司／部门列表原先隐藏的重复状态继续隐藏，不修改阶段、接收、日期及权限规则。

验证：前端构建通过；元信息显隐、日期编辑与跨日倒计时、任务池两种保存流程、公司／部门列表共 5 项现有浏览器测试最终通过。倒计时测试原本在搜索过滤后检查被隐藏任务，已先清空搜索再检查跨日更新；未更改业务代码。临时浏览器检查普通树和任务池的状态左边缘、同一行及无溢出通过，未新增持久化测试。

所有浏览器业务接口使用模拟数据，没有生产写入。任务管理为桌面端应用，本次未涉及手机页面。

证据：

- 构建：`/tmp/task-status-row-preview-20261123/`
- 元信息：`/tmp/task-metadata-visibility-SJN7L7/`
- 日期最终验证：`/tmp/task-inline-deadline-WBHOk8/`
- 任务池：`/tmp/task-pool-browser-IIdpAZ/`、`/tmp/task-pool-browser-q6NcYf/`
- 列表：`/tmp/task-view-board-browser-dXDOo5/`
- 状态布局截图：`/tmp/task-pool-browser-d1bP8t/pool-status-left.png`、`/tmp/task-pool-browser-d1bP8t/tree-status-left.png`
