# 材料保障只读查询：正式发布

2026-11-24 11:23:54（北京时间）完成。用户明确授权“发布更改”。已发布生产排程桌面前端及生产排程、采购、仓储三个配套后端，并同步更新对应 worker，共 10 个服务。

## 本次生效

- 生产任务单详情、车间办理详情共用材料保障表：冻结需求、分公司可分配库存、本任务有效剩余预留、真实实领、缺口、读取时间及独立刷新／重试。
- 缺口只扣本任务实领及剩余有效预留；公共库存、其他公司库存、采购在途、共享待分配不扣减缺口。无法核验保持未知，不显示为零。
- 正式链路为生产排程 → 采购 → 仓储官方只读 API。保留白名单、来源范围和内部调用方校验；没有进入带写入的 `materials/read` 或登记／投递流程。
- 手机实现、自动排程停用、现有下达和办理规则保持原正式版本。

## 发布范围与源码

发布版本：`material-availability-20261124-030944-scoped`。实际镜像 ID 及服务清单见 [release.json](evidence/release-material-availability-20261124/release.json)。

从运行中的三个正式后端镜像提取真实基线，只叠加材料查询相关的 11 个业务文件；前端使用上次正式发布的完整源码和共享 UI 基线，仅合入两个详情组件及新材料表。完整文件及摘要见 [源码差异清单](evidence/release-material-availability-20261124/release-source-delta.json)。所有原有受保护的来源撤回逻辑继续保留。

工作树另有仍在修改的任务单接收／工艺配置／采购下达迁移，以及采购表格界面修改。本次没有发布这些无关工作，没有新增 `ReceivedProduction*` 或 `ProductionSheet*` 表，也没有接管或重发历史单据。材料读取对尚未安装的来单模型使用兼容检测；该独立来单流程正式发布后才启用其查询分支。当前已有单据和执行任务的查询不依赖该迁移。采购和仓储前端保持原镜像。

冻结发布源码位于 `backups/apps/production-scheduling/material-availability-20261124-030944/release-source/`，文件摘要保存在同目录 `evidence/frozen-source-sha256.json`。实际部署使用此隔离源码，不使用工作树全量构建产物。原始材料候选包含独立任务单迁移，未原样发布，其历史验收结果与本次正式镜像验收分开保留。

## 验证

- 实际候选镜像、隔离 PostgreSQL：生产排程 41 项、采购 29 项、仓储 29 项通过，共 **99 项**。包含无来单模型时的两个详情入口、冻结需求、来源隔离、六位精度、未知值、来源撤回、405 条分块、只读 SQL 断言及现有生产／材料规则。
- 正式配置隔离源码构建成功，显式使用 `server.env.docker`；生产前端配置预检通过。三个候选后端系统和模型一致性检查通过，**无新增迁移**。
- 针对实际发布 dist：材料 6 项、八视图／手机 10 项、任务列表 7 项、甘特 15 项通过，共 **38 项浏览器回归**；覆盖 1440×900、1024×768 和 390×844。
- 生产侧初轮 41 项断言全部通过，但测试库删除受线程连接占用影响；使用 `--keepdb` 重跑 41 项成功，最终清理整个隔离 PostgreSQL 容器。此清理问题不涉及生产库。
- 后端和 worker、前端共 **10 个服务全部健康**；公网 TLS 地址 **18 个候选静态文件**逐字节一致，JavaScript MIME 正确。
- 真实 Auth 内部鉴权：生产→采购新材料路由拒绝不存在的批次，返回预期 `409 / MATERIAL_SOURCE_INACTIVE`；采购→仓储成功只读查询 1 个真实材料、返回 2 家公司，六位字符串契约正确。未扩大服务允许名单。
- bootstrap 和两个材料读取入口匿名均为 401。注册表及网关路由文件未变，仅正常 reload 网关；非目标容器镜像与启动时间未变。
- 两端正式车间执行任务均为 0；未向生产写入测试任务、报工、领料或示例库存。本次生产验证没有可用于完整任务读取的真实执行任务，数量与业务链路以隔离验收为依据。

[上线验证](evidence/release-material-availability-20261124/post-publication.json) · [后端验收](evidence/release-material-availability-20261124/scoped-backends-ok.json) · [浏览器验收](evidence/release-material-availability-20261124/scoped-browser-ok.json)。截图位于备份目录 `evidence/scoped-browser-material-availability/`、`scoped-browser-app/`、`scoped-browser-task-list/` 和 `scoped-browser-gantt/`。

## 备份与回退

备份目录：`backups/apps/production-scheduling/material-availability-20261124-030944/`。写入前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`；实际位于规定的新盘。

含三个完整 PostgreSQL dump、两端附件卷、原正式镜像、原运行配置和冻结源码。数据库 `pg_restore --list`、附件遍历、镜像 gzip 及 SHA-256 检查通过，见[备份摘要](evidence/release-material-availability-20261124/backup-checksums.json)。没有回落写入系统盘备份目录。

本次没有数据库结构或业务数据迁移。回退时持平台修改锁，仅将这 10 个服务的镜像字段恢复到 `runtime-before-switch/compose.apps.yaml` 中对应值，启动并等待健康，reload 网关，再同步三个 manifest 的对应镜像字段；保留其他服务配置和后续业务数据。通常无需回灌数据库，禁止为代码回退覆盖后续业务事实。原镜像继续保留来源撤回保护，不能退回更早、没有该保护的版本。

本次没有新增权限、数据完整性或核心业务技术债务。独立任务单接收流程仍属于另一批待发布工作；它的接口和迁移不能视作本轮已上线。

[正式生产排程](https://oa.hzmaijie.com:4433/?app=production-scheduling) · [统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)。材料查询所需三个正式后端现已更新；统一预览仍可能包含上述独立任务单流程，其正式接口限制继续保留。
