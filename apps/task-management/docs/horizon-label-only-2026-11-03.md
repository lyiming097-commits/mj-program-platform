# 长短期仅作标签（2026-11-03）

## 本次契约

- 短期／长期只用于手动设置、卡片标识和集合主动筛选，默认短期；已有标记保留，不批量重置。
- 去掉超过 15 天自动转长期：创建、局部日期编辑、详情、批量改期、拖动排期、复制和保存队列均不再根据日期改变标记。
- 日期主动显示不再判断长短期：有开始和预计完成日期时显示闭区间，只有一个时显示该日；真实今天显示未结束且已到开始日（无开始日也符合）的任务；完成／终止日独立显示。无日期不产生计划位置。
- 移除长期专用创建日、转长期日、补填预计完成日期日及倒计时提醒节点。完成后计划区间继续可见，与短期一致。
- 交办给别人的任务仍遵守原有创建日例外，对长短期一致；没有新增“固定创建日期”机制。
- 主动筛选后继续携带全部递归子节点和向上单链父路径，携带不再次检查标记。任务归属、内容授权、结构、引用、归档和备忘录不变。

## 实现与兼容

- 服务端 `task_timeline_periods.visible_on` 删除长期分支，日期复制／转换等调用使用相同判断。
- 前端 `taskTodoTimelineProjection` 删除长期提醒日期集合，脑图、周视图、日期计数、搜索和时间看板共用基础投影。
- `TaskItem.save` 与 `projectTaskPlanningChange` 同时移除自动分类；无条件保留既有手动标记。
- 模型历史字段、旧迁移和事件时间仍兼容保留，不再参与上述业务规则。本次无 schema／数据迁移，不操作生产业务数据。
- `taskTodoLongTasks` 为未被运行时引用的旧分组工具，现有分组／筛选工具仅按标记选择主动任务；未借本次功能修改删除旧文件或重写其他功能。

## 验证与发布状态

- 前端单元测试 346 项全部通过：`/tmp/task-horizon-labels-tkMczT/unit-final.log`。
- 后端全量 707 项，704 项通过，3 项 PostgreSQL 专用检查在 SQLite 下按既定条件跳过：`/tmp/task-horizon-labels-tkMczT/backend-full-final.log`。使用现行发布镜像的依赖，只读挂载本轮源码，`--network none` 隔离且使用内存数据库；未连接生产库。
- 4 项浏览器回归通过：日期切换及计数、长短期标记切换不改变日期、集合筛选／携带、时间看板计划与结束日期、详情与保存队列不自动分类。日志 `browser-dates.log`、`browser-board-final.log` 及 `browser-board.log` 中独立通过的 `task cycle badge...` 用例均位于上述临时目录。早期合跑使用了错误的初始视图，后按各用例对应视图重跑；时间看板旧 mock 补齐真实创建人和备忘录来源字段，没有调整业务归属规则来迁就测试。
- 前端构建通过，只有既有大包提示：`build.log`；`makemigrations --check --dry-run` 输出 `No changes detected`，`git diff --check` 通过。
- 详情截图：`/tmp/task-planning-horizon-zk6N1f/manual-label-only.png`（已目视检查）；日历截图：`/tmp/long-task-dates-o5LQ6F/ended-date.png`；集合截图：`/tmp/task-long-entry-n4eYeM/horizon-groups.png`。
- 工作树原状快照：`/tmp/task-horizon-labels-tkMczT/before.tar.gz`。运行时代码只改 `models.py`、`task_timeline_periods.py`、`taskPlanningHorizon.js`、`taskTodoTimelineProjection.js`，没有覆盖其他既有修改。
- 临时本地 Vite 已停止；隔离测试容器随结束自动移除。统一预览入口未登录返回 302，保留正式登录和权限，不旁路认证。

开发阶段按根 AGENTS 和平台规范先提供[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=task-management)，随后用户明确要求“部署”。已于 2026-11-03 21:42:32（Asia/Shanghai）完成正式切换，21:43:17 完成正式地址校验，前后端规则均已生效。
开发阶段的浏览器测试全部拦截业务 API，后端测试使用无网络隔离容器和内存数据库，不通过预览新增或改写真实任务。

## 正式发布记录

- 发布目录：`/usr/local/mj_program_platform/backups/apps/task-management/horizon-labels-20261103-3v2vTH`。以此前已部署的 `inbox-last-20261103-v1` 源码快照为基线，仅叠加上述四个运行时文件及本轮对应测试、文档；依赖版本与原生产镜像完全一致，没有包含其他工作树或共享组件改动。
- 前端镜像：`mj_program/task-management-frontend:horizon-labels-20261103-v1`，ID `sha256:3a466448d1a022b49b729d96403631515b768ee460a127b8defc47a9670eb2d5`。
- 后端及工作服务镜像：`mj_program/task-management-backend:horizon-labels-20261103-v1`，ID `sha256:e9252452bb513c2462657e98315be5f9de732faeefc9d8f7382705e2162509a5`。
- 发布前完成 `task-management.dump` 备份、归档目录校验及隔离 PostgreSQL 17 完整恢复；备份 SHA-256 为 `52601d98c1e595b03e21085b2ca46d54cdf10f119059fe5df7cf6e430025b62d`。恢复库的迁移检查通过；发布镜像在隔离 PostgreSQL 下运行全部 707 项后端测试，全部通过，无跳过，覆盖此前 SQLite 不执行的行锁测试，见 `postgres-tests.log`。
- 新发布镜像的本地静态站点验证 4 项浏览器用例全部通过；正式地址再次执行相同 4 项，也全部通过，见 `staged-calendar-browser.log`、`staged-board-browser.log`、`published-calendar-browser.log`、`published-board-browser.log`。覆盖日期、集合及携带、时间看板、手动长短期选择及保存队列。浏览器业务 API 均 mock 并拒绝未预期请求，未使用真实账号写入生产任务。
- 正式原入口 `/task-management/workspace/` 及兼容入口 `/task-management/` 均返回 200，HTML、JS、CSS 与发布镜像构建产物逐字节一致；HTML 禁止缓存，哈希资源保持 immutable。发布资源为 `index-CoS5vU6Z.js`、`index-B6umE9P1.css`。原平台地址和应用入口不变。
- `/api/task-management/health/live`、`/health/ready` 均 200；未登录 `/api/task-management/workspace` 仍返回 401。三个目标服务均 healthy，Django check、生产迁移检查通过，见 `deployment.log`、`public-verification.log`。
- 切换时间 21:41:46—21:42:32（Asia/Shanghai），仅重建任务前端、后端、时间工作服务。对比所有容器身份及启动时间，PostgreSQL、Auth、Portal、网关及全部其他服务均未重启。没有新增迁移、手工业务数据更新或重新执行交办初始化。
- 发布后截图：`/tmp/long-task-dates-4HNcab/ended-date.png`、`/tmp/task-long-entry-oBDXIv/horizon-groups.png`、`/tmp/task-planning-horizon-uqQqhH/manual-label-only.png`（已目视检查详情展示）。本次没有修改页面布局。
- 回滚用旧镜像标签：前后端各自的 `before-horizon-labels-20261103-3v2vTH`，配套 `rollback.override.yaml` 已保留。本次无 schema 变化，应用回滚只恢复镜像，不自动恢复数据库或覆盖发布后新增的任务数据。
- 验证结束后清理本轮临时静态站点、隔离恢复库及测试网络；正式数据库未清理，备份、发布源码、镜像和验收日志均保留。
