# 恢复采购端生产执行

日期：2026-11-23（北京时间）。状态：已于 2026-11-24 00:06:26（北京时间）配套正式发布，版本 `all-pending-20261123-155448`，见[正式发布记录](deployment-all-pending-20261123-155448.md)。以下预览说明保留开发阶段边界。恢复范围对应用户指定的“生产执行全面退役”之前，采用原删除清单逐项逆向恢复；不是将整个采购 App 回退到旧版本。

## 来源与范围

恢复来源为 `backups/apps/procurement-management/remove-production-execution-20261123-074200/baseline/`。该目录是在生产退役前保存的前后端源码，文件摘要已按原 `source-diff.json` 核对。恢复原清单中的 217 个删除文件、逆向合并 122 个修改文件，移除 6 个退役实现专用文件。两个后续发生变化的文件单独合并：备料父组件恢复正确的生产路由计算，真实 API 测试服务器保留总账套库存刷新夹具。

恢复内容包括生产任务与车间入口、任务单编制及分组下达、进度与实际完工、工艺路线、领料、报工、交接、装配和对应前后端校验、路由、调度与测试。备料仍使用“车间生产”名称，生产办理仍合并为“生产任务单／进度与完工”，不重新引入此前已单独移除的重复任务下发表单。装配流程节点与对应倒排逻辑恢复。更早已退出的独立 APS／旧排程实现不属于此次退役清单。

保留后续的采购单输出入口移除、总账套默认值、总账套登记后库存策略刷新和其他采购／合同修改。备料空白问题中的遗留监听由恢复后的真实 `routedProduction` 计算承接，768／1024／1440px 的父子组件挂载、刷新与重新进入回归通过。不恢复任何演示业务数据，不改产品档案或仓储 App。

## 已下发生产需求保护

正式服务只读核查发现 1 个已有 `demandDispatch` 需求，关联 44 张生产单和 1 条投递。恢复代码不修改这些记录、数量或所有权：

- `queue_preparation` 不覆盖已投递需求的配置和版本；后台消费不为这些需求生成本地任务。
- 生产单下达和人工完工同时检查需求所有权及 `progress_snapshot.demandDeliveryId`，返回明确的只读错误；装配创建、下达及完工按产品／拆分来源检查所有权。
- 本地自动到料计算排除投递标记对应的外部生产单，避免创建第二套本地分配事实。
- 关联生产列表不将这些草稿当成待下发来源。生产办理窗口说明由独立生产端执行，禁止编制本地任务单及登记实际完工。

这不是把外部生产单迁回采购端。原需求、投递与历史事实完整保留，既有独立生产回传联调事项继续记录于 PM-PRODUCTION-HANDOFF-001。

## 验证与证据

证据根目录：`backups/apps/procurement-management/restore-production-20261123-153111/`。写入前核实 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。`before/` 保存本轮开始前 App 文件，`restore-manifest.json` 保存逐项恢复动作，`apply-manifest.json` 与 `final-source-diff.json` 保存相对本轮开始的最终文件摘要。测试使用隔离副本和专属临时数据库，未在正式服务执行生产办理写入。

| 检查 | 结果／日志 |
| --- | --- |
| 前端全量单元 | 428/428；`logs/frontend-unit-final.log` |
| 生产分组、任务单分组与下达组件 | 15/15；`logs/frontend-production-components.log` |
| 备料节点挂载／刷新／重新进入，三个桌面宽度 | 3/3；`logs/frontend-node-render.log` |
| 外部需求只读界面与键盘切换 | 1/1；`logs/frontend-ownership-browser.log` |
| 后续总账套库存刷新回归 | 6/6；`logs/frontend-ledger-refresh-final.log` |
| 真实隔离 API 任务单、下达、完工及单窗口 | 2/2；`logs/frontend-real-api-final.log` |
| PostgreSQL 核心生产、自动到料、分组下达、装配、工期及外部所有权 | 109/109；`logs/postgresql-core-final.log`。该数是实际测试执行数，包含测试夹具模块导入的桥接类，不作为唯一新增方法数 |
| PostgreSQL 车间报工交接、工艺、装配、分组与身份保护 | 22/22；`logs/postgresql-workshops-final.log` |
| 增量迁移／模型检查 | 隔离 PostgreSQL 完整迁移至 0098；Django check 通过，`makemigrations --check --dry-run` 无变更；`logs/postgresql-migrations.log`、`logs/django-check-final.log` |
| 前端生产配置构建 | `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root backups/apps/procurement-management/restore-production-20261123-153111/source`；通过，`logs/frontend-build-final.log`。保留既有大分块提示 |

首次新增所有权测试在事务外调用需要行锁的服务产生两项夹具错误，已改为真实事务并通过四项定向和 109 项最终回归。首次组件挂载模拟缺少 release-history 的 `batches`，修正响应夹具后 3 项通过。首次合并的真实 API 浏览器运行中，生产办理两项通过；总账套六项因夹具 HTML 路由误拦 Vite `html-proxy` 请求失败，保留并采用已有并行修复，六项最终通过。首轮日志未删，失败不计作通过。

这不是旧有全部扩展后端套件全绿的声明；PM-TEST-003 的 SQL 增长、旧采购／委外夹具等已知历史边界继续保留，没有提高断言阈值或放宽业务保护。

## 实施阶段预览与后续发布

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>，继续连接正式登录、权限和 API，没有增加开发身份或放开权限。实施阶段正式后端仍为 `all-pending-20261123-090336` 的生产退役实现，正式前端仍为 `all-pending-20261123-142401`；预览明确显示“正式服务仍为需求下发版本，生产任务单、排单及完工办理需配套发布后启用”。完整写入链路本轮仅在隔离环境验证，预览展示不能替代配套后端上线。

本轮不新增模型或迁移，不改写正式业务数据，不切换正式镜像，不执行历史清理。用户确认预览后，再冻结采购 App 届时全部待发布更改，按平台流程统一备份及配套发布前端、后端与三个使用同镜像的 worker；核验正式身份、旧外部需求只读、可本地办理的新来源、同步状态与真实请求链路。回退使用配套镜像及配置，不直接回灌或删除业务数据。

无新增延期的业务实现债务或权限／数据完整性豁免。剩余 P1 为预览确认后的配套发布及正式核验；外部生产闭环联调、历史扩展测试和更早 APS 兼容结构继续按既有债务单独管理。

配套发布更新：用户确认并授权后，本轮已随 `all-pending-20261123-155448` 正式上线；后端、前端与三个 worker 配套切换，外部生产单和库存签名一致，发布及核验 P1 完成，详见[正式发布记录](deployment-all-pending-20261123-155448.md)。
