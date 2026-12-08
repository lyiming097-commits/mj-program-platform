# 详情固定区域与审批侧栏优化

日期：2026-11-12。状态：用户确认后于 2026-11-12 17:45（北京时间）正式发布，统一预览继续保留。

## 变更

- 桌面详情的流程条固定在抽屉顶部。报销总金额、单据类型、提交时间在费用内容滚动时保持可见。
- 宽抽屉采用左右独立滚动：左边查看费用和核对项，右边查看审批记录及操作；右侧标题保持可见。
- 抽屉不足 980px 时，费用和审批记录纵向排列，使用同一滚动区域；概览仍固定，审批历史可以完整滚动到达。布局规则仅在桌面视口（至少 768px）生效。
- 右侧采用纵向时间线，统一节点、状态、间距和意见块；长意见换行，当前审批操作集中在浅蓝边框区域。
- “费用类型”的列名与分类选框上下排列，继续复用共享 `PlatformTableFilterMenu`，保留分类清空、键盘选择及日期排序。
- 保留审批权限、核对要求、附件关联、问题标记、打印与未保存保护；未改后端接口或审批路由。

实现：`frontend/src/components/expense/ExpenseDetailDrawer.vue`。保留工作区此前的类型／说明拆列、必填校验、筛选排序及其他既有改动。

## 验证

- 前端 `npm test` 通过，`npm run build` 通过；构建仍有既有的大包体积提示。
- 浏览器回归 `frontend/scripts/detail-filter-sort.browser.mjs` 在 1440×960、1024×768、390×844 通过。
- 实际滚动超过 500px 后核对流程条和概览位置；宽屏审批区独立滚动不改变费用位置，标题固定，长意见无横向溢出。
- 单列滚动到末尾时概览仍固定，费用与审批记录不重叠；“去完成核对”定位到可见区域。
- 1440px 视口中实际拖窄抽屉至 640px，再拖回双列；历史记录可见，拖动不关闭详情。
- 原有 26 条费用回归通过：整单升序／降序／原序、分类与分页、同日及空日期、附件和问题标记关联、打印全部费用、关闭重开重置、个人详情入口。
- 手机保留原控件及原序，检查宽表格不会撑开页面、滚动复位后概览完整位于视口内；新增内容容器明确允许收缩，避免横向偏移。

所有浏览器登录和业务 API 均模拟，未读取或修改生产业务数据。未以真实用户在统一预览中操作报销单。统一预览服务为 `active`，健康检查返回 `ok: true`，且已运行迈杰报销预览。

构建及单元测试日志：`.runtime/expense-pinned-layout-build.log`、`.runtime/expense-pinned-layout-unit.log`。

截图目录：`.runtime/expense-pinned-layout-test/`，已人工查看宽屏固定区域、分类菜单、窄屏核对定位、640px 抽屉末尾审批记录及手机初始布局。截图为测试证据，不是回滚备份。

本机启动 Vite 后可复现：

```bash
PLAYWRIGHT_MODULE='/usr/local/python_env/mj_program/react_files/产品档案库/node_modules/playwright' \
EXPENSE_TEST_ORIGIN=http://127.0.0.1:17912 \
EXPENSE_TEST_ARTIFACT_DIR=/usr/local/mj_program_platform/.runtime/expense-pinned-layout-test \
node apps/maijie-expense/frontend/scripts/detail-filter-sort.browser.mjs
```

可用 `EXPENSE_TEST_WIDTHS=390` 单独复核手机；默认运行三种视口。

## 预览

[打开迈杰报销预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense)。使用原登录和业务权限，进入“待我审批”或“我的单据”查看详情。已有预览窗口刷新后读取新界面。

已与费用明细及退回交互更新一起部署正式镜像并更新入口；未执行真实单据审批或改写历史数据。

正式构建回归、上线校验、备份和回退说明见 [费用明细及退回交互发布记录](detail-improvements-release-20261112.md)。
