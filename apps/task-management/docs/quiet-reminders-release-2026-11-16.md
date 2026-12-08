# 提醒静默刷新发布记录

用户明确要求“部署”后，于北京时间 2026-11-16 16:26:51 完成正式发布及验证。原入口 `/task-management/` 已生效。

## 变更范围

交办提醒后台轮询、版本变化或重新聚焦时保留现有内容，不再反复插入／移除加载提示行。首次加载与失败重试放入原有表头，表格、人员搜索和滚动位置保持稳定；任务池空提醒也不随轮询切换加载文字。

运行代码仅涉及 `TaskReminderGroup.vue`、`TaskWorkspace.vue`、`TaskOutgoingBoard.vue`，并补充 `daily-work.browser.test.mjs` 回归。冻结构建以上一批已发布源码为基线，只加入本次变更，未纳入工作树中的无关修改。

- 前端：`mj_program/task-management-frontend:quiet-reminders-20261116-v1`。
- 前端镜像：`sha256:64984fbe97e278e43e08f371c7470b3e6e791a67ccae409fc64946034fe0939c`。
- API／worker 保持 `mj_program/task-management-backend:daily-reminders-20261116-v1`，镜像 `sha256:b823d9bdbd74e19f641b5c5ceae63c5fca219814fe35cc381d3819aef8ebac38`。
- 只替换 `mj_task_management_frontend`，数据库、API、worker 和其他应用未重启；无迁移、历史清理或业务规则变更。

## 备份与验证

发布目录：`backups/apps/task-management/quiet-reminders-release-20261116-0BeOMO/`。写入前核验底层为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`；数据库 dump、附件、旧前端镜像、冻结源码与构建输入及校验和均保存在该目录。

前端构建通过，仅保留原有单块大于 500 kB 的提示。候选与正式入口各 7 条浏览器回归全部通过，覆盖提醒初次读取、空结果、后台慢请求、失败重试、人员选择／搜索、滚动位置、历史日期隔离、来源定位、回应保护及交办看板原行为。浏览器使用隔离模拟 API，没有创建生产测试数据。

公开入口、工作台与文本脑图路由和哈希资源内容均与发布产物一致；HTML 非缓存、哈希资源长期缓存，旧哈希资源保留。健康检查均返回 200，未认证业务接口返回 401。前端、API、worker、数据库健康，仅前端容器变更。

主要证据：`frontend-build.log`、`candidate-browser.log`、`published-browser.log`、`public-verification.log`、`task-containers-after.txt`、`deploy.log` 和 `deployment-completed.txt`。

## 回退

前端上一版本为 `mj_program/task-management-frontend:daily-reminders-20261116-v1`，镜像 `sha256:10bc7f3df49e13e4c0497354509bafc878da4238e1e5655b8cb9ba146079f52d`。

使用发布目录中冻结的 Compose 文件及 `rollback.override.yaml`，只替换 `task-management-frontend`，不重建依赖服务。必要时从 `previous-frontend-image.tar.gz` 恢复旧镜像。回退后重新核验原入口、资源及健康；本次没有数据库变更，无需恢复数据库或附件。
