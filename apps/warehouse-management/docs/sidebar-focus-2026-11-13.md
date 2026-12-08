# 进入应用时的侧栏黑框修复

首次进入或刷新应用时，未保存确认框处于关闭状态。`useModalFocus` 的立即监听仍执行了焦点归还，通过备用目标把焦点移到当前侧栏项。隔离浏览器记录的调用栈为 `restoreFocus → HTMLElement.focus`，此时“仓储总览”命中 `:focus-visible`，浏览器默认轮廓为 `rgb(16, 16, 16) auto 1px`。

修复仅在弹窗实际打开并捕获焦点后允许归还一次。初始化关闭、已经关闭后的卸载均不移动焦点；弹窗打开、Tab 限制、Escape、关闭归还及触发器移除后的备用目标继续生效。未删除或覆盖原有焦点样式。

## 验证

- Node.js 22.18.0：356 项现有单元测试通过，前端构建通过。构建仍有原有 XLSX 分包体积提示。
- `platform-preview.browser.test.mjs`：1440×960、1024×768 下六页直接进入及刷新均无侧栏自动聚焦，鼠标切页正常，Tab/Enter 导航及键盘焦点提示保留，无业务写请求。
- `modal-focus.browser.test.mjs`：初始关闭不抢焦点、Tab 首尾限制、Escape、反复开关、关闭后卸载、备用目标及打开时卸载归还均通过。
- 最终两项浏览器测试在 `--network none` 的容器内按顺序通过，排除宿主 Docker 网络变化及 Vite 缓存并行竞争。测试关闭 HMR，统一预览仍保留原 HMR 配置。
- 验证使用隔离页面和模拟身份/API，不代表真实用户的生产登录验收。

日志及修复前后截图：`.runtime/warehouse-sidebar-focus-20261113/`；`after/warehouse-empty-overview-1440.png`、`after/warehouse-empty-overview-1024.png` 为修复后的总览截图。

复测使用 Node.js 22 与已安装的 Playwright/Chromium，在隔离容器内运行：

```bash
node --test --test-concurrency=1 \
  apps/warehouse-management/frontend/tests/modal-focus.browser.test.mjs \
  apps/warehouse-management/frontend/tests/platform-preview.browser.test.mjs
```

## 发布状态

统一预览读取本次修复源码：<https://oa.hzmaijie.com:4433/__preview/start?app=warehouse-management>。用户确认后，本修复已于北京时间 2026-11-13 16:23:44 随新版前端正式发布，见[正式发布记录](frontend-publication-2026-11-13.md)。

本次构建 `mj_program/warehouse-management-frontend:warehouse-focus-20261113-080641`，镜像 ID `sha256:34db7bf7277aa0f293c999a43acb35958fe57d646216f8e01a40a7f56ab3e650`，与安装记录中的当前候选 `warehouse-feedback-20261113-080240` 指向同一镜像，并保留同期的候选加载提示修复。旧升级验证文件保留为历史记录。当前候选输入摘要及仅含前端镜像的待发布覆盖配置位于本次验证目录，发布前需重新核对源码摘要与用户确认范围。

修改前源码、修改后文件、候选镜像及验证结果归档于 `backups/apps/warehouse-management/sidebar-focus-20261113/`。写入前已核对 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。
