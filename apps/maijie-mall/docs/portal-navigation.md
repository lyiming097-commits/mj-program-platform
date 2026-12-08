# 门户商城路由完成回执

门户只管理工作区标签；商城继续独立执行登录、权限、路由守卫和草稿保护。不能用 iframe 的 `load` 或 `location.hash` 作为方案已打开的证据。

桌面真实 `portal-frame-maijie-mall` 内的商城支持同源 DOM 直连和父窗口 `postMessage`。2026-11-27 后续修正先进入统一预览，未正式发布；见 [MJ-20261127-003](operation-log/records/MJ-20261127-003.md)。

门户优先向真实商城窗口派发可取消的 `mj.portal.mall.navigation` 事件，`detail` 包含 `{ source: window, origin: location.origin, data, reply }`。商城检查目标窗口、父窗口来源、同源及回调后同步 `preventDefault()` 表示接收；异步路由结束后通过 `reply(result)` 回执。未确认接收时兼容窗口消息，并继续探测稍后安装的直连监听器；相同请求 ID 只执行一次导航。直连通道避免内嵌客户端丢失窗口消息后误报超时。两种通道使用相同数据：

```js
{ type: "mj.portal.mall.navigate", requestId, mode: "verify", path: "/opportunity/42/solution/7" }
{ type: "mj.portal.mall.navigate", requestId, mode: "navigate", path: "/mall" }
{ type: "mj.portal.mall.navigate.cancel", requestId }
```

`requestId` 必须是非空且不超过 100 字符的字符串。`path` 仅允许商城首页 `/mall` 或 `/opportunity/:id/solution/:solutionId?`（允许查询参数）；不接收完整 URL、其它业务路由或跨域地址。

- 新文档使用 `verify`：等待公开 `router.isReady()`，只核对初始路由结果。初始授权被拒绝后不重新推送目标。
- 已有文档使用 `navigate`：等待 `router.isReady()`，再通过公开 `router.push()` 导航；等守卫、组件懒加载和 Vue 更新完成。
- 最终 `router.currentRoute.value.fullPath` 必须与 `router.resolve(path).fullPath` 相同才回成功。权限重定向、守卫中止或加载失败回失败。
- 新请求替代旧请求；取消只影响匹配 ID。取消正在等待的 push 时，通过对当前路由的公开 push 使旧导航失效，保留当前页面。
- 安装函数返回 `captureNavigation(to)` 与 `dispose()`。权限守卫在等待登录信息前捕获当前具体路由及其桥接请求，等待结束后核验仍有效；已取消或被新导航替代时直接中止，防止迟到的权限拒绝重定向再次发起新导航。初始 `verify` 取消不另推路由。

回执只发送给同源父窗口：

```js
{ type: "mj.portal.mall.navigate.result", requestId, ok, message, path: "当前实际路由" }
```

门户同时校验真实商城 iframe 来源、同源、请求 ID 和成功目标；订单/CRM 的旧调用协议不变。新版门户遇到没有此协议的旧商城时等待超时并提示“未收到商城路由完成确认”，不冒充已打开；两边应配套预览/发布。

成功只表示目标路由已完成，并不承诺其后所有业务 API 都成功；方案数据加载、对象级权限和保存继续由商城页面独立处理。

验证与现场恢复：[MJ-20261127-001](operation-log/records/MJ-20261127-001.md)。
