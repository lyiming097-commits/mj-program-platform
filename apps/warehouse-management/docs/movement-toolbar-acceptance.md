# 出入库紧凑工具栏验收

日期：2026-10-28。

本轮调整入库、出库页面的工具区布局及其浏览器测试，继续使用原有真实 API、筛选、排序、选择与业务动作。其他页面工具栏、共享组件、后端和记账规则不在本轮布局修改范围内。

## 入口与结果

| 入口／条件 | 实际结果 | 验证依据 |
| --- | --- | --- |
| 入库、出库常规来源视图 | 第一排为业务页签和扫码、导出、新增；第二排为视图、清空筛选、批量与展示工具 | 两页、两种尺寸的工具栏几何及截图 |
| 1440×960 | 常规状态为两排，每排 32px；单层内边距、行间距和控件间距均为 7px | `movement-toolbar.spec.js` |
| 1024×768 | 功能组自然换行，工具不裁切，无整页横向溢出；表格继续填满剩余高度并内部滚动 | 工具栏几何、表格与长单号回归 |
| 实际记录及不同批量类型 | 入库五类、出库四类的类型、阶段、已选数量及办理按钮持续显示；无选择时保留禁用与原因提示 | 批量类型／阶段切换及禁用反馈回归 |
| 出库办理条件加载或失败 | 状态及重试显示在独立状态行；无内容时不占该行 | 延迟／失败／重试测试 |
| 字段设置 | 字段勾选立即生效且菜单保留；高级字段展开为独立开关，不覆盖字段勾选 | 连续勾选与重新打开测试 |
| 排序设置 | 入口展示当前规则；浮层内保留字段、方向及恢复默认；继续使用现有排序请求和作用域记忆 | 排序请求参数、列表列对齐及原有排序测试适配 |
| 字段／排序浮层 | 共用本地外壳并 Teleport 至 body；边缘避让、一次只开一个、外部关闭、Escape 归还焦点、Tab／Shift+Tab 离开均正常 | 两种尺寸键盘及嵌套共享选择器回归 |
| 采购退货 | 保留独立查询、重置及结果导出；不出现不适用的批量、字段和排序工具 | 退货视图入口测试 |
| 全部公司 | 保留只读限制和不可操作说明，不根据记录归属绕过限制 | 只读按钮及提示测试 |

布局与浮层分别由 `MovementListToolbar.vue`、`MovementToolbarPopover.vue` 负责；字段和排序仍通过事件连接页面状态。批量控件及状态行按业务域拆分，未把业务状态转移到通用布局组件。

## 测试与证据

- 前端单元及静态测试：268/268 通过。
- 生产构建通过；保留既有 Excel 解析器 chunk 大小提示。
- `appctl.py check --skip-secrets`：首次校验 21 个 manifest 通过；收尾复查时，工作树中并行新增的采购协作 worker 配置触发跨 App 服务依赖校验，当前未通过。具体为 `app.manifest.yaml` 中 `warehouse-management-procurement-worker` 的 `depends_on` 包含 `procurement-management-backend`，报错 `depends on service(s) outside the app`。该配置不属于本轮布局改动，已保留并行修改，未通过更改部署配置来绕过检查。
- 仓储范围 `git diff --check` 通过。
- 显式测试夹具模式下，新增工具栏用例 10/10 通过。夹具仅在 `WAREHOUSE_TOOLBAR_FIXTURES=1` 时启用，拒绝仓储写请求；运行时页面没有模拟数据回退，浏览器测试默认仍使用真实 Gateway/API。
- 真实 Gateway 下，相关浏览器回归本轮为 27/28 通过。唯一中断项为 1024px 出库工具栏：本地后端文件重载时，会话接口返回 502，页面未能进入。服务恢复后，原用例不改断言单独复验 1/1 通过；28 项均取得通过证据，但不将这两次运行记为一次 28/28 整轮通过。

真实 Gateway 整轮报告保存在 `.runtime/compact-toolbars-20261028/gateway-run-report/index.html`，结果及中断截图在同目录的 `gateway-run-results/`。单项复验报告在 `gateway-recheck-report/index.html`，结果在 `gateway-recheck-results/`。测试中的列表失败和办理条件失败为显式注入，用于验证保留数据及重试状态，不是业务写入失败。

截图保存在本地 `.runtime/screenshots/`，不提交业务数据或构建产物：

| 尺寸 | 入库 | 出库 | 批量换行 |
| --- | --- | --- | --- |
| 1440×960 | `movement-toolbar-inbound-1440.png` | `movement-toolbar-outbound-1440.png` | `movement-toolbar-batch-wrap-1440.png` |
| 1024×768 | `movement-toolbar-inbound-1024.png` | `movement-toolbar-outbound-1024.png` | `movement-toolbar-batch-wrap-1024.png` |

## 复验命令

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management

# Gateway 与 Auth 开发登录可用时，默认读取真实 API。
npm --prefix apps/warehouse-management/frontend run test:e2e -- movement-toolbar.spec.js

# 本轮相关的只读浏览器回归；不运行包含业务提交的完整套件。
npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  movement-toolbar.spec.js movement-table-alignment.spec.js picker-toggle.spec.js \
  filter-control-styles.spec.js filter-control-height.spec.js \
  loading-feedback.spec.js disabled-action-feedback.spec.js \
  --grep 'compact movement toolbars|warehouse filters and selects|date period selectors|warehouse list header|movement columns align|long document numbers|warehouse table filter choices|all warehouse picker types|query retains rows|loading locks explain'

# 可选：隔离后端可用性，仅检查工具栏 UI；仍使用现有 Auth 登录。
WAREHOUSE_TOOLBAR_FIXTURES=1 npm --prefix apps/warehouse-management/frontend run test:e2e -- movement-toolbar.spec.js
```

本轮页面通过现有 Gateway 检查，静态资源固定使用本地生产构建预览（`WAREHOUSE_E2E_PREVIEW_URL=http://127.0.0.1:18109`），避免前端热更新干扰。预览服务可在仓储 `frontend/` 下执行 `./node_modules/.bin/vite preview --host 127.0.0.1 --port 18109 --strictPort` 启动。

本轮没有确认收货、质检、出入库等业务写入，不代替完整业务回归或实体打印验收。
