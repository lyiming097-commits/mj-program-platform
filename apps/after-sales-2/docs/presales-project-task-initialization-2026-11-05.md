# 项目任务表初始化：字段来源与数据核查

2026-11-05。当前为只读核查结果，未写入生产数据。

用户提供 29 个项目表头；图片无法辨认记录值。尚需确定“项目任务表”是使用现有系统数据形成项目汇总，还是外部文档中的历史记录导入。两种操作的记录来源和去重依据不同。

## 已提供的外部文档

用户随后提供钉钉文档：

`https://alidocs.dingtalk.com/i/nodes/MNDoBb60VLrYeOGZSP9dOpeN8lemrZQ3?utm_scene=team_space&iframeQuery=viewId%3DZASJu53%26sheetId%3Dqj498c0puau2b8uzhl6yt`

- 文档节点：`MNDoBb60VLrYeOGZSP9dOpeN8lemrZQ3`
- 数据表：`qj498c0puau2b8uzhl6yt`
- 视图：`ZASJu53`

服务器直接读取该地址时，HTTP 302 跳转钉钉 OAuth 认证，最终返回“钉钉文档 - 钉钉统一身份认证”页面，未返回字段结构或记录。当前工具没有已登录的钉钉文档连接器，仓库也未找到现成的钉钉表格读取接口契约。链接标识不能替代文档访问权限，尚未取得源记录。

下一步需要该项目表的 Excel/CSV 导出；如果“关联任务”和阶段列引用其他数据表，还需要相应任务明细及记录关联标识。可先上传原生 Excel 导出文件，保留原有列名和人员信息，再判断是否还缺任务明细。无需提供钉钉密码、Token 或 Cookie。

## 现有数据

通过迈杰服务2已部署后端自身的 Django ORM 只读统计，未读取其他应用数据库：

- 未删除售前项目 1,606 个，其中 CRM 来源 1,604 个、本地项目 2 个。这是库存数量，不代表当前用户可见或应初始化的项目数。
- 节点轮次 JSON 和旧轮次排期索引各 21 条。
- 新独立任务 `presales_tasks`、工时 `presales_work_logs`、审核 `presales_task_reviews` 各 0 条。
- 21 个旧轮次中，6 个有稳定 `roundId`，15 个没有；20 个所在节点只有一名执行人，1 个没有执行人。这两项为独立统计，不能据此直接推定可迁移数量。
- 15 个轮次所属节点已完成，6 个所属节点进行中；节点通过不能解释成新独立任务已按其审核规则审批通过。
- 项目总面积、设计面积、项目等级、紧急程度分别只有 1 个项目已填写；本地预计招标时间均未填写。CRM `bidTime` 有 53 个项目已填写，但现有契约明确不将它自动替代本地预计招标时间。

现有库存包含已经不在当前售前项目列表阶段范围的 CRM 记录。读取、导入或展示应继续使用有效用户的业务权限及 CRM 实时可见范围，并沿用目标页面的阶段过滤，不能用全库库存数直接生成可见列表。

## 29 列对应关系

| 原始列 | 现有数据来源 | 初始化处理 |
| --- | --- | --- |
| 项目名称 | `ServiceProject.name` | 使用稳定项目 ID 关联，名称不作唯一键 |
| 审批链接 | 现有项目统计接口无此字段 | 需要外部原始链接；不把项目详情链接冒充审批链接 |
| 启动时间 | `actual_start_date`，统计接口当前缺失时使用创建日期 | 保留日期来源；导入历史启动时间时不能用创建日期冒充 |
| 项目金额 | CRM 项目 `crm_snapshot.amount`；本地项目 `business_data.projectInfo.amount` | 沿用现有金额单位，缺失保持空值 |
| 项目总面积 | `business_data.projectInfo.totalArea` | 不用 CRM 工程施工面积替代 |
| 设计面积 | `business_data.projectInfo.designArea` | 缺失保持空值 |
| 项目性质 | CRM `integrationWorkTypes`；本地项目 `projectInfo.nature` | 保留多选值 |
| 预计招标时间 | `projectInfo.expectedBidAt` | 不自动使用 CRM `bidTime` |
| 紧急程度 | `projectInfo.urgency` | 项目紧急程度与任务优先级分别处理 |
| 项目最新阶段 | 有效项目节点的当前状态，统计接口 `latestStage` | 不与 CRM 销售阶段混为一列 |
| 前期沟通阶段 | 统计接口 `earlyTasks`，节点 `early-plan / budget-match` | 当前接口值是阶段关联的轮次列表；若原表表示阶段状态，需要明确原始字段类型 |
| 项目申报阶段 | `filingTasks`，节点 `project-filing` | 同上 |
| 标底阶段 | `tenderBaseTasks`，节点 `late-plan / device-plan / budget / device-budget / cost-control / device-cost-control / rendering / tender-plan / layout` | 同上 |
| 投标结束阶段 | `bidTasks`，节点 `bid-prep` | 同上；表头本身不能证明对应关系符合外部文档定义 |
| 施工阶段 | `constructionTasks`，节点 `construction` | 同上 |
| 项目编号 | `ServiceProject.code` | 统计接口当前未输出；外部编号应与系统编号分别保存 |
| 项目等级 | `projectInfo.projectLevel` | 仅使用已维护的真实值 |
| 项目说明 | `projectInfo.info`，缺失时 `ServiceProject.summary` | 沿用现有接口来源 |
| 关联任务 | 旧轮次排期 `PresalesTaskSchedule`；新任务 `PresalesTask.project_id` | 两类记录来源不同；现有项目统计只统计旧轮次，不会自动读取新独立任务 |
| 项目任务进度 | 关联任务的已完成数与总数计算 | 先明确采用旧轮次、新任务或去重后混合口径，不能直接相加重复计数 |
| 销售负责人 | `ServiceProject.owner_user_id / owner_name` | 使用稳定人员 ID，CRM 来源仍由 CRM 维护 |
| 设计负责人 | `early-approval` 节点 `projectLeads.design` | 经既有人员结构解析，姓名仅为快照 |
| 方案负责人 | 同节点 `projectLeads.solution` | 同上 |
| 参与人汇总 | 项目负责人配置和节点 `managementAssignment` | 现有统计汇总设计、方案及节点执行人，按 `userId` 去重；若增加独立任务负责人/工时贡献人须显式定义口径 |
| 项目需求文档 | `private_attachments` 的 `presales_project` 以及原 `early-approval` 节点通用附件 | 复用私有附件 ID 与鉴权下载，不生成公开地址、不复制文件 |
| 任务总数 | 现有统计 `taskCount` | 目前为已启用节点的旧轮次数；不得称为新独立任务数 |
| 已完成任务 | 现有统计 `completedTaskCount` | 旧轮次按所属节点完成状态统计，新独立任务按自身状态统计 |
| 备注 | 现有统计 `note` 来自 `projectInfo.reason` | 该字段原本是申请补充说明；外部独立备注不能未经确认覆盖它 |
| 父记录 | 项目模型无同层父记录关系 | 不能写入任务 `parent_id`，也不能把售前转售中关联当项目父记录；需要外部父记录标识及关系定义 |

## 初始化条件

如果使用现有系统数据形成项目汇总，优先扩展现有项目统计/列表的授权读取与字段映射；不重复插入 1,606 个项目，也不凭项目名称生成独立任务。任务统计口径需与新任务管理一致，并处理旧轮次与新任务关联后的去重。

如果导入外部历史记录，需要可读取的原文档/导出数据及稳定记录 ID，区分项目行、任务行和父子关系；通过正式 API 核对项目、CRM 范围和 Auth 人员，不按同名人员自动匹配。先形成包含匹配、缺失、冲突、重复项的试运行清单，解决缺少任务名称、负责人、状态、轮次标识等问题，再执行可重复运行的初始化。

无实际工时明细或审核过程证据时，工时和审核表保持空值记录集，不依据项目金额、进度或节点完成状态生成工时、审核人或批准记录。
