# 我要提议

App ID: `feedback`.

## 桌面完成时间排序

各任务列表的“期望完成时间”和“预计完成时间”表头提供升降序箭头：升序从早到晚，
降序从晚到早，空日期始终排在最后。再次点击已选方向取消排序；两列及既有“操作时间”
排序互斥。排序重置到第一页，并保存在各视图偏好和 URL 的 `dateSort` 参数中。
手机保持原布局，不显示或应用新增排序。

`GET /api/feedback/items` 接受 `dateSort=expected-asc|expected-desc|estimated-asc|estimated-desc`，
在筛选后、分页前排序，同日期按创建时间和 ID 从新到旧排列；响应回传 `dateSort`。
无效值或与 `actionSort` 同时传入返回 400。统一 Vite 预览连接的正式后端尚未发布新接口时，
仅在开发预览中读取全部有权查看的筛选结果后排序，批次失败不展示部分排序结果；
正式构建使用后端排序。

验证：`feedback_api.tests.FeedbackItemTests`；前端
`node --test apps/feedback/frontend/tests/completion-date-sort.browser.test.mjs apps/feedback/frontend/tests/action-sort.browser.test.mjs`。

2026-11-19 11:38（北京时间）已正式发布前后端，生产 PostgreSQL 跨页排序及正式网页回归通过。
发布范围、验证和回滚见 [完成时间排序发布记录](docs/completion-date-sort-release-20261119.md)。

## 任务接受时间

`FeedbackItem.accepted_at` 为系统只读的首次接受时间；新任务默认为空，仅成功执行
“接受任务”（`accepted`）时在现有行锁和业务事务内写入服务器时间，已有值时保留原值。
转交、登记进展、提交完成、退回及其他操作不会覆盖它；失败操作不会留下时间。
迁移 `0033` 只新增可空字段，历史任务不自动补填或根据创建时间推算。

任务列表、详情和流程操作响应返回 `acceptedAt`（ISO 时间，空值为 `""`）。
桌面列表及详情展示到分钟；各桌面列表提供“接受时间”的年月日级联筛选，
筛选保存在 URL（`acceptedYear`、`acceptedMonth`、`acceptedDay`）和各视图偏好中。
重置清空筛选；手机沿用原布局，且不应用此筛选。
`GET /api/feedback/items` 支持 `acceptedDateYear`、`acceptedDateMonth`、`acceptedDateDay`，
按北京时间筛选后计算阶段数量及分页；月必须带年、日必须带年月，无效日期返回 400。

验证：后端 `feedback_api.tests`（含 PostgreSQL 并发接受），前端
`node --test apps/feedback/frontend/tests/accepted-time.browser.test.mjs`。
2026-11-17 09:59（北京时间）已正式发布前后端及迁移，验证和回滚见
[接受时间发布记录](docs/accepted-time-release-20261117.md)。

## 接收任务时填写预计完成时间

桌面点击“接受任务”打开居中日期弹窗，自动聚焦可直接输入的日期框；
“预计完成时间”必填，精度与“期望完成时间”一致，均为日历日期。
左侧按钮为“确认接收任务”，右侧为“取消”。弹窗展示发起人设定的期望完成日期，
实时显示 `max(0, 预计完成日期 − 期望完成日期)` 天；没有期望日期的历史任务显示无法计算。
日期不预填，不额外限制早于今天的日期。手机沿用原来的直接接受流程。

迁移 `0034` 新增可空、只读的 `FeedbackItem.estimated_completion_date`，历史任务保持空值。
接收使用现有流程接口 `POST /api/feedback/items/{id}/process-records`，桌面传入
`estimatedCompletionDate: YYYY-MM-DD` 和弹窗展示的 `expectedCompletionDate`。
新契约中日期为空、格式错误或不存在时返回 400；期望日期已变化时返回 409，请重新打开任务确认。
未传入新字段的手机和旧客户端保持兼容。仅原有可接受任务的当前负责人可提交，权限不变。
预计日期、首次接受时间、阶段、流程记录、历史及通知队列在同一事务内保存。
失败请求不留下部分更改；重复接受只成功一次，已有首次接受时间不会覆盖。
普通新建/编辑接口不能设置预计日期；客户端传入的延期天数不作为计算依据。

列表、详情和流程响应增加 `estimatedCompletionDate`（空值为 `""`）及
`estimatedDelayDays`（无法计算为 `null`），桌面列表及详情展示为只读字段。
延期天数由两份已保存的日期计算；发起人后续修改期望日期时自动重新计算，
接受时的日期和延期情况另保留在流程记录和操作历史中。
关闭、Escape、遮罩点击、浏览器离开及嵌入宿主关闭沿用草稿保护；失败保留日期，提交中禁止重复提交和关闭。

统一预览连接正式接口。正式后端尚不支持新增字段时，弹窗可预览填写和计算，但确认接收被拦截，
避免旧接口忽略预计日期后直接接受任务。正式发布前后端及迁移后即可正常保存。
验证和截图见 [预计完成时间验证记录](docs/estimated-completion-preview-20261117.md)。

2026-11-17 16:00（北京时间）已正式发布前后端及迁移，正式页面和统一预览均可保存预计日期。
发布范围与回滚见 [预计完成时间发布记录](docs/estimated-completion-release-20261117.md)。

## 桌面提议期望完成时间

桌面「我要提议」入口和应用内新建/编辑表单的「期望完成时间」为必填，显示红色星号。
留空或清空日期后保存会显示「请选择期望完成时间」，保留草稿且不发出保存请求；填写日期后清除提示。
此项为桌面表单校验，手机表单及其他来源的 API 契约保持原行为。
验证：`node --test apps/feedback/frontend/tests/recent-selections.browser.test.mjs`。

2026-11-16 10:29（北京时间）已发布首页公共提议入口和提议应用前端；正式网址复验通过。
发布范围、验证及回滚见 [期望完成时间必填发布记录](docs/expected-date-required-release-20261116.md)。

## 桌面提议视频异步上传

提议应用的新建/编辑表单支持 MP4、MOV、WebM，单个视频最大 200MB（200 × 1024² 字节）。
选择或拖入文件后立即异步上传，显示进度及服务器处理状态；上传期间可继续填写其他字段，
上传成功后才能保存。支持取消、重新选择和失败重试，失败时保留草稿。手机保留原表单和保存时上传流程。

`POST /api/feedback/video-uploads` 接收一个 multipart `file`，返回私有 `uploadId` 和 `expiresAt`。
上传不创建提议，也不替换既有视频。保存提议后，向原 `POST /api/feedback/items/{id}/attachments`
传 JSON `{"uploadId":"…"}` 关联视频；沿用提议编辑权限，并校验上传人的有效身份及实际操作人。
关联直接复用文件，无需再次传输；同一关联请求可重试，已用于其他提议或被替换的凭据不可复用。
内容已保存但附件关联失败时，重试仍使用原提议 ID。原 multipart 附件 API 继续兼容旧客户端。

移除/放弃草稿调用 `DELETE /api/feedback/video-uploads/{uploadId}`；已关联的文件不会被迟到的取消请求删除。
未知结果的中断上传由过期清理兜底：临时视频 24 小时过期，现有后台进程每五分钟清理最多 100 条。
文件写入和关联失败不会损坏旧附件；清理失败保留记录供下轮重试。迁移 `0032` 新增暂存表。
网关通过本应用 manifest 将请求上限设为 201MB，为 multipart 留出空间；大文件由 Django 临时文件处理器落盘。

验证：`manage.py test feedback_api.test_video_uploads feedback_api.tests.FeedbackAttachmentTests`；
`node --test apps/feedback/frontend/tests/video-upload.browser.test.mjs`（1440、1024、390）。

## 任务机器人通知

任务的成功操作在同一业务事务内保存 `FeedbackNotification`，提交后由
`dispatch_feedback_notifications` 通过共享 `platform_auth.robot_messages` 客户端调用
Auth 内部机器人接口。通知直接发给相关员工；一个事件的多个角色按员工 ID 去重。
关注人接收下表中需要通知的任务动态，转交任务除外。
取消关注不影响其作为负责人或发起人的办理通知。浏览、已阅、关注切换、失败及无变化的保存不通知。

| 操作 | 接收人 |
| --- | --- |
| 发起任务 | 当前负责人、当前关注人 |
| 接受任务 | 发起人、当前关注人 |
| 转交负责人 | 仅新负责人 |
| 登记进展、上传/替换/删除附件 | 发起人、当前负责人、当前关注人 |
| 提交完成、申请放弃 | 发起人（确认人，转交后不变）、当前关注人 |
| 退回处理、拒绝放弃、发起人直接终止 | 当前负责人、当前关注人 |
| 确认完成、同意放弃、修改内容/期限、删除、恢复、彻底删除 | 所有人均不通知，包括关注人 |

卡片采用固定通知标题和两行正文，唯一按钮为“查看详情”。标题统一以 `【我要提议】` 开头，
正文第一行为 `标题：{提议标题}`，第二行按接收人的业务角色显示：

| 场景／接收人 | 通知标题（省略统一前缀） | 正文第二行 |
| --- | --- | --- |
| 发起 → 负责人 | 你有一条新的任务 | 发起人：{发起人姓名} |
| 转交 → 新负责人 | 你有一条转交的任务 | 转交人：{操作人姓名} |
| 接受 → 发起人 | 你发起的任务已接受 | 接收人：{操作人姓名} |
| 提交完成 → 发起人 | 你有一条任务待确认完成 | 提交人：{操作人姓名} |
| 申请放弃 → 发起人 | 你有一条放弃申请待确认 | 申请人：{操作人姓名} |
| 退回 → 负责人 | 你的任务被退回处理 | 退回人：{操作人姓名} |
| 拒绝放弃 → 负责人 | 你的放弃申请未通过 | 确认人：{操作人姓名} |
| 直接终止 → 负责人 | 你的任务已终止 | 操作人：{操作人姓名} |
| 登记进展／附件变更 → 发起人、负责人 | 你的任务有新动态 | 操作：{操作人姓名} · {操作名称} |
| 需要通知的操作（转交除外） → 仅作为关注人接收 | 你关注的任务有新动态 | 操作：{操作人姓名} · {操作名称} |

办理角色的文案优先于关注动态；转交给发起人本人时，使用新负责人文案，一人仍只收一张卡片。
事件内容和 UUID 保存后不随模板更新而修改；已进入队列的通知沿用原快照，防止重试产生幂等冲突。
默认链接为 `https://oa.hzmaijie.com:4433/?app=feedback&itemId=<ID>`，可通过可信部署环境
`FEEDBACK_PORTAL_URL` 调整入口。Auth 将按钮转换为钉钉工作台 AppLink，目标页面保留现有登录和权限校验。
删除后的链接仍指向原任务，按现有页面显示记录不可用；恢复后可再次查看。

后端容器由 `run_services.py` 同时管理 Gunicorn 与通知进程；任一子进程退出时停止另一进程，
由容器重启策略恢复。通知按接收人独立保存，单个离职/不可用账号不阻止其他人接收。
数据库租约防止并发认领，进程中断后可恢复。重试先查询原 UUID；仅当查询返回 404 时使用原编号、
原内容和原接收人再次提交。`accepted` 表示钉钉已受理，不代表已读；明确失败、部分失败和不确定结果
保留在本地及 Auth 已创建的发送记录中，不自动换编号重发。管理员可在机器人群发历史按“我要提议”查看。
部署只对之后发生的操作产生通知，不追溯群发历史任务。

验证：`manage.py test feedback_api.test_notifications`；PostgreSQL 环境额外验证并发认领及事务提交前不可见。
需要人工运行一次调度时可用 `manage.py dispatch_feedback_notifications --once --limit 100`，
该命令会真实发送已提交的待发通知，仅用于正式调度/运维，不用于发送测试消息。

### 每日任务统计

每日北京时间（`Asia/Shanghai`）09:00，由现有通知进程为每个当前需要办理任务的人生成一张个人统计卡片：

```text
【我要提议】你的每日任务统计
你有 X 条任务待接收
你有 Y 条任务待确认
你有 Z 条任务进行中
［查看任务］
```

顺序固定为待接收、待确认、进行中。三项都为 0 时不发；任意一项不为 0 时完整展示三项，包括 0。
待接收按当前负责人统计任务池任务；待确认按发起人统计完成待确认及放弃待确认；进行中按当前负责人
统计处理中的任务。放弃待确认只计入确认人的待确认，不计入负责人的其他两项。已完成、已终止、
已删除的任务不计入，仅关注或参与执行不会增加个人待办数。统计通过一次数据库查询获取一致快照。
按钮“查看任务”打开正常门户的 `https://oa.hzmaijie.com:4433/?app=feedback` 任务列表。

迁移 `0030` 初始化 `FeedbackDailySummarySchedule`，从部署后的下一个北京时间 09:00 开始。
调度游标与通知记录在同一事务内保存；日期/接收人唯一键及行锁防止重启、并发调度重复生成。
统计复用 `FeedbackNotification`，`action=daily_summary`，`item_id=NULL`，业务编号为
`feedback:daily-summary:YYYY-MM-DD`，不伪造任务编号。发生故障后，当日 09:00 之后恢复可生成当天统计，
不补发过去日期；09:00 前恢复则等到当天 09:00。零接收人也推进游标，当天不重复统计。
平台队列继续负责异步发送，09:00 是生成/入队时间，不代表所有钉钉客户端同时收到。

验证：`manage.py test feedback_api.test_daily_summary feedback_api.test_notifications`，覆盖时区、
零值、状态/角色归属、重启、事务失败重试、卡片顺序与 PostgreSQL 并发调度。

### 工作日办理提醒与延期认可

任务池、处理逾期、完成/放弃待确认及领导介入的办理提醒，复用现有迈杰小智通知进程。
工作日北京时间 09:00 生成卡片，点击“前往处理”打开原任务抽屉；打开或阅读消息不会完成办理。
两工作日按“今天、明天等待，第三个工作日早上提醒”计算，排除法定假日并包含调休工作日。
任务池及处理逾期在首次提醒的下一工作日起，每日同时提醒负责人和其钉钉部门主管；
完成/放弃待确认只每日提醒发起人，领导介入只每日提醒指定介入人员。提醒不改变任务状态。

桌面任务详情支持负责人申请新的预计完成日期，由发起人认可后生效；暂不认可仍保留待办和原计时。
等待认可期间每天提醒发起人，到第三个工作日早上增加负责人和主管提醒，主管可直接认可日期。
等待认可不妨碍提交办结，办结时关闭延期待办及后续提醒；认可后再次逾期沿用原规则。
主管取负责人最深的钉钉部门，同层取部门 ID 最小者；本部门无主管则逐层向上查找。

迁移 `0035_working_day_reminders` 新增待办、计时、幂等操作及调度表。
前后端需协同发布；后端未支持时统一预览只允许填写，不会提交延期操作。
法定工作日依赖固定版本 `chinesecalendar==1.11.0`（支持至 2026 年）；新年度需更新官方日历数据并回归节假日边界。
规则、API、验证及预览边界详见 [工作日提醒与延期认可](docs/task-reminders-20261120.md)。

## 提议统计

桌面侧栏“提议列表”下方提供“提议统计”，地址为 `/feedback/statistics/`。
默认当年当月，月份按北京时间计算；桌面页面左右各占一半显示发起人统计、完成人统计。
两张表各自选择统计月份、多选状态和多选问题分类，独立加载、重试和重置，互不影响。
问题分类默认全选，支持搜索、全选及清空；清空后显示空表，“重置”恢复全选。
发起人默认包含处理中、完成待确认、已完成；完成人默认包含完成待确认、已完成。
表格显示各状态数量及合计，按合计从多到少排列，同名人员按员工 ID 分开统计；已删除提议不计入。

发起人表按任务发起月份归属，完成人表按最近一次有效提交完成的月份及实际提交人归属，
确认完成的操作人不作为完成人。退回处理后原提交失效，再次提交按新月份和新提交人统计，
同一任务只计一次。旧任务没有可追溯的提交完成记录时，不推测完成人和月份。
状态筛选使用当前状态；完成人表即使选择其他状态，仍要求存在有效提交完成记录。
多选在“完成”或点击外部时应用，“取消”或 Escape 放弃草稿；清空状态显示空表。
两张表的月份（`creatorMonth`、`completerMonth`）、状态及问题分类（`creatorCategories`、`completerCategories`）保存在 URL，刷新、前进后退和本次会话切换侧栏后可恢复。
分类参数缺省或 `all` 为全选，空值为清空。各表“重置”仅恢复该表当前月、默认状态及全部分类；旧链接的 `month` 参数仍作为两张表月份的默认值。

`GET /api/feedback/statistics` 沿用应用使用权限，支持 `month=YYYY-MM`、
`creatorStates=processing,completed,archived`、`completerStates=completed,archived`，
状态参数缺省使用上述默认值，`none` 或空值表示不选状态。`categoryIds=1,2` 按问题分类筛选，缺省统计全部（含未分类），`none` 或空值为空表。
分类 ID 最多 100 个，校验正整数及数据库范围；不存在的分类不匹配任务。返回 `creators`、`completers`，
每行包含 `userId`、`name`、`total` 和按状态键名保存的 `counts`；响应不缓存。
该功能只读取任务与流程记录，不修改任务、不生成机器人通知，无新增数据库迁移。

验证：`manage.py test feedback_api.test_statistics`，以及
`node --test apps/feedback/frontend/tests/statistics.browser.test.mjs`。

## 问题直达链接

使用 `/?app=feedback&itemId=<问题ID>` 可在正常门户工作区内自动打开问题详情抽屉，背后为全部任务列表。独立应用地址为 `/feedback/items/<问题ID>/?scope=all`。两个入口均使用现有登录态和业务权限；未登录时沿用平台登录流程，登录后可重新打开链接。

提议应用仅向同源门户父窗口报告当前问题编号（`mj.portal.feedback.location`），门户校验发送 iframe 后同步地址。通过链接或浏览器历史跳转到另一问题仍经过未保存修改保护；关闭抽屉、返回、切换门户标签和刷新不会把问题编号带入其他应用。

## 处理过程展示

桌面详情的处理过程左列为操作，中间为操作人与富文本说明，右侧为时间。
阶段作为横跨整表的独立分界行，仅显示阶段名称；发起任务显示初始阶段，之后只在阶段变化时插入。
保持记录时间倒序，阶段结果位于产生该阶段的操作上方；登记进展、同阶段转交不重复插入阶段行，
加载更多也不额外生成分界。放弃待确认按实际流程状态展示，拒绝后恢复原阶段；领导介入同样适用。
阶段行不计入处理记录条数。手机保留原阶段分组布局。

验证：`node --test apps/feedback/frontend/tests/process-timeline.browser.test.mjs`。

### 转交说明

桌面“转交任务”在新负责人下方提供选填的富文本“转交说明”，复用现有编辑器，支持文字格式及粘贴图片。
“转交”和“转交并关注”均将说明随同一次转交提交；处理过程保留“负责人由 A 转交给 B”，并在下方显示说明。
服务端沿用处理说明的格式清理与长度校验；说明与负责人变更、处理记录、关注操作保持同一事务。
空说明兼容原转交行为，手机保留原弹窗布局。说明纳入未保存保护，关闭、取消、Escape 和完整遮罩点击均提示；
提交失败保留人员选择与说明。原转交权限、阶段及通知接收范围不变。

验证：后端 `feedback_api.tests`；前端 `node --test apps/feedback/frontend/tests/transfer-note.browser.test.mjs`。

## Start Here

- `frontend/src/App.vue` owns the platform shell, navigation and page switching.
- `frontend/src/components/feedback/FeedbackListPage.vue` contains the searchable, paginated desktop and mobile list.
- `frontend/src/components/feedback/FeedbackDetailPage.vue` and `FeedbackFormPage.vue` contain the standalone detail, create and edit pages.
- `frontend/src/components/feedback/RichTextEditor.vue` and `EmployeePicker.vue` contain the rich-text and Auth employee controls.
- `frontend/src/components/AdminPermissionSettings.vue` contains the Auth organization based administrator and regular-user assignment page.
- `backend/feedback_api/models.py`, `views.py`, `permissions.py` and `urls.py` contain the feedback data, employee directory and permission APIs.
- Edit `frontend/src/styles.css` for App-specific layout, colors and responsive styles.
- Keep routine work inside `apps/feedback/`; leave `api.js`, `session.js` and `config.js` unchanged unless the App's API or login integration really changes.

## Feedback source API

Desktop task lists support selecting multiple categories in the category filter,
following the App template: check options continuously, then choose 完成 or click
outside to apply; 取消 or Escape discards the current selection draft. Clearing
the field removes the category restriction. Mobile retains its single selection.
Task list URLs and saved tab preferences store categories as comma-separated IDs
and continue to accept earlier single-category values.

Desktop task-stage filters in all task lists and their recycle views also support
multiple selections, using the same 完成 / outside-click and 取消 / Escape behavior.
The stage buttons toggle individual selections and stay in sync with the table
filter. Matching any selected stage is sufficient; clearing the filter removes
the stage restriction. All selected values persist in the URL (`stage`, separated
by commas) and each view's preferences. 等我确认 retains its confirmation-stage
options; 我执行中 remains fixed to 处理中. Mobile retains single selection.
Verification: `node --test apps/feedback/frontend/tests/workflow-filter.browser.test.mjs`.
2026-11-17 10:12（北京时间）已正式发布，验证及回滚见
[阶段多选发布记录](docs/workflow-multiselect-release-20261117.md)。

Desktop 全部任务 also provides cascading 年/月/日 filters under 创建时间,
using the same controls as 期望完成时间. Selecting a year or month clears its
dependent fields; 重置 clears both date filters. Creation filters return to page
1 and are retained in the URL (`createdYear`, `createdMonth`, `createdDay`) and
saved view preferences. They apply only while the creation column is visible;
selecting only terminal workflow stages or switching to mobile clears this restriction.
`GET /api/feedback/items` accepts `createdDateYear`, `createdDateMonth` and
`createdDateDay`, using the Asia/Shanghai calendar before counts and pagination.
Month requires year, day requires month, and invalid dates return HTTP 400.

Only the desktop 全部任务 view shows 操作时间 between 负责人 and 创建时间.
When the selected stages contain only 已完成 and/or 终止放弃, both 操作时间 and
创建时间 are hidden, and the action-time sort is cleared. Mixed selections that
include an active stage and the unfiltered all-tasks list retain these columns,
regardless of selection order.
It displays the elapsed time since the latest workflow action in 24-hour days,
rounded to one decimal (for example, `5.6天`), and refreshes every minute.
Content edits, attachment changes, follows, reads and recycle operations do not
reset it. Rows in 已完成 show `-` without an action-time tooltip, including in
unfiltered and mixed-stage lists; 完成待确认 retains its elapsed time while awaiting confirmation.
2026-11-17 13:05（北京时间）已正式发布此显示修正，验证及回滚见
[已完成任务隐藏操作时间发布记录](docs/completed-action-time-release-20261117.md)。
The task API returns `lastActionAt` from the latest process record, falling back
to `createdAt` when no process record exists. Lists also return `serverTime` to
align the display with the server clock; no new database field is required.
The column header has ascending (shortest first) and descending (longest first)
arrows. Selecting the active arrow again or using 重置 restores the default order.
`GET /api/feedback/items?actionSort=asc` (or `desc`) sorts all matching records
before pagination using the unrounded duration, with task ID as a stable tie-breaker.
Sorting returns to page 1 and is kept in the URL and the desktop all-tasks view's
saved preferences. Other views, recycle mode and mobile retain their default order.

`GET /api/feedback/items` accepts `categoryId=1,2` or repeated `categoryId` parameters
(up to 100 distinct positive IDs). Matching any selected category is sufficient;
other filters, pagination, workflow counts, access checks and recycle scope still
apply. Omitting the parameter or passing an empty value removes this restriction.

Feedback can optionally be associated with an App and with one stable location
defined by that App. The source values have these meanings:

- Omit both `appId` and `sourceId` for feedback created directly in the feedback App.
- Send only `appId` for feedback created from an App-wide entry point.
- Send both `appId` and `sourceId` for feedback created from a specific record,
  field or page location. `sourceId` is opaque to the feedback service and only
  needs to be stable and unique within that App.

Create feedback through the existing authenticated endpoint:

```http
POST /api/feedback/items
Content-Type: application/json
```

```json
{
  "appId": "crm",
  "sourceId": "opportunity:42:amount",
  "title": "商机金额显示不正确",
  "detailHtml": "<p>问题描述</p>",
  "assigneeUserId": "user-id",
  "categoryId": 1,
  "orgRevision": "7"
}
```

`appId` uses the lowercase manifest App ID and is at most 64 characters.
`categoryId` is required for public creation and cannot be explicitly cleared on edit.

Desktop proposal forms show 最近填写 below category and assignee, with up to three
distinct choices per field. `GET /api/feedback/recent-selections` returns
`categories: [{id, name}]`, `assignees: [{userId, name, ...}]` and `orgRevision`.
The server derives the owner only from the authenticated effective user; there is
no user-ID override, including for administrators and proxy sessions. Responses
are private and not cached. Successful create/edit transactions remember the
submitted category and assignee by stable IDs; failed or cancelled drafts do not.
Repeated choices move to the front. Existing own proposals supply initial
choices; removed categories and unavailable employees are excluded. The global
and application forms use the same endpoint and shared controls. Mobile layout
retains its existing controls.

`sourceId` is at most 255 characters. A non-empty `sourceId` requires `appId`.
The association is immutable after creation, while the same `appId + sourceId`
may be used by multiple feedback records.

An App can fetch its newest non-deleted feedback records in one request:

```http
GET /api/feedback/apps/crm/items?limit=20
GET /api/feedback/apps/crm/items?sourceId=opportunity%3A42%3Aamount&limit=20
```

`limit` defaults to 20 and must be between 1 and 100. Omitting `sourceId`
returns all feedback belonging to the App; supplying it filters by an exact
location ID. Supplying an empty `sourceId` returns only App-wide feedback.
Results are ordered by `createdAt` and feedback ID, newest first. The response is
lightweight: it includes the source IDs, title, a plain-text detail excerpt
(at most 500 characters), current workflow state, responsible person, creator
and timestamps, but not rich HTML, inline images, attachments or action
permissions. Use
`GET /api/feedback/items/{id}` when the full feedback detail is needed.
The response also includes `offset`, `total`, `openTotal` and `hasMore`;
`openTotal` excludes terminal `archived` and `aborted` records. Pass a
non-negative `offset` to load additional records without changing the existing
`limit` contract.

For a table that needs record counts for several visible locations, use one
bounded summary request instead of issuing one request per row:

```http
GET /api/feedback/apps/product-archive/source-summaries?sourceId=price-review%3Aproduct%3A7%3ApriceInfo.a1Approved&sourceId=price-review%3Aproduct%3A8%3ApriceInfo.a1Approved
```

Between 1 and 100 non-empty `sourceId` values are accepted. Duplicate IDs are
collapsed while preserving first-seen order. The response includes every
requested source with `count` for all non-deleted records and `openCount` for
records that have not reached `archived` (已完成) or `aborted` (终止放弃),
including zero counts. The App item list likewise returns `openTotal` beside
its all-record `total`; completed-awaiting-confirmation and abort-awaiting-
confirmation records remain open until their workflow reaches a terminal state.

The shared frontend package exposes the page-level integration without each App
reimplementing the drawer or request contract:

```js
import {
  inferPlatformFeedbackAppId,
  indexPlatformFeedbackBySource,
  loadPlatformFeedbackLatestItems,
  loadPlatformFeedbackSourceSummaries,
  PLATFORM_FEEDBACK_CREATED_EVENT,
  requestPlatformFeedback,
} from "@platform-ui";

requestPlatformFeedback(`opportunity:${opportunityId}:amount`);

const appId = inferPlatformFeedbackAppId({ baseUrl: import.meta.env.BASE_URL });
const { items } = await loadPlatformFeedbackLatestItems(apiGet, { appId, limit: 50 });
const itemsBySourceId = indexPlatformFeedbackBySource(items);
const { items: counts } = await loadPlatformFeedbackSourceSummaries(apiGet, {
  appId,
  sourceIds: ["product:128:price:sales", "product:129:price:sales"],
});

window.addEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, ({ detail: item }) => {
  // Refresh the single App-level request after a proposal is saved.
});
```

`appId` and `sourceId` are association metadata, not an authorization boundary.
These browser-facing endpoints reuse the feedback App's authenticated access
check and intentionally follow its existing visibility model: a user who may
open the complete feedback list may also request any App's latest feedback.
Do not use this fetch-all contract for row-confidential business data. Such a
use case needs a server-side endpoint filtered to authorized `sourceId` values,
and a service-to-service integration that needs cross-App isolation must bind
`appId` to a validated internal service identity instead of trusting a
browser-supplied value.

## Software optimization suggestions

The desktop starter App uses `/starter-app/suggestions/`, with the reusable
`PlatformSoftwareSuggestions` component. Suggestions are separate from proposal
tasks and have no category, stage or deferred action. Numbers are allocated atomically per
App and are never reused. Existing plain text is preserved as escaped rich text.
The desktop list shows the current status, without number or action columns.
Open the title to edit, convert or soft-delete in the detail drawer; its header
retains the number and the follow toggle. Unconverted suggestions show 待讨论;
converted suggestions show the linked task state. Conversion publishes the
existing `platform-feedback-created` event and a same-origin Portal message
(`appId`, integer `itemId`) to refresh task counters and an already open task list.
The new task first belongs to the assignee's confirmation queue, moves into their
in-progress queue on acceptance, and into the creator's confirmation queue on completion.

The shared `PlatformFeedbackTaskDrawer` opens the existing task detail at
`/feedback/items/{id}/?presentation=drawer` in a same-origin iframe marked
`data-platform-feedback-task`. Only that marked embedding suppresses the App shell
and list; ordinary task links retain their normal presentation. The task App sends
`platform-feedback-task-state` (ready/dirty/busy/error),
`platform-feedback-workflow-changed`, and `platform-feedback-task-closed`, each with
an integer `itemId`. Ready is sent after the initial task content or detail error is
rendered. The host validates origin, iframe source and task ID. Closing
uses `platform-feedback-task-close` and the existing task draft/busy guard. The
suggestion host preserves discussion drafts and refreshes the task status on changes
and return; callers retain their own navigation guards.

The shared component accepts `appId`, `apiGet`, `apiPost`, `apiPatch`, `apiUpload`,
`apiDelete` and `suspended`. Hosts handle `dirty-change`, `busy-change` and
`request-leave` through their navigation guard. It exposes `discard()` and
`navigate(path)`; the template also guards same-origin Portal navigation messages.

Endpoints below use `/api/feedback/apps/{appId}/suggestions` as the base:

- `GET/POST` base: paginated list or creation. Filters: `keyword`, `view`
  (`all`, `mine`, `following`, `unread`), `creator`, `from`, `to`, `page`.
  Date boundaries use Asia/Shanghai. Creation accepts `title` and `detailHtml`; legacy plain `detail` remains accepted.
  Old category input/query parameters are ignored and category fields are not returned.
- `GET/PATCH/DELETE /{id}`: detail/edit/soft-delete; writes require `revision`. Rich content uses the
  existing feedback sanitizer and supports embedded images. Deletion is idempotent
  for an authorized actor, records both effective user and proxy actor, and requires
  the current revision on the first request. Deleted suggestions disappear from
  lists, reminders, details, mutation routes and attachment downloads; stored
  content, comments, follows, files and any independent linked task remain intact.
- `POST /{id}/comments`: sanitized `contentHtml` (legacy `content` accepted).
- `POST /{id}/follow`: boolean `follow`; `POST /{id}/read`: observed
  `activityVersion` and optional `taskUpdatedAt`. Reading an older response cannot
  clear newer activity. Creation and discussion subscribe the actor; own writes
  are read. Edits, discussions, attachments and linked task updates notify followers.
- `GET /summary`: unread count and five latest unread suggestions for the shared
  desktop top bar. Reads remain side effect free; read marking uses POST.
- `POST /{id}/attachments`: multipart `file`, `attachmentType=video`, `revision`;
  `DELETE /{id}/attachments`: JSON `revision`. One optional MP4/MOV/WebM video,
  up to 20MB, with atomic replacement and cleanup after commit.
- `GET /api/feedback/apps/{appId}/suggestion-attachments/{attachmentId}/content`:
  authorized video streaming; `?download=1` downloads it. Never expose storage paths.
- `POST /{id}/convert`: `revision`, `assigneeUserId`, `orgRevision`, optional
  `expectedCompletionDate`. Creates one existing proposal task with source ID
  `software-suggestion:{id}`, rich content, images and discussion.
  The video is copied into a separate task-owned storage object. File/database
  failures roll back conversion; retries return the existing task. Task deletion
  never enables reconversion. Detail reads show linked task progress and results.

App IDs select lists and are not an authorization boundary. Feedback App access
is required for every operation and attachment download. Only the creator or
feedback administrator can edit/upload/convert an unconverted suggestion.
The creator or feedback administrator may also delete a converted suggestion.
Anyone with feedback access can view, discuss and follow active suggestions. The UI preserves the
saved ID and pending video when content saves but uploading fails.

Validation: `manage.py test feedback_api.test_software_suggestions`, including
PostgreSQL row-lock concurrency, upgrade preservation, attachment rollback and
unread-version tests. Migration `0025` creates the base tables; `0026` adds rich
content, attachments and follows, preserving existing numbers/content/comments
and subscribing existing creators and discussion participants. `0027` adds soft
delete audit fields and an active-list index. Legacy category values are retained
for compatibility but ignored, and no longer block category deletion.

## Validate

Run from the repository root:

```bash
python3 scripts/appctl.py secrets ensure --app feedback
python3 scripts/appctl.py check
```

## Backend

Create one isolated Python environment for this App from the repository root.

Linux / macOS:

```bash
python3 -m venv .local/venvs/feedback
.local/venvs/feedback/bin/python -m pip install -r apps/feedback/backend/requirements.txt
.local/venvs/feedback/bin/python apps/feedback/backend/manage.py makemigrations
.local/venvs/feedback/bin/python apps/feedback/backend/manage.py makemigrations --check --dry-run
.local/venvs/feedback/bin/python apps/feedback/backend/manage.py check
.local/venvs/feedback/bin/python apps/feedback/backend/manage.py test
```

Windows PowerShell:

```powershell
py -3 -m venv .local/venvs/feedback
./.local/venvs/feedback/Scripts/python.exe -m pip install -r apps/feedback/backend/requirements.txt
$AppPython = (Resolve-Path ./.local/venvs/feedback/Scripts/python.exe).Path
& $AppPython apps/feedback/backend/manage.py makemigrations
& $AppPython apps/feedback/backend/manage.py makemigrations --check --dry-run
& $AppPython apps/feedback/backend/manage.py check
& $AppPython apps/feedback/backend/manage.py test
```

Commit generated migration files together with every model change. Host-side checks use an in-memory SQLite database and must not be treated as a production migration test. `app-deploy` runs migrations against the App's Docker PostgreSQL database; the handoff packager rejects any file-based local database left in the App source.

## Frontend

```bash
npm --prefix apps/feedback/frontend ci
npm --prefix apps/feedback/frontend run build
```

## Package For Handoff

Run from the repository root after validation:

```bash
python3 scripts/package_app.py feedback --base TASK_BASE_TAG_OR_COMMIT
```

Windows PowerShell:

```powershell
py -3 scripts/package_app.py feedback --base TASK_BASE_TAG_OR_COMMIT
```

Replace `TASK_BASE_TAG_OR_COMMIT` with the exact tag or commit assigned by the platform owner. Packaging checks committed, staged, unstaged and untracked changes and rejects anything outside `apps/feedback/`. Send the generated `export/feedback.app.zip`, its printed SHA-256, the assigned platform baseline, and the test results. Do not manually archive local Secret, database, upload, cache or build directories.

## Deploy

Linux developers must explicitly deploy with `local.env.docker`:

```bash
bash scripts/app-deploy.sh feedback local.env.docker
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File ./scripts/app-deploy.ps1 -AppId feedback -EnvFileName local.env.docker
```

macOS with PowerShell 7:

```bash
pwsh -NoProfile -File ./scripts/app-deploy.ps1 -AppId feedback -EnvFileName local.env.docker
```

The Linux shell script depends on Linux Bash, `flock` and `timeout`; do not use it on macOS.

Platform maintainers deploy the accepted package on the target machine with `server.env.docker`. Developers must never receive or use the server environment file, production Secrets or production data.

<!-- software-suggestions-rollout -->
## 本软件优化建议（桌面）

桌面工作台新增「本软件优化建议」，地址为 `/feedback/suggestions/`；共用应用模板的 `PlatformSoftwareSuggestions`。建议按 App ID 隔离，经 `/api/feedback/apps/feedback/suggestions` 正式接口读写，保留本应用原有访问与业务权限；建议服务仍独立校验我要提议的使用权限。原型版本管理沿用原建议和附件记录。

支持状态表格、关注/未读提醒、富文本与图片、视频附件、讨论意见弹窗、编辑、软删除、转为任务及真实任务抽屉；建议不提供分类或阶段字段。宿主导航、浏览器返回和门户提醒深链接入草稿/提交保护。手机菜单保持原有入口；桌面专用系统仍按原终端范围使用。

### 领导介入

- 发起人、当前负责人可从任务池、处理中、完成待确认、放弃待确认发起；选择任意当前可用人员，填写必填富文本说明。已完成、终止放弃和回收站任务不可发起，同一时间仅允许一轮介入。
- 新增独立阶段“领导介入”，保留原负责人；仅指定介入人员能选择“支持继续”或“支持放弃”并填写必填富文本评价。期间暂停常规阶段操作。
- 支持继续回到处理中，由原负责人继续办理；支持放弃进入放弃待确认，由原发起人按现有流程确认，同意后终止，拒绝后回到处理中。
- 每轮申请、介入人员快照、评价、操作人和时间均进入处理过程；服务端锁定任务并校验当前申请，防止重复/过期评价。
- 介入人员可在“等我确认”“我负责的”“我参与的”找到任务；每日 09:00 北京时间统计归入介入人员的待确认，不重复计入原负责人。
- 发起介入通知目标人员，支持继续通知原负责人，支持放弃通知发起人；三个动作都通知关注人并去重。卡片保留标题、操作人及“查看详情”抽屉链接；原有静默动作规则保持生效。
- 从完成待确认发起介入后，旧办结提交不再计入完成人统计，重新办结后按新的提交人和月份统计。统计状态选项新增领导介入，既有默认状态不变。
