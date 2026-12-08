# 设置界面 UI 优化验收

日期：2026-10-23。范围：仓储本地前端设置页及其浏览器回归；基于确认的“顶部分类＋内容工具栏”方案。

## 页面结构

- 基础参数只保留一个外层主面板；一级分类左对齐，参数概况入口位于同一行右侧。概况默认收起，在面板内按需加载，不使用浏览器持久化。
- 多项分类显示二级标签；盘点与调拨只有 `workRules`，直接显示作业规则，不显示重复标签。所有分类、配置项 ID 和 `group`、`tab`、`companyId` URL 参数保持兼容。
- 当前配置工具栏集中显示名称、公司范围和操作；说明合并成一段，保留字段作用范围、引用限制及期初导入风险。字段、参数和主数据保留现有业务组件及动作。
- 具体公司显示真实名称；汇总显示“全部公司 · 只读”及选择具体公司的文字说明。公司管理显示“全局维护”，继续遵循管理员权限。
- 主面板充满工作区；导航和工具栏允许换行，间距为 7px，保留平台圆角和焦点规范。宽表在内部横向滚动，字段/参数列表操作区在 1024px 下保持可见。
- 导航、工具栏、概况分别由 `SettingsNavigation`、`SettingsContentToolbar`、`SettingsOverviewPanel` 负责；设置页继续负责业务动作、公司范围及离开保护。

## 十三项设置清单

下表中的导航、名称、按钮、URL、无重复说明和布局均由 `settings-layout.spec.js` 在两个桌面尺寸逐项检查。业务写入通过真实 API，正常公司的已有配置不执行恢复默认。

| 分类 | 配置项 ID | 当前名称 | 工具栏操作 | 补充业务证据 |
| --- | --- | --- | --- | --- |
| 通用设置 | `materials` | 物料档案 | 导出、新增物料 | CSV；编辑冲突保留草稿及 Escape 离开保护 |
| 通用设置 | `companies` | 公司管理 | 新增公司 | 汇总范围仍可打开全局新增弹窗；取消不写入 |
| 通用设置 | `warehouses` | 仓库设置 | 导出、新增仓库 | 引用保护拒绝删除，确认框保留错误并防重复提交 |
| 通用设置 | `locations` | 库位设置 | 导出、新增库位 | 同码不同仓库的编辑、启停与删除正确定位 |
| 通用设置 | `barcodes` | 条码管理 | 导出、新增条码规则 | 验收公司新增规则、样张窗口、公司名称及打印记录持久化 |
| 通用设置 | `initialData` | 初始数据 | 新增期初库存 | CSV/XLS/XLSX 预览和确认；错误保留预览、清空确认及刷新持久化 |
| 仓储总览 | `overviewMetrics` | 看板指标 | 新增参数 | 既有参数组件与 `overviewMetrics` 映射保留 |
| 仓储总览 | `agingRules` | 库龄规则 | 新增参数 | 既有参数组件与 `agingRules` 映射保留 |
| 出入库管理 | `movementList` | 清单字段 | 恢复默认字段、新增清单字段 | 新增、编辑、显隐、排序、删除；验收公司恢复默认 |
| 出入库管理 | `movementProcess` | 流程规则 | 新增参数 | 既有参数组件与 `movementProcess` 映射保留 |
| 库存台账 | `query` | 查询条件 | 恢复默认字段、新增查询条件 | 新增、编辑、显隐、排序、删除；验收公司恢复默认 |
| 库存台账 | `inventoryRules` | 库存规则 | 新增参数 | 新增、编辑、启停、删除及真实模块归属 |
| 盘点与调拨 | `workRules` | 作业规则 | 新增参数 | 单项分类不渲染二级标签，刷新保持原配置项 ID |

## 状态与交互

- 分类及标签支持方向键、Home、End；切换复用原离开保护。导入预览拒绝切换时保持原标签，取消确认后归还焦点。
- 未确认导入预览下，公司切换及刷新均先触发离开保护；取消后保留原范围及预览。清空只丢弃未确认预览，确认前可取消，已保存余额保持不变。
- 概况仅展开时读取统计；加载、失败及成功分别展示。失败不显示零值统计，重试位于概况内，刷新后重新收起。
- 期初导入同时等待仓库资料与库存列表加载，资料未就绪时不能选择文件，避免首次进入时误报“仓库必填”。导入成功保留导入条数提示，刷新失败仍沿用需要重新加载的反馈。
- 修正提示容器的响应式数组传参，避免空白提示遮挡设置列表。弹窗和确认框继续使用既有焦点、遮罩、Escape、busy 和版本冲突处理。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 前端测试 | 197 项通过 |
| 前端构建 | 通过；保留既有 XLSX 分包体积提示 |
| 设置相关浏览器组合回归 | 22 项整轮通过，约 1.8 分钟；覆盖 1440×960、1024×768 |
| `appctl.py check --skip-secrets` | 通过，21 个 App manifest 与运行时模型有效；本命令跳过 Secret 文件检查 |
| 仓储范围 `git diff --check` | 通过 |

浏览器通过本地 Gateway `http://127.0.0.1:18081` 使用 Chromium 和真实 Auth/API；未使用强制点击。组合回归包括权限、十三项设置布局、概况故障重试、导航与未保存保护、字段/参数维护、期初导入、导出、主数据引用/版本错误，以及验收公司恢复默认与条码打印。

复现命令（平台根目录）：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/settings-ui-report \
  npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  tests/browser/settings-layout.spec.js tests/browser/settings-artifacts.spec.js \
  tests/browser/settings-controls.spec.js tests/browser/settings-failures.spec.js \
  tests/browser/settings.spec.js tests/browser/auth.spec.js \
  tests/browser/entries.spec.js tests/browser/entry-workflows.spec.js \
  --grep 'settings|real session|prototype list exports|location edit' \
  --output ../.runtime/settings-ui-results
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

## 截图与边界

截图保存在仓储本地 `.runtime/settings-ui/`：`materials-{1440,1024}.png`、`query-{1440,1024}.png`、`initialData-{1440,1024}.png`、`overview-{1440,1024}.png`。对应视口为 1440×960、1024×768。HTML 报告位于 `.runtime/settings-ui-report/index.html`。这些运行产物不纳入源码提交。

恢复默认和新条码规则只操作 `acui*`、名称以“仓储验收-设置UI-”开头的独立验收公司；其余写入使用 `warehouse-acceptance:*` 或 `AC-*` 标记的验收记录，不清理开发库、不重置正常公司的配置。两类字段的自定义项测试结束后移除自己的验收字段，原顺序保持。

本次不改变后端、数据库、权限策略或参数执行范围。已有参数分类共享表单的写入以库存规则为代表回归，其余类别逐项验证入口和映射；未声称逐一修改所有既有参数。实体打印机、纸张输出和移动端不在本次验收内。条码验证覆盖浏览器样张与真实打印登记，不能替代实体打印验收。
