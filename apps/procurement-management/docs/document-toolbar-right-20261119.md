# 单据制作页头控件右对齐

> 发布状态更新：2026-11-19 15:44:22（北京时间）已随 `all-pending-20261119-072403` 正式上线。下文开发阶段的“仅预览／未发布”和发布待办为历史状态，以[正式发布记录](deployment-all-pending-20261119-072403.md)为准。

2026-11-19，桌面采购、委外“单据制作”的搜索、刷新和导出改为紧邻的一组，整体靠右排列。

原先待制单专用筛选及制单按钮在已制单视图隐藏后仍保留原位置，导致搜索与刷新之间留下大段空白，右侧导出也没有对齐页头边缘。现将待制单专用控件移至公共控件左侧，窄桌面时放在下一行；搜索、刷新、导出始终同一行，保持 36px 高度及现有 7px 间距。左侧工作区页签与公共控件顶端对齐，导出右边缘对齐页头内边距。

隐藏的待制单控件继续保留必要槽位，切换视图、加载、选择及筛选时页头、搜索、按钮、二级页签和表格位置保持稳定。仅调整桌面布局，复用原禁用说明、请求、权限和导出行为；手机布局保留。

验证结果：

- 原工具栏浏览器基线 5/5 通过；最终回归 8/8 通过，覆盖 1440×900、1024×768 下采购的两种后端能力、委外，以及 768×768 的窄桌面与 390×844 手机。
- 实际尺寸断言检查搜索/刷新/导出的同排、间距、右边缘、统一高度、视图切换及加载不跳动；检查表头筛选保留、负责人键盘选择、已制单隐藏控件不可聚焦，以及搜索→刷新→导出的键盘顺序。无页面横向溢出或浏览器脚本错误。
- 已查看桌面截图；手机待制单、已制单截图与修改前逐像素一致。
- 冻结源码后显式使用 `server.env.docker` 执行 `scripts/frontend-release.py build --app procurement-management --source-root … --out-dir …`，构建通过，保留既有大分块提示。浏览器使用隔离模拟 API，没有写入生产业务数据；本轮未重复后端或全量单元回归。
- 统一前端预览的组件及样式请求均为 200，包含本次布局；目标源码与冻结副本哈希一致。

截图：[修改前 1440](evidence/document-toolbar-right-20261119/before-fixed-made-1440-true.png)、[委外 1440](evidence/document-toolbar-right-20261119/right-made-outsource-1440.png)、[委外 1024](evidence/document-toolbar-right-20261119/right-made-outsource-1024.png)、[待制单 1024](evidence/document-toolbar-right-20261119/fixed-pending-1024-true.png)、[手机](evidence/document-toolbar-right-20261119/fixed-pending-mobile-390.png)。尺寸记录见同目录 `fixed-measurements.jsonl`。

备份、冻结源码、产物及完整日志：`backups/apps/procurement-management/document-toolbar-right-20261119-063619/`；最终日志 `final-browser.log`、`final-build.log`。写入前已确认备份路径位于 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，未正式发布。无新增技术债务或临时业务妥协，保留其他未发布修改；剩余 P1 为用户确认预览后的统一正式发布与上线核验，既有债务保留。
