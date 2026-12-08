# 售前项目列表查询改造（2026-11-05）

## 实现范围与发布状态

桌面「售前服务 → 项目管理」按用户截图重构查询和结果区。五种视图为全部项目、按项目性质、按项目阶段、按销售、按设计负责人；原省份栏继续移除。项目详情、新建项目、原有登录、代理、业务权限和审计继续使用原组件和 API。手机仍使用原项目列表，不引入桌面分组查询。

经用户确认，**生产后端查询接口于 2026-11-05 17:15（上海时间）发布，前端于同日 17:37 正式发布**。统一前端预览访问已更新的生产 API，继续沿用原登录、业务权限与审计。预览入口为 <https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2>。本次查询改造不涉及数据库模型、迁移或数据回填；工作树中的其他任务中心迁移不属于本次查询发布范围。

## 下拉值与查询口径

| 字段 | 实现与真实来源 |
| --- | --- |
| 搜索项目名称 | 只匹配项目名称，不混入客户、地址或人员；完全匹配、开头匹配、包含匹配依次排序，然后沿用原创建时间顺序 |
| 搜索人名 | 销售负责人、全部设计负责人、全部方案负责人姓名或 ID 的包含匹配，多人记录不只查第一人 |
| 项目性质 | 截图五项：设备类项目、家具、装修、图文、集成；同时保留当前授权项目的实际历史性质值，不把历史“设备”等值强行重命名或合并 |
| 流程节点 | 实际 19 个售前节点，显示“序号. 节点名称”，提交稳定 nodeKey；进行中项目匹配任一启用活动节点，结束/停止的项目匹配其停留节点 |
| CRM 阶段 | 方案渗透、标前准备、挂网投标、待开标评审、中标公示、项目采购、中标待签；另有无 CRM 阶段。后三个截图新增阶段按 CRM 同名值匹配，**不**互换成合同阶段 |
| 启动时间起/止 | 沿用统计口径：项目实际开始日期，缺少时使用项目本地创建日期，按上海日期解释；边界包含当天，允许只填一端，默认不限日期 |
| 任务状态 | 独立任务中心记录：未开始、进行中、待审核、已完成、已打回；已打回对应 review_status=rejected，并与普通进行中区分。只要项目有一条匹配的有效任务即命中；删除或取消任务不参与计数 |

CRM 阶段对应关系已经用户确认。共享 CRM 售前准入新增“待开标评审、中标公示、项目采购”，原合同阶段继续原样保留在原业务链路；新桌面列表不自动将“待审合同、已签合同”纳入项目列表，不改写 CRM 商机或流程。

查询条件之间取交集。项目性质、流程节点、CRM 阶段、任务状态和日期选中或清空后立即叠加查询；名称与人名输入可点击“查询”或回车应用。切换顶部分类时应用当前全部可见条件（包括尚未提交的名称和人名），重置页码；再次点击当前分类也可应用条件。“重置”清空条件并重新查询。导出使用已生效条件，避免导出尚未查询的文字输入。

分组在完整授权和筛选结果上计算，随后分页；金额来自已有 CRM amount 或本地 projectInfo.amount，以元保存，页面和 CSV 转为万元。未填写与零区分；部分金额缺失时汇总只累计已填写金额。多性质/多人项目可属于多个分组，每个分组内去重，总项目数和总金额按项目去重，不把分组重复相加。销售和设计使用稳定人员 ID 分组，同名不同 ID 不合并。

结果列：项目名称、客户名称、项目性质、当前节点、CRM 阶段、启动时间、销售负责人、设计负责人、方案负责人、金额（万元）、任务（已完成/总数）、查看。

## 只读接口

`GET /api/after-sales-2/presales/project-query`

全部参数可选：

| 参数 | 值 |
| --- | --- |
| groupBy | all（默认）、nature、stage、sales、design |
| nameSearch / personSearch | 最长 200 字 |
| nature | 授权项目实际性质字符串，精确匹配 |
| nodeKey | 19 个真实节点 key |
| crmStage | 真实阶段字符串，或 __empty__ 表示无 CRM 阶段 |
| startedFrom / startedTo | YYYY-MM-DD；不合法日期或倒序区间返回 400 |
| taskStatus | not_started / in_progress / pending_review / completed / rejected |
| page / pageSize | 项目页码与每页条数，默认 1 / 20，上限 100；全部视图或 groupKey 的明细使用 |
| groupPage | 分组列表页，默认 1，每页最多 10 个分组 |
| groupKey | 分组稳定 key，只返回该分组的项目页；未知 key 返回空列表，不退回全部数据 |
| groupPages | JSON 对象，最多 10 个分组 key → 正整数项目页码；用于分组后台刷新与 URL 恢复，非法值返回 400 |
| export | csv 时按相同授权与筛选结果导出全部匹配项目，不受屏幕分页限制 |

普通响应包括 options、summary、groupBy、items、page、pageSize、total、totalPages、groups 和 CRM 来源同步状态。分组模式无 groupKey 时，每个 group 有独立的 items/page/total/totalPages 以及完整 count/amount/knownAmountCount；顶层 items 为空，并返回 groupPage/groupTotal/groupTotalPages。全部模式忽略旧 groupKey。

条件、视图、页码、分组页码使用 projectQuery_ 前缀保存在 URL。旧项目名称 search/nameSearch 链接可迁移；旧 province 不再被隐式应用。定时刷新保留正在查看的分组项目页。离开页面、打开详情/新建或身份变化时中止结果应用；旧请求不能覆盖新查询或新身份数据。失败保留输入、明确错误并支持重试，不用空结果冒充失败。

权限走 Auth 中间件、业务中间件、_ensure_app_admin、_visible_projects 及 CRM 授权范围。系统管理员、服务管理员、业务员按各自有效身份授权；代理不会继承操作者权限；微信和未授权人员不得访问，匿名为 401。列表、选项、汇总、分组及导出使用同一可见集合。CRM 拒绝/故障时只保留仍有权限的本地项目，明确提示来源失败。

CSV 使用 UTF-8 BOM、标准转义，并处理单元格公式注入；不虚构缺失人员或金额。接口不接收写操作。

## 测试证据

测试仅操作隔离数据库和浏览器 mock API，未用真实账号创建生产项目、任务或修改权限。

- PostgreSQL 17.4 独立临时容器：查询、原统计、CRM 来源和独立任务四个后端专项共 **133 项通过，无跳过**。新查询类包含 **25 项**；覆盖真实 HTTP 路由和鉴权中间件、匿名、三个管理角色、微信拒绝、代理有效身份、授权撤销、CRM 故障、CRM 新阶段导入、19 节点选项、多人搜索、多性质与同名人员分组、边界日期、组合条件、状态区分、删除/取消任务排除、全量汇总后分页、分组分页及恢复、未知分组、参数校验、零/缺失金额、CSV 单位/转义/公式注入、读接口拒绝写、查询次数不随项目数线性增长。
- SQLite 首轮四专项 **124 项通过，3 项仅 PostgreSQL 并发测试跳过**；之后新增鉴权与分页测试在 PostgreSQL 最终回归中全部运行。SQLite 中间版本新查询 24 项通过；最终新增的分组刷新测试以 PostgreSQL 结果为准。
- 新查询浏览器场景 **4 项通过**：显式查询、八字段参数、重置、导出已应用条件、五视图、分组项目分页、URL 恢复、迟到响应丢弃、失败恢复、原详情入口及手机原列表；检查 1920/1440/1024 页面无横向溢出。
- 原统计页面浏览器回归 **3 项通过**，包括详情复用、附件预览、查询错误与迟到响应、宽表/分组滚动、手机入口；测试已适配项目查询的新接口及新布局，统计内部表格主题仍保持一致。
- 独立任务、审核、工时、附件及人员工作量浏览器原专项 **10 项通过**（同次运行中的统计旧断言失败已修正并单独重跑通过）。工作树并行发生的任务中心文案/分类改动不计入本次查询实现范围。
- 前端构建、Django check、makemigrations --check --dry-run 通过。

日志（本机）：

- `.codex-artifacts/presales-project-query-postgres.log`
- `.codex-artifacts/presales-project-query-sqlite.log`
- `.codex-artifacts/presales-project-query-sqlite-final.log`
- `.codex-artifacts/presales-project-query-browser.log`
- `.codex-artifacts/presales-project-query-statistics-browser.log`
- `.codex-artifacts/presales-project-query-existing-browser.log`
- `.codex-artifacts/presales-project-query-build.log`

已人工检查隔离浏览器截图：`.codex-artifacts/presales-project-query/grouped-1920.png`、`grouped-1440.png`、`grouped-1024.png`、`all-1024.png`。截图数据均为明确标识的隔离测试项目，不代表正式库业务数据。

## 代码位置

- `backend/after_sales_2_api/presales_project_query.py`：只读查询、分组、选项、导出。
- `backend/after_sales_2_api/urls.py`：新增查询路由。
- `backend/after_sales_2_api/crm_source.py`：新增三个同名 CRM 阶段的准入。
- `frontend/src/components/PresalesProjectQuery.vue`：桌面查询及分组表格。
- `frontend/src/components/ProjectWorkspace.vue`：接入新查询，复用项目详情与新建。
- `frontend/src/components/PresalesWorkspace.vue`：桌面项目页按内容自然滚动。
- `backend/after_sales_2_api/test_presales_project_query.py`、`frontend/tests/presalesProjectQuery.browser.test.mjs`：专项测试。

后端发布只应纳入本次新增接口及其必要路由/CRM 阶段变化，先做正式备份与健康检查，不把工作树其他任务、迁移或未发布功能一并带上；正式前端待用户完成预览确认后再发布。


## 后端发布核验

- 发布镜像：`mj_program/after-sales-2-backend:presales-project-query-20261105-091355`。以发布前最新任务中心线上镜像为基础，仅叠加新查询文件、路由和 CRM 阶段支持，保留线上已有功能。
- 实际发布镜像在隔离 PostgreSQL 17.4 上运行新查询、原统计、CRM 来源三项专项：**99 项通过，无跳过**，其中新查询 25 项。日志：`.runtime/presales-project-query-20261105-091355/image-postgres-tests.log`。未将当前工作树其他测试或业务文件打包发布。
- 发布前完整备份数据库并恢复到临时数据库校验，随后删除临时恢复库；附件归档可列出，已记录 SHA-256。备份：`backups/apps/after-sales-2/presales-project-query-20261105-091355.dump` 与同名 `-uploads.tar.gz`。
- 仅重建 `mj_after_sales_2_backend`，其余运行容器 ID 保持不变，正式前端未更新。`RUN_MIGRATIONS=0`；发布前后生产迁移记录一致，本次没有执行迁移。
- 新路由解析与发布源码逐文件一致；公网 `/api/after-sales-2/health/ready` 为 200；查询及 CSV 导出匿名请求均为 401；预览入口正常返回 302 跳转。
- 生产验收未伪造身份、未创建测试业务数据；带身份的筛选、权限、分组和导出验证在隔离数据库 HTTP 测试完成，实际业务数据由用户通过预览复核。
- 发布核验记录：`.runtime/presales-project-query-20261105-091355/verification.json`。回滚镜像：`mj_program/after-sales-2-backend:rollback-presales-project-query-20261105-091355`，回滚仅替换后端镜像，无数据库迁移需要逆转。


## 叠加查询预览修正（2026-11-05）

用户反馈“按项目性质 + 家具”未叠加。排查发现前端下拉显示 draft，而切换分类仍读取上次应用的 applied 条件；后端 `_matching` 已对性质、CRM 阶段等条件取交集。前端现改为选框/日期即时应用全部条件，分类切换也统一应用可见条件，保持筛选、分页、URL 恢复和导出一致。本次未修改或重新发布后端，正式前端仍未部署。

浏览器新增混合性质/阶段场景：24 个隔离项目 → 家具 12 个 → 叠加标前准备 6 个 → 五种视图均保持条件 → 再加项目名 2 个 → 刷新/导出保持 → 清空性质 3 个 → 重置 24 个。新查询全套 5 项、原统计 3 项以及前端构建完成后，证据分别保存于 `.codex-artifacts/presales-project-query-stacking-browser.log`、`presales-project-query-stacking-statistics.log`、`presales-project-query-stacking-build.log`。


## 前端生产发布（2026-11-05，用户已确认预览）

任务中心、任务统计组合筛选、方案设计职能、人员工作量和桌面项目查询（含叠加搜索）已正式发布。正式入口 https://oa.hzmaijie.com:4433/after-sales-2/ 。已进入统一预览的浏览器须先访问 https://oa.hzmaijie.com:4433/__preview/exit ，再进入正式入口。

本次仅重建 `mj_after_sales_2_frontend`，后端和全部其他既有容器 ID 保持不变，没有数据库迁移或业务数据写入。新镜像 ID `sha256:e4b5cb0f0f9ee3b790b1e0fb04eac2ff58e47c721054d370bacefe1164756426`，回滚镜像 `mj_program/after-sales-2-frontend:rollback-20261105-173334`。原静态资源备份 `backups/apps/after-sales-2/after-sales-2-frontend-release-20261105-173334-static.tar.gz`（归档检查通过）。

20 项浏览器回归串行全部通过，覆盖项目查询叠加、分组分页、任务/工时/审核/附件、统计组合查询、手机旧入口及 HTTP/HTTPS 预览连接。发布前校正了两条旧导航名称预期；初始并发运行有一项审核用例超时，串行完整通过后才切换生产。Docker 构建成功，正式 HTML、主 JS 以及任务中心和人员工作量模块的线上哈希核验通过，前端健康、两个域名 API readiness 均 200，匿名项目查询和任务统计仍返回 401。

发布证据 `.runtime/after-sales-2-frontend-release-20261105-173334/`，日志 `.codex-artifacts/after-sales-2-production-frontend-serial-tests.log` 与 `after-sales-2-production-frontend-deploy-final.log`。静态资源按正式 oa 域名验证；service 域名仅验证现有 API 健康，不承诺该域名提供 `/after-sales-2/` 前端。


## 用户验收后的正式前端发布

2026-11-05 用户明确确认预览通过并授权生产发布。最终线上版本包括桌面项目查询、叠加筛选、移除省份栏、任务中心及新建任务弹框、人员工作量，并去掉售前顶部“招投标管理”菜单。

正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/>。已处于预览模式的浏览器可先访问 <https://oa.hzmaijie.com:4433/__preview/exit> 再进入正式入口。

准备切换时发现同一源码快照已由并行发布任务完成上线，已验证其全部源码哈希与本次快照一致，未重复重启前端。实际发布记录为 `.runtime/after-sales-2-frontend-release-20261105-173334`，镜像 `sha256:e4b5cb0f0f9ee3b790b1e0fb04eac2ff58e47c721054d370bacefe1164756426`。本次额外核验记录为 `/usr/local/mj_program_platform/.runtime/presales-frontend-release-20261105-093317/verification.json`。

- 实际发布任务串行浏览器回归 20 项通过，日志 `.codex-artifacts/after-sales-2-production-frontend-serial-tests.log`。本次独立快照镜像额外运行新查询 5 项、任务中心 11 项均通过，统计修正菜单断言后 3 项通过。开发服务器回归曾出现偶发加载超时，实际构建镜像回归全部通过。旧 `crmPresales` 桌面测试仍使用被替换的项目列表接口夹具，相关两项失败不计为通过；新查询专项覆盖当前接口和组合查询。
- 公网入口 HTML、19 个前端构建及相关入口资源与当前线上镜像一致；编译包包含项目查询及任务中心，无“招投标管理”菜单文字。仅 `mj_after_sales_2_frontend` 容器改变，后端、Auth、网关及其他容器保持不变，未执行数据库迁移。
- OA、服务两域名后端健康接口均为 200；项目查询、CSV 导出和任务统计匿名请求均为 401，生产核验未伪造身份或写入测试业务数据。
- 前端备份 `backups/apps/after-sales-2/after-sales-2-frontend-release-20261105-173334-static.tar.gz` 已校验可解包；回滚镜像 `mj_program/after-sales-2-frontend:rollback-20261105-173334` 与发布前镜像一致。后端此前发布的数据库及附件备份仍保留，本次前端发布不涉及数据库或附件写入。
