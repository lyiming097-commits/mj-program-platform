# 备料区块折叠

桌面备料节点的“备料操作”“仓储备料事实”“关联合同”“关联生产任务”均默认展开，可分别点击标题收起或展开，也支持 Enter 和空格键。收起后保留标题、原有数量及备料进度，互不影响。

四处共用 `PreparationSection.vue`，使用原生 `details/summary`。折叠不卸载正文，不触发业务请求或重置表格状态；局部数据更新不会强制展开。重新进入节点时默认展开，手机保持原有布局及交互。

2026-11-10 验证通过：

- 前端 `npm run build`。
- `task-production-orders.browser.test.mjs`、`contract-inbound-progress.browser.test.mjs`、`preparation-progress.browser.test.mjs` 共 11 项浏览器回归。
- 1440、1024px 桌面独立折叠、键盘操作、数据更新保留开合状态、折叠后高度减少、展开后原有操作可用；760、400px 分栏无页面横向溢出。
- 390px 手机保留原布局及合同、预留操作入口。

隔离浏览器使用测试数据，无开发库数据写入。截图为全部收起后的 400px 分栏：[1440px 桌面](evidence/preparation-folds/desktop-1440.png)、[1024px 桌面](evidence/preparation-folds/desktop-1024.png)。
