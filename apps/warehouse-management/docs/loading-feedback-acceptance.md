# 加载与提交反馈验收

日期：2026-10-23

## 已实现行为

- `WarehouseLoadingState` 提供页面、面板、行内和按钮规格。请求开始后立即设置 busy/禁用语义，持续 200ms 才显示旋转图标，8 秒后补充耗时说明；减少动态效果时保留状态文字并停止动画。操作结果 Toast 固定显示在浏览器视口上方居中，不拦截底层操作，仅关闭按钮接收指针。
- 页面首次加载使用页面级反馈；同公司列表刷新保留表头、筛选、旧结果及滚动位置，并在分页状态区显示加载或失败恢复入口。首次加载失败不会伪装为空结果。
- 详情、候选、总览辅助信息、设置标签及导出使用局部加载状态，不卸载整个工作区。
- 业务动作区分 `submitting` 与 `refreshing`。写入成功后的刷新失败提供只读重载入口，不会再次执行写入；不确定结果继续复用原幂等键。
- 列表和总览读取失败不在后台自动重试；筛选焦点、联网及窗口回到前台不会抢先触发查询。用户通过明确的“重试”操作重读，成功写入后的已观察列表仍由 Gateway 正常刷新。
- 普通导出按钮长时间等待时显示耗时说明；业务提交由弹窗操作状态区提示“请勿重复提交”，按钮不重复播报。

## 验证结果

| 验证 | 结果 | 证据 |
| --- | --- | --- |
| 加载反馈单元测试 | 通过，前端单元测试共 197 项 | `npm --prefix apps/warehouse-management/frontend test` |
| 前端构建 | 通过；保留既有 XLSX chunk 体积提示 | `npm --prefix apps/warehouse-management/frontend run build` |
| 加载反馈浏览器专项 | 通过，`1440×960` 与 `1024×768` 各 3 项 | `.runtime/screenshots/loading-retained-list-1440.png`、`loading-retained-list-1024.png`、`loading-detail-1440.png`、`loading-detail-1024.png`、`loading-candidates-1440.png`、`loading-candidates-1024.png`、`loading-submitted-refreshing-1440.png`、`loading-submitted-refreshing-1024.png` |
| 六页页面回归 | 通过，5 项；覆盖六页布局/刷新/历史导航、表单焦点保护、IME 查询及库存筛选 | `.runtime/screenshots/{overview,inbound,outbound,inventory,operations,settings}-{1440,1024}.png` |
| 关联详情导航 | 通过，`1440×960` 与 `1024×768` 各 1 项 | `frontend/tests/browser/detail-navigation.spec.js` |
| 列表故障恢复 | 通过，两个视口各 2 项；瞬时失败仅在显式重试后读取，畸形响应不显示为空列表 | `frontend/tests/browser/list-recovery.spec.js` |
| 延迟加载与懒加载 | 通过，生产路由数据等待及业务弹窗首次使用均覆盖两个视口 | `frontend/tests/browser/loading-strategy.spec.js` |
| 加载相关浏览器整组回归 | 通过，26/26；覆盖 Auth/权限、页面、详情导航、列表恢复、加载状态、懒加载及失败草稿保护，含 `1440×960` 与 `1024×768` | `npm --prefix apps/warehouse-management/frontend run test:e2e -- tests/browser/loading-feedback.spec.js tests/browser/list-recovery.spec.js tests/browser/loading-strategy.spec.js tests/browser/pages.spec.js tests/browser/detail-navigation.spec.js tests/browser/auth.spec.js` |

加载专项覆盖了同公司列表失败后保留旧记录及只重试读取、详情与远程候选局部加载、减少动态效果、提交期间防重复操作、提交成功后刷新失败恢复，以及恢复不重放写入。浏览器写入仅使用标记验收数据。

## 尚未完成

- 全量浏览器套件仍没有整轮通过报告。本次尝试后在首批用例处停止：Auth 用例通过，`batch-operations.spec.js` 有 5 项失败、1 项中断、217 项未运行。失败包含验收候选 702/710 未出现在远程候选分页，以及其他入库/调拨用例仍按 `searchbox` 查找当前对话框的 `combobox` 控件；报告和错误上下文位于 `.runtime/browser-results/`。这些批量业务用例尚未在本轮修复或重新验收。
- `dialog-styles.spec.js` 仍有既有断言问题：它把组合选择器内部无边框的搜索输入当成有 1px 边框的独立控件，后续焦点颜色断言也未通过。本次未修改该样式或测试文件，需另行核对共享选择器焦点状态。
- 浏览器验收限定于 `1440×960`、`1024×768` 桌面尺寸；未记录移动端或实体打印验证，本专项也不覆盖这些范围。
