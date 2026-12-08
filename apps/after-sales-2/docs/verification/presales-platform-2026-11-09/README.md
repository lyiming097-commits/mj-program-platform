# 验证证据

全部业务写入与催办仅在隔离数据库或浏览器 mock API 中执行。

| 检查 | 结果 | 日志 |
| --- | --- | --- |
| PostgreSQL 17 后端 | 109/109；含完整迁移与三项新增并发测试 | [日志](backend-postgres.log) |
| SQLite 后端 | 103 通过，6 项 PostgreSQL 专用检查跳过 | [日志](backend-sqlite.log) |
| 新页面浏览器 | 8/8；六类桌面页面与手机旧入口 | [日志](frontend-browser.log) |
| 原功能浏览器 | 38/38 | [日志](frontend-regression.log) |
| 权限、查询、预览浏览器 | 8/8 | [日志](frontend-access-query.log) |
| 共享遮罩浏览器 | 9/9 | [日志](backdrop-browser.log) |
| 前端构建 | 通过；沿用体积及第三方注释警告 | [日志](frontend-build.log) |
| Django / 迁移差异 | check 无问题；makemigrations --check --dry-run 无变化 | [记录](summary.json) |
| 遮罩静态检查 | 通过 | [记录](summary.json) |

[截图目录](../../../frontend/artifacts/presales-platform/) 包含 1440×960、1024×768 的经营统计、项目列表、并行流程、任务中心、任务详情及产值报表，以及核算确认、成果提交截图。截图数据均为测试夹具。统一预览未绕过登录与业务权限；匿名访问返回 302 /auth/。

[机器可读记录](summary.json) 同时列出本轮相对工作前备份的文件清单及哈希。临时 PostgreSQL tmpfs 容器已停止并自动移除。

正式前后端及生产迁移已于 2026-11-09 发布。35 项 HTTP 检查、34 个当前静态文件及 17 个旧资源哈希通过；生产备份在隔离 PostgreSQL 实际恢复并完成候选镜像迁移演练。详见 [正式发布记录](../../presales-platform-release-2026-11-09.md)。真实钉钉客户端登录后操作未实测；生产验证仅做读取。
