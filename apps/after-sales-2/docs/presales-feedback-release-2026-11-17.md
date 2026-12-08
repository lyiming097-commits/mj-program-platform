# 售前七项调整与任务人员改造正式发布（2026-11-17）

用户明确要求“正式发布”后，于 **2026-11-17 15:38:26（Asia/Shanghai）** 完成本轮前后端上线。正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>，门户进入“销售管理 → 迈杰服务 → 售前服务”。

## 上线内容

- 七项调整：112×104px流程卡片、查询按钮跟随筛选、销售内容五项单项选择、项目名称／整行打开并移除查看列、32px紧凑按钮、基本信息移入项目信息、“数据统计”改名。
- 配套后端新增 `crmSalesContentMatch=item`。设备能够匹配真实“布线+设备”组合，集成仅匹配CRM明确记录；旧完整组合筛选继续兼容。列表、分组、汇总、分页和CSV保持同一结果集。
- 此前十项改造一并上线：负责人／审核人互斥与后端自审拦截、任务详情及真实协作、统一优先级、真实员工下拉与独立版本保存、基本信息合并、资料去重、紧凑可追溯留痕、分组平铺及金额对齐。
- 项目人员维护、单项销售内容能力已由正式后端提供，统一预览也随生产API获得新增能力。原手机入口和业务权限保留；没有新增模型、迁移或回填CRM数据。

开发验证与截图见[七项调整](seven-feedback-2026-11-17.md)和[十项反馈](ten-feedback-2026-11-17.md)。

## 发布与回退

仅替换本应用前后端两个容器，数据库、附件卷及渲染服务使用原实例。切换与线上核验耗时 **42.71秒**。核对其余 **97个既有生产容器** 的ID、镜像、启动时间及健康状态均未变化；平台运行配置哈希未变。期间一个其他任务的临时容器正常退出，已在原始结果中记录，未影响生产容器。

| 服务 | 镜像标签 | 镜像ID |
| --- | --- | --- |
| 后端 | `mj_program/after-sales-2-backend:release-20261117-073430` | `sha256:04a5327cbc5b9fbe5b364f4c9a8707dba07be52a3fe0d8967c0fabe8fd32596d` |
| 前端 | `mj_program/after-sales-2-frontend:release-20261117-073430` | `sha256:9aa51ad15a64810e1d8151b38d18402f7ac6c52c03d29e4200e3b03f8b213d86` |

两项`:server`标签同步更新。后端沿用已核对的生产依赖和共享认证环境；前端使用平台生产构建参数，并保留旧哈希资源供已打开的页面使用。

备份目录：`backups/apps/after-sales-2/release-20261117-073430/`，实际位于新盘`/data/disk1/backups/mj_program_platform/`。写入前已核验`/dev/sda`、XFS及UUID `b6a8a116-d267-4755-b300-758729d7750b`。

备份包含数据库、附件、旧镜像、旧后端源码、前端资源、本轮冻结源码及私有运行配置，并保存SHA-256。数据库备份实际恢复到无外网、无宿主端口的隔离PostgreSQL 17；候选后端的Django check、migrate --check、makemigrations --check --dry-run和新能力只读校验通过，无待执行迁移。

私有`candidate.compose.private.json`、`rollback.compose.private.json`、`publish.py`、完整日志及`opened`标记保存在该目录；当前发布指针已更新。回退仅恢复本应用镜像及容器，不回灌已开放后的业务数据库。不要重跑已存在`opened`标记的发布批次。

## 线上核验

- **11项HTTP检查**通过：正式新旧入口、存活与就绪正常；匿名会话、项目查询、产值、月报及任务继续返回401。另复核门户健康接口正常。
- **111个新旧公开资源**通过HTTP内容SHA-256核对；**120个后端Python文件**与冻结源码一致。
- 正式容器只读事务验证单项包含、集成不推算、旧组合匹配、真实人员角色与版本字段、自审拒绝、交付时间和资料能力字段。
- 发布前后**45张表**记录数一致，**1691条项目、7条任务、7.00小时有效工时、11个附件**核对一致；附件路径、大小和逐文件SHA-256一致。
- 生产Django check和migrate --check通过；未写生产测试数据、伪造业务身份、发送催办或核算确认。没有可用的真实钉钉会话，登录后的交互与业务写入沿用此前隔离后端及模拟浏览器验证。

证据：[发布结果](verification/release-feedback-2026-11-17/deployment.json)、[HTTP与资源](verification/release-feedback-2026-11-17/production-http.json)、[线上源码及能力](verification/release-feedback-2026-11-17/production-capabilities.json)、[数据核对](verification/release-feedback-2026-11-17/inventory-summary.json)、[恢复检查](verification/release-feedback-2026-11-17/restore-check.json)、[生产容器及门户复核](verification/release-feedback-2026-11-17/post-release-check.json)。
