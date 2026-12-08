# 售前静默更新、任务看板与面积绩效计分

2026-11-17。本轮已完成源码开发与隔离验证，交付统一前端预览，**未正式部署、未执行生产数据库迁移**。

[打开统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，进入“售前服务 → 任务中心 / 产值分析”。沿用平台登录、应用权限及 CRM 项目范围。预览连接生产 API：新面积计分与任务看板接口尚未发布时显示“未接入”，不使用测试数据填充生产页面。原项目面积及金额确认继续可达。

## 本轮实现

- 后台读取保留现有内容，首次进入才显示加载；重复数据保留 DOM、滚动、分页与折叠。隐藏页面暂停轮询，返回合并读取；不重叠请求，旧筛选/旧身份响应被丢弃。编辑、保存、选择文字、拖动期间延迟应用结果。暂时读取失败保留内容；权限失效清理内容及尚未应用的旧快照。
- 钉钉同一有效用户、操作者和代理身份续期时就地更新会话并复核权限，保留页面及输入。用户、操作者或代理身份变化仍清理旧身份内容并重新授权。
- 桌面任务中心默认看板，也可切换紧凑列表。五个固定状态栏互斥，暂停/取消有数据时显示；各栏完整数量和独立分页由服务端返回。卡片显示项目、节点、人员、需求、计划/实际日期、工时及附件；保留发布、审核、催办、详情和完整 CSV。名称支持键盘，普通卡片区域支持点击，拖动和文本选择不触发详情。
- 产值分析只保留“项目数量”指标；移除报表类型、月报及排名，不再请求月报。保留项目面积/金额页签、个人面积汇总、完整 CSV 与横向打印。金额确认复用原有七项确认能力，面积配置独立保存。
- 面积明细采用七岗分组表头、固定项目名称列和表内横向滚动。管理员通过“维护计分”抽屉显式保存；缺失、未配置和真实 0 分别展示。打印/导出期间锁定筛选，避免跨页读取混用条件。
- 手机仍使用原有入口和业务页面；本轮没有修改小程序。

## 计分口径

绩效面积 = 设计面积 × 难度系数 × 最终设计阶段系数 × 项目结果系数。

设计面积读取现有项目基本信息，在计分抽屉中只读。三个项目系数的名称和值以及空间设计系数由应用系统管理员填写；名称/必要数值缺失时不计算。

| 岗位 | 岗位面积系数 |
| --- | --- |
| 空间设计 | 管理员逐项目填写 |
| 建模 | 0.4 |
| 渲染 | 0.8 |
| 视频 | 0.6 |
| 施工图 | 0.7 |
| 强弱电 | 0.6 |
| 视觉设计 | 0.3 |

岗位各自独立：未配置为待完善，不参与为 0，参与须选择真实人员。同岗人员不可重复，各人比例大于 0、合计恰好 100%；一个人可承担多个岗位。后端 Decimal 计算，面积四舍五入至 4 位小数，人员分配使用最大余数法，余数相同按 userId 稳定分配，合计严格等于岗位面积。

保存成功立即生效；再次保存按最新设计面积重新计算。历史快照和修改前后配置记录于项目事件，包含有效身份、代理操作者和时间。停用或离职人员保留原岗位历史分配，不能被新增到另一岗位。

个人按姓名和 userId 稳定排序，不展示名次。个人合计累计其七类岗位的有效分配面积；有待完善部分时单独标注，缺失不冒充 0。部门单选包含下级，多部门人员按 userId 去重。占比为个人合计除以所选部门人员合计，保留两位小数，零分母显示“—”。无法匹配当前部门的历史人员单列说明；目录失败时不生成部门占比，选定部门范围无法确定时不展示错误人员结果。

范围始终标明“当前可见项目范围”，不宣称部门全量。面积及个人报表按项目启动日期归期，沿用现有实际启动日期、缺少时取上海时区创建日期的口径；年度使用所选年，周/月/季度使用上海当前日期，全部不限制日期。部门仅影响个人汇总。金额仍按确认日期，任务中心按计划开始日期，全部周期包含未排期任务。

## 后端与兼容

新增独立 `PresalesAreaPerformance` 模型及 `0036_presales_area_performance` 迁移。正常迁移不创建历史计分配置，不修改金额确认和既有项目面积。

| API（前缀 `/api/after-sales-2/`） | 用途 |
| --- | --- |
| `GET presales/projects/{id}/area-performance` | 配置、计算结果、写入能力及来源版本；GET 不写入 |
| `PATCH presales/projects/{id}/area-performance` | 显式保存配置，并记录修改历史 |
| `GET presales/area-performance/report` | 分页项目、完整个人汇总、项目数、待完善数与部门信息 |
| `GET presales/area-performance/report?export=area` | 完整项目面积 CSV |
| `GET presales/area-performance/report?export=person` | 完整个人分岗面积 CSV |
| `GET presales/tasks/board` | 状态数量及各栏独立分页任务 |

PATCH 携带 `expectedRevision`、`designAreaSourceVersion` 和完整配置。项目行锁串行化首次配置、后续修改与面积来源校验；两个版本任何一个过期均返回 409，前端保留输入，不自动覆盖。管理员还须通过原项目维护及 CRM 范围校验；已完成项目遵守现有资料维护权限，可维护绩效结果，软删除项目拒绝维护。

配置包括 `difficultyName/difficultyCoefficient`、`stageName/stageCoefficient`、`resultName/resultCoefficient`、`spatialCoefficient`，以及七岗 `roles`：每岗包含 `state`（`unconfigured/participating/excluded`）与 `people`（`userId/percent`）；姓名快照由后端目录解析。系数可清空、允许 0，最大 1000、最多 6 位小数；比例最多 4 位小数。

报表支持 `year/period/search/departmentId/page/pageSize`。任务看板支持原筛选与 `page_<状态>`；新列表、统计及导出显式携带 `periodScope=plannedStartDate`，旧调用不传时保持原有周期行为。任务 options 返回 `plannedStartPeriod/exclusiveBoardStatus` 能力，旧后端缺少能力时禁用可能产生错误结果的新筛选。新状态和筛选、各栏分页、面积/金额页签继续写入 URL，并接入统一前进后退与未保存保护；旧个人金额报表链接定位个人面积汇总。

## 验证结果与边界

所有浏览器写入、附件和催办使用模拟接口；没有生产测试写入或真实催办。截图使用测试项目和测试人员，未导入生产数据。

| 验证 | 结果及证据 |
| --- | --- |
| 隔离 PostgreSQL 回归 | 87 项通过，无跳过；金额确认、回复/草稿、任务、面积和月报原能力。[日志](verification/area-performance-2026-11-17/backend-postgresql.log) |
| 最终面积专项 | 11 项通过，含公式、七岗、尾差、空值/0、清空、审核状态互斥、部门去重、停用人员、权限、审计和并发首次写入 200/409。[日志](verification/area-performance-2026-11-17/backend-final.log)。与上行用例重叠，不相加统计。 |
| 迁移与系统检查 | `makemigrations --check --dry-run` 无遗漏；0036 在隔离 PostgreSQL 正常执行；Django check 无问题；初始计分配置为 0，无历史回填。 |
| 浏览器专项 | Node 报告 11 项通过，覆盖静默更新、权限清理（含延迟快照）、续期/代理、看板完整数量、独立分页、文本选择、视图/URL、导出和打印。[日志](verification/area-performance-2026-11-17/browser-specialized.log) |
| 最终产值复核 | Node 报告 6 项通过（与专项重叠），补验完整 45 条跨页打印、打印时筛选保护、编辑成功/409、失败保留、缺能力兼容。[日志](verification/area-performance-2026-11-17/browser-output-final.log) |
| 原项目与手机回归 | Node 报告 21 项通过，覆盖旧链接、项目资料、流程、任务详情、附件、筛选和 390px 原手机入口。[日志](verification/area-performance-2026-11-17/project-regression.log) |
| 尺寸和缩放 | 面积和看板检查 1920/1440/1024 宽、80%/100%/125% 缩放；页面无横向溢出，宽表和看板内部滚动。 |
| 前端构建 | `npm run build` 通过。既有分包体积及 VueUse 注释提示仍存在，不影响本次构建。[日志](verification/area-performance-2026-11-17/build.log) |

后端使用无外网、无生产卷的 PostgreSQL 17 临时容器，业务代码只读挂载；测试数据库与正式库隔离，验证结束后已移除临时数据库容器。浏览器测试在隔离网络命名空间运行，避免主机网络切换干扰 Chromium。新功能在模拟浏览器及隔离后端分别验证；统一预览尚未连接新后端，不将上述验证描述为生产新接口联调。

截图：

- 产值分析：[1920](verification/area-performance-2026-11-17/area-1920.png)、[1440](verification/area-performance-2026-11-17/area-1440.png)、[1024](verification/area-performance-2026-11-17/area-1024.png)。
- 任务看板：[1920](verification/area-performance-2026-11-17/task-center-1920.png)、[1440](verification/area-performance-2026-11-17/task-center-1440.png)、[1024](verification/area-performance-2026-11-17/task-center-1024.png)。
- [版本冲突时保留输入](verification/area-performance-2026-11-17/area-editor-conflict.png)。

## 备份与生产状态

修改前备份：`backups/apps/after-sales-2/area-performance-20261117-090743/`，包含 `source.tar.gz` 和逐文件 SHA-256 `manifest.json`。写入前及交付时核实底层为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`；实际存储位于 `/data/disk1/backups/mj_program_platform`。

本轮未修改共享 Auth、门户、网关、Compose 或其他 App。生产前后端容器的镜像、启动时间保持不变且健康；预览源码模块 HTTP 200。见[预览与运行状态](verification/area-performance-2026-11-17/preview-status.json)及[相对备份的源码差异清单](verification/area-performance-2026-11-17/source-changes.json)。

后续正式发布需要一并发布前后端并执行 0036 迁移；本轮没有执行该步骤。
