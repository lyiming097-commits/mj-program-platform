# 提议表格样式对齐

内部端的独立提议列表、项目提议抽屉及预览“提议列表”页签，使用本地 `frontend/src/school/proposal-table.css` 统一表格样式，参照内部“我要提议”的渐变表头、细网格、紧凑筛选及选中状态。复用原有提议表格、名单浮层、滚动加载及详情关闭后的焦点归还；不修改右侧提议卡片或其他 App。

窄窗口保持 1024px 桌面布局。项目提议抽屉在本应用内修正最大宽度及外层滚动，避免筛选控件被压窄或遮挡。共享包保持原样。

实现范围、核验及技术债务记录见源工程 [提议表格样式对齐](/usr/local/mj_prototype_proposal/docs/提议与标注/列表与详情/提议表格样式对齐.md)。临时构建和浏览器产物放 `/tmp/prototype-proposal-table-*`，不写入生产业务数据。

需求遗留、临时妥协及新增技术债务：无。不更新历史离线 HTML，不发布生产。

统一开发预览：<https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management>。
