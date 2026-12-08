# 售前项目管理十项反馈（2026-11-17）

> 后续状态：本轮前后端已于2026-11-17正式发布；下文保留开发预览时的记录。见[正式发布记录](presales-feedback-release-2026-11-17.md)。

本轮修改已进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，没有正式部署。桌面进入“售前服务 → 项目管理”；原手机业务入口保留。

| 反馈 | 完成内容 |
| --- | --- |
| 负责人不能兼审核人 | 创建、编辑均互斥选择员工，并保留提交校验。后端拒绝相同 userId 的创建、更新、提交和历史待审核任务的自审；既有记录保留，可先撤回／更正后再提交。 |
| 任务详情参考左侧 demo | 左侧白色资料卡展示优先级、状态、项目与节点、需求、日期／人员／工时、正式附件及成果回复；右侧协作时间线。工时、审核快照、文件存档集中为紧凑辅助入口。1024px 下自然上下排列。 |
| 两个字段不一致 | 按任务优先级处理，创建与编辑统一为“重要且紧急、紧急、一般、低”，与筛选及详情一致，沿用 critical / urgent / normal / low。 |
| 项目人员下拉 | 设计、方案、招投标、商务使用可搜索、可清空的员工下拉，显示真实人员名称，支持姓名／工号／拼音及部门搜索。销售负责人继续读取原 CRM 归属。保存采用独立版本、事务和操作留痕。 |
| 内容重复 | 桌面项目信息移除重复的“项目各阶段时间记录”，实际日期仍在十九节点流程及节点详情中读取。 |
| 舍弃项目资料 | 项目信息移除重复资料表单，保留费用、需求文档和金额核算。项目资料编辑集中在基本信息，管理员完整业务编辑器继续可达。 |
| 留痕字号与布局 | 改为 12px 紧凑表格：上海时间、操作人、类型、变更摘要；展开可查看完整变更前／后快照，历史记录不删减。 |
| 分组平铺 | 五种分组方式中所有分组标题一次展开列出，无分组翻页；保留每组内部的项目分页、单组折叠和全部展开／折叠。 |
| 表头数据对齐 | 项目金额列的表头和数值统一右对齐、等宽数字；固定名称列、内部横向滚动和拖动防误点继续可用。 |
| 合并基本信息 | 原基本信息与项目概况合为“基本信息”。保留概况、教学楼、项目金额及面积／空间数量；客户等已在摘要中展示的内容不重复。等级、紧急程度、预计招标仍可在“更多资料”维护，隐藏的历史教室数量不会被清空。 |

## 接口与数据

- `PATCH projects/{id}` 新增 `presalesProjectPersonnel`，角色为 design / solution / tender / commercial，值为真实员工 userId。携带 `expectedPersonnelVersion`，对应前期立项节点 updatedAt；与节点编辑采用相同项目→节点行锁顺序，防止两个入口覆盖。
- 人员继续保存在前期立项节点既有 `businessData.projectLeads`，设计／方案的列表、统计来源保持一致；新增两岗位不推算人员，不生成演示值。服务端从组织目录解析名称快照，拒绝不存在、离职或停用员工。项目维护权限、有效身份、CRM 对象权限及审计继续生效。
- 项目详情新增 `supportedPresalesPersonnelRoles` 和 `presalesPersonnelVersion`。已完成节点的历史审核快照不改写；人员维护单独记录完整前后值。
- `GET presales/project-query?flatGroups=1` 支持返回全部组，仍按 pageSize 对每组项目分页；保留默认旧分组分页接口。旧后端由前端逐页取齐分组标题，并保留过期请求和身份校验。
- 基本信息采用显式“保存资料”，携带现有 expectedDraftVersion；与人员、附件、核算等保存共用忙碌和未保存保护。保存失败与 409 保留输入。
- 不新增模型、迁移或回填数据；不修改 CRM、不跨应用读库。

## 预览边界

统一预览连接生产 API。生产后端尚未发布本轮新能力时，人员选择显示既有人员并禁用，提示“人员选择尚未接入”；完整保存已在隔离后端及模拟浏览器验证。任务创建的互斥选择在前端预览生效，后端的所有客户端自审拦截随本轮后端正式发布生效。截图全部来自模拟数据，不导入正式系统。

正式环境仍为上一批健康镜像：后端 `cc240f802ce6`、前端 `6ae3bd33a477`。本轮没有重建正式容器、执行迁移、生产业务写入或真实催办。

## 验证与证据

- PostgreSQL 隔离数据库：145 项全部通过，包括真实并发测试、人员版本冲突／单一审计、组织目录故障、CRM 范围、代理身份、任务自审、资料及既有权限、回复草稿等回归。[日志](verification/ten-feedback-2026-11-17/backend-postgres.log)
- 项目管理浏览器专项 17 项全部通过（16 个业务场景及总测试）：[日志](verification/ten-feedback-2026-11-17/browser-project.log)，覆盖分组新旧接口、对齐、基本信息保存、清空、零值、409、人员下拉、优先级、附件失败重试、草稿、历史返回、长名称、拖动和手机入口。
- 相关浏览器首次回归 56 项，48 项其他页面和 5 项详情通过，3 项详情失败；已修复遗漏的 CRM 错误提示、历史人员回退，并更新移除重复字段后的旧断言。详情 8 项重新验证全部通过。[首次日志](verification/ten-feedback-2026-11-17/browser-regression-initial.log) · [详情复测](verification/ten-feedback-2026-11-17/browser-detail.log)。其他回归覆盖原入口、旧链接、任务、侧栏和产值分析。
- 1440×960、1024×768 检查任务详情、创建、流程、人员和留痕；1920／1440／1024 及等效 80%／100%／125% 缩放检查列表、基本信息与边界；390px 原手机入口回归。
- 前端构建通过，保留现有 Rollup 注释／包体积提示。[构建](verification/ten-feedback-2026-11-17/frontend-build.log)。Django check 和 makemigrations --check --dry-run 均通过，无迁移变化。
- 统一预览健康接口及实际 Vite 基本信息、人员、任务模块均返回 200。[记录](verification/ten-feedback-2026-11-17/preview-health.json)

| 截图 | 1440px | 1024px |
| --- | --- | --- |
| 基本信息 | [查看](verification/ten-feedback-2026-11-17/basic-1440.png) | [查看](verification/ten-feedback-2026-11-17/basic-1024.png) |
| 项目人员配置 | [查看](verification/ten-feedback-2026-11-17/personnel-1440.png) | [查看](verification/ten-feedback-2026-11-17/personnel-1024.png) |
| 任务详情 | [查看](verification/ten-feedback-2026-11-17/task-detail-1440.png) | [查看](verification/ten-feedback-2026-11-17/task-detail-1024.png) |
| 创建任务 | [查看](verification/ten-feedback-2026-11-17/task-create-1440.png) | [查看](verification/ten-feedback-2026-11-17/task-create-1024.png) |
| 版本留痕 | [查看](verification/ten-feedback-2026-11-17/history-1440.png) | [查看](verification/ten-feedback-2026-11-17/history-1024.png) |

另见[分组平铺与金额对齐](verification/ten-feedback-2026-11-17/flat-groups-amount-1440.png)、[390px 手机](verification/ten-feedback-2026-11-17/mobile-390.png)。

修改前源码备份：`backups/apps/after-sales-2/ten-feedback-20261117-061858/source-before.tar.gz`。已核实指定 `/dev/sda` XFS 挂载及 UUID `b6a8a116-d267-4755-b300-758729d7750b`，实际位于新盘 `/data/disk1/backups/mj_program_platform`。应用原有工作和其他应用修改均保留。
