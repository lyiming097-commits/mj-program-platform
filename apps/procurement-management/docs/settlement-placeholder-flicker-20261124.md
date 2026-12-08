# 采购结算提示闪动修复

2026-11-24 已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，尚未正式部署。

## 原因与修复

结算工作区没有将请求的 `loading` 状态传给采购单、付款申请、进项发票、辅费表格。首次读取尚未完成时，表格提前显示“暂无…”；表格上方又单独插入“正在加载采购结算…”，加载结束时移除该行，造成提示切换及表格上沿移动。慢请求浏览器用例在修改前两个桌面尺寸均失败，日志为 `before-loading.log`。

现在四种表格复用 DataTable 已有的加载优先规则，请求期间仅显示中央“正在加载当前列表…”，返回后再显示数据或空状态；移除表格外重复加载行。独立款项草稿在自己的表格内互斥显示加载、数据及空状态。未改变请求接口、结算计算、权限、手机页面或共用占位定位算法。

静置、不同窗口尺寸和小数高度下未复现独立于加载的持续闪动。本次修复针对已复现的加载／空提示冲突及其布局位移，不将未观察到的原因写成已证实事实。

## 验证

| 检查 | 结果 |
| --- | --- |
| 结算组件浏览器 | 5 个唯一场景通过：4 项完整轮 + 1 项独立草稿专项；1440×900、1024×768 |
| 加载与刷新 | 慢请求、空数据、正常数据、页签切换、503 后重试；加载提示唯一，不提前显示空数据，表格上沿位移 ≤2px |
| 连续帧 | 34 种状态，各 90 帧，共 3,060 帧；每种状态几何与可见性稳定，水平／垂直居中偏差均为 0px，单种状态最多 1 次样式属性变化 |
| 共用表格回归 | 15 个唯一场景最终通过；首次 13/15，两项 1024px 夹具页面启动超时，保留原 15 秒阈值定向复测 2/2 通过。包含宽表、分栏、抽屉、固定列及 390px 窄屏 |
| 相关单元 | `task-flow-settlement.test.js`、`disabled-feedback.test.js`，4/4 通过 |
| 显式生产配置隔离构建 | 通过；既有大于 500kB 分块提示保留 |
| 统一预览 | 三份变更组件均 HTTP 200，已包含 loading 绑定；旧独立加载提示已移除，预览健康检查正常 |

浏览器使用真实 Vue 组件、样式和独立 mock API，没有写入生产业务数据。本次不涉及后端及迁移，未执行新的财务写入链路验收或全量历史集成套件。

证据：

- [1440 加载截图](evidence/settlement-placeholder-flicker-20261124/loading-1440.png)、[1024 加载截图](evidence/settlement-placeholder-flicker-20261124/loading-1024.png)
- [1440 空数据截图](evidence/settlement-placeholder-flicker-20261124/settlement-1440.png)、[1024 空数据截图](evidence/settlement-placeholder-flicker-20261124/settlement-1024.png)
- [逐状态连续帧统计](evidence/settlement-placeholder-flicker-20261124/measurement-summary.json)、[预览资源核验](evidence/settlement-placeholder-flicker-20261124/preview.json)

源码快照、构建及原始日志保存在 `backups/apps/procurement-management/settlement-placeholder-flicker-20261124-031025/`。写入前确认实际存储为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。隔离源码未复制 Secret 或完整生产环境。

复测命令（采购前端目录）：

```bash
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
  node --test tests/settlement-placeholder.browser.test.mjs
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
  node --test tests/table-placeholder.browser.test.mjs
node --test tests/task-flow-settlement.test.js tests/disabled-feedback.test.js
```

构建命令（仓库根目录）：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/apps/procurement-management/settlement-placeholder-flicker-20261124-031025/source
```

已完成修复、专项验证、构建及预览。待办为用户预览确认与后续正式发布；无新增业务实现技术债务、临时业务妥协或权限绕过。既有分块体积和历史测试维护项维持原优先级。
