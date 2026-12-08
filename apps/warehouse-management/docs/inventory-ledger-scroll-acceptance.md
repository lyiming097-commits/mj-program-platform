# 库存台账纵向滚动修复验收

日期：2026-11-10。范围：库存台账表格内部滚动与固定表头。

## 原因与修复

`InventoryReport.vue` 将旧的 `wm-inventory-ledger` 面板类用于 `WarehouseTableScroll` 滚动容器。旧面板样式的 `overflow: hidden` 覆盖了容器的原生滚动；实际表格高度超过可视区域，但滚轮无法改变 `scrollTop`。

在当前台账组件内明确使用 `overflow: auto`，保留既有高度约束、横向浏览和固定分页。纵向滚动恢复后，发现公共表头样式将筛选行固定在 `34px`，而当前标题行实际高 `49px`，导致重叠。现将整个 `thead` 固定，单元格采用正常布局，两行间距由实际高度决定。

变更位于 [InventoryReport.vue](../frontend/src/components/inventory/reports/InventoryReport.vue)，未修改共享组件、API、数据库或业务记账。

## 回归与结果

[inventory-ledger-scroll.spec.js](../frontend/tests/browser/inventory-ledger-scroll.spec.js) 在真实页面加载路径中隔离台账响应，提供 86 条确定数据，验证滚轮向下、向上、滚动到底、翻页、PageDown、横向方向键、表头及分页固定、整页无横向溢出。

修复前运行下列命令，失败于 `vertical mouse wheel must scroll the ledger rows`：预期 `scrollTop > 0`，实际为 `0`。

```bash
npx playwright test tests/browser/inventory-ledger-scroll.spec.js --grep '1440px' --reporter=line
```

修复后在前端目录执行：

```bash
npx playwright test tests/browser/inventory-ledger-scroll.spec.js tests/browser/inventory-column-filters.spec.js --grep 'scrolls vertically|sorting and export' --reporter=line
npm test
npm run build
```

| 检查 | 实际结果 |
| --- | --- |
| 浏览器专项及筛选、排序、导出回归 | 同轮 5 项通过，0 失败 |
| 滚轮与键盘、两页数据 | `1440×960`、`1024×768`、`2560×1398` 均通过 |
| 固定表头与筛选行 | 向下滚动后两行位置不变、互不重叠 |
| 固定分页与整页宽度 | 分页始终可见，整页无横向溢出 |
| 前端测试 | 354 项通过，0 失败 |
| 生产构建 | 通过；既有 xlsx 分块超过 500 kB 警告保留 |
| `python3 scripts/appctl.py check --skip-secrets` | 通过，验证 21 个 manifest；未检查 Secret |
| `git diff --check -- apps/warehouse-management` | 通过 |

## 真实数据复验与截图

通过本地 Gateway `127.0.0.1:18081` 使用真实登录及库存只读查询，当前公司共有 86 条台账，第 1 页 50 条、第 2 页 36 条。以下截图使用真实 API，未使用隔离台账响应。所有交互使用正常滚轮、点击和键盘，没有强制点击；本轮未新增、删除或更改业务数据，无验收业务记录需要清理。

| 桌面尺寸 | 第 1 页向下滚动 | 第 2 页滚动到底 |
| --- | --- | --- |
| 1440×960 | [截图](evidence/inventory-ledger-scroll/2026-11-10/ledger-scrolled-1440.png) | [截图](evidence/inventory-ledger-scroll/2026-11-10/ledger-page2-bottom-1440.png) |
| 1024×768 | [截图](evidence/inventory-ledger-scroll/2026-11-10/ledger-scrolled-1024.png) | [截图](evidence/inventory-ledger-scroll/2026-11-10/ledger-page2-bottom-1024.png) |
| 2560×1398 | [截图](evidence/inventory-ledger-scroll/2026-11-10/ledger-scrolled-2560.png) | [截图](evidence/inventory-ledger-scroll/2026-11-10/ledger-page2-bottom-2560.png) |

本次只验收台账滚动及相关筛选、排序、导出，不代替全 App 业务或后端回归；未提交或部署。
