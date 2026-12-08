# 导航栏应用标题遮挡修复

侧栏已向共享 `PlatformSidebar` 传入“生产排程”和应用图标，但 App 没有配置公共 `--platform-shell-top-inset`。App 的侧栏 `top` 覆盖规则优先级低于共享组件的固定定位样式，实际仍从窗口顶部开始，标题被平台顶栏遮住；独立设置的高度还导致侧栏底部少占 56px。

参照采购 App 的公共变量接入方式，将该变量绑定到现有 `--ps-topbar-height`，删除无效的侧栏定位及重复高度覆盖。保留共享标题、图标、216px 宽度及平铺导航，不修改共享组件，不恢复内容区独立标题行。独立打开时侧栏位于 56px 顶栏下方；门户嵌入时从 iframe 顶部开始。手机原有导航面板及业务流程不变。

使用构建版前端和隔离 Django／内存 SQLite 验证：

- 修复前新增的遮挡断言成功复现：侧栏头部 top=0、平台顶栏 bottom=56，标题中心命中其他遮挡元素，见[修复前结果](evidence/sidebar-title-20261118/before-tests.tap)。
- 使用显式 `server.env.docker` 的统一前端构建通过。
- 应用浏览器回归 **10 项通过**，见[完整结果](evidence/sidebar-title-20261118/browser-tests.tap)。在 1440×900、1024×768 遍历八视图、工艺工时及设置，断言标题完整可见且不被顶栏遮挡；实际 iframe 验证门户嵌入没有重复顶部占位。保留原有无溢出、导航历史、草稿保护、授权及手机报工、附件和工艺设置回归。
- 已核对[独立页面截图](evidence/sidebar-title-20261118/tasks-1440.png)、[1024 独立页面](evidence/sidebar-title-20261118/tasks-1024.png)及[门户嵌入截图](evidence/sidebar-title-20261118/embedded-tasks-1024.png)。其他截图在同目录。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 使用工作区源码，继续连接正式 API。未登录入口检查返回 401，真实账号预览核对由用户完成；本次未正式发布。
