# 移除采购车间排单与 APS

日期：2026-11-20。状态：代码、隔离验证及统一前端预览已完成，尚未正式发布。

## 本次行为

- 保留原“车间排单”导航、图标、位置、高亮及 `/procurement-management/workshop-scheduling/`，正文只显示“车间排单功能已移除”。旧排单参数不再打开业务窗口；占位页不请求车间、APS 或全量业务资源。
- 删除专用排单看板、任务列表、甘特、资源调配、产能、方案及异常页面，以及对应请求、样式、路由、视图、服务、输入校验和专用测试。备料执行详情中的排单计划、计划日期编辑、排单状态、整单排产和依赖计划的预计完工展示同时删除。
- 生产／装配任务单编制、保存、Excel 导出、单条／分组手工下达、进度、报工、交接、领料和仓储保留。登记不会因为本次改动自动下发或生成排单。
- 将车间初始化、基础配置和装配小组维护入口放在生产任务单办理及装配任务单区域，复用原配置字段、API 和业务权限。首次读取由用户打开配置窗口触发；不会由占位导航初始化账套。
- 将历史整条执行链的工艺转换移至执行任务详情，保留转换条件、整链校验、版本及审计；转换成功后切换至新任务，不继续读取已取消的旧任务。
- 配置和转换窗口接入原导航、未保存、嵌套暂停及焦点归还保护。配置保存结果不明时保留原命令，锁定编辑并允许重试同一 `operationId`，避免重复初始化或覆盖不明结果。

## 后端接口与历史边界

本版后端不再注册下列接口，隔离 API 中管理员、采购主管、采购人员及代理请求均为 `404`：

| 退役路径（前缀 `/api/procurement-management/`） | 范围 |
| --- | --- |
| `workshops/aps/…` | 全部任务、甘特、产能、资源、调配、方案及异常接口 |
| `workshops/orders`、`workshops/export` | 排单订单汇总及导出 |
| `workshops/configurations/{id}/reorder` | 顺序调整 |
| `workshops/tasks/{id}/schedule-context`、`workshops/tasks/{id}/plan` | 排单上下文及计划保存 |

正式 API 尚运行原版本，只有配套发布后才退役。没有删除生产数据、历史排单表、审计或已发布迁移，也没有新增迁移。独立生产排单 App 未作修改，未新增跨应用下发。

保留下列代码均有现存用途，不是可访问的本地排单实现：

| 保留内容 | 用途 |
| --- | --- |
| `workshops/board` 及共用查询 | 备料生产进度的既有读取／兼容回退，不由导航占位调用 |
| `workshops/planning.py` 的只读工时、时间和统计 | 保持历史任务查询响应，不再提供排单写入 |
| `schedule_projection`、任务历史计划字段 | 历史结果及既有外部执行回传的只读兼容 |
| APS 模型、模型注册、历史迁移 | 使现存表及审计可继续读取，不再注册本地 APS 路由 |
| `modules/workshop-orders.js`、`workshop-execution.js` | 原模块状态消费的生产事实，不承载排单页面 |

当前保留的执行与任务单 API 见 [workshop-api.md](workshop-api.md)。开发数据中的专用排单逻辑和调用也已清理。

## 验证结果

所有写入均使用隔离 PostgreSQL／API。临时数据库使用 `postgres:17.4-alpine3.21`，数据存于容器 tmpfs；未连接生产数据库执行模拟操作。

| 验证 | 结果与证据文件 |
| --- | --- |
| 退役接口、历史兼容、任务单、手工下达、材料、报工、交接、工艺及仓储等后端回归 | 97 项通过；`backend-final.log` |
| PostgreSQL 并发装配、幂等报工及跨账套约束 | 3 项通过；`backend-concurrency.log` |
| 从空库执行完整迁移链 | 至 `0095` 通过；`full-migration.log` |
| Django 系统检查、模型迁移一致性 | 无问题、无缺失迁移；`django-check.log`、`migration-check.log` |
| 前端单元 | 386 项通过；`frontend-unit.log` |
| 模块按需加载 | 5 项通过；`browser-module-loading.log` |
| 装配编制、标准单据预览、下达、打印和按需加载最终扩展 | 24 项通过（19 项装配 + 5 项模块）；`browser-assembly-final.log` |
| 材料就绪与执行详情 | 5 + 3 项通过；`browser-core.log`（该次模块首项超时由上一行独立复测覆盖） |
| 生产任务单保存、失败留稿、三车间 Excel 导出、重新打开及历史导航 | 4 项通过；`browser-production-sheets.log` |
| 分组手工下达与领料确认 | 各 1 项通过；`browser-group-issue.log`、`browser-feeding-final.log` |
| 占位导航、旧参数、刷新／前后退、配置／装配小组、历史转换、结果不明后的同命令重试 | 5 项通过；`browser-execution-final.log` |
| 真实生产进度、完成／返工、父窗口草稿及 BOM 工艺手工确认 | 定向 2 项通过，其余 4 项未选运行；`browser-preparation-final.log` |
| 最终生产构建产物，三种角色分别检查 1440／1024／768px、旧深链及无退役／全量业务请求 | 3 项通过；`browser-dist.log` |
| 显式生产配置的隔离前端构建 | 通过；`frontend-build.log`，仅有现有大分包体积提示 |

构建使用根规范命令，没有裸构建替换正式资源：

```sh
python3 scripts/frontend-release.py build \
  --app procurement-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/apps/procurement-management/remove-workshop-scheduling-20261120-031411/candidate-source
```

最终候选与当前前端及共享 UI 源码已按 SHA-256 核对一致；构建及浏览器测试没有切换正式镜像。桌面截图位于 `docs/evidence/process-scheduling/retired-workshop-{1440,1024,768}.png` 和 `retained-configuration-{1440,1024,768}.png`。遵守 App 的不开发维护移动端约定，本轮不承诺手机验收。

### 失败与复测边界

- 旧 `test_workshop_postgresql.test_incremental_migration_preserves_source_ids_and_external_snapshot` 试图从最新结构退回 `0048`，跨越不可逆 `0073 remove_supplier_scope` 而失败。本次没有修改此测试或已发布迁移；该失败未计为通过。完整向前迁移、97 项业务及 3 项并发／约束独立通过。原始失败见 `backend-regression.log`，维护项为 `PM-TEST-003`。
- 根 `check-backdrop-dismiss.cjs` 的采购相关检查通过，全平台仍报告其他 App 两处既有问题；没有修改其他 App，不将全平台检查宣称通过。见 `backdrop-check.log`。
- 部分浏览器第一次运行曾因旧夹具、Vite 并发缓存或等待超时失败。生产备料夹具已按真实预采购登记补 `prePurchase: true`；领料、模块及执行专项分别复测通过。装配扩展的旧定位使用 `searchbox` 而现有控件为 `combobox`，拖动起点落在明确排除拖动的标题标签上；仅修正测试定位和可见明细行起点，装配与模块共 24 项最终通过。已移除两份装配测试对退役 CSS 的引用。原日志（包括 `browser-assembly-layout.log` 的 12 通过／7 失败）均保留，不放宽后端校验，不隐藏失败。

## 备份、预览与交付

修改前完整 App 备份、哈希、候选、构建、原始测试日志及证据汇总统一存于：

```text
backups/apps/procurement-management/remove-workshop-scheduling-20261120-031411/
```

写入前已核实 `findmnt -T backups`：底层 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`，实际存储在新盘。`before-app/` 与 `source-before.json` 为修改前证据；`app-differences-observed.json` 是同时期工作树差异快照，包含其他会话改动，不全部归属于本任务。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。预览服务健康，采购 Vite 已返回新版占位；继续使用原登录、权限和生产 API，没有为预览放开授权。完整后端及模拟写入只在隔离环境验证。

尚未完成工作为用户确认预览后的配套正式发布与上线验收（P1）。届时按根 `AGENTS.md` 和 App 流程统一冻结采购全部待发布更改，重新核实新盘，备份源码、配置、数据库、权限及运行镜像，再配套更新服务；验证接口 `404`、服务健康和手工业务链。失败回退配套镜像，保留真实业务及后续权限变更，不能回灌整库。

本次没有业务、授权或数据完整性临时绕过。历史结构的有意保留为 `PM-WORKSHOP-RETIRED-001`（P3）；旧迁移夹具维护归入既有 `PM-TEST-003`（P2）。清理条件与后续方案已记录于 [TECHNICAL_DEBT.md](../TECHNICAL_DEBT.md)。
