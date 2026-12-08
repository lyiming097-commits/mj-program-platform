# 打印完善与工程收尾交付清单

当前验收入口：[打印完善与工程收尾验收](printing-engineering-acceptance.md)。本清单同时列出本轮已跟踪文件的修改和新增的必要实现，不包含本地运行产物。

本轮开始时工作树干净，起点提交为 `899a9be`，仅用于说明修改来源。该提交不是平台负责人指定的正式打包基线；本轮不自动提交、打包或部署。正式交付仍须由平台负责人指定真实基线。

以下路径均相对于 `apps/warehouse-management/`。

## 打印实现

| 文件 | 状态 | 职责 |
| --- | --- | --- |
| `frontend/src/utils/printing/documentData.js` | 新增 | 五类单据真实字段投影、纸张方向、按单位合计与列比例 |
| `frontend/src/utils/printing/documentView.js` | 新增 | 单据文本渲染、重复表头、明细、合计及签字区 |
| `frontend/src/utils/printing/styles.js` | 新增 | A4 纵横向、10mm 页边距、分页及毫米标签样式 |
| `frontend/src/utils/printing/window.js` | 新增 | 同步开窗、内容就绪、登记幂等及系统打印控制 |
| `frontend/src/utils/printing/labelData.js` | 新增 | 公司启用规则匹配、尺寸解析及有提示的类型回退 |
| `frontend/src/utils/printing/labelView.js` | 新增 | CODE128 SVG、静区、标签溢出校验及独立登记 |
| `frontend/src/utils/warehouseDocuments.js` | 修改 | 保留业务单据打印的原调用入口，组合打印模块 |
| `frontend/src/utils/warehouseFiles.js` | 修改 | 复用标签打印入口，保留现有文件导入与 CSV 能力 |
| `frontend/src/components/actions/WarehouseRecordActions.vue` | 修改 | 详情标签传入当前公司规则及原登记动作 |
| `frontend/src/pages/WarehouseInventoryPage.vue` | 修改 | 库存标签使用当前公司尺寸规则 |
| `frontend/src/pages/WarehouseSettingsPage.vue` | 修改 | 规则样张使用所选规则，尺寸不进入登记参数 |

## 加载与验证

| 文件 | 状态 | 职责 |
| --- | --- | --- |
| `frontend/src/components/common/lazyView.js` | 新增 | 异步组件加载、错误提示及保留当前 URL 的重新加载入口 |
| `frontend/src/App.vue` | 修改 | 六个业务页面及权限页按当前路由加载；全局公司选择移到左侧栏底部 |
| `frontend/src/styles/warehouse-company.css` | 修改 | 仓储本地侧栏容器及底部公司选择样式，不修改共享侧栏 |
| `frontend/src/pages/WarehouseMovementPage.vue` | 修改 | 来源抽屉、退货记录按需加载，关闭的来源抽屉不提前下载 |
| `frontend/src/components/movements/MovementSourceDrawer.vue` | 修改 | 抽屉中的退货记录统一按需加载 |
| `frontend/tests/printing-layout.test.js` | 新增 | 公司规则隔离、默认尺寸、纸张方向及精确数量合计 |
| `frontend/tests/browser/printing.spec.js` | 新增 | 五类 PDF、分页、条码软件解码、失败重试及页面加载回归 |
| `frontend/tests/browser/entry-workflows.spec.js` | 修改 | 分开验证盘点和调拨，保留业务断言 |
| `frontend/playwright.config.js` | 修改 | 完整真实业务用例统一 120 秒预算，控件限时保持 10 秒 |
| `frontend/tests/browser/support.js` | 修改 | 统一等待真实数据与异步页面就绪，提供显式刷新后等待；各测试上下文独立登录 |
| `frontend/tests/browser/companies.spec.js` | 修改 | 公司范围与失败刷新恢复后等待工作区就绪 |
| `frontend/tests/browser/auth.spec.js` | 修改 | 权限页冷加载完成后验证管理员及普通代理边界 |
| `frontend/tests/browser/latest-prototype.spec.js` | 修改 | 汇总只读的直接访问等待页面就绪 |
| `frontend/tests/browser/latest-outbound.spec.js` | 修改 | 销售刷新后等待页面就绪；调拨每次推进后等待下一步可办理，再断言库存 |
| `frontend/tests/browser/latest-receiving.spec.js` | 修改 | 采购刷新持久化检查等待工作区就绪 |
| `frontend/tests/browser/movements.spec.js` | 修改 | 完整入库流程刷新后等待就绪 |
| `frontend/tests/browser/operations.spec.js` | 修改 | 库存作业刷新后等待就绪 |
| `frontend/tests/browser/pages.spec.js` | 修改 | 六页刷新回归等待数据与异步页面就绪，验证公司选择位于左下角且工作区不再重复显示 |
| `frontend/tests/browser/prototype-gaps.spec.js` | 修改 | 实际记录及看板刷新后等待就绪 |
| `frontend/tests/browser/receiving-alignment.spec.js` | 修改 | 生产入库刷新后等待就绪 |
| `frontend/tests/browser/settings-controls.spec.js` | 修改 | 字段及参数刷新持久化检查等待就绪 |
| `frontend/tests/browser/settings.spec.js` | 修改 | 期初导入刷新后等待就绪 |
| `frontend/package.json` | 修改 | 增加仅用于测试的 CODE128 解码和 PNG 读取依赖 |
| `frontend/package-lock.json` | 修改 | 锁定测试依赖；沿用运行时依赖与 XLSX 解析器 |
| `scripts/measure_frontend.mjs` | 新增 | 通过本地 Gateway 真实会话测量生产构建入口和首屏实际加载量 |
| `scripts/run_browser_regression.mjs` | 新增 | 独立后台运行完整浏览器套件，保留日志、结束状态与退出码 |

## 后续演示主数据补齐

按用户后续要求，将原型最终六家公司、迈杰教育六个仓库及十三个库位固化为独立的本地演示资料初始化；不改变打印实现、接口或模型。

| 文件 | 状态 | 职责 |
| --- | --- | --- |
| `backend/warehouse_management_api/acceptance/fixtures/demo_catalog.json` | 新增 | 子模块固定版本的最终演示公司、仓库与库位数据 |
| `backend/warehouse_management_api/acceptance/demo_catalog.py` | 新增 | 只读预览、冲突保护、事务追加与新公司标准配置初始化 |
| `backend/warehouse_management_api/management/commands/seed_warehouse_demo_catalog.py` | 新增 | 本地 DEBUG 命令入口，显式 `--apply` 才写入 |
| `backend/warehouse_management_api/tests/test_demo_catalog.py` | 新增 | PostgreSQL 预览、幂等、引用保留、冲突及整批回滚测试 |
| `backend/warehouse_management_api/acceptance/catalog_cleanup.py` | 新增 | 本地非原型公司关联数据清理、主数据对齐及保留事实摘要校验 |
| `backend/warehouse_management_api/management/commands/cleanup_warehouse_demo_catalog.py` | 新增 | 默认预览，使用明确预览摘要执行授权清理 |
| `backend/warehouse_management_api/tests/test_catalog_cleanup.py` | 新增 | 独立 PostgreSQL 删除范围、权限保留、库存一致性与回滚测试 |

清理工具来自并行工作并原样保留；打印验收不执行其初始化或清理命令。执行历史见演示资料验收文档，完整后端测试另覆盖其隔离测试库行为。

## 保留的新版总览

用户确认并行总览修改已经结束，完整验收以以下新版实现为准；本打印任务未追加页面布局调整。

| 文件 | 状态 | 职责 |
| --- | --- | --- |
| `frontend/src/components/overview/OverviewSection.vue` | 新增 | 辅助信息可折叠外壳，保留键盘展开操作 |
| `frontend/src/components/overview/OverviewWorkspace.vue` | 新增 | 待入库、待出库、库存预警与库龄分析四页签主工作区 |
| `frontend/src/components/overview/OverviewSupportingPanel.vue` | 新增 | 默认收起的仓库占用、趋势与最近动态辅助面板 |
| `frontend/src/composables/overviewTabNavigation.js` | 新增 | 总览页签方向键及 Home/End 导航 |
| `frontend/src/styles/overview-workspace.css` | 新增 | 主工作区页签、任务行与分析区内部滚动 |
| `frontend/src/styles/overview-support.css` | 新增 | 紧凑辅助面板与内部页签样式 |
| `frontend/src/pages/WarehouseOverviewPage.vue` | 修改 | 组合主工作区和辅助面板，指标联动库龄分析 |
| `frontend/src/components/inventory/InventoryAgingPanel.vue` | 修改 | 总览紧凑模式，保留库存页原有分析与办理 |
| `frontend/src/styles/overview.css` | 修改 | 总览布局与紧凑工作区样式 |
| `frontend/src/styles/inventory.css` | 修改 | 紧凑分析分类金额与内部滚动 |
| `frontend/tests/browser/overview-layout.spec.js` | 新增 | 两种桌面尺寸的总览页签、辅助展开、键盘导航与汇总只读 |

## 文档更新

- `README.md`：当前验收入口及交付清单链接。
- `docs/demo-catalog-acceptance.md`（新增）：后续原型公司与仓库初始化的本地执行、数据保留及专项验证证据。
- `docs/overview-layout-acceptance.md`（新增）：总览信息收紧的交互、定向回归及截图证据。
- `docs/printing-engineering-acceptance.md`（新增）：本轮结果、体积对比、样张和实体设备未验证项。
- `docs/printing-delivery.md`（新增）：本文件。
- 以下文档仅添加历史阶段提示，原始验收结果保留：`docs/frontend-entry-acceptance.md`、`docs/latest-prototype-acceptance.md`、`docs/local-business-acceptance.md`、`docs/multi-company-acceptance.md`、`docs/prototype-gaps-acceptance.md`。

## 本地证据与排除项

`.runtime/printing/` 中保留 PDF、标签栅格图和预览截图；`.runtime/browser-report/` 保留浏览器报告，当前整轮因外部信号中断，不能作为整轮通过证据；`.runtime/screenshots/` 保留页面截图；加载测量为 `.runtime/loading-before.json` 与 `.runtime/loading-after.json`。这些文件用于本地复核，不纳入源码打包清单。实体打印机、真实纸张及扫描枪尚未验证。

不得交付 Secret、数据库及备份、上传文件、`node_modules/`、`dist/`、测试缓存或其他运行时产物。打印阶段没有后端源码修改，后续并行工作增加演示资料初始化、清理命令、服务、fixtures 和测试；没有模型、迁移、原型、其他 App、共享组件、根 Compose 或 Gateway 的修改。

可在仓库根目录复核清单：

```bash
git status --short -- apps/warehouse-management
git ls-files --modified --others --exclude-standard -- apps/warehouse-management
git diff --check -- apps/warehouse-management
```
