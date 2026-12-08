# 生产排程候选验证报告 · 2026-11-17

2026-11-17 用户明确授权“正式发布”后，已完成新 App 首次安装和门户配套更新，详见[正式发布记录](deployment-20261117.md)。下方保留候选交付时的验收记录和当时边界。

## 本轮交付

通过正式脚手架初始化独立 `production-scheduling`，迁移八视图及车间办理到自有前后端、模型、数据库和附件卷。门户“订单管理”分组增加入口，并在模块接口、历史页签、直达和能力撤销时应用当前有效 Auth 白名单。采购实现保留，未安装新应用到正式环境。

候选镜像标签：

- `mj_program/production-scheduling-backend:candidate-20261117-v1`
- `mj_program/production-scheduling-frontend:candidate-20261117-v1`

摘要记录在 [candidate-images.json](evidence/candidate-images.json)。只构建、隔离运行候选，没有更新生产镜像标签或容器。

## 自动验证

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| Django check、迁移一致性 | 无问题、无待生成迁移 | 后端构建与测试日志；模型迁移文件 |
| PostgreSQL 17 回归 | 59 项通过，包含四项真实并发测试 | [后端 PostgreSQL](evidence/backend-postgresql.log) |
| 后端候选镜像内 PostgreSQL 回归 | 59 项通过 | [镜像内回归](evidence/candidate-backend-tests.log) |
| SQLite 兼容回归 | 59 项运行，55 通过、4 项 PostgreSQL 专项跳过 | [SQLite](evidence/backend-sqlite.log) |
| 初始迁移、重复运行、逆迁移后重建 | 通过；业务表全空，仅 APSMutex 1／APSResource 3 | [初始化结果](evidence/initialization.json) |
| 构建版浏览器回归 | 6 组通过 | [浏览器](evidence/browser-tests.log)、[请求／测量](evidence/browser-results.json) |
| 门户后端 | 12 项通过 | [门户后端](evidence/portal-backend.log) |
| 门户浏览器 | 普通身份／代理、直达、历史恢复、撤销及不自动恢复旧页签通过 | [门户浏览器](evidence/portal-admission-browser.log) |
| 共享遮罩浏览器 | 9 项通过 | [共享遮罩](evidence/shared-backdrop.log) |
| App 和门户前端构建 | 通过 | [App 构建](evidence/frontend-build.log)、[门户构建](evidence/portal-build.log) |
| manifest | 23 个清单检查通过，本次静态检查跳过 Secret 内容校验 | [清单](evidence/manifests.log) |
| 独立性 | 扫描 247 个源文件，无采购 API／业务源码引用，独立服务／数据库／附件卷 | [隔离结果](evidence/independence.json) |

浏览器六组覆盖桌面八视图、1440×900／1024×768 单外框和溢出、资源草稿与历史导航、资源确认及借调预览／撤销、390×844 六位报工及真实附件上传下载、白名单／未安装／组织目录失败、工艺保存与加载逐帧背景、默认账套保存和快速切换。后端覆盖冻结工时、真实前后道、部分报工、返工、六位数量、齐料缺失拒绝、实领事实、跨账套产能、覆盖与借调、零产能、超载确认、幂等和版本冲突。

四项 PostgreSQL 并发分别为两份草案同基线发布、相同操作重放、原排单改期与 APS 发布、报工与 APS 发布。保持一致事务与固定锁顺序，失败不部分修改执行事实。

全仓库遮罩静态扫描发现 `maijie-expense` 两处既有违规（`ExpenseAttachmentField.vue:133`、`ExpenseUploadZone.vue:106`），因此该全仓命令未整体通过；生产排程四处遮罩绑定无违规。保留这些无关修改，未越界修复。[原始扫描日志](evidence/repository-backdrop.log)。

## 查询与截图

[性能记录](evidence/query-metrics.json) 包含按接口归并的耗时、SQL 数量和返回字节。数据来自环回 Django、隔离 PostgreSQL、两个账套和四条测试执行任务；Auth／组织响应为隔离 fixture，不能用来推断真实组织网络延迟或大规模业务性能。分页查询次数不随当前页逐行增长的断言在后端回归中验证。

桌面八视图各保留 1440×900 截图，原有排单、任务列表、甘特另保留 1024×768；手机保留任务详情与排单 390×844，另有无权限、后端未安装与组织失败提示。已人工查看代表截图，修复迁移时遗漏屏幕阅读器隐藏规则导致禁用说明占位的问题。

- [原有排单](evidence/legacy-1440.png)
- [任务列表](evidence/tasks-1440.png)
- [甘特 1024](evidence/gantt-1024.png)
- [部门资源](evidence/resources-1440.png)
- [资源调配](evidence/allocation-1440.png)
- [产能负荷](evidence/capacity-1440.png)
- [排程方案](evidence/plans-1440.png)
- [生产异常](evidence/exceptions-1440.png)
- [手机任务](evidence/mobile-task-390.png)、[手机排单](evidence/mobile-legacy-390.png)

## 边界与技术债务

1. 真实任务源、仓储发布、回执同步及相关 worker 均未启用。仅迁移自有冻结事实模型和办理校验，预留 ingress 校验信封／数量后明确拒绝；后续接入仍需完整来源映射、服务授权和端到端联调。测试事实只在隔离库创建。
2. `procurementTaskId` 等既有 wire 字段／局部兼容命名保留，全部指向本 App 来源；后续若重命名，需要兼容版本，不能直接改公共字段。
3. 当前采购手机工作区入口是占位组件。本 App 使用已迁移的执行、详情与办理组件适配手机，验证了真实报工及附件，没有声称旧占位页逐像素相同。未穷举所有设备、手势与业务组合。
4. 生产零数据安装、真实 Auth 服务凭据和正式权限名单验收须等用户确认安装后进行。当前正式 API 尚无新后端路由，统一预览显示接口未就绪；不使用候选后端冒充正式 API。
5. 大规模 APS 负荷计算仍需在后续真实任务接入后按实际数据量压测，本轮记录的是隔离功能验收耗时。
6. 记录首批 163 个迁移源文件的 SHA-256，核对这些采购源文件均未因本次迁移修改；迁移后目标摘要另行记录。仓库其他已有未发布修改原样保留。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 已识别新应用；未登录访问返回 401 登录确认页。没有新增候选后端路由、放开权限或执行正式安装。首次安装与备份、回退流程见 [安装说明](install-and-rollback.md)。
