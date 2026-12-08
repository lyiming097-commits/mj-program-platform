# 工作台五个主模块（2026-12-01）

已于2026-12-01正式发布 `task-workbench-20261201-v1`，包含后续标题及样式调整。下文保留开发时的未部署记录，发布结果以 [正式发布与验证](task-workbench-release-2026-12-01.md) 为准。

用户确认：必读消息是需要明确确认的通知；通知我的展示普通通知；我已处理包含本人办理过但尚未结束的任务。工作台沿用平台白底、蓝色选中态、细分隔线，不另造任务或处理状态。前端已进入统一预览，新增数据口径和必读确认需要后端配套发布。预览连接旧正式 API 时明确提示服务待更新，不伪造数量或显示旧口径。

## 页面与业务规则

五个主模块依次为我的待办、必读消息、我发起的、我已处理、通知我的，默认我的待办。右侧原日历保留，首次不加载完整工作计划；选择日期才读排期。点击任务仍在本页打开原详情抽屉，关闭后保留模块、搜索、滚动与分页。

| 模块 | 范围与排序 |
| --- | --- |
| 我的待办 | 本人负责的未结束任务、本人当前可审批的任务，以及已触发且本人可回应的进度提醒任务，按任务去重。内部保留全部待办、进度确认、待我确认、今日到期、已逾期。进度确认按提醒事件显示，不把同任务的不同登记节点合并。 |
| 必读消息 | 通知模型中明确标为需要确认的消息，未确认在前。点击“确认已读”才确认，保留确认时间与实际操作者；查看任务、普通标为已读或批量已读不代替确认。顶部数为待确认条数，列表总数包含已确认历史，标题明确两者。 |
| 我发起的 | 实际创建人为本人的全部可见任务，包含未分配、自建自负及完成、终止、归档的任务，按创建时间倒序。 |
| 我已处理 | 本人实际提交过接收、登记、完成、审批、终止、延期、介入、撤回等处理，或实际编辑／转交过的任务。任务不必结束，按最近办理时间倒序，同任务只出现一次。仅创建、仅打开、处理记录阅读指针及自动接收字段不算办理。 |
| 通知我的 | 同一通知模型中的普通通知／新交办通知，按发送时间倒序，无确认按钮。沿用既有72小时保留及已处理移出规则。不会把人工处理记录的未读数转换为必读消息。 |

各模块仍检查当前任务查看权，曾经处理或收到通知均不授予访问权。任务删除、转文本或失权后不返回标题和消息原因。搜索仅缩小当前列表，顶部模块计数保持完整可见范围。

必读消息不自动到期；确认历史保留。尚未确认时禁止“处理完毕”绕过确认，任务池共用组件也遵守。旧提醒保持原类型，没有补发或批量转换历史数据。相同任务的多个通知按消息 ID 保留，不按任务 ID 合并。

## 存储和 API

没有新增表或迁移，复用 `TaskReminder.kind="required"` 以及 `read_at/read_actor_user_id`。普通提醒仍为 notice/assignment，进度及到期提醒仍为 progress/deadline。

`GET /api/task-management/dashboard` 新增 section：`todo/required/initiated/handled/notifications`。保留旧 section 与旧 counts 口径供兼容客户端使用，响应新增：

- `modulesVersion: 1`、`moduleCounts`，按五模块统计；required 统计未确认消息。
- 消息行仍包含授权任务摘要及来源，另有 `notification` 事件对象（id/reason/kind/createdAt/readAt/requiresConfirmation/confirmedAt/canConfirm）。
- 我已处理行新增 `handledAt`，来自有效用户处理记录或实际操作者的 updated 审计。审计没有代理有效用户字段，不能把管理员代理的编辑记录冒记为被代理人操作。
- 固定每页30项，消息按事件分页，任务按任务分页。日期与通知时间显示按上海时区，本年省略年份。

`POST /api/task-management/task-reminders` 的 `action=create` 新增可选严格布尔字段 `requiresConfirmation`，默认 false。为 true 时创建 required 消息；相同接收人、来源、eventId 重试不得改变任务、正文或必读类型，否则409。

```json
{"action":"create","taskId":"真实任务ID","recipientUserId":"接收人ID","source":"业务模块","eventId":"稳定事件编号","reason":"需要确认的通知内容","requiresConfirmation":true}
```

明确确认使用 `{"action":"confirm_read","id":"消息ID"}`。仅当前有效接收人且仍有任务查看权可操作，保存实际操作者及时间，重复提交不重复计数。普通 read/read_all 排除 required，未确认 required 的 dismiss 返回409。提醒读取接口补 `requiresConfirmation/confirmedAt/canConfirm` 和 `capabilities.requiredConfirmation`。

本批仅提供规范化的必读消息写入入口，没有擅自把某类旧业务事件改成必读。现有登录、发送权限和接收人内容权限校验保持。

## 验证与发布边界

- 独立 PostgreSQL 的104项回归通过，覆盖工作台、消息确认、通知幂等、旧提醒、周期提醒、跨日留存及并发。40任务首屏仍少于25次SQL，不加载正文、附件或布局。
- 五条浏览器长流程覆盖主模块、搜索分页、迟到响应、消息不误合并、明确确认与失败重试、未结束的办理任务、详情原地打开／编辑、草稿和保存保护、进度登记必填及日历。业务API全部拦截模拟，不写生产测试数据。
- 在统一前端预览进行1440px及1024px目视核对；预览HMR连接由测试拦截，不影响业务请求验证。模块切换不丢右侧日历状态。
- 使用显式 `server.env.docker` 的标准前端构建通过。既有较大脑图分包提示保留。

源码备份及验证日志：`backups/apps/task-management/dashboard-modules-20261201-hIKizu/`。写入前已验证新盘 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。运行截图是临时测试证据，不是回滚备份。

最终日志为 `backend-final.log`（104项）、`browser-final.log`（5条完整流程）及 `frontend-final-build.log`。截图证据包括 `/tmp/task-dashboard-browser-X69NGG/`、`/tmp/task-dashboard-notifications-Lr5tA3/`、`/tmp/task-dashboard-progress-fe1Hyj/`。隔离测试数据库容器已移除，没有连接生产数据库。

未修改生产数据、未部署服务。正式发布需前后端配套，无需运行初始化或迁移；不得因本批改动重跑之前的全员任务补位。旧工作台六筛选说明以本文件的新模块口径为准。

## 后续：按参考图调整工作台标题与页签

桌面主面板顶部增加“我的工作台”。五个模块改为靠左紧凑排列的文字页签，数量显示在括号内，选中项下方显示短蓝线；移除原满宽色块、页签图标和重复的模块标题／描述。搜索、筛选、任务列表保持左侧对齐，右侧日历和原有操作流程保留。较窄桌面收紧间距，小屏原布局保持。

已在统一预览核对1440px和1024px截图，五个页签均正常显示，没有横向溢出。两条工作台／通知浏览器回归通过，显式指定 `server.env.docker` 的标准前端构建通过，差异格式检查通过。本次只调整前端外观，仍未正式部署。

本次源码备份及验证日志：`backups/apps/task-management/dashboard-header-20261201-rLrn3k/`（写入前已验证新盘）；截图证据：`/tmp/task-dashboard-browser-Z7e5fo/workbench-1440.png`、`/tmp/task-dashboard-notifications-dQfquc/handled-1024.png`。

随后按用户截图收紧页签高度和下划线间距，标题前复用 Lucide 工作台图标。数量无可用值时由破折号改为0，主模块显示 `(0)`；读取失败／后台待更新提示仍单独保留，0不代表读取成功。两条原有浏览器流程（包含旧后台的错误提示与0占位）、显式配置构建和1440px／1024px截图核对通过。备份与日志：`backups/apps/task-management/dashboard-header-polish-20261201-UbjLpF/`；截图：`/tmp/task-dashboard-browser-9PCQxc/workbench-1440.png`、`/tmp/task-dashboard-notifications-yNNfQ9/handled-1024.png`。仍仅更新统一预览。
