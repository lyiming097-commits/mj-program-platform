# 初始数据布局验收（历史记录）

> 本文记录旧版页面。2026-11-14 已在候选源码中移除此页面及 HTTP 导入命令，当前范围和待发布状态见 [移除初始数据设置](initial-data-removal-20261114.md)。

日期：2026-11-03。范围：“设置 → 通用设置 → 初始数据”的仓储前端布局。沿用平台规范的共享选择器、按钮、禁用提示、表格滚动和加载反馈，保留 7px 间距、既有字段、权限及导入流程。

## 调整内容

- 顶部只放仓库、下载模板和选择文件，导出当前仓库单独靠右。选择文件在尚无预览时使用主操作样式。
- “导入格式说明”默认折叠，可用鼠标或 Enter 展开，说明已有的文件、编码、单位、库位及成本要求。
- 当前库存与期初导入预览使用不同标题；当前列表明确显示“当前页 N 条”，总数继续使用服务端分页，不将当前页条数说成仓库总数。
- 预览显示文件名、总条数、校验通过／有误数量及尚未写入库存的说明。长文件名换行，不撑宽整页。
- 清空预览和确认导入仅在已有预览时出现，固定在预览底部。错误行保留具体原因，确认按钮禁用并显示说明。
- 表格填满剩余工作区，滚动限制在表格内；表头、物料编码、状态及底部分页／确认区保持可见。数量和成本右对齐，保留全部 14 列。
- 加载反馈放在表格内容区域，读取错误交由现有分页错误区展示；加载及错误期间不显示正常空库存提示。无仓库、空库存分别说明下一步。

未修改后端、公共 API、数据库、期初记账规则或开发库存。预览、确认、失败保留、清空确认、零成本二次确认和 App 级离开保护继续使用原有处理链路。

## 文件职责

| 文件 | 职责 |
| --- | --- |
| [InitialStockImportToolbar.vue](../frontend/src/components/settings/InitialStockImportToolbar.vue) | 仓库及文件操作、导出入口、按需展开的导入格式说明 |
| [InitialStockSettingsPanel.vue](../frontend/src/components/settings/InitialStockSettingsPanel.vue) | 当前库存／预览摘要、可滚动表格、错误行及固定确认区 |
| [warehouseSettingsCatalog.js](../frontend/src/data/warehouseSettingsCatalog.js) | 初始数据用途和当前库存的说明文案 |
| [WarehouseSettingsPage.vue](../frontend/src/pages/WarehouseSettingsPage.vue) | 原有文件读取、服务端预览／确认、未保存及忙碌保护；本轮未修改 |
| [initial-stock-layout.spec.js](../frontend/tests/browser/initial-stock-layout.spec.js) | 两种桌面尺寸的布局、下载、导入预览、失败和加载验证 |
| [initial-stock-layout-support.js](../frontend/tests/browser/initial-stock-layout-support.js) | 仓库、库存及期初命令的浏览器隔离响应 |
| [settings-layout.spec.js](../frontend/tests/browser/settings-layout.spec.js) | 设置分类与键盘回归；期初草稿用例改为隔离响应，避免依赖本地有效仓库 |

## 环境与逐项结果

Chromium 经本地 Gateway `127.0.0.1:18081`，使用真实登录；仓库、库存、预览及确认的专项数据通过浏览器隔离响应提供，期初命令不落开发数据库。场景使用明确标识的验收物料和文件，不使用强制点击。

| 入口／场景 | 条件 | 验证结果 |
| --- | --- | --- |
| 当前库存首屏 | 63 条隔离库存，每页 50 条 | 当前页显示 50，分页总数 63；下一页显示 13，不显示无预览的清空／确认按钮 |
| 表格内部滚动 | `1440×960`、`1024×768` | 表格内容区域高度超过 330px，表头和编码固定，分页不移动，无整页横向溢出 |
| 模板及导出 | 已选仓库 | 浏览器取得文件，模板含库存单位成本，CSV 包含第 63 条库存和公司列，未截断为当前页 |
| 导入格式说明 | 默认收起 | Enter 可展开，说明首工作表、文本编码及现有导入要求 |
| 预览及固定确认 | 选择有效的两行 CSV | 显示通过条数及未写入提示，仓库锁定，横向滚动不影响确认区 |
| 长预览 | 63 行 CSV | 纵向／横向滚动到底部仍可看到确认按钮和表头，最后一行可见，确认区位置不变 |
| 清空及设置离开 | 存在未确认预览 | 取消保留预览及焦点，确认清空才回到库存列表；未发送确认导入命令 |
| 公司切换及浏览器刷新 | 存在未确认预览 | 原有未保存确认生效，取消保留当前公司、文件及草稿 |
| 更换文件失败 | 隔离预览请求返回 503 | 保留原文件名及预览，显示具体失败信息 |
| 预览错误 | 隔离服务端行错误 | 显示错误条数、行内原因及底部修正说明，确认禁用，可重新选择文件 |
| 确认冲突及重试 | 首次 409，随后延迟成功 | 失败保留预览；请求中禁止重复提交、换文件及 Escape 离开；成功回到库存列表 |
| 全部公司／无仓库 | 无有效仓库响应 | 文件选择及新增只读；导出要求先选仓库，空区域说明原因 |
| 加载、503、重试 | 延迟库存读取后注入失败 | 表格内可见加载反馈，不出现误导空态；错误区重试成功恢复 50 行 |
| 其他设置与导航 | 13 个设置页签 | 两种尺寸的设置分类、键盘、URL 和只读范围相关回归通过 |

## 执行结果

在 `apps/warehouse-management/frontend/` 执行：

```bash
npm test
npm run build
npx playwright test tests/browser/initial-stock-layout.spec.js tests/browser/settings-layout.spec.js
```

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 前端测试 | 347 通过，0 失败 | [frontend-tests.txt](evidence/initial-stock-layout/2026-11-03/frontend-tests.txt) |
| 生产构建 | 通过；既有 xlsx 大于 500kB 分块警告保留 | [build.txt](evidence/initial-stock-layout/2026-11-03/build.txt) |
| 浏览器专项和设置回归 | 16 通过，0 失败 | [browser-tests.txt](evidence/initial-stock-layout/2026-11-03/browser-tests.txt) |
| 本轮变更文件空白检查 | 通过 | `git diff --check` 按本轮文件执行；新增文件另查行尾空白 |

浏览器日志中的 409／503 是主动注入的异常场景。本轮仅验证前端布局及原有交互契约，未重跑完整业务浏览器套件、真实期初写入或后端测试。仓储全范围 `git diff --check -- apps/warehouse-management` 检出并行修改中的 `frontend/src/data/api-actions/transfers.js` 行尾空格；该文件不属于本轮布局修改，予以保留，未将全范围检查记录为通过。

## 优化前后截图

截图采用同一组隔离验收仓库和库存。横向滚动后的截图展示右侧数量与成本，左侧物料编码保持固定。

| 画面 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 优化前库存列表 | [截图](evidence/initial-stock-layout/2026-11-03/before-list-1440.png) | [截图](evidence/initial-stock-layout/2026-11-03/before-list-1024.png) |
| 优化后库存列表 | [截图](evidence/initial-stock-layout/2026-11-03/list-1440.png) | [截图](evidence/initial-stock-layout/2026-11-03/list-1024.png) |
| 优化前导入预览 | [截图](evidence/initial-stock-layout/2026-11-03/before-preview-1440.png) | [截图](evidence/initial-stock-layout/2026-11-03/before-preview-1024.png) |
| 优化后导入预览 | [截图](evidence/initial-stock-layout/2026-11-03/preview-1440.png) | [截图](evidence/initial-stock-layout/2026-11-03/preview-1024.png) |
| 错误预览 | [截图](evidence/initial-stock-layout/2026-11-03/errors-1440.png) | [截图](evidence/initial-stock-layout/2026-11-03/errors-1024.png) |
| 长预览滚动到底部 | [截图](evidence/initial-stock-layout/2026-11-03/long-preview-1440.png) | [截图](evidence/initial-stock-layout/2026-11-03/long-preview-1024.png) |
