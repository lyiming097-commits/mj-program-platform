# 采购 App 页边距与列表分栏验收

日期：2026-10-28。桌面范围为宽度 ≥768px；手机端沿用原有布局。本次修改采购 App 前端、相关测试及验收记录，不部署。工作树中已有的筛选、BOM、账套和其他业务修改继续保留。

## 实现

- 通过桌面内容外壳的 `--procurement-page-padding: 7px` 统一所有页面的四边留白，采购任务、其他业务模块和设置页使用同一参数。手机端原有的 10px／12px 规则继续生效。
- 四个采购任务首页视图共用 `TaskListLayout.vue`。主视图标签、统计、内部分类、保存视图标签、筛选、筛选摘要及操作区均保持通栏；仅表格和结果栏参与详情分栏。
- 大卡片继续包裹页头和工作区。任务详情作为下方列表区域的独立面板，与表格内框并列；不占用或覆盖上方标签区域。五个二级工作区继续使用原有大卡片和独立抽屉。
- 宽度 >1200px 时保留左右分栏，详情默认占比 48%，鼠标拖动和键盘方向键可在 32%–60% 之间调整。768–1200px 时表格和详情上下排列，各自保留可操作高度。
- 布局样式集中在 `task-list-layout.css`，限定采购任务工作台。手机端使用透明包装保留原有列表滚动边界；视口变化不会重新挂载业务组件。表格保留内部横纵滚动，视图菜单继续可见、可点击。
- URL、视图偏好、API、业务模型和权限契约不变；详情与表单继续使用既有草稿离开保护、忙碌保护和焦点逻辑。

## 验证结果

- 前端单元测试：122/122 通过。
- 前端构建：通过；保留既有超过 500kB 的分包提示，本次未调整业务拆包。
- 专项边界检查：2/2 通过。覆盖 20 个页面入口在 1440×900、1024×768 下的四边 7px 留白及页面无横向溢出；四个首页视图打开详情、键盘调宽至 32%／60% 后，上方标签、统计和筛选区域的几何位置保持一致。
- 相关浏览器回归：一次串行执行 19/19 通过。覆盖九个任务工作区、全页面边距、直达／刷新／历史、视图及筛选、CSV、详情开关和调宽、菜单完整可点击、固定表头和列表滚动、草稿离开及忙碌保护、手机搜索和 767／768px 断点切换。这是本次相关集合，不代表整个 App 的全量浏览器测试。
- 截图内容及手机几何对照：42/42 通过。可见内容、控件、表头和行数一致，所有状态无页面横向溢出；390×844 的页头、标签、表格、详情及表单关键几何尺寸误差均不超过 0.5px。
- `18081` 真实开发入口：真实登录与岗位、九个任务工作区卡片、主要模块在两种桌面尺寸下的 7px 页边距、四视图的列表区域分栏、权限页、刷新、历史及三种宽度检查通过；连续 31 秒无循环重载，无页面脚本错误。核对过程未提交业务表单。
- `git diff --check -- apps/procurement-management`：通过。

日志：[单元测试](evidence/list-split/unit.log)、[构建](evidence/list-split/build.log)、[专项边界](evidence/list-split/focused.log)、[浏览器回归](evidence/list-split/browser.log)、[截图对照](evidence/list-split/compare.log)、[真实开发入口](evidence/list-split/live.log)。

## 截图与内容对照

以本轮开始时的完整工作树页面为基线，保留此前大卡片改造及正在进行的业务修改。四视图、五个二级工作区、任务摘要、来源详情、内部需求表单、采购需求表单和接单待办共 14 个页面／状态，分别在 1440×900、1024×768、390×844 下保存改造前后截图，各 42 张。

- [改造前截图](evidence/list-split/before/)与[内容清单](evidence/list-split/before/inventory.json)
- [改造后截图](evidence/list-split/after/)与[内容清单](evidence/list-split/after/inventory.json)
- 示例：[1440px 列表区域分栏](evidence/list-split/after/task-detail-1440.png)、[1440px 进度视图](evidence/list-split/after/progress-1440.png)、[1024px 采购计划](evidence/list-split/after/plan-1024.png)、[390px 进度视图](evidence/list-split/after/progress-390.png)
- 真实开发入口示例：[1440px 流程节点分栏](evidence/list-split/development-workflow-1440.png)、[1440px 进度视图分栏](evidence/list-split/development-progress-1440.png)、[1024px 采购计划详情](evidence/list-split/development-plan-1024.png)

截图使用固定时间 `2026-10-26T04:00:00Z`。中等宽度打开详情时，既有自动聚焦行为可能将卡片正文滚动至详情；上下排列及列表保留高度另由浏览器几何断言检查。

## 复验

从仓库根目录执行：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
node --test --test-concurrency=1 apps/procurement-management/frontend/tests/procurement.browser.test.mjs apps/procurement-management/frontend/tests/task-ui-layout.browser.test.mjs apps/procurement-management/frontend/tests/task-split.browser.test.mjs apps/procurement-management/frontend/tests/workflow-scroll.browser.test.mjs apps/procurement-management/frontend/tests/task-toolbar.browser.test.mjs
PROCUREMENT_UI_EVIDENCE_ROOT=apps/procurement-management/docs/evidence/list-split node apps/procurement-management/frontend/tests/task-ui-capture.mjs after
PROCUREMENT_UI_EVIDENCE_ROOT=apps/procurement-management/docs/evidence/list-split node apps/procurement-management/frontend/tests/task-ui-capture.mjs compare
npm --prefix apps/procurement-management/frontend run test:live
git diff --check -- apps/procurement-management
```

截图使用固定时间和隔离的原型对照数据；真实开发入口 `18081` 的核对只读，不提交业务表单。

此前的大卡片布局及原始截图保留在[大卡片验收](task-card-ui-acceptance.md)。任务详情的位置以本记录所述的列表区域分栏为准。
