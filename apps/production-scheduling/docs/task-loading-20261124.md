# 任务列表加载动画居中

状态：已更新统一前端预览，未正式发布。

首次读取任务时，原页面同时渲染 `flex:1` 加载占位和任务表格，造成两个区域分摊高度，列表被推向下方。现在使用 App 已有的 `ProcurementLoadingState`，加载占位与内容互斥：蓝色动画和提示在侧栏右侧的可用内容区居中，读取完成后显示完整表格。

保留已有结果时的刷新方式、失败重试、总任务／任务单切换和原有加载状态类。其他使用同一 APS 首次加载入口的桌面视图同步复用该动画；甘特独立加载逻辑及手机入口不变。未修改查询、权限、后端或业务数据。

## 验证

- 统一预览 Vite 源码：模拟慢请求，核对 1440×900、1024×768 的动画中心、单一加载区域、读取完成后的布局、刷新不下移及失败重试。
- 构建版：`bootstrap.browser.test.mjs` 共 7 项，包含上述加载回归、启动续期、390px 手机启动、草稿保留、切换身份、白名单撤销及启动失败重试。
- 使用 `server.env.docker` 和隔离源码通过 `scripts/frontend-release.py build`，产物位于 `.runtime/task-loading-20261124/dist`。此产物仅供验证，未替换正式资源。
- 浏览器 API 均为隔离响应，没有使用生产会话或写入生产数据。

截图：[1440 加载态](evidence/task-loading-20261124/build/task-loading-1440.png)、[1024 加载态](evidence/task-loading-20261124/build/task-loading-1024.png)、[1440 完成态](evidence/task-loading-20261124/build/task-ready-1440.png)、[1024 完成态](evidence/task-loading-20261124/build/task-ready-1024.png)。截图中的账号和空结果属于隔离验收。

统一预览：https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling

待办仅为预览确认后的正式发布。本次没有新增技术债务、临时业务实现或后端依赖。
