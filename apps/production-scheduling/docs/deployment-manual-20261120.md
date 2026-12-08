# 生产排程自动排程停用：正式发布

2026-11-20 16:13:27（北京时间）完成。用户明确授权“发布”，已发布生产排程 App 当前全部未发布更改，更新前端、后端及 production-worker。

## 生效内容

- 甘特工具栏、窄屏菜单、共享方案栏、任务列表及排程方案页的自动补排入口隐藏。
- 后端自动补排、指定任务重排及旧成功请求重放统一返回 `409 / APS_AUTO_SCHEDULING_DISABLED`，算法及审计历史保留。
- 人工加入、日期编辑、拖动确认、校验及发布保留。产能未配置时警告无法评估负荷，不再误判成零产能超载或停工。
- 已确认日历、实际超载、缺工时审批、非法日期、前后道、锁定、开工状态、白名单和版本校验继续生效。

与上一正式源码相比，业务改动为 8 个桌面前端源码文件及 4 个后端实现文件；同时包含对应测试、文档和验收证据。没有新迁移、任务来源或仓储协议变动，没有修改采购、Auth、门户或其他 App。

## 版本与核验

| 服务 | 镜像 | 镜像 ID |
| --- | --- | --- |
| backend／production-worker | `mj_program/production-scheduling-backend:manual-all-pending-20261120-080844` | `sha256:0a3b9e925b3c33584919cc2173bad5c923cc0ad3afd4b0cd4f0c408ce08c6830` |
| frontend | `mj_program/production-scheduling-frontend:manual-all-pending-20261120-080844` | `sha256:e092157fab4e8dc7b2b15476d4ccc6b2ed6bc3e872b451d0e7d3d7607200bf82` |

隔离冻结源码显式使用 `server.env.docker` 构建并通过统一配置检查。前端资源与此前验收构建逐字节一致；后端镜像源码与冻结文件一致，运行依赖版本未变。在实际候选后端镜像、独立 PostgreSQL 重跑 **104 项**业务测试通过；此前 **15 项**甘特及 **10 项**原页面／手机浏览器回归通过，追加两项检查覆盖未配置日／周负荷和旧上下文。

新前后端及 worker 均健康，数据库仍为 `0009_frozen_route_conditions`，没有待执行迁移。启动前后业务表行数一致，未创建测试生产任务、报工或示例资源。线上后端及 worker 均确认自动策略关闭，命令及直接服务调用被拒绝，未触发业务回调。

公网和本机入口全部静态资源 SHA-256 一致、JavaScript MIME 正确；bootstrap、周历和待排池匿名请求仍为 401。真实内部 Auth 及采购材料接口的无业务写入鉴权探测通过。132 个非目标容器的镜像、启动时间和运行状态未变，仅 reload 网关；注册表、路由配置及其他服务定义未改。

[上线核验](evidence/release-manual-20261120/postverify.json) · [候选镜像验收](evidence/release-manual-20261120/candidate-verification.json) · [候选后端测试](evidence/release-manual-20261120/candidate-backend-tests.txt) · [原浏览器证据](manual-scheduling-20261120.md)

## 备份、回退和业务边界

备份保存在 `backups/apps/production-scheduling/manual-all-pending-20261120-080844/`，底层为规定 `/dev/sda` XFS 新盘，UUID `b6a8a116-d267-4755-b300-758729d7750b`。包含数据库初备及停写终备、附件、旧镜像、冻结源码及受限配置；归档与 SHA-256 已核验。

上一正式后端／worker 和前端均为 `calendar-all-pending-20261120-071827`。回退须持平台修改锁，基于最新运行配置仅恢复该 App 配套镜像，再检查健康和网关，不覆盖其他应用变更。本次无需数据库结构回退，也不应回灌覆盖后续业务事实；旧版将重新采用原产能确认和自动入口规则，因此回退后应继续按人工操作约定办理。

当前发布完成，无新增待发布步骤。`PS-MANUAL-001`（P2，按业务决定暂停）继续记录资料不足时人工判断产能可行性的边界；资料齐备后须专项验收再受控恢复自动排程。既有 `PS-GANTT-001` 规模优化保留，没有新增权限、精度或投递可靠性妥协。

[正式入口](https://oa.hzmaijie.com:4433/?app=production-scheduling)，刷新或重新进入应用可加载新版。统一预览也已连接具备新规则的正式 API。
