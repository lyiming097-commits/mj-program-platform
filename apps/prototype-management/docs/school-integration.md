2026-11-23 内部项目提议已接入精确的参与路由及语音授权，支持自动查看成员新增、当前负责人处理、项目级多人转交和本人确认；学校接口口径保持不变。接口、权限规则传递与开发验收说明见 [内部项目提议适配](internal-project-proposals.md)。本轮无新增迁移，未发布生产。

> 2026-11-23 当前源码已永久移除“原型结构与需求”、通用结构树管理及项目结构树关联，保留历史审计；仅开发环境应用移除迁移，生产未更新。后文带日期的发布与验收内容为历史记录，不代表模块仍可用。执行与恢复要求见 [移除说明](structure-requirements-removal.md)。

# 学校原型统一数据接口与内部应用切换

桌面正常项目新增筛选沿用源服务 `name`、`version_count_min/max`、`updated_from/to`、`updated_by`，BFF 原样透传。提议发起人与负责人目录共用源服务正常项目可见范围，保留原响应字段并增加必要的 `username`。界面显示姓名、账号及历史停用状态，不改变新增及转交校验。完整对齐清单和隔离验收说明见 `/usr/local/mj_prototype_proposal/docs/产品规划/内外系统桌面体验对齐.md`；本轮无迁移或生产发布。

学校、校方账号、学校及内部项目、版本、提议和附件保存在学校源服务。内部 App 保留平台权限及独立历史审计，不再注册结构树、节点、需求、专属附件和项目结构树关联模型；旧原型模块继续禁用。管理员设置默认页面与其余设置权限、手机布局保持不变。独立管理员与内部员工调用相同业务服务、事务、附件存储和校验。

## 请求路径与身份

- 独立前端：`/api/v1/`，使用本系统密码登录与 JWT 会话。
- 内部浏览器：`/api/prototype-management/school/`，使用平台 Cookie 会话。
- 内部 BFF → 源服务：`/api/internal/prototype-proposal/v1/`。所有记录 ID 保持 UUID 字符串，禁止转为旧整型 ID。
- 源服务逐次通过 Auth `auth/service/validate` 验证服务，再通过 `auth/introspect` 验证平台会话。只接受 `appId=prototype-management`、`serviceName=prototype-management-backend`。
- BFF 从现有平台会话与应用权限规则计算 view/edit/admin；覆盖浏览器传入的权限和服务认证头。浏览器不持有服务 Secret，不直接请求源服务内部接口。
- BFF 转发 `Authorization: Bearer <平台令牌>`、`X-Internal-Service`、`X-Internal-Auth-Secret`、`X-Prototype-App-Permission`。后两个头只能由受信后端生成。
- 有效人员与代理操作者均以 Auth 返回值为准。审计记录的 `platform_user_id` 是有效人员，`operator_platform_user_id/operator_name` 是实际操作者，`source_system=prototype-management` 标识内部来源。

平台人员首次调用或被分配时按唯一 `platform_user_id` 自动关联本系统 UUID；不合并同名管理员，不设置本地密码，不重新启用已停用身份。业务身份的 `role=admin` 仅供共用业务外键与服务判断；内部路由的授权由平台权限上下文单独限制，平台身份不能用本地密码登录。分配负责人不修改平台权限规则。

## 权限矩阵

| 接口/操作 | view | edit | admin |
| --- | --- | --- | --- |
| 学校、项目、版本、提议与附件读取 | 是 | 是 | 是 |
| 新建／编辑项目、发布版本 | 否 | 是 | 是 |
| 受理、转交、完成提议 | 否 | 是 | 是 |
| 删除本人提议 | 是 | 是 | 是 |
| 删除他人提议 | 否 | 否 | 是 |
| 开通/停用学校 | 否 | 否 | 是 |
| 校方账号列表、开通、停用、重置密码、学校管理员设置 | 否 | 否 | 是 |
| 管理独立管理员账号 | 否 | 否 | 否 |

确认办结和要求继续处理仍只能由原提交人操作。校方始终受学校范围限制，只读取已发布版本和相应附件；讨论回复功能不开放。

## 接口清单

以下路径相对两个内部前缀，字段为 snake_case。GET 列表筛选、权限错误和状态检查沿用 `/api/v1/`。

| 路径 | 方法 | 内容 |
| --- | --- | --- |
| `session/` | GET | `{user, permission}`，user 含本系统 UUID、identity_source、platform_user_id |
| `schools/`、`schools/{id}/` | GET / POST、GET / PATCH | 学校列表/创建、读取/启停 |
| `accounts/`、`accounts/{id}/` | GET / POST、GET / PATCH | 仅校方账号；PATCH active、is_school_admin |
| `accounts/{id}/reset-password/` | POST | `{password}`，8–64 位并通过密码校验 |
| `directory/` | GET | 业务人员目录，用于当前负责人/操作人展示 |
| `directory/employees/?q=&offset=` | GET | Auth 在职、启用人员搜索；`{items,total,org_revision}` |
| `projects/` | GET / POST | 分页列表/创建项目 |
| `projects/options/` | GET | 学校项目选项 |
| `projects/{id}/` | GET / PATCH | 详情含 versions、attachments、activities、people；资料更新检查 revision |
| `projects/{id}/versions/` | GET / POST | 版本列表／直接发布内部正式版本 |
| `versions/{id}/` | GET | 版本详情 |
| `proposals/`、`proposals/{id}/` | GET / POST、GET | 提议列表/提交、详情 |
| `proposals/{id}/{action}/` | POST | accept、assign、complete、confirm、reopen |
| `proposals/{id}/delete/` | POST | 无请求体；提交人或应用管理员软删除，204；重复删除 404 |
| `attachments/{id}/`、`attachments/{id}/content/` | GET | 附件元数据/流式认证内容 |

项目创建字段：`school_id,name,status,description,remarks`，负责人使用 `owner_platform_user_id` 或已有业务 `owner_id`，二选一。新建必须选学校；更新必须带当前 `revision`，学校不能更改。响应同时返回 `owner_id` 和可空 `owner_platform_user_id`；每次资料更新 revision 加一，过期返回 409，前端保留未保存输入并要求刷新核对。

版本 POST 为 multipart：`payload={"notes":"更新日志"}`，文件字段为 `prototype_files`、`other_files`、`architecture_files`，每组可重复。更新日志必填。创建时在项目行锁事务中分配编号，发布后默认仅内部可见。兼容 `publish:true`，明确拒绝 `publish:false`。附件本体通过 BFF 转发，不存入内部 App 数据库。

提议响应同时含 `assigned_to_id` 与可空 `assigned_platform_user_id`。`scope=assigned` 按调用人的平台关联 UUID 筛选。转交使用 `{assignee_platform_user_id}` 或 `{assignee_id}`；complete 必须提交非空 `body`。新提议在事务内绑定提交时的项目负责人；以后更换项目负责人不改旧提议，必须显式 assign。

项目列表筛选：`q,name,school,owner,remarks,status,version_count_min,version_count_max,latest_prototype,latest_notes,updated_from,updated_to,updated_by,sort,page`。提议列表筛选：`q,school,project,status,creator,assignee,scope,page`。分页响应 `{count,next,previous,results}`，每页 20 条。内部桌面 URL query 保存筛选、分页、项目、tab、proposal、edit、compose；项目内提议使用 pq/ps/pp，独立于外层列表。校方继续使用 Hash 路由。

错误：400 字段校验；401 会话/凭据缺失或失效；403 角色、学校、服务或停用身份无权限；404 不存在；409 资料并发/状态冲突；503 Auth 或源服务不可用。BFF 保留上游状态和字段，同时返回 `ok:false,error,fields`。断网不回退旧数据库，界面显示重试。

## 提议软删除

内部 BFF 新增 `POST school/proposals/{UUID}/delete/`，转发既有受信通道，成功 204。仅此路径允许平台查看人员提交本人删除请求，源服务按业务提交人 UUID 或应用管理员权限复核；其他写操作保持 edit/admin 限制。有效人员与代理操作者来自原平台会话，不接受浏览器指定身份。项目回收站上下文继续只读。

源服务增量迁移 `proposals.0006_proposal_soft_delete`，内部无新迁移。软删除保留状态、正文、附件、负责人及处理记录；列表、阶段统计、待办、项目内列表、项目数量和人员候选排除已删除提议。详情、附件及处理请求不可访问，重复删除 404。恢复项目不恢复单独删除的提议，彻底删除项目仍清理所有保留提议及文件。删除与学校业务审计同事务，BFF 不重复记成功日志。

桌面普通及嵌套详情按 `allowed_actions` 独立显示删除按钮，不受其他编辑按钮控制；手机不新增入口。确认取消和失败保留草稿，提交中保护导航；成功刷新统计及候选、修正空页、归还焦点，嵌套详情返回原项目页签并保留筛选。失效链接显示“提议不存在或已删除”并可返回列表。

源码、开发迁移和隔离验收完成后，已按授权发布生产版本 `proposal-soft-delete-20261020-085706`，源生产迁移已应用，内部无新增迁移。源全量 298 项、最终软删除专项 41 项、BFF 相关 PostgreSQL 16 项及浏览器 13 组通过；两端类型检查、构建、Django 和迁移检查及源 OpenAPI 校验通过。脚本/截图在 `/tmp/proposal-delete-acceptance/`，完整接口及回退说明见学校源工程 `/usr/local/mj_prototype_proposal/docs/提议与标注/提交与处理/提议软删除.md`。本次两端数据库和附件备份及隔离恢复迁移、正式页面和静态资源、13 组生产页面浏览器检查均通过；两端数据库容器未重启，验收未写入生产业务数据。私有发布回执与兼容回退配置见源工程 `/usr/local/mj_prototype_proposal/docs/提议与标注/提交与处理/提议软删除.md#生产发布`。回退后端必须兼容提议软删除，不得使用忽略删除状态的旧镜像。

## 网络与 Secret

源服务 Compose 的 backend 加入 `${PLATFORM_SERVICES_NETWORK:-mj_program_services}` 外部网，别名 `school-proposal-backend`，数据库仍仅在项目私网。`PLATFORM_AUTH_INTERNAL_URL` 默认 `http://auth-backend:8000/api/internal`。

内部 App 的 `app.manifest.yaml` 声明 `SCHOOL_PROPOSAL_API_BASE_URL`，默认 `http://school-proposal-backend:8000/api/internal/prototype-proposal/v1/`。使用该 App 已注册的 Auth internalService Secret；由平台生成的 Secret 挂载和共享 bootstrap 物化环境提供，BFF 也支持 `AUTH_SERVICE_INTROSPECTION_SECRET_FILE` 直接读取。不得将 Secret 写进 Vite 环境、源码或浏览器存储。此次没有修改平台根 Compose、Auth、网关或 Portal。

## 历史：内部项目关联原型结构树（已移除）

内部 App 新增项目 UUID 与本地结构树的关系元数据，位于项目信息独立卡片；不复制学校项目，不写旧原型表，不向学校源服务新增字段。内部 `GET/PATCH school/projects/{UUID}/structure-tree/` 在 BFF 通配代理前本地处理，仍校验源项目和平台身份。详见 [项目结构树关联](project-structure-tree.md)。增量迁移 `0011` 随源码交付，运行中数据库和容器尚未更新。

## 本地联调

1. 在校方原型提议项目根目录运行 `docker compose up -d postgres backend`、`docker compose exec backend python manage.py migrate`。源 Vite 继续 `cd frontend && npm run dev`，默认 5173，API 8001。
2. 内部 App 单独启动使用其依赖的开发数据库和已注册服务凭据（Secret 挂载）；运行迁移后启动 Django。配置 Auth 地址和上述源接口地址，不连接源数据库。
3. 内部前端可通过 `BACKEND_PROXY_TARGET=http://127.0.0.1:<内部后端端口> AUTH_PROXY_TARGET=http://<开发平台网关> npm run dev -- --port 5174` 启动。内部 Django 同时配置 `DJANGO_CSRF_TRUSTED_ORIGINS=http://127.0.0.1:5174`；使用其他主机名或端口时填实际 Origin，多个地址用逗号分隔。平台会话仍需在同一浏览器站点可用，必要时使用平台开发反向代理。
4. 仅重建/启动本地开发实例；生产发布另行安排。内部已运行的正式容器不会因源码改变而切换。

## 旧数据清理与切换顺序

旧接口默认返回 410 `PROTOTYPE_SOURCE_CHANGED`，manifest 固定 `PROTOTYPE_LEGACY_ENABLED=false`。旧代码、迁移模型保留供隔离回归测试，不能作为备用通道。

1. 备份正式内部 App 数据库，记录原型四表及其他模块数量；在维护窗口关闭旧写入，确认旧请求返回 410。此时新源码尚未部署的旧镜像仍会写入，必须先切换后端。
2. 在待切换内部环境先统计（不删除）：
   ```sh
   python manage.py clear_legacy_prototypes
   ```
3. 指定新建的受控备份文件执行：
   ```sh
   python manage.py clear_legacy_prototypes --apply --backup /secure-backups/prototypes-before-school-cutover.json
   ```
   命令在事务内锁定四张表，序列化记录和附件二进制，创建 0600 且不覆盖的备份，fsync 后验证 SHA-256 与反序列化记录数量，再依次清理操作记录、附件、版本、原型记录。备份失败不删除；空库重复执行无副作用。命令不在启动或自动迁移中调用。
4. 核对原型结构与需求、结构树、权限规则等保留；源服务当前数据不参与清理。恢复只在维护窗口验证过的隔离库或完整恢复流程中进行，不能开启旧写入口回退。
5. 接通学校项目、校方提议与学校账号管理入口，完成开学校/账号、项目、发布、预览、提议、负责人处理、原提交人确认的闭环。

本次仅在隔离库执行清理和恢复验证，未删除内部正式库旧原型数据。正式清理必须随上线切换执行。

## 验收证据

源服务新增 `integrations/platform/tests/test_integration.py`；内部新增 `tests/test_school_integration.py`，验证权限、UUID、平台身份、代理审计、停用、409、草稿发布和附件、提议负责人、共享学校与确认限制、BFF 头覆盖、流式内容、不可用无回退，以及清理的备份恢复/重复执行。

浏览器脚本和截图位于 `/tmp/school-unified-*`。隔离验收中的源服务与 BFF 为真实 Django/PostgreSQL 实例，Auth 使用契约测试服务；正式平台注册凭据及代理会话须在上线联调时再验证，不使用生产数据库做验收写入。

2026-10-15 本地验收结果：

- 源后端 104 项 PostgreSQL 测试及追加的 1 项真实并发编辑测试通过；内部后端 42 项 PostgreSQL 测试通过。两端 Django 检查、迁移一致性通过，源 OpenAPI 校验通过。
- 两端前端类型检查与生产构建通过；平台 19 个 manifest 静态校验通过（`--skip-secrets`，不包含服务凭据可用性校验）。
- 67 项真实 HTTP 检查通过，包含 UUID 一致、权限头覆盖、代理审计、停用会话、409、连续发布、大附件 SHA-256、分页，以及提议负责人和提交人确认限制。
- Playwright 完成内部开通、项目、版本、附件预览下载、校方提议、负责人处理及提交人确认；补测键盘焦点、历史、未保存保护、空状态与错误重试。桌面 1440×960、1024×768 和手机 390×844 已检查，包含长文本、工具栏控件完整边界、表格键盘横向滚动及分页刷新恢复。
- 清理命令只在隔离数据库验证，包含备份恢复、二次执行及其他业务表保留；内部旧原型四表保持 0 条。

汇总记录为 `/tmp/school-unified-verification.json`；分项报告为 `/tmp/school-unified-api-result.json`、`/tmp/school-unified-result.json`、`/tmp/school-unified-extra-result.json`、`/tmp/school-unified-visual-result.json` 和 `/tmp/school-unified-toolbar-result.json`。测试脚本、报告与截图留在 `/tmp`，不打包 Secret、数据库、媒体卷或构建缓存。本地交付不包含正式容器重建、旧正式数据清理和生产发布。

## 2026-10-15 容器切换完成

用户明确授权发布后，已发布学校系统与内部 App 的前后端镜像 `school-20261015-040703`。学校固定发布入口为 `http://172.16.100.21:8088/`，内部入口仍为 `http://172.16.100.21:18080/prototype-management/`；校方旧 `5173` Vite 前端继续保留。源 API 改用 Gunicorn、固定镜像及生产设置，服务别名仍为 `school-proposal-backend`，不再挂载后端源码。

切换前两端 PostgreSQL 备份已在隔离库完整恢复验证，附件另有备份；三个既有应用容器被显式重建，新增校方前端容器，数据库、Auth、网关与 Portal 不参与本次重建。旧写入口关闭后，专用命令事务清理旧原型 3 条、版本 6 条、附件 7 条、操作记录 14 条，命令备份在复制到宿主机后再次核验 SHA-256。

校方所有既有业务记录哈希一致，8 个附件可读取；内部其余 10 个业务模型的原记录哈希一致，结构树、需求与权限保留。四个容器均 healthy，254 个后端文件及 21 个前端静态文件与冻结产物一致。真实 Auth 服务凭据、人员搜索及准确 ID 查询通过，新服务对无效平台会话返回 401。发布浏览器检查使用真实静态资源，内部身份与业务响应仅在浏览器中隔离模拟；未生成或冒用真实平台会话，未写入验收业务记录。

源码目录的 `compose.published.yaml` 用于学校后续发布，默认复用当前数据库和附件卷；内部 App 后续发布仍采用 manifest 的服务地址和旧模块禁写配置。不能通过回退旧镜像重新开启旧原型写入。私有备份、回退配置、清理结果及发布回执分别位于源项目 `.runtime/deploy-20261015-040703/` 和内部 App `.runtime/deploy-school-source-20261015-040703/`，不纳入 Git 或交付包。

2026-10-15 内部前端追加修复已发布为 `row-open-20261015-044948`：项目、校方提议及项目内提议支持桌面整行打开，保留版本数和附件的独立操作、文字选择和表格拖动保护，以及关闭后归还名称按钮焦点；手机维持现有交互。同时移除原型结构与需求及通用结构树设置的前端入口，旧地址显示停用提示。生产构建及发布页面均通过 1440×960、1024×768、390×844 隔离浏览器检查；身份和业务接口只在浏览器中模拟，无正式业务写入。12 个发布文件逐一核验哈希，仅 `mj_prototype_management_frontend` 容器变化，后端和数据库未操作。回退配置与验收回执见 `.runtime/deploy-row-open-20261015-044948/`。

## 提议筛选与统计

桌面已移除独立提议池，统一使用 `/prototype-management/school-proposals/` 的 `status=pending` 阶段筛选查看待受理记录。支持学校、项目、发起人、负责人、关键词和分页，阶段筛选可切换或清空。旧 `school-proposals/pool/` 和 `school-proposals/?scope=pending` 链接保留查询、分页及详情定位并规范到普通列表的待受理筛选。平台 view 可读，edit/admin 可通过详情受理或转交。手机导航及学校隔离规则保持原状。

两个内部接口前缀均新增只读 `proposals/summary/`，返回 `{total,by_status:{pending,processing,review,completed}}`。支持列表筛选，忽略 `status` 和 `page`，保留范围与权限约束。BFF 仅允许 GET。列表与统计在处理后共同刷新，状态冲突返回 409，页面保留输入并提示刷新。

`directory/proposal-creators/` 为只读发起人筛选选项，返回提议历史涉及人员的安全业务信息，不包含账号名、密码或登录凭据；原 `directory/` 继续返回管理员负责人目录。两端只通过既有认证 API 共享提议记录和附件，不直接访问其他应用数据库。

## 版本记录操作与当前项目回收站

2026-10-15 已发布版本表及新增/修改表单，编辑人员可修改草稿或已发布版本的日志与附件、发布草稿；应用管理员另可删除和恢复整版。查看人员只读。软删除期间附件不可预览下载，提议保留关联且显示已删除；恢复原 UUID、编号及附件。手机保留原有布局与操作。

版本 API 新增 PATCH、delete、restore，写入携带 revision；回收站通过项目 versions 的 scope=deleted 查询。内外 API 及 BFF 均校验权限；409 保留输入。新编号包含回收站历史记录，草稿操作记录的校方可见性在发生时固化。详细契约在校方工程 `/usr/local/mj_prototype_proposal/docs/项目与学校开放/可见范围与学校/学校原型统一数据接口与内部应用切换.md`。

2026-11-23 开发版增加 `POST versions/{UUID}/purge/`（`{revision}`），学校与内部项目 BFF 均仅向应用管理员开放。版本须已软删除且没有任何提议引用，软删除提议也阻止彻底删除；项目回收站只读。成功 202 返回持久化文件清理任务，保留项目时间线与审计，不触发结构树关联清理。只回收末尾编号、不补中间空号，新 UUID 不复用；旧版本/附件链接返回 404。源迁移为 `projects.0009_version_purge_tasks`，内部无新增迁移。本轮未更新生产容器。完整契约见校方工程 `/usr/local/mj_prototype_proposal/docs/协作与版本/版本回收站彻底删除.md`，验收脚本、截图与报告在 `/tmp/version-purge-*`。

当前源后端/内部 BFF 镜像为 `version-ops-20261015-052454`，内部前端为 `version-ops-20261015-052454-ui2`。发布与回退的冻结配置、备份及验证在校方工程 `.runtime/deploy-version-ops-20261015-052454/`；禁止将源后端回退为不识别软删除的旧镜像。

### 移除不采纳流程

提议仅保留待受理、处理中、完成待确认、已完成四种状态；转交和提交人要求继续处理规则不变。独立 API、内部 API 及内部 BFF 的 `reject` 操作已移除，旧请求返回 404。增量迁移将历史 `rejected` 提议恢复为待受理，保留原负责人、关联版本、附件及全部历史记录，并追加明确标识为系统调整的处理记录。旧状态筛选链接自动切换至待受理并重置相关分页；原不采纳处理记录仍在时间线中显示。迁移重复执行不会重复追加记录，回退迁移不自动恢复旧处理结果。


2026-10-15 已恢复桌面「原型结构与需求」及「通用」结构树管理，发布版本 `restore-structure-20261015-071700`。管理员仍默认进入学校管理，编辑人员可进入通用，手机入口保持原状。类型检查和生产构建、28 组恢复模块浏览器场景、7 组学校业务回归、38 项隔离 SQLite 后端测试及 9 项展开状态测试通过；发布后再次检查两档桌面设置/节点跳转、角色权限和手机布局。浏览器身份及业务接口仅在隔离验收上下文中模拟，不使用正式账号写入业务数据。本次只更新内部前端容器，18 个静态文件哈希一致，后端、数据库及其他容器均未重启；保留当前学校筛选、版本软删除和提议四阶段流程。回退配置与验收回执见 `.runtime/deploy-restore-structure-20261015-071700/`，截图及临时脚本位于 `/tmp/restore-structure*`。

## 内部发起提议

平台桌面已补齐列表新增、项目最新发布版本快捷提议、指定已发布版本快捷提议，以及原内部提交人的确认办结和要求继续处理。新增表单保留当前项目上下文；学校和项目负责人只读，归属和状态由源服务确定。`proposal_mode=new`、`proposal_project`、`proposal_version` 独立保存新增入口，不参与主列表查询。详见 [源码与固定镜像发布清单](internal-proposal-release.md)。本次为源码及隔离验收交付，未自动更新正式容器。

## 内部新提议的校方负责人

新增提议必须选择项目学校的至少一名启用校方账号，复用搜索多人控件，不默认选择。使用 `GET school/projects/{UUID}/school-assignees/`；提议 multipart `payload` 提交 `assignee_ids`。项目内部负责人目录和结构树关联保持不变。

提议 `recipient_side=school` 时，内部编辑可调整校方负责人，受理和处理结果由当前校方负责人操作，完成后由原内部提交人确认或要求继续处理。按源响应 `allowed_actions` 显示操作，BFF 原样透传错误及 UUID，不接受浏览器自报身份。已有提议保留 `internal` 处理方向。

提议负责人筛选使用 `school/directory/proposal-assignees/`，可选择已有校方负责人；项目负责人筛选继续使用内部目录。仅新增桌面操作，内部手机入口及布局不变。源增量迁移为 `proposals.0005_proposal_recipient_side`，内部数据库无新迁移。发布只更新两端前端、源后端及 BFF；不得将不识别处理方向的旧源后端直接回退到新数据。

### 项目回收站详情

桌面回收站支持七类表头筛选和只读详情，项目/版本/提议/附件读取通过 BFF 传 `project_scope=deleted`；项目提议列表必须传项目 UUID。仅 edit/admin 可读，view 不可通过参数访问；写操作禁止使用删除上下文。结构树 GET 同样校验源项目删除范围，只保留查看与跳转。数量筛选含单独删除的保留版本，删除日期按上海自然日含首尾。恢复和彻底删除仍沿用原专用端点及 revision 校验。URL 保存筛选、页码、详情页签及嵌套提议，详情不触发外层列表重载。接口不可用不回退旧数据库；本次无模型迁移。


### 删除按钮外观统一（2026-10-20）

两端桌面“删除提议”采用平台“我要提议”详情的删除按钮样式：白底红字、浅红边框、浅红悬停底色及 14px 垃圾桶图标。按参考页面实际渲染尺寸适配各工程的基础字号，保持确认、忙碌、未保存保护及手机入口规则。

本次仅更新两个前端容器，发布标签 `proposal-delete-button-20261020-092136`；原镜像及回退配置保存在 `/usr/local/mj_prototype_proposal/.runtime/deploy-proposal-delete-button-20261020-092136`。两端类型检查、生产构建及 13 组浏览器回归通过，生产验收拦截业务请求，不写入业务数据。后端、数据库和清理任务保持运行。

## 普通提议分类退役

普通提议的 `category` 已从桌面列表、详情、创建请求及源服务的响应、筛选、OpenAPI 定义中移除。旧客户端传入值仅被忽略，不保存、不筛选；旧 URL 参数在导航时清除，其他定位及筛选保留。BFF 继续使用原有精确转发，无新增端点。数据库历史值及旧审计标签保留，新审计不再记录该字段。协作修改方案类型和附件分类不受影响。统一预览使用生产 API，后端变更需后续发布后生效。
