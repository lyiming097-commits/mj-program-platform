# 采购合同打开后保留来源界面

后续桌面入口已改为[直接打开统一合同表单](contract-window.md)，本页父页面与草稿保护规则继续生效。

验证日期：2026-11-05。范围：采购 App 桌面任务分栏、任务抽屉及备料登记中的采购合同入口。

## 原因与处理

- 原合同入口清空 URL 中的 `task/node/item/inbox`，任务详情随之卸载。桌面改为只更新 `purchase`，关闭后返回原任务、节点和筛选状态。
- 原零部件入口查看既有合同时调用 `discard()`。移除这次销毁，父表单挂起但继续保存草稿。首次制作采购单成功后保留来源登记，并进入该登记的编辑状态，后续更正不会重复创建登记或采购单。
- 原合同编辑取消调用全页未保存确认，确认放弃会清理整个采购工作台。增加弹窗级清理回调，只清理当前合同表单；离开整个页面仍使用原有全页保护。
- 合同使用共享详情抽屉，在采购 App 桌面使用现有弹窗层级，挂起下层任务、备料表单和 BOM，避免 Esc 和焦点处理同时作用于下层。
- 仅改变 `purchase` 的浏览器历史导航使用当前合同表单的保护范围，保留父表单草稿。移动端沿用原有入口和导航行为。

相关状态集中在 `frontend/src/composables/usePurchaseOverlay.js`。

2026-11-05 补充修复“查看采购单”被遮挡：合同窗口的 Teleport 锚点先于备料窗口创建，两者原本同为 170 层，后出现的备料窗口会覆盖合同。桌面合同及其遮罩现在统一使用 175 层，低于选框菜单的 180 层和确认框的 220 层。回归同时核对实际层级和点击命中；不能只检查可见性或 `elementFromPoint`，因为下层窗口的 `inert` 会阻止指针命中，却不会阻止其绘制遮挡。手机端层级不变。

## 验证

使用 `realApiEnvironment` 创建隔离数据库、附件目录和测试身份；测试结束自动清理，没有写入开发业务库。

- 本次遮挡修复：合同上下文专项 3 项、统一合同桌面与手机入口专项 1 项均通过，前端构建通过；开发容器 `18081` 内嵌页面的只读重放验证两份既有采购单以及 1440×900、1024×768 布局，业务快照和临时诊断文件已清理。
- `PROCUREMENT_TEST_PYTHON=/home/silas/mj_program_platform/.local/venvs/procurement-management/bin/python node --test --test-concurrency=1 tests/contract-context.integration.test.mjs`：4 项通过，覆盖分栏、抽屉、既有合同查看/编辑/保存、父表单草稿、合同未保存确认、首次制单及登记更正不重复建单、Esc 与浏览器历史。
- `tests/approval-refresh.integration.test.mjs`：2 项通过。
- `node --test --test-concurrency=1 --test-name-pattern='离开确认|跨桌面手机断点' tests/settings-layout.browser.test.mjs`：2 项通过，覆盖原全页放弃保护和桌面/手机切换。
- `npm test`：210 项通过。
- `npm run build`：通过；仍有现有的大包体积提示。
- `tests/parts-purchase-form.integration.test.mjs`：布局及手机回归通过；附件历史测试在第 152 行失败。该测试仍断言备料登记附件位于 `taskFlow.records.purchase`，而当前聊天投影已只返回聊天消息。历史登记前端也仍从该聊天集合取附件，这是本次额外发现的独立显示问题，未在本次合同上下文修复中修改。

父表单恢复截图：`/tmp/procurement-contract-parent-restored.png`。
