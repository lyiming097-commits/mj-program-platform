# 未分配任务的创建日规则（2026-11-03）

## 本次契约

- 本人创建、当前负责人为空的任务，与本人交办别人负责的任务一样：在本人的日期图中只于创建日主动显示。创建日使用现有 `createdAt` 的 Asia/Shanghai 业务日期，非设备时区，也不使用开始日或发起人替代创建人。
- 这项例外优先于普通计划区间、真实今天动态显示、实际完成／终止日。无计划日期、只有一个日期、未来开始、计划跨多天以及长短期标记都不改变结果。次日不再主动显示，但回看创建日仍能看到，不是删除任务。
- 日期中新建的任务仍默认由本人负责，正常按“计划区间／单日＋真实今天未结束且已到开始日＋实际结束日”的并集显示。没有改变创建默认值、计划日期、任务内容或权限。
- 判断依据是当前创建人和负责人，不添加另一套按创建视图分支的规则。因此在公司／部门／自定义视图创建但由本人负责时照常显示；把自己的日期任务手动清空负责人也进入创建日例外；后来指定自己负责则恢复普通日期筛选，指定别人则继续创建日例外。不添加“改负责人当天”位置。
- 例外只约束主动显示：主动任务的全部递归下级、向上单链父路径仍被携带，父路径的其他兄弟不带出。未分配任务即使不主动命中，也可以被携带。
- “全部”主树及三个身份集合的纳入规则、状态／长短期筛选不变。本人创建且负责人为空仍同时属于“我的任务”和“我交办他人的”。不修改原图、引用、排序和个人整理结构。
- 备忘录仍独立；被授权代看人员时使用该人员作为日历主人，保留权限。日期搜索、计数、整周、时间看板共用同一投影。

## 修改范围

- 前端 `taskTodoTimelineProjection.outgoingCreationDate`：去掉“负责人列表必须非空”的豁免。
- 后端 `task_timeline_periods.visible_on`：同步相同条件，保证日期位置操作和前端展示一致。
- 无模型、数据库迁移和真实业务数据操作，不运行全员初始化，不重置标签或计划时间。
- 缺失创建时间的非标准前端数据沿用既有兼容路径；正式 `TaskItem.created_at` 为必填创建时间，本次不编造或回填历史日期。

## 验证与发布

- 证据目录：`/tmp/task-unassigned-dates-tZnjPH`；本轮修改前源码存于 `before.tar.gz`，补充旧测试快照存于 `legacy-test-fixtures-before.tar.gz`、`master-test-before.js`。
- 新增回归先在旧实现下确认失败，然后修改两个运行时条件；前端全量 349 项通过，见 `unit-final.log`。原主树测试中“未分配任务次日仍主动出现”的预期随新规则更新，集合保留预期不变。
- 4 项浏览器测试通过，见 `browser.log`、`browser-regression.log`：新增跨日创建日例外、自我指派恢复、日期计数、主树保留、时间看板；原交办筛选、完整主树操作和时间看板操作回归也通过。测试按 `ai-friendly-web-design` 使用用户操作和已有稳定定位；所有业务 API mock，未知请求拒绝，不写入真实用户数据。
- 前端构建通过，产物在证据目录 `dist/`，只有既有大包提示，见 `build.log`。
- 后端全量 710 项，707 项通过，3 项 PostgreSQL 专用行锁测试在 SQLite 下按原条件跳过，见 `backend-pass.log`；专项 27 项全部通过，见 `backend-focused.log`。Django check、`git diff --check` 通过。本次使用当前正式镜像依赖、无网络隔离容器及内存数据库，不连接生产库。无模型或迁移变化，本轮未另跑 PostgreSQL 实库测试。
- 首次测试容器挂载遮住共享鉴权模块，产生导入错误，已修正为 `/source` 只读挂载并保留镜像 `/app` 依赖。其后发现 4 个旧日期测试用空负责人模拟个人任务，已为这些用例明确指定本人负责，保留原删除、计划与携带断言；新增未分配任务的专用正反向测试，不通过放宽业务规则迁就测试。新增携带测试也显式使用固定开始日，避免模型默认日期读取真实系统时间。
- 浏览器截图 `/tmp/calendar-unassigned-OLdDVD/self-assigned.png` 已目视检查；测试 Vite 和浏览器已退出，隔离容器自动移除，正式服务仍为 `horizon-labels-20261103-v1` 且健康。
- 开发阶段按根 AGENTS 先提供[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=task-management)，未登录入口返回 302，保留平台登录。随后用户明确要求“部署”，已于 2026-11-04 00:19:35（Asia/Shanghai）完成正式切换，00:20:04 完成原地址校验；前后端规则均生效。

## 正式发布（2026-11-04，Asia/Shanghai）

- 发布目录：`/usr/local/mj_program_platform/backups/apps/task-management/unassigned-dates-20261104-0WR8aN`。以此前正式 `horizon-labels-20261103-v1` 的冻结源码为基线，仅叠加上述两个运行时文件及对应测试、文档；共享 UI、依赖、模型、迁移及其他应用未纳入工作树新改动。Python 依赖与原运行镜像逐项一致。
- 前端：`mj_program/task-management-frontend:unassigned-dates-20261104-v1`，镜像 ID `sha256:afe489307201223ae74134b4f9ea30217fafd1c06979c2f46fb465b653fc697e`。发布 JS 为 `index-CM0uK2Kh.js`，CSS 仍为 `index-B6umE9P1.css`，页面样式不变。
- 后端及工作服务：`mj_program/task-management-backend:unassigned-dates-20261104-v1`，镜像 ID `sha256:9b7b1476ec83629883d126c2850b3668efbe0688287b3a68a9a2673115083fb2`。
- 发布前备份 `task-management.dump`，SHA-256 `ab69ebe808a7affaa0e60e8e305be8d7515ea209e809f5a0bf59fcc578492fdc`；归档目录校验、隔离 PostgreSQL 17 完整恢复及恢复库迁移检查通过。源代码与构建输入备份为同目录 `source-and-build-inputs.tar.gz`。
- 发布镜像 PostgreSQL 全量 **710 项全部通过，无跳过**，包含行锁测试，见 `postgres-tests.log`。构建阶段镜像使用实际 Node 22 和 lockfile 依赖执行前端全量 **349 项全部通过**，见 `unit-verified.log`；此前在未安装 Vue 的冻结宿主目录执行出现 4 个依赖加载错误，改用构建阶段镜像后完整通过，没有为此修改代码。迁移 dry-run 输出 `No changes detected`。
- 发布静态页面的 **4 项浏览器回归全部通过**，正式原地址再次执行同样 4 项也全部通过，见 `staged-calendar-browser.log`、`staged-board-browser.log`、`published-calendar-browser.log`、`published-board-browser.log`。覆盖未分配任务跨日与创建日回看、自我指派恢复、日期计数、交办集合、主树编辑、携带及时间看板。业务 API 全部 mock，未写入真实任务。
- 原入口 `/task-management/workspace/` 及兼容 `/task-management/` 均 200，HTML／JS／CSS 与发布产物逐字节一致；HTML no-cache，哈希资源 immutable。`health/live`、`health/ready` 均 200；未登录工作区仍 401。三个任务服务 healthy，Django check 和生产迁移检查通过，见 `deployment.log`、`public-verification.log`。
- 服务切换时间 00:18:48—00:19:35。只重建任务前端、后端、时间工作服务；全部非目标容器身份与启动时间均保持不变，包括数据库、Auth、Portal 和网关。不执行数据初始化，不修改负责人、计划日期或任务结构。
- 发布截图：`/tmp/calendar-unassigned-sxCcT0/self-assigned.png`、`/tmp/calendar-outgoing-9gubFY/outgoing.png`、`/tmp/personal-master-H7xUwD/master-tree.png`；构建版本的日历截图已目视检查。
- 回滚镜像保留前后端各自的 `before-unassigned-20261104-0WR8aN` 标签及 `rollback.override.yaml`。无 schema 变化，回滚只恢复应用镜像，不自动恢复数据库或覆盖后续业务数据。验证后清理本次临时静态服务、隔离恢复库及测试网络，保留正式库、备份、镜像和日志。
