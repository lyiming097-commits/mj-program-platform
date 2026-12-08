# 售前任务与人员工作量（2026-11-05）

统一预览：[打开迈杰服务2预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，登录后进入「售前服务 → 任务管理 / 人员工作量」。前端仅工作区预览，尚未正式发布。预览连接正式 API，保存任务、登记工时和上传文件都会实际生效，沿用现有登录、业务权限及操作审计。

## 数据表

本次仅新增下列三张表。员工复用 Auth 组织目录，项目复用迈杰服务2的 `service_projects`，业务员、方案负责人、项目性质由关联项目读取。每个任务直接保存一名当前负责人，不新增团队成员表或分派表；保留旧的节点轮次排期表，其记录不自动转为独立任务。

三张表都包含 `id`、`created_by / created_actor_id / updated_by / updated_actor_id` 及 `created_at / updated_at`，区分有效用户与代理操作者；均有独立 `revision`。其他字段如下。

| `presales_tasks`（共 34 字段） | 含义 |
| --- | --- |
| code | 服务器生成的唯一任务编号 |
| project_id | 必填售前项目，创建后不可更换 |
| parent_id | 可选父任务，同项目，禁止自指及循环 |
| node_id / round_id | 可选现有流程节点及稳定轮次 ID，不自动推进旧流程 |
| title / description | 任务名称（必填，255 字）与说明（最多 20000 字） |
| category | 需求调研、空间设计、技术方案、渲染、投标支持及已有方案/预算/维护等分类 |
| priority | 重要且紧急 / 紧急 / 一般 / 低 |
| urgency | 一般 / 紧急 / 非常紧急，与优先级分开；新建默认继承项目紧急程度 |
| assignee_user_id / assignee_name | 当前负责人稳定 ID 及经 Auth 校验的姓名快照 |
| requires_review | 是否需要审核，默认需要 |
| reviewer_user_id / reviewer_name | 指定审核人 ID 及姓名；需要审核时必填 |
| status | 未开始 / 进行中 / 待审核 / 已完成 / 已暂停 / 已取消 |
| review_status | 未提交 / 不需要审核 / 待审核 / 通过 / 退回 / 已撤回 |
| planned_start_date / planned_end_date | 可空日期，截止不得早于开始 |
| actual_start_at / actual_end_at | 系统记录开始工作及提交工作完成的时间 |
| completed_at | 最终完成或审核通过时间，与实际工作完成分开 |
| current_review_id | 当前审核轮次，历史审核不覆盖 |
| completion_snapshot | 完成时任务、人员、项目属性、存档文件及工时记录 ID 快照 |
| deleted_at / deleted_by | 软删除标记及有效操作者 |

归属周、时间管理、累计工时、项目相关人员、文件数量和可操作能力从记录计算，不重复落任务字段。时间管理按上海日期判断，截止当日不超期；待审核以实际工作完成时间判断工作交付是否延期。

| `presales_work_logs`（共 17 字段） | 含义 |
| --- | --- |
| task_id | 所属任务，保留引用 |
| contributor_user_id / contributor_name | 实际填报人，取当前有效身份，客户端不能代填他人身份 |
| work_date | 工作发生日期，用于人员工时归集 |
| hours | 大于 0、不超过 24，最多两位小数；数据库同时约束 |
| note | 工作说明，最多 10000 字 |
| request_key | 同任务、创建人下唯一，用于幂等重试；相同 key 的不同内容返回 409 |
| voided_at / voided_by | 作废时间与人员；保留原记录，不计入有效工时 |

更正工时采用「作废本人记录 → 重新登记」，所有增减要求任务版本。单条最多 24 小时，不限制跨任务全天累计。任务改派不会转移历史工时；待审核、完成、取消的任务不可增减工时。

| `presales_task_reviews`（共 22 字段） | 含义 |
| --- | --- |
| task_id / attempt | 任务及第几次提交，同任务轮次唯一 |
| submitted_by / submitted_name / submitted_at | 提交人 ID、姓名及时间 |
| submitted_revision | 提交后任务版本，决定时核对，防止沿用旧批准 |
| snapshot | 提交内容及当次存档文件、有效工时 ID 的不可变快照 |
| reviewer_user_id / reviewer_name | 本次指定审核人及姓名快照 |
| decided_by / decided_name / decided_at | 实际处理人、姓名及时间，撤回也记录 |
| result | 待审核 / 通过 / 退回 / 已撤回 |
| opinion | 处理意见，退回必填，最多 10000 字 |

提交需要全部未取消子任务完成。退回或撤回后可修改重提，每次新增审核记录；只有本次指定审核人能通过或退回，只有提交人能撤回。重新打开已完成子任务前，先打开已结束或待审核的祖先任务。

## 附件与历史保护

复用 `private_attachments` 的上传、私有下载与预览能力，仅扩展目标类型：

- `presales_task`：任务文件存档。编辑状态可以上传；提交后引用的文件永久保留，即使退回或重新打开也不能删除旧快照文件。
- `presales_review`：某次审核的修改意见文件，仅指定审核人在当前待审核轮次可维护，处理后只读。

两类目标仅接收 `general` 分类，单文件沿用 200 MB 限制；微信服务人员不能访问售前任务附件。附件写入与任务流转共用「项目 → 任务 → 审核」锁顺序。存档变更更新任务版本；意见文件更新审核版本，不改变已冻结的任务内容版本。

任务台账、详情及 CSV 包括业务员、方案负责人、项目性质、紧急程度、实际开始/完成、最终完成、归属周、时间管理及父任务。文件从台账进入存档或审核分区，历史提交可查看当次存档。已有子任务、工时、审核或存档文件的任务不可删除，应取消任务以保留历史和统计。

## 人员工作量

新增 `GET /api/after-sales-2/presales/workload`，与任务列表使用相同 App 角色和有效用户 CRM 可见范围，不新增人员权限或绕过项目范围。

- `period=month / quarter / year`，配合 `year / month / quarter`；默认当前上海年月。
- 可按 `projectId`、`personSearch`（姓名或 ID）筛选，`page / pageSize` 分页。摘要先汇总全部筛选结果，再分页展示人员。
- 任务数、完成数、待审核数和完成率：按任务计划开始日期归属周期，归于当前负责人；完成率使用同一批任务的分子和分母。
- 工时：按有效工时明细的 `workDate` 归属周期，归于实际贡献人。可以出现本期任务数为零但有工时的人。
- 关联项目数对负责任务和本期贡献任务取并集去重；父子任务只累计各自实际登记的工时，不给父任务重复汇入子任务工时。
- 未排期任务单列数量，其本期工时照常计入。没有负责任务也没有本期工时的员工不生成卡片，不虚构岗位或零任务团队名单。
- 传 `personId` 返回该人员的任务与工时明细，`detailPage` 独立分页。前端卡片、明细和筛选使用 `work*` URL 参数，任务详情复用任务抽屉并保护未保存内容。

任务统计接口原有按计划开始日期选择任务、累计这些任务全部有效工时的口径保留；页面明确显示口径，与人员工作量按实际工作日期的口径区分。

## 后端正式更新记录

用户已授权「后端更新及三张表迁移，前端只预览」。已执行：

1. 正式库完整备份，并恢复到临时新库验证后删除临时库；附件归档检查通过。
2. 在正式 `after_sales_2_db` 执行 `0032_independent_presales_tasks`。三表字段数依次为 34、17、22；发布后核验均为空，无样例业务数据。
3. 以原运行镜像为基础，仅覆盖本功能的 8 个后端文件，保留未涉及的在线代码。仅重建并启动 `mj_after_sales_2_backend`，其他运行容器 ID 保持不变。
4. 后端 readiness 返回 200、无待执行迁移；匿名任务与工作量请求均返回 401。前端未正式发布。

本机备份：

- `backups/apps/after-sales-2/presales-tasks-20261105.dump`
- `backups/apps/after-sales-2/presales-tasks-20261105-uploads.tar.gz`

发布镜像：`mj_program/after-sales-2-backend:presales-tasks-20261105`，ID `sha256:dc7c9f0e2eea383d6133effe27b9d0bd191cd5da0045f1d2386db43b589a8b72`。回滚镜像：`mj_program/after-sales-2-backend:rollback-presales-tasks-20261105`。新增表为兼容性迁移，回滚代码时保留新表及新增业务记录，不执行破坏性回退迁移。

发布证据位于 `.runtime/presales-tasks-release-20261105/`（不加入版本库），含备份哈希、恢复验证、表字段数量和容器变更记录。本机旧版 Compose 已重建后端容器后报依赖启动错误，已单独启动该已重建容器并完成上述核验；没有重启其他服务。

## 验证

- 发布镜像在专用 PostgreSQL 测试库执行 33 项专项测试全部通过，包含三项真实并发测试、权限/代理、CRM 范围及实时写入复核、版本冲突、重提历史、工时幂等、跨期工作量及附件保护。
- 发布镜像断网 SQLite 下任务、附件和需求文档回归 57 项通过（其中 3 项 PostgreSQL 并发测试按数据库类型跳过）；原有统计及轮次另 36 项 SQLite 回归通过。
- 旧附件回归直接运行于 PostgreSQL 时，测试中的 `FileResponse.close()` 触发连接清理，与 `TestCase` 外层事务冲突，出现连接已关闭；上述 SQLite 回归已通过，新增附件业务另在 PostgreSQL 专项中验证。
- 前端构建通过；任务、工时、审核、附件、人员工作量及导航保护共 10 项浏览器测试全部通过。原有统计、HTTP/HTTPS 预览连接及共享遮罩共 13 项浏览器回归通过，遮罩静态检查通过。已人工查看 1440 桌面任务页、1024 工作量页及审核抽屉截图。
- Django check、迁移差异检查通过；预览连接与浏览器测试记录见 `.codex-artifacts/presales-*.log`，截图为明确标识的隔离测试数据，未写入正式库。


## 任务中心布局调整（待确认）

桌面售前导航与页面标题改为「任务中心」。查询区统一为统计周期、分组维度、任务名称、职能、项目、状态、负责人七列，第二行查询/重置；修改筛选后点击查询生效。统计展示六项指标及分组任务数、进行中、已完成、完成率、工时。项目读取现有任务 options 的授权项目列表，负责人读取现有员工 directory（含拼音搜索），不写死名单。原手机入口保持不变。

新增本周（上海日期周一至周日）、全部周期；全部含未排期任务。已打回筛选匹配当前进行中且审核结果 rejected 的任务，不新增任务状态。新增八项职能选择并保留旧分类，不改写历史任务；0033 仅更新 Django category choices 状态。

前端仍仅统一预览。用户随后授权更新配套后端，已正式发布本周、全部、新职能及已打回筛选支持，发布记录见下文。单个接口失败不清空其他成功接口的数据和动态下拉。


本次验证：任务专项浏览器回归 10/10 通过，覆盖 1440 桌面、1024 桌面及手机入口；Django 隔离 SQLite 回归 34 项（31 通过，3 项 PostgreSQL 并发测试按数据库类型跳过）；迁移差异检查通过。截图 `.codex-artifacts/presales-tasks/task-center-desktop.png` 为隔离模拟数据，未写生产记录。日志为 `.codex-artifacts/task-center-{browser-final,backend,build}.log`。


## 任务中心配套后端发布（2026-11-05）

用户明确授权「更新配套后端」后，仅以当前线上镜像为基底覆盖 `presales_tasks.py`、`presales_task_models.py` 和 `0033_task_center_functions.py`，其他在线文件保留。镜像 `mj_program/after-sales-2-backend:task-center-20261105`，ID `sha256:cab579a864166ee1cbf6aa38799e4d30bacb3365ca3aa38df9af1fcd6e00ce31`。回滚镜像 `mj_program/after-sales-2-backend:rollback-task-center-20261105`；回滚代码不回退兼容性迁移。

- 数据库备份 `backups/apps/after-sales-2/task-center-20261105.dump`，已在临时数据库成功恢复验证；附件备份 `backups/apps/after-sales-2/task-center-20261105-uploads.tar.gz`，归档检查通过。
- 0033 已应用，无待执行迁移，三张任务表字段数维持 34/17/22，不改写历史分类。全部周期按周分组时，未排期记录归入「未排期」。
- 发布镜像断网 SQLite 专项测试 34 项：31 通过，3 项 PostgreSQL 并发测试按数据库类型跳过。Django check 通过，健康检查 200，外部匿名统计请求仍返回 401。
- 仅 `mj_after_sales_2_backend` 容器变化，前端和其他服务容器未重建。线上三个发布文件逐字节核验一致。运行时本周、本月、本季度、本年、全部周期边界与八项职能已核验。
- 发布证据 `.runtime/task-center-release-20261105/`；日志 `.codex-artifacts/task-center-release.log`、`task-center-release-image-tests.log`。未使用生产账号写入测试任务。


## 统计查询与分组联动调整（统一预览）

本次核对确认线上统计接口已将关键词、职能、项目、状态、负责人取交集后按周期选取任务，再依 groupBy 汇总。切换维度只改变分组，不强制改变同一批任务的总数、完成数与工时；筛选条件改变后，所有指标随命中的任务重新计算。

前端修正：初始化即冻结已应用条件，分页/导出/刷新沿用已应用条件；未查询的控件修改不会被分页写入 URL。新查询清理等待中的分页请求，加载时清空旧统计，保留过期响应拦截。表格首列随结果切换为职能、负责人、项目或项目性质，隐藏零任务分组，添加来自接口 summary 的合计行。多性质任务的分组允许重叠，但摘要和合计按任务去重，不累加重叠分组。增加待查询提示与周期/工时口径说明。

验证：构建通过；原有 10 项浏览器回归通过，新增组合筛选/四维切换/无结果/多性质去重/未查询条件分页隔离专项通过（单独重跑，修正了测试对空 URL 参数的预期）；后端隔离 SQLite 35 项（32 通过、3 项 PostgreSQL 并发测试跳过）。后台新增验证仅为测试，没有修改或发布后端业务代码。截图 `.codex-artifacts/presales-tasks/statistics-nature-filtered.png` 与 `statistics-query-state.png` 使用隔离模拟数据；未写入生产数据。前端继续只在统一预览，未正式发布。


## 前端生产发布（2026-11-05，用户已确认预览）

任务中心、任务统计组合筛选、方案设计职能、人员工作量和桌面项目查询（含叠加搜索）已正式发布。正式入口 https://oa.hzmaijie.com:4433/after-sales-2/ 。已进入统一预览的浏览器须先访问 https://oa.hzmaijie.com:4433/__preview/exit ，再进入正式入口。

本次仅重建 `mj_after_sales_2_frontend`，后端和全部其他既有容器 ID 保持不变，没有数据库迁移或业务数据写入。新镜像 ID `sha256:e4b5cb0f0f9ee3b790b1e0fb04eac2ff58e47c721054d370bacefe1164756426`，回滚镜像 `mj_program/after-sales-2-frontend:rollback-20261105-173334`。原静态资源备份 `backups/apps/after-sales-2/after-sales-2-frontend-release-20261105-173334-static.tar.gz`（归档检查通过）。

20 项浏览器回归串行全部通过，覆盖项目查询叠加、分组分页、任务/工时/审核/附件、统计组合查询、手机旧入口及 HTTP/HTTPS 预览连接。发布前校正了两条旧导航名称预期；初始并发运行有一项审核用例超时，串行完整通过后才切换生产。Docker 构建成功，正式 HTML、主 JS 以及任务中心和人员工作量模块的线上哈希核验通过，前端健康、两个域名 API readiness 均 200，匿名项目查询和任务统计仍返回 401。

发布证据 `.runtime/after-sales-2-frontend-release-20261105-173334/`，日志 `.codex-artifacts/after-sales-2-production-frontend-serial-tests.log` 与 `after-sales-2-production-frontend-deploy-final.log`。静态资源按正式 oa 域名验证；service 域名仅验证现有 API 健康，不承诺该域名提供 `/after-sales-2/` 前端。
