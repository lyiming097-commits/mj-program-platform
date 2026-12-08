# 报销概览分隔线正式发布

按用户“发布吧”授权，于 2026-11-13 12:53（北京时间）上线。在报销总金额和可抵扣税额之间补齐与右侧概览一致的分隔线、内边距；窄抽屉金额上下排列时采用横向分隔。手机保持原概览。

本次以 11:39 已发布源码及依赖为基线，仅叠加 `ExpenseDetailDrawer.vue` 的四行 CSS 调整；未改变后端或业务数据。

正式工作台入口：`/maijie-expense/release-20261113-summary-divider/`。保存当前内容后关闭并从工作台重新打开“财务报销”即可加载。统一预览继续保留，不强制刷新未保存窗口。

## 验证

- 正式候选 Vite 构建通过，保留既有大包提示。
- 对正式构建执行既有明细浏览器回归，1440／1024／390 通过，含 640px 窄抽屉、概览税额、筛选排序、固定区域及手机行为。登录及业务 API 全部模拟，无生产业务写入。人工查看宽屏与窄抽屉截图。
- 真实 HTTP 缓存回归通过：旧入口 HTML 被浏览器保留时，从新工作台入口加载新资源；旧静态资源继续可用。
- 正式容器文件、新旧／规范入口 HTML、191 个公开静态资源哈希及缓存头均验证通过；运行中 Portal 模块路径正确。
- 平台 manifest 检查通过（该检查跳过 Secret），发布前另校验目标应用 Secret 文件权限；报销前后端、数据库、Portal、网关及统一预览健康。Auth 注册表及无关容器保持原状。

## 备份与回退

源码、旧镜像、数据库、附件、配置及日志位于：

`backups/apps/maijie-expense/summary-divider-frontend-20261113-release/`

写入前核对新盘 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。镜像与附件归档校验通过，发布前两份数据库备份通过 `pg_restore --list` 检查。证据包括 `approved-source-changes.json`、`source-manifest.json`、`backup-artifacts.json`、`prepared.json`、`result.json`、`built-browser.log`、`cache.log`、`browser-artifacts/` 和 `cache-regression/`。

新前端镜像：`sha256:6d87ad936e46f40073182811fab9bd3594b894e8f500deb6749ca6c2a5d0eebc`。

确认没有后续发布后，执行以下命令恢复前一前端及入口；不回灌数据库：

```bash
python3 backups/apps/maijie-expense/summary-divider-frontend-20261113-release/release.py --rollback
```
