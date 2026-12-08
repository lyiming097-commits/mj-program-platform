# 采购 App 全部待发布更改正式上线

发布时间：**2026-11-23 22:31:18（北京时间）**。版本：`all-pending-20261123-142401`。用户已授权“发布该 app 所有未发布的更改”。

## 本次发布范围

从线上 `all-pending-20261123-090336` 及其冻结源码逐文件比较，全部待发布运行代码仅有 `TaskFlowPreparation.vue` 的两处调整：

- 删除生产执行退役后遗留的未定义 `routedProduction` 监听，修复打开备料节点时详情空白。
- 备料第四个选项名称调整为“车间生产”，继续使用现有需求登记／下发逻辑。

新增配套节点浏览器测试一并归档。本轮没有未纳入的采购业务源码；后端、三个 worker 与当前线上源码一致，不重复替换相同镜像。此前移除采购单打印及 PDF 导出已在 17:14 的 `all-pending-20261123-090336` 发布，正式页面继续保持两个入口移除。旧生产任务单 Excel 导出已随执行功能退役，不恢复该入口。

## 发布与数据保护

备份与证据：`backups/apps/procurement-management/all-pending-20261123-142401/`。写入及切换前均核实 `/dev/sda` XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

已保存完整在线 PostgreSQL 备份 590,291,013 字节、附件、旧镜像、配置、采购 Secret 及冻结源码；数据库目录及归档可读取，记录 SHA-256。完整数据库备份沿用现有流程，没有扫描历史大表做一致性校验、清理历史数据或暂停 API／worker。

仅切换 `procurement-management-frontend` 镜像，保留其他服务配置与运行实例；网关配置测试后 reload。无新增迁移、数据库清理或生产测试写入。

- 前端：`sha256:5dbeccc1b1a503024d35811e1e235743aecab3f2878be3051023bc2d664efd55`。
- 后端及三个 worker：沿用 `all-pending-20261123-090336`，镜像 `sha256:650844abee2928880b50e9a83ef11e59f6bb162a216cdd6293477b0277a12b8b`。
- 五个应用服务及 PostgreSQL 健康；其他应用容器 ID、镜像和启动时间核对保持一致。
- 库存快照 31,716 条，内容签名一致；采购单 7、采购明细 29、采购任务 4，切换前后数量一致。

## 验证

- 冻结源码前端单元 373/373 通过。
- 9 个相关组件浏览器场景通过，包括 768、1024、1440px 打开／刷新／重新进入备料节点、需求弹窗及权限状态。
- 实际生产构建的三个岗位浏览器检查通过，使用隔离数据库和身份夹具，没有写正式数据。
- 显式 `server.env.docker` 的统一隔离构建及发布配置预检通过，保留既有大 chunk 提示。
- 候选镜像内 74 个文件与 dist 完全一致，正式服务 74 个资源逐字节核对一致，公网首页匹配构建版本。
- 正式后端 768 个文件与冻结源码一致，Django 检查和正式迁移状态检查通过。因没有后端或迁移变化，本轮未重复整套 PostgreSQL 迁移验收。
- 公网浏览器未登录访问进入原登录边界，匿名业务 API 返回 401。真实用户完整写入流程没有在生产操作；岗位浏览器检查来自隔离环境。

证据：`evidence/release-readiness.json`、`evidence/published.json`、`evidence/post-publication.json`、`evidence/formal-assets.json`、`evidence/formal-browser.json`、`evidence/backend-source-unchanged.json` 及 `logs/`。

## 回退与剩余事项

失败回退使用 `runtime-before-switch/compose.apps.yaml` 和原前端镜像，配套恢复前端镜像配置及网关解析，不回灌数据库或删除数据卷。

本次无新增技术债务、临时权限豁免或业务妥协。既有 PM-PRODUCTION-HANDOFF-001（P1：生产端独立执行／完工回传联调）、PM-TEST-003（P2：旧扩展夹具）及 PM-WORKSHOP-RETIRED-001（P3：历史兼容）继续按原范围保留，不视为本次已完成。
