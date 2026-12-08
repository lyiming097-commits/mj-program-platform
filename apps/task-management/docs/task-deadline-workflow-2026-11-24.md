# 接收、延期与领导介入（2026-11-24）

状态：已于北京时间2026-11-24 18:40随 `task-deadline-20261124-v1` 正式发布，前端、API、worker和0089迁移均生效，详见[发布记录](task-deadline-release-2026-11-24.md)。新流程按 `deadlineWorkflowSupported` 能力启用。下文保留研发期验证记录；写流程测试使用模拟API和隔离数据库，未向生产提交测试业务操作。

## 已确认的业务规则

- 待接收任务详情恢复“接受任务”。负责人填写预计完成日期，默认使用要求完成日期；缺少要求日期时必须填写预计。部门任务由有接收权限的部门管理者处理。
- 接收与落位在同一事务中完成。已有当前有效位置时复用；个人没有位置时建立今天的工作计划引用，部门任务建立对应部门树引用。过去日期的孤立位置不代替今天的接收位置。拖入任务池目标树和按钮接收共用规则。
- 预计日期晚于要求日期时，接收同时创建延期申请，任务立即进入按开始日期计算的待开始／进行中，不等待审批。
- 要求完成日期和负责人预计完成日期独立保存。延期待审／驳回不改变要求日期，逾期、倒计时和原提醒仍按要求日期计算。没有要求日期时只保存预计日期，不制造未经发起方确认的要求日期。
- 负责人可在任何任务阶段申请延期，包括待确认、完成及终止；延期处理本身不改变主阶段。发起方同意后更新要求日期，驳回保留预计日期。存在待审批申请时不重复新增。
- 现有审批／非审批区别保留：审批任务提交完成后由发起方确认，退回继续处理；非审批任务直接完成。自己交给自己的既有自动接收和完成规则保持。
- 发起方和当前负责人可申请领导介入，选择有效人员并填写说明。介入申请独立于任务阶段；只有指定人员可以处理。支持继续只记录意见；支持放弃使未结束任务进入发起方的终止确认，已结束任务只留下介入意见。
- 介入人员在申请有效期间获得此任务的查看及介入处理权，不因介入获得普通编辑权。处理结束后收回这项临时权限；原来没有其他查看权限时清除详情和缓存。
- 发起方待审批延期、指定人员待处理介入均进入现有工作台“待确认”汇总，通过共用任务详情处理；不修改工作台页面布局，不接入外部消息发送。
- 改派清空前任负责人的预计日期并取消未决延期／介入，接收状态沿既有规则重新计算。发起方改要求日期后，旧延期不能覆盖新要求；需要重新核对申请。
- 处理记录和未读数只计算人工填写的说明。自动接收、延期日期及介入人员等系统信息保留在历史记录中，不制造额外的人工处理记录。

## 存储与兼容

迁移 `0089_task_deadline_workflow` 新增 `TaskItem.promised_completion_date`、待处理申请外键，以及 `TaskDeadlineExtension`、`TaskLeaderIntervention` 两个记录模型。每个任务每类最多一条 pending 申请，由数据库约束保证。历史任务的旧要求日期不改写，新增预计日期允许为空。

| 返回字段 | 含义 |
| --- | --- |
| `estimatedCompletionDate` | 旧 API 字段名，继续表示要求完成日期，保留已有客户端和提醒算法 |
| `requiredCompletionDate` | 要求完成日期的明确只读别名 |
| `promisedCompletionDate` | 负责人接收／申请延期时填写的预计日期 |
| `deadlineWorkflowSupported` | 本轮接收、延期及介入协议能力 |
| `canEditRequiredCompletionDate` | 是否可直接修改要求日期，服务端仍独立校验 |
| `deadlineExtension` | 当前待审申请及申请、同意、驳回能力，详情按需返回 |
| `leaderIntervention` | 当前介入申请及申请、处理能力，详情按需返回 |

正文、引用与树位置继续共用原任务 ID。申请不会复制业务任务。临时失权响应返回 `unavailableTaskIds`，不携带已经无权读取的任务和处理记录正文。

## 操作接口

统一使用 `POST /api/task-management/tasks/{id}/process-records`，沿用 `version`、`revision`、`orgRevision`、`expectedWorkflowStage`。新动作带 UUID `operationId`；不确定结果重试复用原编号和请求，相同编号不同内容返回冲突。业务写入、位置、流程记录和幂等收据原子提交。

| action | 额外字段 |
| --- | --- |
| `accepted` | `expectedCompletionDate`，可选 `contentHtml` |
| `extension_requested` | `requestedCompletionDate`，可选 `contentHtml` |
| `extension_approved` / `extension_rejected` | `expectedExtensionId`；驳回必填说明 |
| `intervention_requested` | `interventionUserId`、说明和所选人员目录 `orgRevision` |
| `intervention_continued` / `intervention_abandoned` | `expectedInterventionId`，必填说明 |

前端仅根据服务端 `availableProcessActions` 提供操作，不用可编辑任务权限推断审批权。新操作保留输入、离开保护、忙态及返焦；任务和请求代次双重核对，过期成功或错误响应均不能改写另一条任务。正常编辑详情时仍沿原规则只显示保存按钮。

要求日期的普通、批量修改和节点快捷入口均执行发起方权限；不能通过直接改截止日期绕过延期审批。外部任务继续使用其来源系统能力，本轮不接管外部工作流。

## 验证

本轮验证均使用模拟业务 API 或隔离数据库，未写入生产业务数据。

- 前端核心单测 50/50 通过，覆盖双日期独立、旧接口兼容、权限、流程动作及人工记录判断。日志：`/tmp/task-deadline-core-final-20261124.log`。
- 新流程浏览器 3/3 通过：接收默认日期及必填、延期审批、各阶段申请、介入、权限变化、失败重试、切换任务后的迟到响应，以及失权后清除共用详情。日志：`/tmp/task-deadline-workflow-final-browser-20261124.log`。
- 详情摘要和工作台共用详情 2/2 通过；最后一笔任务池请求保护修改后，再以最新静态构建验证共用详情 1/1 通过，无页面错误或意外 API。日志：`/tmp/task-deadline-detail-regression-20261124.log`、`/tmp/task-deadline-workflow-verified-browser-20261124.log`。
- 任务池完整浏览器回归 2/2 通过。新增用例先在旧构建复现“接收成功后，旧池请求把待接收卡片刷回”，再在新构建通过，并验证重新读取后任务在树中。日志：`/tmp/task-deadline-pool-race-before-20261124.log`、`/tmp/task-deadline-pool-race-after-20261124.log`。
- PostgreSQL 相关回归 157/157 通过，包含新接收／延期的 3 项并发场景及原有并发、权限、日期、待确认、记录回归。日志：`/tmp/task-deadline-workflow-pg-20261124.log`。Django `check` 和 `makemigrations --check --dry-run` 均通过。
- 历史系统摘要补齐后，流程、历史、任务池及未读关联回归 67/67 通过；详细历史保留预计日期、延期日期和介入人员，人工富文本只显示一次。日志：`/tmp/task-deadline-workflow-history-pg-20261124.log`。
- 隔离 PostgreSQL 完整迁移至 `0089` 成功；另验证 `0089` 回退到 `0088`、创建历史任务后重新升级，原要求日期保留、新字段为空。日志：`/tmp/task-deadline-workflow-migration-preservation-20261124.log`。该验证不代表已迁移生产数据库。
- 最新前端构建通过：`/tmp/task-deadline-workflow-verified-build-20261124.log`。构建仅供隔离测试，不是生产发布包；保留既有大分块提示。

截图已目视检查：`/tmp/task-deadline-actions-erQW4K/acceptance-late-date.png`、`/tmp/task-deadline-details-OYcHEN/shared-detail-accepted.png`、`/tmp/task-pool-browser-jvyZp2/accepted-before-stale-pool-refresh.png`。统一前端预览健康正常。

验证完成后已关闭本轮两处临时静态服务；隔离 PostgreSQL 容器及 tmpfs 测试数据已清理，日志与截图保留，统一预览继续运行。

同日后续深查已独立覆盖个人／部门任务池、左右双窗接收、旧响应和位置同步，并补齐重启、归档、实际完成日等集成问题，见 [深查记录](task-deadline-audit-2026-11-24.md)。前后端和迁移现已正式发布，生产接口能力已只读验证；未对生产账号提交新流程测试写入。
