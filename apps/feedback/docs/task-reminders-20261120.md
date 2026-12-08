# 工作日办理提醒与延期认可（2026-11-20）

已于 2026-11-20 11:06（北京时间）按用户“部署”指令正式发布前后端并执行迁移 0035，
详见 [发布记录](task-reminders-release-20261120.md)。未发送测试通知，正式通知由正常调度产生。
统一前端预览：https://oa.hzmaijie.com:4433/__preview/start?app=feedback 。
预览使用正式 API，保留现有登录、代理身份、业务权限和审计。
正式 API 已支持延期认可，工作日办理提醒已启用。
端到端交互验证使用隔离浏览器及 mock API，不在正式任务上试办。

## 办理规则

所有新增提醒通过迈杰小智 action card 送达，按钮“前往处理”打开门户中的原任务抽屉。
“收到”指完成实际业务处理，打开消息、点击按钮或阅读任务均不会解除提醒。
工作日 `Asia/Shanghai` 09:00 生成当日卡片；节假日不生成，调休工作日生成。
今天和下一个工作日等待，第三个工作日早上首次提醒，例如周一进入任务池，周三早上首次提醒。
非工作日产生的任务从下一个工作日算第一天。09:00 为入队时间，消息到达仍经过原异步队列。

| 场景 | 首次提醒 | 持续未处理 |
| --- | --- | --- |
| 任务池未接收 | 第三个工作日早上提醒当前负责人 | 首次提醒的下一工作日起，每工作日提醒负责人及其 +1 |
| 处理中逾期 | 截止日期之后的第一个工作日早上提醒负责人 | 首次提醒的下一工作日起，每工作日提醒负责人及其 +1 |
| 完成待确认、放弃待确认 | 等待的第三个工作日早上提醒发起人 | 每工作日提醒发起人，不升级主管 |
| 现有领导介入 | 等待的第三个工作日早上提醒指定介入人员 | 每工作日继续提醒该人员 |
| 延期日期待认可 | 申请后的工作日调度提醒发起人 | 每工作日提醒发起人，第三个工作日早上起增加负责人和 +1；主管可认可日期 |

同一卡片中重合角色按员工 ID 去重。主管提醒不进入“领导介入”阶段。
本次不因一般状态变换重置已经建立的对应等待计时。
上线已有积压任务，任务池/逾期首次先提醒负责人，下一工作日才增加主管。

### 主管与组织

只使用 Auth 提供的钉钉权威组织快照，不使用本应用自定义部门。
负责人同时属于多个部门时，取父部门数量最多者；层级相同时按数值部门 ID 升序取第一项。
该部门没有可用主管则逐层向上查找；排除负责人本人，采用找到的当前可用主管。
顶层主管由既有组织数据保证。本部门有多位可用主管时均接收，角色重合只发一张卡片。

### 延期与完成

- 负责人在处理中申请预计完成日期，日期不得早于今天且须晚于当前有效截止日期。
- 同一任务同时只保留一个待认可申请，不新增任务状态。发起人认可后写入预计完成时间，原期望完成时间保留。
- 发起人可填写原因“暂不认可”，申请继续待认可，原申请时间不变；发起人仍每天收到提醒。
- 第三个工作日 09:00 起，负责人当前 +1 可认可日期，无需另发领导介入申请。
- 待认可期间仍可提交办结；办结与认可锁定同一任务，防止并发留下未结束的延期待办。
- 提交办结关闭尚未认可的申请及未发出的相关提醒，随后按正常完成待确认规则提醒发起人。
- 认可后再次逾期使用该次认可日期重新执行逾期规则；再申请延期仍走相同流程。
- 已删除、已完成、已终止及流程已失效的提醒在实际发送前再次校验。此前已经受理的钉钉消息仍保留其历史记录。

## 接口与存储

`GET /api/feedback/items/{id}/deadline-extension` 返回 `supported`、`pending`、`canRequest`、`canApprove`、`canReject`。
待办包含 `id`、`date`、`originalDate`、`createdAt`、`revision`、`rejectionReason`。
沿用反馈应用访问授权，操作权限由服务端根据当前任务角色、当前组织快照和工作日边界判断。

`POST` 同一路径使用以下字段：

| 字段 | 规则 |
| --- | --- |
| `action` | `request`、`approve`、`reject` |
| `requestId` | 客户端生成的 UUID，同一操作重试保留编号 |
| `expectedUpdatedAt` | 必须与当前任务版本一致 |
| `date` | 申请时必填，`YYYY-MM-DD` |
| `extensionId`、`revision` | 认可/暂不认可时核对当前待办 |
| `reason` | 暂不认可必填，最多 2000 字 |

成功返回更新后的 `item` 和 `extension`。操作收据绑定实际操作人、有效身份和完整请求内容；
同编号同内容重试返回当前结果，不重复写入。不同内容、任务或实际操作人复用编号返回 409。
任务、待办、流程记录、操作历史和幂等收据在同一事务内写入，越权/版本冲突/失败不会部分保存。

迁移 `0035_working_day_reminders` 新建：

- `FeedbackDeadlineExtension`：延期申请、认可及关闭历史；数据库约束每任务最多一个待认可申请。
- `FeedbackReminderState`：不同办理分支的持久计时与实际首次提醒日期。
- `FeedbackReminderOperation`：延期写入的幂等操作收据。
- `FeedbackReminderSchedule`：每日调度游标。

提醒复用 `FeedbackNotification`，`action=task_reminder`。
日期、场景、任务、接收人及延期申请 ID 共同避免重复/错发；单例调度行锁和任务行锁保证并发一致性。
发送前重新核对日期、假日、当前状态、人员及延期申请，不补发前一天已经过期的提醒。
发送结果不确定时沿用原 UUID 查询，保留既有通知队列的对账机制。
原通知进程 `dispatch_feedback_notifications` 同时调度统计和办理提醒，无需新增 cron。
`--once` 会真实发送消息，仅用于正式运维，不用于试发验证。

## 日历维护

新增 `chinesecalendar==1.11.0`，使用已公布的中国法定放假和调休工作日，当前数据支持 2004—2026 年。
不支持的年份会报错并由调度进程重试，不会猜测为普通周末日历。
下一年度官方日历公布后须升级依赖，核对支持范围并回归跨年、春节、国庆及调休工作日；
应在当前支持年度结束前完成升级。既有每日任务统计保持其原有调度范围。

## 验证与证据

后端完整 PostgreSQL 17 套件 222 项全部通过，覆盖业务角色/代理、非法参数、节假日、提醒去重、状态保持、延期认可、
暂不认可、重复请求、事务回滚、提交完成与认可并发，以及两个调度器并发。
验证使用仅监听本机的独立临时数据库，不连接生产数据库；验证结束移除临时容器。
历史迁移测试恢复最新叶节点，避免旧测试把后续用例的表结构留在 0027。
全套测试将测试连接 `CONN_MAX_AGE` 设为 0，确保旧并发用例的线程连接在测试结束时释放；生产设置未修改。

```sh
node --test apps/feedback/frontend/tests/task-reminders.browser.test.mjs
node --test --test-concurrency=1 \
  apps/feedback/frontend/tests/estimated-completion.browser.test.mjs \
  apps/feedback/frontend/tests/leader-intervention.browser.test.mjs \
  apps/feedback/frontend/tests/portal-navigation.browser.test.mjs \
  packages/platform-ui/tests/backdrop-dismiss.browser.test.mjs
```

延期浏览器覆盖 1440×960、1024×768、390×844：申请/认可/暂不认可、草稿保护、失败保留输入、
相同 UUID 重试、提交中锁定、主管操作、待认可时提交办结、旧 API 阻止误提交及手机原流程隔离。
接收日期、领导介入、宿主导航和共享遮罩回归通过，共享遮罩包含 8 个场景。
全库遮罩静态扫描仍报告费用应用的既有 `ExpenseAttachmentField.vue` 和 `ExpenseUploadZone.vue` 问题；
本应用扫描无问题，未修改费用应用。

前端已通过显式配置的隔离构建，输出未替换生产：

```sh
/usr/bin/python3 scripts/frontend-release.py build --app feedback \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/.codex-artifacts/feedback-task-reminders/candidate-source \
  --out-dir /usr/local/mj_program_platform/.codex-artifacts/feedback-task-reminders/candidate-dist
```

截图（mock 数据）：

- `.codex-artifacts/feedback-task-reminders/extension-request-1440.png`
- `.codex-artifacts/feedback-task-reminders/extension-request-1024.png`
- `.codex-artifacts/feedback-task-reminders/extension-pending-1440.png`

统一预览健康检查通过；未登录请求返回 401，未绕过认证，也未将预览视为正式发布。
正式发布已完成新盘备份、候选验证、前后端切换、迁移 0035、健康检查、公网流程验证及生产只读核对，保留无关工作区修改。
