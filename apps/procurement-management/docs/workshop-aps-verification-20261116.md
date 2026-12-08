# APS 第一版候选验证

> 发布状态更新：2026-11-16 已配套正式发布，统一预览已连接更新后的正式 API。下文保留实施及候选验收过程，当前状态以[正式发布记录](deployment-workshop-aps-20261116.md)为准。

采购 App 内完成八视图实现和隔离验证，未正式发布。功能、接口和迁移/回退说明见 [实现说明](workshop-aps-20261116.md)。

## 验证结果

| 验证 | 结果与实际范围 |
| --- | --- |
| 候选后端镜像 / PostgreSQL | **45 项通过**：APS 22 项、原车间与订单板 17 项、PostgreSQL 并发 4 项、迁移 1 项、查询测量 1 项。最终镜像再次执行完整定向套件，日志见 [candidate-postgresql.log](evidence/workshop-aps-20261116/candidate-postgresql.log)。首次空库完整迁移已演练；最终复测复用仅用于测试的已迁移库，升级一致性用例单独重走 0078 → 0079。 |
| APS 浏览器 / 构建镜像 | **6 项通过**。前端 nginx 构建镜像连接候选 Python 后端镜像及独立 PostgreSQL；测试身份和组织只在隔离测试进程中注入，没有改产品鉴权。覆盖八入口、独立查询、1440/1024、手机原页、共享产能确认/每日覆盖、借调影响预览、未保存保护、自动补排/比较/发布、旧日期冲突、历史导航、失败重试、旧 API 404，以及提交后响应丢失的同 operationId 重试。见 [candidate-browser.log](evidence/workshop-aps-20261116/candidate-browser.log)。 |
| 最终布局补测 | 表格样式最后补充数量和日期不换行、内部横向滚动，在最终前端镜像上用隔离库只读接口再次检查 1440×900 / 1024×768，无文档横向溢出、内部横向滚动可用；见 [final-layout.json](evidence/workshop-aps-20261116/final-layout.json)。该调整未改业务逻辑。 |
| 前端单元 | **357 项通过**，包括采购禁用原因提示的全模板检查；见 [frontend-unit.log](evidence/workshop-aps-20261116/frontend-unit.log)。 |
| 原有业务浏览器 | **19 项通过，1 项旧夹具失败**。原排单 7 项全部通过（订单树/统计/滚轮、日期草稿与 409、钣金轴/木工报工交接导出、装配编制下发、任务单归属/直达/历史、手机、任务内工序轴）；工艺及计划 4 项全部通过；现行真实 API 销售编辑器 8 项全部通过（含空表、长错误、六位数量、员工/物料匹配、识别回填、失败保留、草稿及 390px 上传）。旧 `sales-upload.browser.test.mjs` 查找旧默认入口超时，沿用既有 PM-TEST-003，未计入通过数。 |
| 构建与静态检查 | 前后端候选镜像构建通过；候选镜像 `manage.py check`、`makemigrations --check --dry-run` 通过，无遗漏迁移；公有遮罩静态检查通过。前端现有 TaskDetailDrawer/主入口 >500 KB 提示仍存在，新 APS 异步模块约 49 KB。 |
| 统一预览 | 正常预览进程已读取八视图源码，外部入口未登录返回 401，保留平台登录及预览资格。预览仍连接正式 API，新 APS 后端未发布时显示明确提示，原排单仍可用；没有部署正式服务或增加候选 API 路由。 |

后端用例涉及跨账套占用和筛选隔离、每日覆盖/零产能、借调守恒/超额回滚/撤销、各工序剩余量和返工六位数量、缺工时人工排程/自动跳过、主管超载原因、普通人员正常带备注发布、权限撤销后幂等重放、固定后道依赖、草案版本/旧日期变更、历史恢复、甘特移出窗口、任务和人工异常独立分页及异常关闭记录。四项并发分别验证双方案同基线、相同 operationId、旧日期编辑和实际报工与发布，不以 SQLite 代替 PostgreSQL 并发验收。

修复的权限重试问题已有专门回归：权限标记使用不会被公有字段转换改变的 `requiresOverride`，重放读取当前角色；普通正常发布填写备注不触发额外审批限制。不存在超载或未计量时，普通业务人员可正常发布；越权请求仍失败。

## 原有排单保留核对

`LegacyWorkshopSchedulingWorkspace.vue` 与上一轮模块加载修复候选中的原 `WorkshopSchedulingWorkspace.vue` 字节一致，SHA-256：

```text
e5c8925b77ddc6e36ddd9569cd185044af499a82622b0a703cb754cf3353ec5d
```

对照文件：`backups/apps/procurement-management/module-loading-fix-20261116-030742/candidate/frontend/src/workspaces/WorkshopSchedulingWorkspace.vue`。新增 wrapper 只负责桌面八视图和旧组件挂载；默认、无参数、旧 URL 及手机继续走旧实现。手机截图记录原有展示状态，本次未给手机增加 APS 或补写原手机尚未开放的功能。

## 查询耗时及请求记录

独立 PostgreSQL，候选后端镜像；1,001 条合成测试任务（1,000 个冻结工序分段，单来源构造，仅用于重复测量），每个查询连续五次。计时包含 DRF 处理，组织服务为测试快照；不包含真实 Auth/网络延迟，也不代表正式数据规模。

| 查询 | 本页/结果行 | SQL 次数 | 五次中位数 |
| --- | --- | --- | --- |
| 任务列表 | 20 | 9 | 65.420 ms |
| 任务列表 | 100 | 9 | 103.084 ms |
| 时间窗甘特 | 20 | 14 | 94.137 ms |
| 14 天共享负荷 | 42 | 11 | 825.197 ms |

原始五次记录见 [query-metrics.json](evidence/workshop-aps-20261116/query-metrics.json)。20 条与 100 条列表 SQL 次数相同；每页只序列化本页任务。负荷仍批量准备全部相关占用事实，规模增长成本已记录为 PM-APS-001（P2），不能把本表当作大规模生产保证。新增能力没有同口径旧实现，本次不声称首屏提速百分比。

浏览器读请求时间、状态、响应字节与顺序见 [browser-requests.json](evidence/workshop-aps-20261116/browser-requests.json)：该次视图切换采集 22 个请求，其中 13 个 APS 请求、合计 34,786 响应体字节。进入任务列表的断言确认未请求原订单板、全部装配目标或人员目录；没有逐视图启动全量物料/库存加载。此采集是功能切换记录，不作为冷启动完成时间。

## 截图

| 场景 | 证据 |
| --- | --- |
| 原有排单 | [1440](evidence/workshop-aps-20261116/legacy-1440.png) |
| 任务列表 | [1440](evidence/workshop-aps-20261116/tasks-1440.png)、[1024](evidence/workshop-aps-20261116/tasks-1024.png) |
| 甘特草案 | [1440](evidence/workshop-aps-20261116/gantt-1440.png)、[1024](evidence/workshop-aps-20261116/gantt-1024.png) |
| 部门资源 / 每日调整 | [1440](evidence/workshop-aps-20261116/resources-1440.png) |
| 资源调配 | [1440](evidence/workshop-aps-20261116/view-allocation-1440.png) |
| 共享产能负荷 | [1440](evidence/workshop-aps-20261116/capacity-1440.png)、[1024](evidence/workshop-aps-20261116/capacity-1024.png) |
| 排程方案 | [入口](evidence/workshop-aps-20261116/view-plans-1440.png)、[发布比较](evidence/workshop-aps-20261116/plan-published-1440.png) |
| 生产异常 | [1440](evidence/workshop-aps-20261116/view-exceptions-1440.png) |
| 409 保留草案与输入 | [1440](evidence/workshop-aps-20261116/draft-conflict-1440.png) |
| 原手机页面 | [390×844](evidence/workshop-aps-20261116/mobile-390.png) |

## 交付与后续

候选位于 `backups/apps/procurement-management/workshop-aps-candidate-20261116-035242/`。镜像标签、最终镜像 ID、归档和新盘信息见 [candidate.json](evidence/workshop-aps-20261116/candidate.json)，校验清单与源码/镜像归档位于同目录。文档和证据另存 `handoff/`；没有包含正式 Secret、数据库、附件、缓存或 node_modules/dist 目录。

已完成：八视图、兼容 API/增量迁移、共享资源与草案发布、上述测试和候选构建。待办：用户确认统一预览后的采购前后端及两个 worker 联合正式发布，正式业务规模的性能与初始化核对（发布前 P1）。当前生产容器镜像保持原版本，测试容器和临时 PostgreSQL 在验收后清理。

新增技术债务仅 `PM-APS-001`（P2）：负荷和全局基线的批量读取成本，后续评估增量投影；全局互斥/基线是第一版明确的保守取舍，可能使无关草案重新比较。旧夹具失败继续按 PM-TEST-003（P2）处理。没有以延后修复方式遗留授权、日期/依赖、库存或数据完整性问题，也未绕过既有业务校验。
