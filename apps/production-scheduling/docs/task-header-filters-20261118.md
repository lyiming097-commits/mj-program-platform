# 任务列表表头筛选与布局

按采购任务管理的表格形式调整生产排程桌面任务列表：沿用本 App 已迁移的采购表格样式，使用浅色标题、细列网格、交替行和选中高亮；双行表头整体固定，表格内部独立滚动，左右固定列和底部分页保留。

移除 `APSTaskFilters` 独立筛选区及高级筛选。任务／订单／编码搜索、车间、交期范围、优先级、锁定、排程状态、生产状态和风险迁入对应表头。优先级与锁定独立成列，不受剩余人时列显隐影响。数量和人时未增加后端不支持的筛选条件。统计卡片、批量加入草案、单条编辑、甘特定位、排序、分组及显示列继续使用原契约。

交期范围沿用采购范围筛选的本地实现和共享 `PlatformPickerFrame`／`PlatformDatePicker`，保留校验、应用、取消、清空、滚动定位、嵌套日期菜单及焦点归还。本次迁入范围组件、浮层 composable 和样式，不跨 App 引用源码，不修改共享组件。原有 `filter-ranges.js` 直接复用。

搜索继续防抖 300ms，筛选重置页码并写入原 URL 参数；其他条件变化时清理待执行搜索，保留当前搜索内容，避免延迟回写。旧状态链接继续显示原条件并可清除。手机原有排单和办理流程保持原实现，接口、权限、精度和数据库均未修改。

## 验证

显式使用 `server.env.docker` 的统一前端构建通过。构建版前端连接环回隔离 Django／内存 SQLite，不使用生产业务数据：

- [应用浏览器回归](evidence/task-header-filters-20261118/app/browser-tests.tap)：10 项通过，覆盖各视图、门户嵌入、草稿保护、授权、手机报工、附件及工艺设置。
- [任务列表回归](evidence/task-header-filters-20261118/task-list/browser-tests.tap)：7 项通过，覆盖原统计、分页、筛选、排序、分组、历史恢复、草案及冲突、甘特定位、刷新滚动保留、失败重试和权限撤销；新增范围校验、取消／应用、原子更新两端日期、清空和焦点归还。
- 最终固定表头层级调整另执行[尺寸与范围专项](evidence/task-header-filters-20261118/final-header/browser-tests.tap)，2 项通过，检查 1440×900、1024×768 的单外框、交替行、列网格、表头与固定列对齐及遮挡；390×844 仍进入原手机排单。两种桌面尺寸表格滚动区分别约 593px／461px 高。

截图：[1440 任务列表](evidence/task-header-filters-20261118/final-header/tasks-1440.png)、[1024 任务列表](evidence/task-header-filters-20261118/final-header/tasks-1024.png)、[1024 交期范围](evidence/task-header-filters-20261118/final-header/header-date-range-1024.png)、[手机排单](evidence/task-header-filters-20261118/final-header/legacy-mobile-390.png)。本轮请求与尺寸记录保存在各组 `browser-results.json`。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 继续连接正式 API，保留原有白名单及审计。未登录检查返回 401，真实账号视觉核对由用户在预览完成；本次未正式发布。

## 状态列拆分

根据预览反馈，将“优先级与锁定”“状态”拆为“优先级”“锁定状态”“排程状态”“生产状态”四列，筛选控件各占一列，表头筛选恢复单行高度。同步拆分正文及草案生效值说明，未锁定显式显示“未锁定”，并修正订单分组跨列数；原筛选参数和业务行为保持。

本轮构建及 [7 项任务列表浏览器回归](evidence/task-status-columns-20261118/browser-tests.tap) 全部通过，覆盖四列标题与筛选对应、单行筛选高度、正文对齐、1440／1024 尺寸与手机回归。修正通用表格样式覆盖状态圆点及标签后，再次构建并通过[最终尺寸专项](evidence/task-status-columns-20261118/final/browser-tests.tap)，确认生产状态圆点与文字同行、排程标签保持紧凑。已核对 [1440 四列桌面截图](evidence/task-status-columns-20261118/final/task-status-columns-1440.png)、[1024 桌面截图](evidence/task-status-columns-20261118/final/task-status-columns-1024.png)及[手机原排单](evidence/task-status-columns-20261118/final/legacy-mobile-390.png)，完整记录保存在 [状态列拆分证据](evidence/task-status-columns-20261118/)。仍待预览确认后发布。

## 移除顶部统计卡片

移除任务列表顶部“匹配任务”“未完整排程”“生产中”“风险任务”四张卡片及说明文字，同时清理对应的计算属性和样式。任务表直接使用腾出的高度；筛选仍从表头办理，总数在底部分页显示。旧 URL 的快捷筛选参数仍兼容，并可通过“清空筛选”移除。

显式指定 `server.env.docker` 的统一前端构建及 [7 项任务列表浏览器回归](evidence/task-list-remove-summary-20261118/browser-tests.tap) 全部通过，覆盖分页总数、独立状态筛选、排序分组、历史恢复、草案办理、错误重试、1440×900／1024×768 表格布局及 390×844 原手机排单。已核对[1440 桌面截图](evidence/task-list-remove-summary-20261118/tasks-1440.png)和[1024 桌面截图](evidence/task-list-remove-summary-20261118/tasks-1024.png)。统一预览未登录访问返回 401；真实账号预览核对仍由用户完成。本轮未正式发布。
