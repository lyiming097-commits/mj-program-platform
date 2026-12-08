# 共用表格中央提示闪动修复

> 发布状态：已于 2026-11-24 15:46:19（北京时间）随 `all-pending-20261124-073200` 配套正式发布。以下预览／待发布表述为开发当时的历史记录，以[本次正式发布记录](deployment-all-pending-20261124-073200.md)为准。

2026-11-24。用户确认[排查方案](placeholder-flicker-audit-20261124.md)后实施；先进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，本次不正式部署。

## 修复内容

供应商往来、采购结算在真实浏览器 80% 缩放及特定窗口尺寸下，整数 `clientWidth/clientHeight` 与实际小数尺寸存在误差；滚动内容内的占位层稍微越界，导致滚动条出现／消失、ResizeObserver 和定位逐帧互相触发。

- 共用 `.pm-table-placeholder-anchor` 改为零尺寸固定定位，提示层脱离表格滚动范围计算。保留原滚动容器、表头、列宽、分页及数据状态结构，不在业务页面分别修补。
- `useTablePlaceholder` 仅在几何样式发生变化时更新；初始和重新绑定监听时在 post flush 完成定位，避免先隐藏再等待下一帧。继续合并滚动、尺寸更新到动画帧，并在结束及卸载时清理监听。
- 仍按可见数据区居中，扣除表头、筛选行、滚动条及祖先裁切。新增回归发现 body 的 overflow 传播到视口时不应再次按短 body 内容盒裁切；已同步修正，保留真实 containment 的裁切。
- 保留加载优先、文字提示、自定义按钮、键盘操作、小表格高度和分组语义。没有新增动画、公共参数、API、数据库或权限变化。

业务改动仅涉及 `frontend/src/composables/useTablePlaceholder.js` 和 `frontend/src/styles/procurement-tables.css`；`DataTable.vue` 的 DOM 和参数未改。

## 验证

最终日志为新盘工作目录中的 `acceptance.log`、`unit-final.log`、`build-final.log`，结果汇总为证据目录的 `verification.json`。

最终 25／25 项浏览器、424／424 项单元通过，显式 `server.env.docker` 的隔离构建成功。65 次共用表格几何测量最大中心偏差为 0.046875px；真实缩放正向场景最大偏差为 0.013671875px，连续采样中相同定位样式改写为 0 次。两页旧实现反向对照均出现两种尺寸和 178 次样式变化，恢复修复后均再次稳定。当前四个修改源码／测试文件与隔离验证及构建副本的 SHA-256 一致。

新增 `table-placeholder-zoom.browser.test.mjs` 通过隔离扩展调用 `chrome.tabs.setZoom`，使用真实浏览器缩放；不是 CSS zoom 或 deviceScaleFactor。真实完整 App、登录快照和全部 API 使用独立 mock，测试禁止业务写入。

| 场景 | 验证方式 |
| --- | --- |
| 供应商往来 1024×844、80%；采购结算 1440×901、80% | 空数据、重复尺寸事件、加载、加载后空数据及重载修复各连续 90 帧；尺寸和可见性稳定，相同测量无 style 改写，中心偏差 ≤2px |
| 反向对照 | 重新加载时只恢复旧 sticky 锚点，两页均须再次出现尺寸循环；随后恢复修复实现，必须再次稳定 |
| 1440×900、1024×768 共用表格 | 宽表、横向滚动、双行表头、固定列、分栏、抽屉、错误重试、状态切换、折叠分组、真实流程节点及到货组件 |
| 独立层边界 | 原生 IntersectionObserver 独立计算测试期望裁切；滚出可见区隐藏，平移祖先后仍居中，按钮能通过键盘执行，有数据后无残留 |
| 390px 窄屏及虚拟表 | 原有窄屏提示按钮、自定义表体、选择、留稿、屏幕外错误定位 |
| 构建及预览 | 显式 `server.env.docker` 隔离构建；统一预览模块 HTTP 200，保留生产 API、登录及业务权限 |

首轮保留了若干旧夹具挂载前超时日志；没有增大超时或删减业务断言。最终使用隔离源码范围内的 Vite 缓存重新验证。新增裁切测试初版只检查单层祖先，随后改用浏览器 IntersectionObserver 作为独立期望；该测试进一步暴露 body overflow 传播误判，已修复。首次缩放测试碰到供应商已有的延迟加载提示布局变化，最终等待其有限布局变化完成后检查持续循环；旧实现负向对照仍须稳定失败。全部初始失败日志保留，不计入通过数。

未使用真实用户登录态验收正式业务页面；完整浏览器验证为隔离 mock。没有后端改动，因此未执行 Django／迁移检查。既有构建大于 500kB 的分块提醒保留，不作为本轮新增债务。

## 证据与复现

- [缩放逐场景汇总](evidence/placeholder-flicker-fix-20261124/zoom-summary.json)、[最终验证汇总](evidence/placeholder-flicker-fix-20261124/verification.json)、[预览模块核验](evidence/placeholder-flicker-fix-20261124/preview.json)。
- [供应商 80% 缩放截图](evidence/placeholder-flicker-fix-20261124/suppliers-1024-zoom80.png)、[采购结算 80% 缩放截图](evidence/placeholder-flicker-fix-20261124/settlement-1440-zoom80.png)。
- 完整源码副本、修改前文件、逐帧测量、日志及候选产物：`backups/apps/procurement-management/placeholder-flicker-fix-20261124-070522/`。写入前确认底层是 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`；未复制 Secret 或完整生产环境到前端。

在采购前端目录执行以下浏览器回归；本服务器可将 `CHROMIUM_PATH` 指向已安装的 Playwright Chromium，`PROCUREMENT_TEST_VITE_CACHE_DIR` 指向隔离源码范围内的缓存目录：

```bash
PROCUREMENT_TEST_HEADLESS=0 xvfb-run -a node --test --test-concurrency=1 \
  tests/table-placeholder.browser.test.mjs tests/settlement-placeholder.browser.test.mjs \
  tests/parts-virtual.browser.test.mjs tests/table-placeholder-zoom.browser.test.mjs
npm test
```

构建继续使用平台统一入口和显式生产配置：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/apps/procurement-management/placeholder-flicker-fix-20261124-070522/source
```

尚未完成的是用户预览确认和后续正式发布。无新增实现技术债务、临时业务妥协或权限豁免；既有测试维护和分块提醒保留。`PM-UI-PLACEHOLDER-001` 的代码修复及验证状态见最终验证汇总，正式环境仍沿用已发布版本；保留无关工作树修改。
