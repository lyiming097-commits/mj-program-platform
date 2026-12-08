# 表头筛选箭头统一

2026-11-24 完成，已进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，尚未正式发布。

## 原因与实现

普通候选筛选原来使用 `ChevronDown` SVG，数值／日期范围及交期筛选使用文字 `⌄`；供应商物料表另有箭头右边距、输入留白和清空按钮尺寸覆盖，导致同一表头出现不同外观。

在共享 `PlatformPickerFrame` 增加可选 `chevron`，由外框统一绘制 SVG：14×14px、`--mj-text-muted` 颜色（回退 `#64748b`）、右侧 8px、垂直居中，触发器统一预留 30px。普通候选、单多选、数值范围、日期范围和交期筛选均使用该实现。供货物料表四处局部覆盖已删除，恢复共享输入间距及清空按钮尺寸。

普通候选有值时仍按原逻辑显示清空按钮；范围筛选仍在原面板内清空。未启用箭头的外框保持原行为。筛选条件、权限、API、数据库和业务数据不变，保留所有无关工作树更改。

## 验证

最终 7 项浏览器测试、15 项单元测试通过：

- 新增 `filter-chevrons.browser.test.mjs`：普通表格及供应商表格在 1440／1024／768px 下，六类筛选的 SVG 图形、14px 尺寸、颜色、右侧距离、垂直中心及 30px 留白一致；长文字、选中清空、禁用、加载及非选择外框回归通过，无页面横向溢出。
- `filter-inputs.browser.test.mjs`：4 项通过，覆盖三种桌面宽度的文字／范围筛选、清空、禁用、键盘、候选分页、失败重试及范围切换。
- `filter-controls-layout.browser.test.mjs`：2 项通过，覆盖库存筛选、单多选、范围应用／取消／清空、错误范围、嵌套日期、Esc 及焦点恢复。本次补齐其启动接口模拟数据，并将组件夹具改用 Vite 正常转换的入口，避免依赖固定预优化缓存路径而加载第二份 Vue。
- `table-filters.test.js`、`filter-ranges.test.js`、`prepurchase-document-filters.test.js`：15 项通过。
- 使用 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root <本次隔离源码> --out-dir <本次候选目录>` 构建通过。现有超过 500kB 分块提醒仍在，不影响本次构建。
- 已检查统一预览正在运行的 Vite 上游，确认共享外框、普通菜单、范围和交期组件及供应商样式均返回本次版本；未使用生产 API 模拟写入。

首次执行保留在 `browser.log`，其中新增测试的加载文案断言及旧布局测试夹具失败已分别修正，最终结果以 `chevrons.log`、`layout.log` 为准；原 `browser.log` 中 4 项输入筛选测试全部通过。

## 备份、证据与交付边界

写入前已核实 `backups/` 底层为 `/dev/sda`、XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

本次目录：`backups/apps/procurement-management/filter-chevron-20261124-023036/`。包含修改前源码、隔离源码、构建产物、差异、哈希及测试证据。`evidence/` 下保存测试日志、三种宽度截图、几何测量及 `preview-check.json`；原有布局测试截图位于隔离源码的 `apps/procurement-management/docs/evidence/filter-controls/`。

尚未完成：用户确认预览及后续统一正式发布；当前未切换线上镜像。不扩展其他应用的独立范围筛选，不新增手机业务功能。共享普通菜单沿用原行为，本次未逐个验收所有应用。

新增技术债务：无。临时妥协：无。后续建议：确认预览后按仓库现有流程，将采购待发布更改统一冻结发布。

## 追加：展开方向及旋转过渡

按后续确认，在共享外框中增加可选 `expanded` 状态，普通选项菜单、数值／日期范围和交期筛选均传入真实的 `open`。SVG 展开旋转 180° 朝上，收起恢复朝下，使用 150ms `ease` 过渡，尺寸、中心位置及留白保持一致。系统开启减少动态效果时，使用 `transition: none` 直接切换；原有有值时的清空按钮继续保留。

本次累计 9 个唯一浏览器场景通过，包含三种桌面宽度的方向、Esc、外部点击、再次点击、键盘展开、禁用关闭，以及 390px 共享菜单与减少动态效果检查；15 项相关单元测试及显式 `server.env.docker` 隔离构建通过。已查看展开态截图并核对运行中的统一预览组件与样式。

本次备份与证据位于 `backups/apps/procurement-management/filter-chevron-motion-20261124-024331/`，写入前再次确认指定新盘。`evidence/browser.log` 中原有 6 项布局／输入回归均通过；首次减少动态效果测试因将时长固定断言为 `0s` 而失败（平台全局时长为 `.01ms`），已改为验证不播放过渡，箭头 3 项最终结果见 `evidence/chevrons-final.log`。其他证据包括 `build.log`、`unit.log`、`arrow-expanded.png`、`preview-check.json` 及源码差异与哈希。

交付仍为统一预览，尚未正式发布；不改业务逻辑、API 或数据。新增技术债务及临时妥协均无，后续按既定预览确认与统一发布流程处理。
