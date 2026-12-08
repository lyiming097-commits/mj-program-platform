# 共用表格空数据与加载占位居中

2026-11-24 已进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，尚未正式发布。

## 实现

采购 App 的 68 处 `DataTable` 调用统一使用独立占位层。空数据和加载文字在当前可见数据区水平、垂直居中，扣除真实表头、筛选行、分页和滚动条；横向滚动起点、中间、末端，分栏调整、窗口缩放和外层滚动后重新定位。

`useTablePlaceholder` 使用 `ResizeObserver`，将滚动和尺寸更新合并到动画帧；同时处理可视视口及祖先裁切。固定弹窗不受外层锁滚动页面的高度误裁切，`display: contents` 字段容器不参与裁切；抽屉展开动画结束后重新测量。状态结束及组件卸载时清理监听、观察器和动画帧。

占位采用表格后的零高度 sticky 锚点，不扩张滚动范围，原滚动容器、列宽、固定列、分页和表头键盘顺序保持原状。移除原来的 600px 宽度上限和流程节点局部修正，保留流程分组标题样式。小表格仍按自身内容高度显示，空间不足时提示可换行并独立滚动，按钮可通过键盘操作。

保留 `emptyText`、`simpleEmpty`、自定义空状态及按钮；加载优先，仅使用原文字，不增加动画。自定义表体自行展示，折叠全部分组不显示空占位。有数据时移除占位；只保留一处可访问状态及原加载声明。未增加公共参数、接口或数据库变化，未修改业务规则。

## 验证结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 新增共用占位浏览器测试 | 15/15 通过；1440×900、1024×768，另含 390px 窄屏 | `placeholder-final.log` |
| 可见区域几何测量 | 63 次；最大水平偏差 0px，最大垂直偏差 0px，均满足 ≤2px | [measurements.json](evidence/table-placeholder-20261124/measurements.json) |
| 预采购登记及筛选 | 11/11 通过，包含筛选清空、空结果、日期草稿、失败重试及提交保护 | `browser-verified.log` |
| 仓储预留表格 | 4/4 通过，含冻结列、分栏、键盘和横向滚动 | `browser-rerun.log` |
| 虚拟物料表 | 2/2 通过，含屏幕外定位、选择和草稿 | `browser-extended-final.log` |
| 供应商定向回归 | 5/5 通过，7 项未选中；含日期查询、历史导航、冲突留稿和共享表格默认行为 | `supplier-final.log` |
| 前端单元测试 | 423/423 通过 | `unit-final.log` |
| 显式生产配置隔离构建 | 通过；现有大于 500kB 分块提醒仍在 | `build-final.log`、[build.json](evidence/table-placeholder-20261124/build.json) |
| 统一预览资源及健康 | 组件、几何逻辑、样式和预览健康 HTTP 200 | [preview.json](evidence/table-placeholder-20261124/preview.json) |

专项覆盖宽表、自适应列宽、双行表头、固定左右列、分栏、父容器裁切、短数据区、内容自适应小表、加载→空数据→有数据、错误重试、清空按钮、动态自定义表体、折叠分组及卸载。使用真实到货跟进、待接收、备料中和共享详情抽屉组件；任务、供应商、结算及设置样式作用域均做几何检查。供应商／结算／设置的几何检查使用共用表格夹具，不等同于逐页业务全链路验收。

浏览器通过隔离测试数据运行，不向生产 API 写入。预览仍使用原生产 API、登录和业务权限；本轮没有真实用户登录态下的生产页面验收，也未逐一人工打开全部 68 处表格。

## 截图

- [流程节点 1440](evidence/table-placeholder-20261124/workflow-1440.png)、[流程节点 1024](evidence/table-placeholder-20261124/workflow-1024.png)
- [到货跟进 1440](evidence/table-placeholder-20261124/arrival-1440.png)、[到货跟进 1024](evidence/table-placeholder-20261124/arrival-1024.png)
- [窄分栏 1024](evidence/table-placeholder-20261124/split-1024.png)、[加载 1440](evidence/table-placeholder-20261124/loading-1440.png)
- [真实抽屉 1440](evidence/table-placeholder-20261124/drawer-1440.png)、[真实抽屉 1024](evidence/table-placeholder-20261124/drawer-1024.png)、[窄屏按钮](evidence/table-placeholder-20261124/narrow-390.png)

## 扩展测试边界

旧 `workflow-defaults` 套件 6 项在工作台挂载前失败；修改前副本定向复现同一启动失败。旧 `bom-layout` 3 项未打开 BOM 弹窗；修改前副本定向复现首项同一失败。旧供应商扩展套件另有 2 项失败：查找已变更的“查看／跟进”按钮、将文字筛选定位为 combobox；修改前副本均复现。上述结果没有计为通过，也未通过恢复旧入口、放宽权限或删除业务断言规避。按既有 `PM-TEST-003` 跟进，不能宣布全量浏览器套件通过。

本次已更新依赖旧占位 DOM 位置的测试定位，预采购文字筛选兼容现有输入角色；旧全应用 `plan-layout`、`range-filters`、`task-toolbar` 等启动夹具未在本次全面维护。专项以真实组件验证可见区与交互，本轮没有后端改动。

## 复现与交付

源码及日志目录为 `backups/apps/procurement-management/table-placeholder-20261124-024656/`，包括 `source`、`source-before` 和上述日志。写入前确认 `backups/` 位于 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`；未复制 Secret 或完整生产环境到前端。

在采购前端目录执行：

```bash
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
  node --test --test-concurrency=1 tests/table-placeholder.browser.test.mjs
npm test
```

在仓库根目录构建：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/apps/procurement-management/table-placeholder-20261124-024656/source
```

已完成代码、预览、截图和专项验证。尚未完成的是用户预览确认及后续正式发布。无新增业务实现技术债务或临时业务妥协；既有浏览器夹具维护为 P2，实际用户预览确认及统一发布为后续事项。保留无关工作树修改，未切换正式服务或执行迁移。
