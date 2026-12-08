# 审批中心慢接口排查（2026-11-12）

## 结论

当前已实测的主要开销是每个业务请求重复读取 Auth 全量组织目录：读取 41 个部门、141 名人员需要串行请求 Auth 3 次，5 次采样为 353.096～389.344 ms，中位数 369.278 ms。审批数据库只有 2 个流程、2 个表单和 4 条申请，相关 Repository 读取为 0.673～4.955 ms，采样时未见锁等待。

正式前端同时等待多类数据、后端详情全量读取历史记录，会进一步放大等待或随数据增长恶化。应优先减少无关目录读取和前端阻塞，再优化详情查询及列表分页。

这些数字是线上容器内的只读组件测量，**不是带用户登录的 HTTP 接口完整耗时**，不包含用户网络、网关排队、Auth 会话校验和浏览器渲染。本次没有重放提交、审批、上传、权限保存等写请求，也没有改动应用逻辑、运行配置或部署版本。

## 线上版本与观测边界

- 检查时间：2026-11-12 06:19～06:24 UTC（北京时间 14:19～14:24）。
- 后端镜像：`sha256:7d1e8e4c48663365d050afdf4476898f8404c006b454ac5b440af2674bcd53d5`。
- 前端镜像：`sha256:54342f423431509cb22fdeb684080a6ea80e6157131c82d0f6518c4797a25230`。
- 后端、前端、PostgreSQL 均 healthy，重启次数均为 0。后端 Gunicorn 配置为 3 个 worker，未指定异步 worker。
- 已对照容器与工作区 SHA-256：`organization.py`、`permissions.py`、`services.py`、`handlers.py`、`portal_home.py`、`views.py` 一致。
- 正式前端分析依据发布保留源码 `.runtime/approval-settings-20261112-052637/source/apps/form-designer/frontend/src/`。工作区已有“更多”加载优化预览，不能视为线上已生效。
- 查询审批 App 自己的 PostgreSQL；组织数据通过该 App 原有服务身份调用 Auth 正式内部查询 API，未直连其他 App 数据库。只记录耗时、数量，不保存人员或申请内容。

## 实测

在运行中的后端容器内启动独立 Python 进程，使用原 Django 配置和 `organization_snapshot()`、`routing_users()`；每轮新建请求级 ContextVar 容器，保持真实请求的缓存边界。只在该诊断进程包装 `post_internal()` 记录耗时，不改变 Gunicorn 进程。Repository 测量在 `BEGIN READ ONLY` 事务内进行，并设置 5 秒 statement timeout。

| 样本 | 完整组织快照 ms | 部门查询 ms | 人员第 1 页 ms | 人员第 2 页 ms | 已有快照时构建人员映射 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 389.344 | 71.626 | 209.662 | 107.933 | 9.907 |
| 2 | 375.777 | 63.985 | 204.611 | 106.460 | 9.042 |
| 3 | 353.443 | 63.261 | 189.676 | 99.729 | 9.331 |
| 4 | 369.278 | 61.857 | 200.813 | 105.980 | 5.015 |
| 5 | 353.096 | 63.120 | 193.264 | 95.982 | 8.175 |

每轮调用为 `departments/search(offset=0, limit=100)`、`users/search(offset=0, limit=100)`、`users/search(offset=100, limit=100)`，返回数量为 41、100、41。Auth 当前搜索契约每页最多 100 条，不能直接通过增大 limit 消除分页。

| 数据读取 | 行数 | 5 次测量范围 ms |
| --- | ---: | ---: |
| WorkflowRepository.list_schemas | 2 | 0.884～4.955 |
| FormRepository.list_schemas | 2 | 0.673～2.442 |
| WorkflowRunRepository.list_all | 4 | 0.892～3.825 |
| WorkflowRunRepository.list_pending | 3 | 0.968～2.740 |

数据库采样没有等待锁的连接；当时为 3 个空闲连接及诊断查询自身。后端 CPU 约 0.57%，内存约 163 MiB；数据库 CPU 约 0%，内存约 38 MiB。这是瞬时采样，不能排除其他时段高峰。

## 具体问题与处理顺序

### P1：多数接口重复拉取全量组织目录

位置：`backend/form_designer_api/organization.py:13,46,123`、`permissions.py:43,61`、`views.py:85,179`。

`SnapshotMiddleware` 只在一个请求内缓存组织快照。普通成员如需判断管理员授权，会在 `capabilities()` 拉目录；多数业务接口随后又通过 `current_user()` 调用 `routing_users()` 获取完整人员映射。即便页面仅查看一条申请或一份表单，也要支付整份目录读取成本。多个 HTTP 请求之间不会复用快照。

影响接口（前缀均为 `/api/form-designer/`）：`auth/me`、`session`、`portal/home`、`workflows`、`forms`、`approval-records` 及详情、`tasks/inbox`、`tasks/history`、`workflow-runs/mine`、`users/directory`、`uploads/{id}` 及内容等。分类/权限等较早返回的路由，是否拉目录还取决于当前账号和管理员规则。

`permissions/directory` 还有额外重复路径：非平台最高权限的应用管理员在 `capabilities()` 已读取目录后，接口再次调用 `organization_snapshot(refresh=True)`。此分支可能读取两轮目录；本次未用真实账号执行该分支，不能将两倍组件耗时当作接口实测值。

建议：按接口实际需要加载身份及组织资料；普通详情优先使用已校验的 Auth 身份与申请快照，部门授权和主管解析按需查询。复用同一请求内构建的人员映射，目录快照若跨请求复用，必须有可靠的 `orgRevision` 校验和失效机制；权限变动、离职/禁用及提交时校验不能靠过期缓存。权限目录读取避免无条件重复刷新。

### P1：正式前端等待无关接口，且同类请求未合并

正式 `EmployeePortal.vue:296` 的刷新会同时请求流程、待办、处理历史、全量人员、本人申请、个人记录，等待 `Promise.allSettled()` 全部完成后才展示可发起流程。分类读取另外启动。正式 `ApprovalWorkspace.vue:233` 同时等待申请摘要、表单、流程和回收站流程。

正式 `api.ts:211` 的人员目录调用不合并并发请求。多个组件可能各自调用同一接口，重复触发前述组织读取；后端只有 3 个同步 worker，突发请求存在排队风险。本次没有进行生产并发压测，未测得实际排队时长。

建议：先显示流程目录；记录、统计和人员目录按需要加载；只对同一身份、同一参数的进行中读取合并，完成后释放，保持手动刷新读取最新权限和流程。已有该方向的前端预览及验证记录，见 [更多加载优化](home-launcher-performance-preview-20261112.md)，仍按预览验收流程发布。

### P2：申请详情先读取全部申请

位置：`backend/form_designer_api/services.py:829,939,1009`。

`get_approval_record(run_id)` 调用 `approval_record_schemas()`，读取并解析所有 `workflow_runs.result_json` 及所有流程，再在 Python 中按 ID 找一条记录。`uploads.py:97` 的文件读取授权也使用该详情函数，多个图片/附件会重复这段工作。

建议：详情改为按主键读取单条运行记录，仅在历史快照缺失时补对应流程/表单；保留原有发起人、当前处理人、历史实际处理人、抄送及字段可见性检查。附件授权复用同样的单条查询逻辑。当前仅 4 条记录，此问题属于已确认的增长风险，不能认定为本次当前 SQL 耗时的主要来源。

### P2：列表全量扫描，前端/内存内筛选

位置：`services.py:901,996`、`portal_home.py:7`、`repositories.py:185,200`。

`approval-records`、`tasks/history` 和 `portal/home` 会读取全部运行实例，再在 Python 中筛选。首页只返回每组最多 6 条，但后端先处理全部记录。`workflow-runs/mine` 虽在 SQL 中按发起人过滤，使用的是 `result_json::jsonb ->> 'applicantUsername'`，当前没有此表达式索引。

建议：按真实可见范围在数据库筛选，服务端分页，首页统计与前几条数据分开查询；数据量增长前规划发起人/参与人/状态/时间等可索引字段。必须先保证权限语义与旧标题/历史快照兼容，再添加相应迁移。当前小表顺序扫描合理，不应把所有 Seq Scan 当作问题。

### P1：缺少接口耗时观测

当前平台网关配置没有自定义 `request_time`、`upstream_response_time` 日志字段；Gunicorn 没有启用带耗时的访问日志。审批 PostgreSQL 的 `log_min_duration_statement=-1`，未加载 `pg_stat_statements`。

网关近 24 小时、最多 100000 行的采样，实际覆盖审批请求 2026-11-11 07:45:32～2026-11-12 06:22:37 UTC，共 4883 条：200 为 4768，201 为 2，401 为 35，499 为 78，未见 5xx。499 表示客户端提前断开，可能与关闭页面、切换或等待有关，不能据此推断接口超时。该样本包含预览或验证流量，非纯真实用户请求全集。

建议：增加路径模板、状态、总耗时、上游耗时、请求 ID，并分段记录身份校验、组织读取、SQL 次数/耗时。不要记录 Cookie、Token、Secret、人员目录或表单内容。网关变更走模板/生成机制，不直接手改 `.runtime/nginx.conf`。积累数据后才可给出可信的接口 P50/P95/P99 与超过 1 秒的请求占比。

## 后续验证重点

1. 真实登录下测首页、更多、打开申请、处理申请及带图片附件详情的完整 HTTP 链路；记录冷/重复打开和少量并发场景。
2. 优化前后比较 Auth 内部调用次数、SQL 次数、完整响应耗时及页面可操作时间。
3. 用隔离数据验证大批量记录时的分页/详情性能，并覆盖普通成员、分组管理员、总管理员、代理、离职/禁用和字段权限。
4. 提交/审批/上传等写接口的性能验证在隔离环境开展，不通过重复操作生产申请测压。
