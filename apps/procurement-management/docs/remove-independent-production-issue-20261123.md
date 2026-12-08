# 移除采购独立任务下发（2026-11-23）

> 正式发布更新：2026-11-23 15:24:18（北京时间）已随 `all-pending-20261123-070316` 配套上线；下方为开发阶段原始记录，当前发布状态及验收边界以[正式发布记录](deployment-all-pending-20261123-070316.md)为准。

采购的“生产办理”仅保留 **生产任务单／进度与完工**。待下发生产来源默认打开生产任务单，先编制、保存，再在单据中按组或整单人工下达；原 `productionPanel=issue` 链接回到任务单，不再打开独立表单。

## 删除范围

- 删除 `TaskFlowProductionIssue.vue`、待下发来源选择器、独立下发状态及专用样式。
- 删除 `workshopForm('issue')`、单笔请求组装、通用命令弹窗的独立下发分支及未使用的来源／权限状态。
- 删除 `GET workshops/sources`、`GET workshops/sources/{id}/issue-context`、`POST workshops/sources/{id}/issue` 的路由与视图，删除专用 `board_views.py` 和原 `Issue` 输入定义。历史工艺转换改用仅包含自身字段的 `RoutingConversion`。
- 删除独立下发的两套废弃浏览器／集成测试。其余仍覆盖生产业务的测试通过已保存任务单的真实下达接口办理，不保留旧接口别名或测试后门。

## 保留的共用能力

`workshops/production-sheets/{id}/issue-context` 与 `/issue` 继续服务生产任务单；下达草稿由 `productionSheetSourceDraft()` 创建，共用字段校验与领料组件。`group_issue.services.issue` 仍调用 `task_services.issue`、`route_execution.issue`，用于任务单下达的权限、BOM、版本、事务、幂等、工艺及材料归属校验。这些服务和组件也服务历史执行及转换，不能随独立表单删除。

生产／装配任务单、Excel 导出、生产进度、实际完工、报工、交接、领料、仓储及历史审计保留。不恢复采购排单或自动下发，不向独立生产排程新增同步。没有修改模型、已发布迁移、生产数据或其他应用。

继续复用 `BusinessDialog`、现有导航和未保存保护。修正页签在加载任务单时的键盘焦点恢复，补齐所改窗口的禁用原因提示；报工和补领等共用表单保留嵌入展示。

## 验证与证据

备份及证据：`backups/apps/procurement-management/remove-independent-production-issue-20261123-054107/`。写入前及构建前核对为指定 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。修改前源码保存在 `source-before.tar.gz`；隔离源码与构建产物在 `candidate/`，未替换线上镜像。

- 前端单元 **415/415**：`logs/frontend-unit-final.log`。
- 核心 PostgreSQL **68/68**：`logs/backend-final-core.log`。包含实际历史来源 UUID 下旧接口的三角色／代理 `404` 和无数据变更、任务单下达及整批回滚、权限／撤权、版本、重复命令、用料、历史工艺、报工、交接和仓储。
- 生产办理与任务单专项：`logs/frontend-second.log`，首轮 **35/36**；键盘加载焦点修复后该项复验通过，见 `logs/frontend-keyboard-second.log`。包含真实隔离 API 编制、保存、导出、下达失败与同命令重试、提交中保护、旧深链、只读、1440／1024／768px 布局。
- 专项与扩展合计 **64 个唯一浏览器／真实 API 场景通过**，不累加重复复测。扩展初次 23/28，通过单项复验修正装配首次页面加载超时、旧入口、旧状态文字和新增任务单夹具预期；备料及导出最终 6/6、补领料 PostgreSQL 1/1。场景清单见 `evidence/browser-passed-scenarios.json`。扩展及复验见 `logs/frontend-regression.log`、`logs/frontend-focused.log`、`logs/frontend-preparation-final.log`、`logs/frontend-feeding-postgres.log`。修正旧入口及任务单夹具后按现行业务复验；不放宽授权、材料或数量校验。
- Django `check` 与 `makemigrations --check --dry-run` 通过。新建隔离 PostgreSQL 验证库完整执行现有迁移链，本次没有新增迁移。
- 显式 `server.env.docker` 的隔离源码构建通过，命令：`python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root backups/apps/procurement-management/remove-independent-production-issue-20261123-054107/candidate`。详见 `logs/frontend-build-final.log`；既有大分包提示保留。

扩展 PostgreSQL 运行 **128 项，报告 9 个失败记录、2 个错误及 2 项跳过**（失败记录包含子场景），未宣称全绿。失败／错误均在本次修改前源码中复现，失败用例完全一致，见 `logs/backend-third.log`、`logs/backend-before-expanded.log` 和 `evidence/backend-failure-baseline.json`。涉及旧预采购登记即出单假设、自动到料字段与旧库存门槛、旧 BOM 依据夹具；保留原业务断言和失败证据。任务单旧日期导出另有 2 项在修改前同样失败，见 `logs/backend-initial.log` 和 `logs/backend-before-baseline.log`。这些既有检查边界延续 `PM-TEST-003`，未作为本次通过信号。

## 预览与发布边界

已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，核对预览服务已编译两个页签和新的请求组装，不包含独立表单。预览继续使用正式 API；当前线上旧后端仍注册旧接口，接口 `404` 的结果来自隔离后端，待配套正式发布后生效。所有模拟写入在隔离 API 内完成。

尚未正式发布。P1：用户确认预览后，按根规范冻结并统一发布采购全部待发布改动，重新核对新盘、完成数据库／权限／源码／配置／镜像备份及正式健康和业务核验。P2：按现行业务契约维护上述既有扩展测试。保留其他待发布改动；本次无新增业务技术债务、权限绕过或数据完整性妥协。
