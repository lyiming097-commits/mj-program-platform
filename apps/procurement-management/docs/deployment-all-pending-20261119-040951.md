# 采购与生产排程配套正式发布

2026-11-19 12:58:52（Asia/Shanghai）已配套正式上线。采购本轮全部冻结待发布更改及所需生产排程版本已应用，两个前端、两个后端及四个 worker 均健康。本记录替代此前候选及等待联动范围确认状态。

## 发布版本与范围

| App | 镜像版本 | 本轮生产迁移 |
| --- | --- | --- |
| 采购 | `all-pending-20261119-040951` | 0091–0095 |
| 生产排程 | `production-bridge-20261119-candidate`（已验证镜像现已正式使用） | 0005–0009，从线上 0004 升级 |

采购包含统计刷新保留数字、重复加载提示移除、跟进与单据制作内层卡片移除、勾选物料自动选择供应商、供应商完整筛选与列内关系维护、详情和工具栏布局、自适应列宽、采购及委外 BOM 余额核验、退役设置前后端清理，以及生产自动下达和只读进度。

生产排程使用已验证的联动候选，运行代码与工作区一致，测试夹具差异保留。新任务通过正式内部 API 接收、排程与办理，两个新 production-worker 使用各自 backend 镜像。历史生产记录及原执行归属保留；缺工艺、领料规则、组长、小组、日期或材料覆盖时继续显示待处理原因，不补造配置或库存。

仅切换获授权的八个服务。共享 Auth、门户、网关镜像及启动时间未变；网关仅校验配置并 reload。仓储和其他 App 沿用线上版本，运行 Compose 中其他服务定义保持不变，门户及 Auth 注册表无变化。

## 发布配置修正

- 两个新 production-worker 复用各自平台已登记的 backend 服务身份和现有 Secret，避免独立 worker 名称被 Auth 拒绝。
- 生产排程仅在自身 `DJANGO_ALLOWED_HOSTS` 追加 `production-scheduling-backend`，使默认内部 HTTP 调用通过 Host 校验；不改变用户登录、白名单、岗位和代理授权。
- 历史清理沿用线上 `PROCUREMENT_HISTORY_CLEANUP_PAUSED=0`。今日 09:02 的恢复操作已记在[运维记录](warehouse-history-cleanup.md)，本次发布未另行手动清理或 VACUUM。worker 按已有保留规则自动运行。

## 备份与验证

全部备份位于 `backups/apps/procurement-management/all-pending-20261119-040951/`；写入前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

采购完整数据库、附件、原镜像、源码和配置已备份并校验。生产排程补充备份在 `paired-production/`，包含完整数据库、附件、原镜像及源码配置。每次切换前停写后另存采购受迁移影响的表和生产排程完整库，目录、读取验证和 SHA-256 见 `evidence/backup-checksums.json`、`paired-production/evidence/backup-checksums.json` 和 `final-backup-checksums.json`。未扫描历史大表作发布前校验，未整库回灌。

| 验证 | 实际结果 |
| --- | --- |
| 采购前端 | 390/390 单元；统一入口、隔离源码、显式 `server.env.docker` 构建通过 |
| 采购后端 | 152 项中 151 项首次通过；1 项审计测试的全库唯一假设已修正，所属模块 5 项复验通过。业务迁移及审计规则未放宽 |
| 采购浏览器 | 76/81；5 项旧权限夹具失败保留，岗位定义与权限组件和旧线上一致，继续归入 PM-TEST-003 |
| 生产排程候选 | 已有 90 项相关后端及 7 项任务列表浏览器通过；正式配置构建和镜像源码／静态资源摘要一致 |
| 隔离增量迁移 | 采购完整链及 0090→0095 通过；生产排程正式库副本 0004→0009 通过；两端 check、迁移一致性通过 |
| 正式服务身份与网络 | 两端真实 Auth、双向内部 HTTP 通过；错误 Secret 拒绝，随后正确凭据继续通过。探测使用无效业务信封，在业务写入前终止 |
| 正式页面及 API | 两页 index 和入口静态资源与冻结构建逐字一致；浏览器未登录跳转正常、无 JS 错误；两端业务 API 未登录均 401、readiness 为 200 |
| 数据及同步 | 迁移前后核心业务表数量一致；库存展示上线前后 31,716 条、内容签名一致；仓储签名筛选读取通过、最近库存刷新完成，四个 worker 健康 |

上述 31,716 为本次正式库实际基线，未用历史 32,284 常量替代核对。验证未在生产创建测试任务、采购单或生产单；正式人员及代理的业务写入验收仍由真实业务办理观察，相关权限场景已在隔离环境覆盖，不能将本次匿名浏览器检查称为真实用户全流程验收。

## 切换经过及回退边界

首次切换已应用迁移并通过后端及页面验证，脚本误按固定名称检查新 worker，触发自动回退；worker 实际健康。已改为按 Compose 服务获取容器 ID，保留原失败日志和回退记录。确认两端外部批次均为空后重新切换，第二次成功；迁移保留，未回灌数据库。

后续如需回退，先停止新下达和投递。已有外部生产批次时不得退回不识别外部执行归属的旧后端，也不得反删对接表或重置操作号；保留兼容表、幂等、仓储事实和新增业务，按[联动说明](../../production-scheduling/docs/production-bridge-verification-20261119.md)修复或走业务撤销。0095 反向 noop，数据不随镜像自动恢复。

本轮无新增业务实现技术债务或临时权限绕过；发布、配置及正式服务身份 P1 已完成。既有 PM-TEST-003 等 P2 仍保留，工艺、领料规则、组长和产能按真实业务维护。

## 证据索引

`paired-production/evidence/published.json`、`post-publication.json`、`post-publication-browser.json`、`inventory-after.json`、`shared-services-preserved.json`、`business-counts-before.json`、`business-counts-after-migration.json`、`first-attempt-rollback.json`，以及 `logs/publication.log`、`publication-retry1.log`、`auth-pm-to-ps.log`、`auth-ps-to-pm.log`、`warehouse-read-after.log`。候选测试原始日志保留在本轮根目录 `logs/` 和两 App 联动验证目录。
