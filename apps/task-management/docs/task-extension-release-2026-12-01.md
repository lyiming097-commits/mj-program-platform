# 延期审批工作台发布

2026-12-01 15:20（北京时间）切换正式服务，15:23完成验收，版本 `task-extension-inbox-20261201-v1`。任务前端、API及日期worker配套发布。

## 生效范围

- 工作台“我的待办”新增“延期申请”筛选和数量，只收本人当前有权限审批的待处理申请，仍计入全部待办且按任务去重。
- 延期审批不再混入“待我确认”；工作台原位详情使用原审批流程，保留原因、版本和申请ID校验。
- 共用任务节点移除批准／驳回延期按钮，任务、申请延期及撤回入口保留。
- 视图3两个延期测试文本分组此前已按用户授权整理，任务2077和2084保留。本次发布只验证整理结果，没有再次运行清理或初始化。

从 `task-workbench-20261201-v1` 的生产冻结源码叠加4个运行文件：`task_dashboard.py`、`App.vue`、`TaskDashboard.vue`、`taskNodePresentation.js`，同时附带相关测试。共享包及其他应用维持生产基线。无数据库迁移、业务初始化或任务回填。

## 验证

- 冻结源码在隔离PostgreSQL中70项测试通过，前端20项单测通过，无跳过。
- 显式指定 `server.env.docker`，通过标准配置预检和隔离源码生产构建。
- 候选与正式编译页面各3条浏览器流程通过，覆盖延期申请批准／驳回、必填原因、失败重试、计数刷新、工作台和通知模块。全部业务API拦截模拟，无生产测试写入。
- 候选与正式各55项真实数据只读检查通过，覆盖审批权限、延期计数、个人／公司／部门范围、任务本体及引用完整性和测试分组整理结果。使用只读事务、现有目录身份及真实业务权限，无用户令牌或实际审批写入；不代替真实用户登录验收。
- 54个正式静态资源及入口哈希匹配，旧入口资源保持可读，匿名受保护接口返回401。
- 三个服务健康、重启次数0；113个其他平台容器的ID和启动时间保持。
- 统一预览前端HTTP 200，正式同源API健康检查通过。预览使用公网同源API；内部Vite端口22000仅用于前端，直接请求该端口的API返回404，不是正式API故障。

## 备份与回退

备份目录：`backups/apps/task-management/task-extension-release-20261201-X11Tzh/`。

已确认新盘为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。源码、旧镜像、数据库及附件保存在此目录。旧镜像采用流式gzip备份，完成gzip完整性、归档目录和SHA-256验证；数据库使用 `pg_restore --list` 验证。没有删除既有备份或写入系统盘作为替代。

关键证据：`evidence/release-complete.json`、`cutover.json`、`production-api.json`、`production-browser.tap`、`production-assets.json`、`frozen-tests.json`。临时候选和隔离测试容器已移除，正式 `:server` 镜像标签更新为本版本。

回退前持有 `.runtime/platform-app-mutation.lock`，使用备份目录内的 `compose.base.yaml`、`compose.apps.yaml` 和 `previous.override.yaml`，明确平台根目录、项目名 `mj_program` 及 `server.env.docker`，仅切换任务前端、API及日期worker，执行 `up --no-deps --no-build --wait`。旧镜像为 `task-workbench-20261201-v1`，如需恢复镜像先验证 `previous/images.tar.gz` 校验和后加载。本次没有schema变更，正常回退不恢复整库覆盖上线后的业务记录。回退后同步恢复相应 `:server` 标签，再检查健康、静态资源和权限。
