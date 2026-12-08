# 单据制作工具栏顺序调整

2026-11-20（北京时间），按确认的方案调整桌面采购和委外共用的单据制作工具栏。

顺序为“登记范围 → 采购负责人 → 搜索 → 刷新 → 导出全部 → 制作采购单／委外单”。制作按钮放在最右侧，保留蓝色主操作。全部控件高 36px，操作间距 8px；负责人选择框为 144px，制作按钮为 128px，搜索框保持 190px。宽桌面一行排列，窄桌面上行筛选、下行搜索与操作，并向右对齐。

桌面 DOM 顺序同步调整，Tab 顺序与显示一致。桌面导出按钮缩短为“导出全部”，悬停说明及可访问名称仍为“导出全部匹配记录”，导出范围与请求不变。手机继续显示原长文案及原控件顺序。已制单视图保留不可聚焦的隐藏槽位，以维持搜索、操作及表格位置，不因切换发生跳动。

验证：修改前基线 8/8；最终隔离浏览器 8/8 通过，覆盖 1440×900、1024×768、768×768 桌面和 390×844 手机。检查采购、委外、旧后端能力兼容、控件次序与高度、8px 间距、右边缘、筛选及选择、加载、视图切换、键盘选择和完整 Tab 顺序；无浏览器脚本错误和页面横向溢出。手机待制单与已制单截图均与修改前逐像素一致。浏览器使用模拟 API，没有写入生产数据。本次未修改后端或数据库，未重复后端及全量单元测试。

冻结源码后显式使用 `server.env.docker` 执行 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root … --out-dir …`，构建成功，保留既有大分块提示。目标组件及测试与冻结副本哈希一致。

截图：[修改前](evidence/document-toolbar-order-20261120/before-fixed-pending-1440-true.png)、[1440 桌面](evidence/document-toolbar-order-20261120/fixed-pending-1440-true.png)、[1024 桌面](evidence/document-toolbar-order-20261120/fixed-pending-1024-true.png)、[手机](evidence/document-toolbar-order-20261120/fixed-pending-mobile-390.png)。尺寸记录见同目录 `fixed-measurements.jsonl`。

备份、冻结源码、构建产物及日志位于 `backups/apps/procurement-management/document-toolbar-order-20261120-090031/`，最终日志为 `final-browser.log`、`final-build.log`。写入前已核实 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

统一预览使用当前源码，按首次有效访问启动应用 Vite；检查入口对未登录请求返回 401，沿用原登录及访问资格。此次未使用有效生产会话进行页面操作；实际布局通过隔离浏览器查看。可从[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)查看，尚未正式发布。

无新增技术债务、临时业务妥协或权限变更，其他工作树修改保留。剩余 P1 为预览确认后的统一正式发布及上线核验，既有债务保留。
