# 售前项目平台项目管理交付记录（2026-11-09）

> 状态更新：本项改造已于 2026-11-17 随前后端正式发布。见[正式发布记录](presales-improvements-release-2026-11-17.md)。以下保留开发及预览交付时的记录。

本轮完成项目列表、项目详情、创建任务弹窗及任务详情的开发，**交付统一前端预览，尚未正式发布前后端**。没有执行生产迁移、重启、业务写入或真实催办。

## 查看入口

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，使用现有平台管理员身份登录，进入「售前项目平台 → 项目管理」。页面地址为 `/after-sales-2/presales-platform/?tab=projects`。

预览继续连接生产 API，沿用登录、应用权限、CRM 可见范围及审计。新增教学楼、教室数量的后端能力尚未发布时，两项显示「未接入」并禁用编辑；其他现有资料可正常自动保存。本轮没有绕过登录验证，截图与写入验证使用模拟接口。

## 完成内容

- 项目列表采用浅灰背景、白色面板、紧凑表格与蓝色操作，保留五种分组及全部十项筛选。组标题保留项目数量、金额，折叠状态随查询、分组切换、刷新及返回恢复；项目名称列固定，表格内部支持键盘、触控板和拖动滚动，拖动后抑制误点击。分页、汇总、CSV 继续调用同一个真实查询接口。
- 项目详情分为摘要、基本信息、项目概况和三个页签。基本信息的「编辑资料」进入项目信息；顶部「管理员编辑」保留完整业务办理入口。流程可折叠，标题保留节点数、完成比例及当前并行节点；展开呈现真实十九节点、依赖连线、状态和实际日期。选中节点更新右侧详情，办理仍通过已有编辑器。
- 流程下方保留任务管理、节点详情及真实项目人员；窄桌面布局上下排列。缺少岗位来源时显示「未分派」，没有用任务人员推算岗位。项目信息先展示 CRM／商城费用，再展示项目资料、需求文档、已有阶段时间与金额核算。
- 项目任务默认列表，保留优先级排序、状态和优先级筛选。看板提供未开始、进行中、待审核、已完成、已打回，存在暂停或取消任务时追加相应分栏；只有真实处于进行中且审核结果为打回的任务进入「已打回」，不重复放入进行中。
- 创建任务弹窗约 560px，标题和底部按钮固定，内容独立滚动。按标题、需求、负责人／审核人、优先级／真实节点、计划日期、项目和附件排列；职能分类、紧急程度、父任务及轮次收纳到更多设置。从项目发布时预选当前项目。附件失败后保留已创建任务 ID，重试不会再创建一条任务。
- 任务详情采用左侧资料、正式附件和成果回复，右侧协作动态。保留真实回复、本人草稿、开始／提交／完成、指定审核人审核、完整审核快照和工时入口；协作动态使用创建、回复、提交、审核和工时记录，审核附件通过原授权面板查看。正式任务附件可由有权查看任务的人员访问，个人草稿仅保存文字。
- 原售前服务、手机入口、十九节点业务推进规则及既有产值分析保持原业务能力；新增样式仅在售前项目平台桌面上下文启用。

## 项目资料接口

扩展现有 `PATCH /api/after-sales-2/projects/{id}` 的 `presalesProjectInfo`，继续携带 `expectedDraftVersion`。

| 字段 | 保存位置与规则 |
| --- | --- |
| `buildingName` | `businessData.projectInfo.buildingName`，去除首尾空格，最多 255 字，可清空为 `""`。 |
| `classroomCount` | `businessData.projectInfo.classroomCount`，非负 JSON 整数或 `null`，上限为 JavaScript 安全整数；零值显示为 `0 间`。不接受负数、布尔值、小数或数字字符串。 |
| `supportedPresalesProjectInfoFields` | 项目详情响应中的能力列表，包括已支持的资料字段。前端只有在能力列表包含新增字段时才启用并发送该字段。 |

省略新增字段的旧资料更新保留已有值；完整业务编辑器也保留项目级教学楼与教室数量，避免历史节点资料覆盖它们。保存继续使用既有项目维护权限、CRM 范围、版本冲突和事件审计。空默认值不触发无意义写入，历史资料和节点快照不回填。没有新增数据库表或迁移。

## 状态与返回

沿用 `projectQuery_*`、`overviewProjectTab`、`overviewProjectNode` 和 `projectTask*` 等参数，增加 `overviewProjectFlowCollapsed`、`projectTaskPage`。编辑文本不写入 URL。

平台内的筛选、页签、节点、流程折叠、任务视图及分页可通过浏览器前进后退恢复；详情返回按钮跳过内部状态变化，回到原项目列表或项目详情。使用历史位置记录保持返回目标，未保存输入和提交期间拦截离开；版本冲突保留当前输入，重新读取前确认放弃。异步读取沿用请求序列及有效身份检查，防止过期响应覆盖新页面。

## 截图

截图来自模拟业务接口，截图中的人员、项目和数值未导入正式系统。两个尺寸分别为 1440×960、1024×768；部分截图为完整页面。

| 页面 | 1440 | 1024 |
| --- | --- | --- |
| 项目列表 | [截图](verification/project-management-2026-11-09/project-list-1440.png) | [截图](verification/project-management-2026-11-09/project-list-1024.png) |
| 项目流程详情 | [截图](verification/project-management-2026-11-09/project-flow-1440.png) | [截图](verification/project-management-2026-11-09/project-flow-1024.png) |
| 任务看板 | [截图](verification/project-management-2026-11-09/project-board-1440.png) | [截图](verification/project-management-2026-11-09/project-board-1024.png) |
| 项目信息 | [截图](verification/project-management-2026-11-09/project-info-1440.png) | [截图](verification/project-management-2026-11-09/project-info-1024.png) |
| 版本与留痕 | [截图](verification/project-management-2026-11-09/project-history-1440.png) | [截图](verification/project-management-2026-11-09/project-history-1024.png) |
| 创建任务 | [截图](verification/project-management-2026-11-09/task-create-1440.png) | [截图](verification/project-management-2026-11-09/task-create-1024.png) |
| 任务详情 | [截图](verification/project-management-2026-11-09/task-detail-1440.png) | [截图](verification/project-management-2026-11-09/task-detail-1024.png) |

## 验证

| 检查 | 结果及边界 | 记录 |
| --- | --- | --- |
| 隔离 PostgreSQL | 58 项通过：项目资料、项目查询、售前平台和月报相关测试；新增字段保存／清空／零值、非法数据原子拒绝、旧客户端保留值、版本冲突、权限及审计。 | [后端日志](verification/project-management-2026-11-09/backend-tests.log) |
| 新增浏览器专项 | 六组场景：两个桌面尺寸与溢出、固定列和键盘滚动、折叠／筛选恢复、CSV、十九并行节点、打回分栏、任务分页返回、前进后退及未保存保护、新旧后端能力、自动保存及冲突、真实节点 ID、附件失败重试不重复创建、本人草稿及指定审核人入口。 | [专项日志](verification/project-management-2026-11-09/browser-project-tests.log) |
| 原入口资料回归 | 1 项通过：自动保存、费用、文档预览／删除／上传保护、冲突、旧节点留痕、完整业务编辑器保留新增字段、只读权限及手机入口。 | [资料回归日志](verification/project-management-2026-11-09/browser-metadata-tests.log) |
| 现有浏览器回归 | 29 项通过（包含产值分析测试外层汇总）：项目查询、完整详情、原售前平台集成、任务草稿／回复、核算确认撤销、权限、过期请求、手机入口、产值分析导出／打印与金额口径。 | [回归日志](verification/project-management-2026-11-09/browser-regression-tests.log) |
| 前端构建 | `npm run build` 通过；保留既有第三方注解及大包体积提示，未用于正式部署。 | [构建日志](verification/project-management-2026-11-09/frontend-build.log) |
| 检查与预览 | Django `check` 无问题；迁移检查 `No changes detected`；统一预览健康端点 200，未登录入口返回 302 至原登录流程。 | [检查记录](verification/project-management-2026-11-09/checks.log) |

后端测试使用临时 PostgreSQL、独立内部网络和临时存储，未连接生产数据库，已清理本轮专用测试容器及网络。浏览器任务发布、附件、审核、回复、草稿和催办均使用模拟接口；没有发送真实催办或写生产测试数据。没有可用的真实登录会话，未将未登录健康检查当作生产业务页面完整验收。

确认统一预览后，再安排正式发布。新增教学楼和教室数量编辑依赖本轮后端正式发布；现有生产数据不自动填充。

## 项目名称遮挡修复补充（2026-11-09）

修复售前项目平台桌面项目表格的长名称越界：名称列统一为 300px，名称按钮和内部文字受列宽约束，超长中文和连续英文单行显示省略号。悬停仍显示完整名称，点击和键盘操作仍可进入详情；今日新建的「新」标记完整保留。固定列、表内横向滚动及拖动防误点击继续有效。

改动仅位于本应用售前项目平台的表格样式，没有改共享名称组件、接口或数据。全部项目及四种分组均已在 1440×960、1024×768 检查。截图为模拟接口数据，未导入正式系统：

- [1440px 截图](verification/project-name-overflow-2026-11-09/project-list-long-names-1440.png)
- [1024px 截图](verification/project-name-overflow-2026-11-09/project-list-long-names-1024.png)

新增的列边界回归在修复前准确复现「名称按钮越过单元格」错误，修复后通过。项目管理专项七组场景及外层汇总共 8 项通过，原项目查询及售前平台回归 13 项通过，包含手机入口；前端构建通过，保留既有第三方注解和包体积提示。日志与截图保存在 [本次验证目录](verification/project-name-overflow-2026-11-09/)。

统一预览健康检查为 200，未登录入口为 302，继续使用原登录与业务权限。修复已随当前源码提供统一预览；尚未正式发布，没有生产业务写入或真实催办。
