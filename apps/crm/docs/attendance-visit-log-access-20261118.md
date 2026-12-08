# 考勤管理拜访可见性与工作日志只读

日期：2026-11-18。状态：10:13（北京时间）已正式部署，版本 `attendance-access-20261118`。

## 用户确认的范围

恢复考勤管理人员查看所有销售拜访与统计的权限。用户另行确认「可以查看全部销售日志，仅只读」。只调整电脑版入口和必要的共享后端权限，不修改手机专属布局、入口，不改现有人员授权或业务记录。

## 根因与实查

`get_user_crm_scope()` 已为考勤人员返回 `has_attendance_permission=true`、`can_view_all_visits=true`，但 `_filter_visit_queryset_for_crm()` 只处理管理员及客户归属/参与关系，没有使用全量拜访读取授权。考勤人员不因此获得客户详情权限，故查询被错误过滤为空；统计也复用此过滤。

使用生产只读事务核对胡彩芸的身份：权限为 attendance，两项授权均为 true。核对时 2026 年 11 月有 341 条未删除打卡记录，其中刘亚博 14 条，该考勤账号的查询均返回 0。这里是原始记录数，不是按客户、日期去重后的有效拜访次数。诊断脚本只查询，不修改业务数据。

工作日志此前明确只允许 admin/user，前后端都拒绝 attendance；这部分按本次明确授权增加只读访问。

## 修改

- `crm/views.py`：全量拜访读权限纳入列表、详情、历史及统计共同使用的过滤器；缓存策略升为 `customer-visitor-attendance-v3`。编辑删除等仍使用独立校验。
- `crm/worklogs.py`：区分读与销售写权限；考勤人员可以读取月度列表、已保存/已提交内容及空白日期，不能修改日志。日志条目带实际 `canViewCustomer`，客户信息仍使用原客户权限过滤；考勤只读身份不启用上报处理按钮。
- `crm/worklog_comments.py`：考勤只读可以查询本人原本有权看到的评论，不能发布；不因日志全量可见扩大私密评论范围。兼任销售的账号只有在原本人/团队/上报范围内才能发布评论，单靠考勤新增的读取范围不产生评论权限。
- `crm/worklog_review.py`：允许读取日志相关信息，明确拒绝考勤只读的审批请求；审批清单返回无审批能力。
- `worklog-permissions_web.js`、`CrmWorkspace_web.vue`、`CrmVisitManagement_web.vue`、`CrmWorkLogManagement_web.vue`、`CrmWorkLogRows_web.vue`：复用原入口、月历、列表及抽屉。纯考勤身份默认日志列表，仅显示查看入口，不生成本人提交待办或上报处理入口。销售叠加考勤身份保留原本人的写权限。
- `CrmWorkLogDrawer_web.vue`、`CrmWorkLogComments_web.vue`：尊重客户可见标记，避免只读日志尝试加载无权访问的客户详情；考勤只读不显示评论编辑器。新增客户标记只用于桌面分支，不改变手机保存请求。

部门及下级、直属部门、单人授权、排除成员仍通过现有权限解析；代理访问只按有效身份计算权限。撤销授权后不能复用先前全量缓存。

## 验证

所有浏览器业务 API 均模拟；后端测试使用隔离 PostgreSQL 容器，无生产网络、生产凭据或持久数据卷。

- 128 项后端检查通过：拜访客户权限、计数、周评论、拜访客户选择、工作日志、日志评论及审阅。
- 10 个日志工作台浏览器场景通过：新增考勤跨部门只读检查，保留销售本人、主管、上报、休息日、无考勤和错误恢复检查。
- 5 个完整 CRM 身份/终端场景通过：销售、主管、无考勤、考勤管理、手机。考勤场景实际进入拜访管理，验证非零拜访数、月历日志入口和只读日志列表。
- 显式参数构建通过：`python3 scripts/frontend-release.py build --app crm --env-file server.env.docker --source-root /usr/local/mj_program_platform --out-dir /usr/local/mj_program_platform/.codex-artifacts/crm-attendance-visibility-20261118/dist`。此为当前工作树验证产物，未用于替换生产镜像。
- 已检查月历、日志列表和只读详情截图；相关差异空白检查通过，用户级 `frontend-preview` 服务为 active。

证据目录：`.codex-artifacts/crm-attendance-visibility-20261118/`，包括 `diagnose.py`、`check-postgres.sh`、`postgres.log`、`browser.log`、`home.log`、`build.log` 及 `screenshots/`、`home/`。

## 正式发布

用户明确要求部署后，以 `.codex-artifacts/order-final-release-20261117/crm-source/` 和当时运行的 CRM 镜像为基线，隔离纳入 7 个前端文件及 4 个后端文件，保留其他工作树修改。显式使用 `server.env.docker` 构建；只替换 CRM 前后端服务，保留运行配置、网络地址、附件卷及 Secret 挂载，数据库容器不变，无迁移。

候选后端镜像的 128 项隔离 PostgreSQL 测试通过。候选和正式页面各 5 个身份/终端场景通过（测试框架计入父套件共 6 项）；134 个公开静态资源逐个与候选一致，旧会话资源保留，Auth 就绪，匿名客户、拜访和日志 API 返回 401。正式前后端健康，发布后的错误日志扫描未发现 traceback、HTTP 5xx 或 worker 故障。

使用生产只读事务和正常身份解析核验胡彩芸：本月 343 条原始拜访记录全部可见，刘亚博的 14 条全部可见；核验已有日志人员的读取权限，并抽查 3 位人员的列表和详情，均可读、不可编辑、不可发表评论或审批。这里只核对服务端实际身份权限，不代表在她的钉钉设备上代为登录验收。浏览器业务 API 全部模拟，未写测试数据或发送通知。

首次发布核验脚本缺少正式 Host，生成图片地址时被生产 `ALLOWED_HOSTS` 拒绝，流程自动恢复原镜像。修正脚本为正式域名后重新发布通过，未放宽域名校验、业务权限或修改业务代码；首次失败及回退证据保留在发布目录。

数据库、附件、旧镜像和源码回滚资料位于 `backups/apps/crm/attendance-access-20261118/`，已核实底层为指定新盘 XFS 并校验数据库导出、附件归档及 SHA-256。发布证据见 `.codex-artifacts/crm-attendance-release-20261118/`；最新正式前端源码基线为该目录的 `crm-source/`。
