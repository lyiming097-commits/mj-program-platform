# 任务管理系统深度检查（2026-10-14）

本轮按当前任务管理应用检查，没有修改业务代码、业务数据或部署。范围包括后端权限与写入、任务与引用、视图删除、日期顺延、前端交互回归、数据库结构一致性和加载性能；不包含任务系统 2.0 或其他平台应用。

结论：应先处理来源视图删除后的任务归属、个人工作私有边界、自定义视图未保存保护；速度方面最有把握的是消除节点权限重复查询，再缩小工作区读库范围。无需改变当前脑图外观和操作方式。

## 1. 已复现的行为问题

### P1：删除来源视图，可能让保留的任务和引用失去原有管理人

复现：用户在自定义图 A 创建一个没有负责人的任务，再把它引用到自己的图 B，最后确认删除 A。

- 删除接口返回 200。
- TaskItem 和 B 中的引用仍然存在，A 中的本体节点被软删除。
- 任务来源仍指向已删除的 A。来源权限查询只接受未删除视图，因此原主人失去该任务的查看、编辑和删除权限；B 的引用可能从他的画布消失。
- 此处不是引用连带删除了任务数据，而是内容权限的来源失效。若仍有负责人或系统管理员，他们的其他授权可能继续生效。

已在隔离 SQLite 和 PostgreSQL 上复现。正式数据只读扫描也发现 **1 条活动任务指向已删除的来源视图**，但该条当前没有活动普通树节点，不能把它当作“其他引用消失”的线上实例。

建议：删除视图前检查该视图是否仍是活动任务的权限来源。明确选择“先处理来源任务再允许删除”或“保留归档来源的管理权”，不能只删位置而静默切断来源权限。不要自动把权限转给任意引用位置。

代码：[删除视图](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:3805)、[来源视图权限](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_permissions.py:1086)。

### P2：固定“个人工作”后端仍可共享，与当前私有规则不一致

固定个人视图的权限 PATCH 仍接受 `key=personal`。隔离复现中，主人提交给另一人的管理授权后返回 200，对方随即取得该个人来源任务的编辑权。

这不是“未授权用户能直接读取任何人的任务”，而是旧共享入口仍能改变个人工作的私有边界。目前正式库 **没有活动的个人视图共享授权记录**。日期工作区直接指定其他用户仍被拒绝；问题在旧个人树授权与内容权限路径。

建议：服务端拒绝固定个人视图的新共享授权，并明确处理历史规则；不能只隐藏前端入口。保留系统、应用管理员已有规则，需要按既定业务权限单独界定。

代码：[允许个人视图提交授权](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:3984)、[共享规则参与授权](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_permissions.py:1086)。

### P2：自定义视图编辑没有接入页面级未保存保护

浏览器复现：在“编辑视图”弹窗修改名字但不保存，弹窗自己的“取消”会提示放弃；同一草稿触发页面 `beforeunload` 时却没有被拦截。

原因：公司/部门权限弹窗接收了 `dirty-change`，自定义视图使用同一组件，却没有把该事件接到父页面。刷新或关闭标签页可能直接丢失视图名称、权限编辑草稿。

建议：把自定义视图 dirty/busy 状态接入现有离开保护，保持现有弹窗和操作习惯。

代码：[自定义视图弹窗](/usr/local/mj_program_platform/apps/task-management/frontend/src/components/TaskWorkspace.vue:12024)、[父页面离开保护](/usr/local/mj_program_platform/apps/task-management/frontend/src/App.vue:641)。

浏览器证据：[未保存草稿截图](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/custom-view-draft.png)、[复现输出](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/unsaved-view.log)。

### P2：不同用户修改不同任务，也会产生全局版本冲突

隔离复现：两人分别打开自己完全独立的任务 A、B。A 保存成功后，B 的任务自身没有变化，保存仍返回 `409 REVISION_CONFLICT`。

这是现有全局工作区版本机制的结果，不是数据库丢写。后端同时检查全局 revision 和任务 version，任何其他任务更新都可能让当前编辑过期。多人使用时容易表现为“我没动这个任务，也提示被修改”。

建议：普通标题、详情等任务内容修改以任务自身版本为主；移动、排序等结构修改按受影响的树/容器判断版本。保留锁内权限校验。权限修改和跨树操作不能简单删除全局校验，也不应对冲突无条件自动重试。

代码：[任务修改锁与版本检查](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:8060)。

以上三项后端行为的复现记录：[隔离复现](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/characterizations.log)、[PostgreSQL 复现及并发检查](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/postgres-tests.log)。这里的复现测试“通过”表示成功重现问题，并不表示该行为符合需求。

## 2. 速度检查与优化顺序

### 首先：同一棵树的权限被每个节点重复查库

当前 `can_manage_task_tree_namespace` 在个人/自定义图反复查询相同视图，在部门图反复查询相同部门。节点序列化为了计算新增、移动、移除等能力，通常每个节点触发约 3 次这类检查。

正式数据的只读诊断结果如下。时间是后端工作区计算时间，不含 Auth 请求、目录同步、锁等待、HTTP 传输、浏览器解析和绘图；每组列出两次未启用 profiler 的范围。普通用户权限路径与模拟应用管理员路径分开测试，未改变真实用户权限。

| 样本 | 普通树节点数 | SQL 次数 | 工作区计算时间 |
| --- | ---: | ---: | ---: |
| 公司图，用户 A | 309 | 26 | 0.67–0.69 秒 |
| 公司图，用户 B，无可见节点 | 0 | 25 | 0.46–0.56 秒 |
| 部门图，用户 A | 52 | 183 | 0.85–0.86 秒 |
| 部门图，用户 B | 117 | 378 | 1.24–1.25 秒 |
| 个人工作，用户 A | 70 | 257 | 0.86–0.95 秒 |
| 个人工作，用户 B | 14 | 86 | 0.66–0.71 秒 |
| 任务合集，用户 A | 431 | 394 | 1.27–1.34 秒 |
| 有内容的自定义图 | 102 | 335 | 1.13–1.20 秒 |
| 空自定义图 | 0 | 15 | 0.056–0.059 秒 |
| 公司图，模拟应用管理员 | 309 | 14 | 0.62 秒左右 |

“节点数”包括标签和任务的普通树位置；个人工作另外还有日期投影，不能把该列直接当成屏幕上卡片数。

只在独立诊断进程中给树权限函数添加“单请求、按树复用结果”的对照，未修改服务器代码或服务进程：

| 样本 | 当前 | 请求内复用后 | SQL 变化 |
| --- | ---: | ---: | ---: |
| 部门图 A | 0.94–0.95 秒 | 0.49–0.59 秒 | 183 → 28 |
| 个人工作 A | 0.89–0.94 秒 | 0.59–0.63 秒 | 257 → 48 |
| 任务合集 A | 1.21–1.28 秒 | 0.72–0.73 秒 | 394 → 30 |

三组前后完整返回对象的 SHA-256 分别一致。样本平均计算时间下降约 **34%–43%**。这是定位实验，不是已上线效果，也不是端到端提速承诺。

建议优先实施只读请求内复用；写请求等待锁后必须重新验证授权，不能借机建立长期权限缓存。

代码：[树管理权限检查](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_permissions.py:1750)、[节点能力序列化](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:2242)。

证据：[原始分项测量与调用栈](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/performance.jsonl)、[权限复用对照](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/compare.jsonl)。

### 其次：有内容的图仍读取全库任务和节点

空自定义图已经有轻量路径，不能再沿用早期“空图也一定全表加载”的结论。但只要图有内容，目前仍会读取全部活动任务和位置后再筛选。用户 B 公司图最终为 0 个节点，仍花费约半秒计算，就是这类成本的实例。

当前正式库总量：TaskItem 706 条（活动任务 230 条，另有标签内容），TaskTreeNode 748 条（活动有效位置 649 条）。规模还不大，有内容的工作区也已承担约 0.5 秒上下的全量 ORM 加载开销。

建议按目标树筛选候选位置，再加载去重任务；个人工作另按本地创建来源、当前负责人和日期结构引用补齐任务。保留祖先路径、来源权限、引用位置的必要数据，不能简单截断树或只按任务发起范围过滤。

代码：[全量加载入口](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:2819)。

### 再其次：每次加载都取完整组织目录，并占用全局锁

- 当前组织目录是 42 个部门、147 名员工，实测一次 Auth 快照约 **0.21–0.24 秒**；部门、人员分页顺序读取。
- 空自定义图返回的目录等数据，按 UTF-8 JSON 序列化约 **171 KiB**，虽然没有任务节点。这里是诊断序列化体积，不是网关压缩后的实际下载大小。
- 工作区同时携带部门树、部门平铺列表和 Auth 部门目录，存在重复数据。
- 即使组织版本没有变化，目录同步也会锁目录状态、工作区和部门行，再保存同步时间；普通工作区获取还会锁一次工作区行。
- 修改任务时还会在工作区锁内再次等待 Auth。慢组织服务、其他编辑、午夜补顺延可能互相影响。此次没有制造正式并发压力，锁排队程度属于代码确认的风险，尚未量出生产峰值。

建议把目录目录版本/缓存与业务工作区拆开；无变更同步走轻路径；按需加载选择器目录，同时保留卡片姓名和搜索所需信息。逐步缩小事务与锁的范围，不能取消组织变化后的安全校验。

当前完整详情和附件已经按需取，本次没有把它们误判为“工作区每次都传完整详情附件”。

代码：[组织快照](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/org_client.py:153)、[目录同步锁](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/department_directory.py:185)、[工作区获取锁](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_permissions.py:222)。

### 前端：个人工作搜索会在输入时同步重建全年投影

`searchTodoTimeline` 每次查询重建日期投影，搜索输入直接驱动 computed；任务越多、跨年份越多，输入时越容易卡顿。

合成数据、Node 20、相同生产投影算法的三次测量：

| 个人工作任务数 | 当前月投影 | 全年搜索一次 |
| --- | ---: | ---: |
| 100 | 89–134 ms | 78–100 ms |
| 500 | 238–266 ms | 507–525 ms |
| 1,000 | 540–577 ms | 1,105–1,138 ms |

这是合成算法基准，未包括浏览器渲染，不能说当前每个真实用户都会卡 1 秒。它说明数据量增长后的风险。

另外，日期接口接受四位年份，而投影会枚举开始至预计完成年份之间的所有月份。单条跨至 2126 年的合成任务就创建 1,212 个月，耗时约 2.28 秒。尚未把极端年份放入真实数据。

建议在工作区/日期版本变化时复用搜索索引，输入只过滤；按月生成当前画面，跨月结果使用轻量索引。日期跨度应避免无界生成；先优化算法，不擅自限制用户正常规划年份。

代码：[搜索重建投影](/usr/local/mj_program_platform/apps/task-management/frontend/src/taskTodoTimelineSearch.js:6)、[输入触发搜索](/usr/local/mj_program_platform/apps/task-management/frontend/src/components/TaskWorkspace.vue:3996)、[枚举年月](/usr/local/mj_program_platform/apps/task-management/frontend/src/taskTodoTimelineProjection.js:386)。

证据：[前端算法测量](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/frontend-performance.jsonl)。

### 数据长期增长：顺延与引用统计要按用户/任务缩小范围

- 每次顺延复制独立标签/任务位置身份，符合已定业务规则，不建议为了省数据重新合并历史节点。
- 当前追日流程在一笔事务内锁整个工作区，逐日补齐。长时间未运行后的补追可能阻塞其他写入，应按用户、日期有序推进并保留幂等游标。
- 工作区只要序列化一个可删除任务，删除影响位置统计就会读取所有用户的未归档日期版本。已有请求内缓存，但跨用户全量扫描仍会随历史积累增长。
- 当前个人工作接口返回该用户所有活动日期版本，后续适合按月份窗口加载，另提供轻量搜索/定位索引；不能破坏历史查找。

代码：[顺延事务](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/todo_daily.py:151)、[全量日期位置计数](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_identity.py:103)、[日期版本返回](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/todo_timeline.py:355)。

## 3. 现有数据检查

只读扫描结果：

| 检查 | 结果 |
| --- | --- |
| 活动任务缺少来源标记 | 0 |
| 混合标签/任务树存在循环 | 0 |
| 父位置缺失或跨树 | 0 |
| 活动节点挂在已删除节点/任务下 | 0 |
| 活动节点挂在停用标签/已删除视图下 | 0 |
| 顺延游标落后当前日期 | 0 |
| 实际最大结构深度 | 8 |
| 活动任务的来源视图已删除 | 1 |
| 活动任务的 original_node 已删除 | 31 |
| 预计完成日期早于开始日期 | 2 |

31 条“本体节点已删除”中，6 条公司来源任务仍有活动普通树引用。其余有的是没有普通树位置、有的是个人工作日期投影，不能把 31 条全部判断成丢任务。应审视旧数据和本体定位规则，再决定修复方式，不能自动把第一条引用提为本体并改变来源权限。

当前没有活动附件记录，因此“文件缺失为 0”不能视为真实附件样本验收。已审查附件读写、权限及独立文件复制路径；全量测试中的旧权限附件用例中途失败，完整链路仍需按新权限补验，未在生产上传文件。

日期早于开始是否要拒绝尚无明确契约，列为待确定边界，不擅自修改这些记录。

证据：[结构扫描](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/data-integrity.jsonl)、[本体异常分组](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/original-integrity.jsonl)。

## 4. 测试结果与测试债务

| 检查 | 结果 |
| --- | --- |
| 后端全量，隔离 SQLite | 519 个测试；报告 43 次失败、13 次错误、2 个跳过 |
| PostgreSQL 并发测试补测 | 被跳过的 2 项均通过：权限快照一致性、worker/请求并发顺延只复制一次 |
| 新的后端边界复现 | 3 项在 SQLite、PostgreSQL 均成功复现 |
| 前端单元测试 | 219 项，218 通过、1 失败 |
| 前端浏览器测试，顺序运行、mock API | 55 项，45 通过、10 失败 |
| 自定义视图未保存保护专项 | 浏览器成功复现，无页面脚本错误 |
| 运行健康 | 前端、后端、数据库、顺延 worker healthy；页面和 readiness 均 HTTP 200 |

以上“失败次数”不是同等数量的产品 bug，存在 subtest 和 teardown 错误，不能直接相加当作独立缺陷数。

后端失败大部分仍在验证旧规则，例如发起人永久有权、标签单独授权、隐藏父节点投影、本体可移除、非空预计日期默认值。还有错误码/新增响应字段的旧断言。迁移测试的部分错误是测试从最新库回退时撞到 `0050_live_todo_timeline` 不可逆数据迁移；不是当前正式库迁移失败。本轮全新隔离 PostgreSQL 正向建库和迁移可完成。

浏览器失败的主要拦截点：

| 用例 | 本轮失败点 |
| --- | --- |
| cross-page-copy | 仍向旧个人普通树根粘贴，当前个人工作结构已变化；未完成新目的地上的跨页整条链路验收 |
| four-view | 仍期待独立“他人交办”页签 |
| mindmap-adaptive-sizing 的一项 | 仍要求旧数字关联角标 |
| personal-work-references | 期待历史搜索 `1/1`；当前规则保留开始日与完成日，复核实际为两个正确日期结果 |
| personal-work | 仍寻找旧“时序视图”根标题/节点 |
| shared-custom-view | Ctrl+C 测试仍 mock 旧引用接口，未适配当前硬复制/batch-transfer |
| timeline-rollover | 仍断言新建任务预计日期等于当天，当前明确默认空；其前面的跨日步骤已执行通过 |
| todo-placements | 仍寻找旧 `todo-timeline:root` |
| todo-timeline | 仍寻找旧 `todo-timeline:root` |
| unified-nodes | 多选菜单仍寻找旧“从此处移除”，目前按标签删除/任务引用移除分开 |

唯一前端单元失败使用了起始日期重叠的多轮历史 fixture，与后来新增的重启 supersededDate 规则冲突；需要用符合当前时间规则的历史数据重建断言。不能据此断言跨月搜索失效。

这些测试需要按当前已确认需求更新，并补齐它们提前失败后未走到的链路。不要为了让旧测试绿而恢复旧交互，也不能忽略红灯就宣称全系统回归通过。

日志：[后端](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/backend-tests.log)、[前端单元](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/frontend-unit.log)、[浏览器](/usr/local/mj_program_platform/.local/task-audit-GY1dGA/frontend-browser.log)。

## 5. 测量边界与后续建议

生产诊断使用数据库 `SET TRANSACTION READ ONLY`。由于工作区 GET 会触发目录同步、首次初始化及日期补顺延，本次性能测量在独立诊断进程中绕开这些写路径，调用同版本工作区构造函数；因此不是带登录态浏览器的端到端计时。Auth 读取另行计时；profiler 结果仅用于定位调用成本，未混入上述耗时表。

已核对当前工作树与运行容器中 `task_views.py`、`task_permissions.py`、`todo_daily.py` 的 SHA-256 一致。隔离 PostgreSQL 使用临时内存数据卷，已停止并清理；没有重启正式服务。自动化浏览器使用 mock API，没有代替真实账号执行生产写入。

建议实施顺序：

1. 先补来源视图删除边界、个人工作私有边界、自定义视图未保存保护。
2. 加请求内树权限复用，建立部门/个人/自定义图实际节点增长的 SQL 上限测试。当前性能测试主要覆盖公司树收件人查询，没有挡住此次发现的其他路径。
3. 工作区按树筛选，组织目录拆分复用，收窄锁内工作。
4. 前端日期投影/搜索索引复用，避免逐次输入重建全年数据。
5. 按现有交互与权限契约整理失效测试，再统一验证复制引用、日期顺延、并发与数据回填。

本轮没有实施上述修复或优化，也未调整用户前端习惯。完整的登录态端到端性能、生产并发压测、真实附件读写、大规模多年数据仍未验收。
