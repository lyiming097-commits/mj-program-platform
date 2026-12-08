# 工作台统一列表与边界修复正式发布

2026-12-02 09:49（北京时间）完成正式切换，版本 `dashboard-rows-20261202-v1`。公网资源、服务健康、统一预览和正式页面浏览器复验随后全部通过。本记录覆盖 [统一列表及检查记录](dashboard-unified-rows-2026-12-02.md) 中的未部署状态。

## 生效内容与范围

五个工作台模块及待办筛选统一为左侧圆角图标、两行信息、右侧操作。搜索匹配任务编号等元信息时保留进度入口；待审核和待汇报入口独立；修正终止待确认配色、长介入姓名溢出、空通知时间和重复提醒计数。

本次只更新 `task-management-frontend`。从正式 `task-meeting-20261201-v1` 的冻结源码及共享组件基线构建，仅叠加 `TaskDashboard.vue`、`TaskDashboardRow.vue` 两个运行文件，另携带本轮测试脚本。后端、日期 worker、数据库、附件、历史初始化和其他应用均未发布或迁移。

## 发布与验证

- 四盘 mergerfs 备份存储校验通过；旧前端镜像、旧静态资源、源码归档、配置及校验和保存在指定备份池。
- 使用统一 `frontend-release.py check` 预检，并显式指定 `server.env.docker` 和隔离源码根目录构建。保留既有大分包与动态／静态混合导入提示。
- 候选编译页面五条工作台流程全部通过；冻结源码的四条边界浏览器回归全部通过。
- 切换持有 `.runtime/platform-app-mutation.lock`，仅对目标前端使用 `up --no-deps --no-build --wait`。配置与原容器身份在切换前复核，并设置失败回退。
- 正式编译页面五条流程全部通过：原位详情编辑及权限保护、延期通过／驳回／失败重试、必读明确确认与五模块切换、冻结进度要求、搜索／分页／日历及离开保护。浏览器拦截全部业务 API，不对真实任务做写入验收。
- 候选、网关和公网的 57 个入口／静态资源 SHA-256 一致；上一版入口脚本仍可访问且内容保持，入口文档不缓存。
- 公网及本机 API 存活／就绪检查通过，数据库健康；前端 healthy，重启次数 0。统一预览入口返回 200。
- 切换时 129 个非目标容器的 ID、镜像及启动时间保持。验收后仅移除本轮临时候选容器。

标准工具的 `verify-image` 浏览器门禁只适用于 Auth，首次误用于任务应用返回“不支持”。保留该日志，任务系统按规范使用自己的候选编译页面测试及资源校验；生产配置预检和显式构建均完整执行。补充公网健康检查时发现系统 Python 不支持 HTTPS，改用正常校验证书的 curl 完成检查，没有关闭证书验证或调整线上应用。

## 备份与回退

备份目录：`backups/apps/task-management/dashboard-rows-release-20261202-ZtXUbf/`。

旧镜像：`mj_program/task-management-frontend:task-meeting-20261201-v1`。
新镜像：`mj_program/task-management-frontend:dashboard-rows-20261202-v1`，镜像摘要 `sha256:685e527c13b421f9ffdd1b577d908806ee500f5d4fb1cf319531f2773515cfd5`。

默认 `server` 标签在正式验证通过后指向新镜像。回退时持有同一平台变更锁，以平台根为 project directory、项目名 `mj_program`、显式 `server.env.docker`，使用备份内 `previous.private.json`，仅对 `task-management-frontend` 执行 `up -d --no-deps --no-build --wait`；随后将旧正式镜像重新标记为 `mj_program/task-management-frontend:server`。没有数据库变更，正常回退不得恢复旧数据库覆盖业务数据。

证据位于备份目录的 `evidence/`：`release-scope.json`、`source-manifest.json`、`backup-hashes.json`、`candidate-browser.log`、`boundaries-browser.log`、`production-browser.log`、`public-assets.json`、`public-preview-health.json`、`runtime-preservation.json`、`release-complete.json`。旧镜像和源码均留存，未清理历史发布备份。

## 用户验收

刷新工作台，依次切换五个主模块，确认行格式一致；按任务编号搜索仍有确认进度，同一任务待审核且待汇报时两个入口都在。检查长标题／介入姓名不会挡住按钮，终止待确认使用对应颜色；点击整行原位打开详情，右侧按钮继续执行各自流程。
