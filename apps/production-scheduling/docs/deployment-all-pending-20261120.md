# 生产排程全部未发布更改正式发布（2026-11-20）

2026-11-20 12:59:16（北京时间）完成正式发布。用户明确授权“发布生产排程的所有未发布更改”。本轮仅更新生产排程 backend、frontend 和 production-worker；采购、门户、Auth、其他 App、数据库容器及路由配置保持原版本。网关只做配置检查和 reload，没有重启。

## 上线范围与版本

发布冻结源码中的全部待发布内容：相对上次发布的源码，前端业务目录 8 个新增／变更文件，后端 9 个新增／变更文件（包含测试），以及配套文档与验证资料。没有遗漏工作区内生产排程的业务改动，没有发布其他 App 的待发布内容。

- 甘特两行工具栏、7／14／30 天与自定义日期、固定表头与车间列、滚动保持、今天标记。
- 可折叠分页待排池、宽屏属性面板／窄屏共享抽屉、真实任务编号和前后道关联、生产／排程独立状态、风险与产能日历。
- 同车间拖动预览及确认／取消、只读方案、版本隔离、独立加载和重试。
- `POST /api/production-scheduling/workshops/aps/gantt/pool/query`、可选 `includePool`、单据与依赖批量摘要、产能日历及方案版本增强。
- 原有八视图、任务单、工艺工时、采购来源接入及现有办理协议继续保留。

| 服务 | 正式镜像 | 镜像 ID |
| --- | --- | --- |
| backend／production-worker | `mj_program/production-scheduling-backend:all-pending-20261120-044849` | `sha256:a2f548abac1e9cb92ad706f3d3232dd59da018c96b81d56a69324e1ec5b03719` |
| frontend | `mj_program/production-scheduling-frontend:all-pending-20261120-044849-r2` | `sha256:73d4eb33b5f9c4b5c0b1a8f2637dc41d60633c798724b810f14a3d36fc057562` |

运行依赖与原后端镜像逐项相同。没有数据库模型变更；正式迁移仍为 `0009_frozen_route_conditions`，无待应用迁移。启动前后全部业务表行数一致，没有写生产测试任务、测试订单或示例配置。

## 构建、验证与备份

前端执行 `scripts/frontend-release.py build --app production-scheduling --env-file server.env.docker --source-root <冻结源码> --out-dir <候选目录>`，并在发布前再次执行同一配置检查。18 个候选静态文件与此前通过浏览器验收的构建逐字节一致；后端 173 个源码文件与镜像一致。

保留上一轮隔离 PostgreSQL 95 项后端测试、32 项浏览器回归和三种尺寸截图。发布阶段在实际后端候选镜像中再验证 5 项新增甘特 PostgreSQL 用例，全部通过；Django 检查及迁移一致性检查通过。

备份目录：`backups/apps/production-scheduling/all-pending-20261120-044849/`。写入前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`，实际位于 `/data/disk1/backups/mj_program_platform`。包含完整数据库 dump、最终停写 dump、附件、旧前后端镜像、冻结源码、运行配置及受限凭据备份，备份列表和 SHA-256 已保存。私密配置没有进入源码或前端镜像。

第一次切换时静态资源继承备份进程的 `077` umask，nginx 用户无法读取，前端健康检查返回 403。发布流程恢复原镜像并 reload 网关，没有恢复数据库。随后仅将镜像内公开静态目录／文件规范为 `0755`／`0644`，备份目录仍保持受限；新增 nginx 用户读取和实际 HTTP 200 检查后，第二次发布成功。失败与成功两次日志及原候选镜像记录均保留。

## 上线结果

前端、后端及 worker 均健康且镜像 ID 与候选记录一致。正式域名和本机入口的全部 18 个资源均匹配构建 SHA-256，JavaScript MIME 正确。新池查询路由已注册；bootstrap 和池查询对未登录请求均返回 401。白名单及业务权限没有放宽。

真实 Auth 服务凭据校验、无效凭据拒绝、采购材料读取接口的服务鉴权及无业务写入请求校验通过。worker 心跳健康，启动日志没有运行异常。127 个非目标容器的镜像、启动时间与运行状态保持一致；运行时和 manifest 仅改目标服务镜像，apps-registry 与 nginx 路由文件未变。

正式业务办理的完整协议仍以隔离验收及业务受控使用为准，本次上线检查没有代替用户执行报工、领料或发布排程。

## 回退与后续

旧镜像为 `production-bridge-20261119-candidate`，已保存镜像归档。回退时持有平台应用修改锁，以当时最新运行配置为基础，只替换生产排程三个服务的镜像，再检查健康和 reload 网关；不要整体覆盖其他 App 的运行配置。本次无迁移，可回退配套前后端及 worker，不需要回灌数据库；禁止反删既有采购来源、执行或仓储事实。

本次交付和发布已完成，无新增实现妥协或未完成的发布工作。既有 `PS-GANTT-001`（P2）保留：待排池候选事实仍随任务总量计算，万级容量未验收；后续按真实规模优化，不能减少共享占用范围。多制造单共同拥有同一执行任务仍遵守现有唯一归属约束；没有新增重复所有权写入。参见 [技术债务](../TECHNICAL_DEBT.md) 与 [甘特验收](gantt-ui-20261120.md)。

[正式门户入口](https://oa.hzmaijie.com:4433/?app=production-scheduling)；[直接打开](https://oa.hzmaijie.com:4433/production-scheduling/)；[发布证据](evidence/release-20261120/postverify.json)。完整刷新或重新进入应用可加载最新前端。
