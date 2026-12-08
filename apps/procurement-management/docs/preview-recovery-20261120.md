# 采购统一预览恢复

2026-11-20（北京时间）。本次恢复统一前端预览，没有正式部署、修改生产数据、重启统一代理或停止其他应用。

## 原因与处理

- 统一预览代理正常，但采购 Vite 因 `ENOSPC: System limit for number of file watchers reached` 退出，代理随之返回 `预览服务请求失败：socket hang up`。这是同一服务器用户的 inotify 额度耗尽，不是磁盘空间不足。
- 保留并验证工作树中已有的采购预览专用轮询配置：`MJ_FRONTEND_PREVIEW=1` 时每秒检查一次文件变化。采购预览实际 inotify watches 为 0，无需修改系统参数或终止编辑器。
- 浏览器检查另发现 `App.vue` 已删除移动菜单处理函数，却仍在挂载及卸载时引用 `handleKeydown`。删除两处残留监听，避免 `ReferenceError` 在请求 Auth／bootstrap 前中断初始化；不恢复已被移除的菜单功能。
- 采购 Vite 的热更新协议和端口改为由浏览器实际模块地址推导，保留独立应用 WebSocket 路径。避免代理内部 HTTP 连接的 `ws:80` 被带到外部 HTTPS 预览。仅修改采购应用配置。

## 验证

- 真实统一采购 Vite：入口 HTML、`src/main.js`、`PrePurchaseDocuments.vue`、`styles.css` 连续三轮共 12 次请求全部 200，并检查真实 Content-Type，排除 SPA 回退假成功。
- 统一代理及公网 `/__preview/health` 均正常，`runningApps` 包含 `procurement-management`。未登录预览入口仍返回 401，未读取用户 Cookie 或绕过权限。
- 新增可重复运行的 `frontend/tests/preview-startup.browser.test.mjs`：1440×900、1024×768 两项均通过，覆盖后端失败可见、重试重新请求、正常进入应用容器、无岗位权限提示、Escape、刷新、HMR 握手及端口、无页面脚本异常和失败请求。
- 浏览器测试使用隔离 API 响应；未以此宣称真实登录后的生产业务全链路验收。另直接连接当前统一 Vite 验证过初始化继续请求后端及 WebSocket 握手。
- 显式使用 `server.env.docker` 的隔离源码构建成功。保留现有大分块提示，本次不扩大业务分包修改。

记录及修改前副本位于新盘 `backups/apps/procurement-management/preview-recovery-20261120-011652/`：`browser.log`、`build.log`、`source/`、`before/`、`dist/`。已确认底层 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。其中首次浏览器诊断发现缺少默认 Chromium 路径，改用服务器现有 Playwright Chromium；旧通用页面夹具缺 bootstrap 的超时不计为通过，新增验收按现行契约执行。

## 后续与边界

可刷新[采购统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。轮询的热更新检测延迟约 1 秒，不改变正式产物、API、权限和业务数据。

服务器其他应用／编辑器仍共用 inotify 额度。本次没有调整全机参数；平台层长期治理记录为 PM-PREVIEW-001（P2），采购预览本身已绕开该额度。没有新的业务实现债务或权限妥协。保留其他工作树修改。
