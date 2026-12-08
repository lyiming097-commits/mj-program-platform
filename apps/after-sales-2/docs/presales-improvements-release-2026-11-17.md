# 迈杰服务售前改造正式发布记录（2026-11-17）

用户明确要求“帮我把先前的修改正式发布”后，于 **2026-11-17 13:58（Asia/Shanghai）** 完成此前预览改造的前后端正式发布。

正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>。门户进入“销售管理 → 迈杰服务”，桌面侧栏选择“售前服务”。仍使用平台钉钉登录和原业务权限；手机保留原入口。

## 本次上线

- 项目管理、项目详情、十九节点流程、任务列表／看板、创建任务弹窗、任务详情与协作时间线等此前预览改造。
- 产值分析年度月报、面积／金额页签、个人部门及占比、四类 CSV 和打印；缺少业务规则的面积系数和岗位计分仍显示“未接入”。
- 八项反馈：移除桌面新建项目、紧凑筛选、CRM 销售内容、多性质及六项选项、唯一“售前服务”入口、长名称与窄屏表格、节点开始／结束时间、流程筛选下拉箭头。
- CRM 项目预计交付年月列、详情与导出；跨分组分页的全部展开／全部折叠；项目概况显式保存总面积、设计面积和独立空间数量；等级及紧急程度上移。
- 后端同步发布 `crmSalesContent`、`crmProjectTime`、`buildingName`、`classroomCount`、`spaceCount` 及个人产值部门／占比能力。CRM 年月依正常授权同步更新，不改 CRM 原始信息，不回填历史空间数量。

## 发布与备份

仅重建 `mj_after_sales_2_backend`、`mj_after_sales_2_frontend`。最终批次切换及核验耗时 **49.69 秒**。其他既有容器的 ID、镜像、启动时间与健康状态均保持一致；网关、Auth、Portal 和平台运行配置未改动。数据库、附件卷与渲染服务使用原实例。

| 服务 | 镜像标签 | 镜像 ID |
| --- | --- | --- |
| 后端 | `mj_program/after-sales-2-backend:release-20261117-055124` | `sha256:cc240f802ce69f8b0a97649fb8ea87a258c53bb0280b0ef58182140aab426d36` |
| 前端 | `mj_program/after-sales-2-frontend:release-20261117-055124` | `sha256:6ae3bd33a477c63166f98f2ccdc54859dc09a1a3cf71545b0900ef18a99d6e02` |

两项 `:server` 标签同步指向上述镜像。后端在原生产依赖与共享认证环境上叠加已验证的应用源码；依赖文件、既有迁移均未变化。前端通过平台 `frontend-release.py` 使用明确的生产构建参数生成，基于原生产镜像保留旧哈希资源。

备份目录：`backups/apps/after-sales-2/release-20261117-055124/`，实际位于新盘 `/data/disk1/backups/mj_program_platform/`，已验证 XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`。

私有备份包含 PostgreSQL custom-format 数据库、附件、旧前端资源、旧后端代码、旧镜像、源码及运行配置，并保存 SHA-256。配置和数据含私有信息，不随源码公开。数据库备份已实际恢复到无外网、无宿主端口的隔离 PostgreSQL 17，再用候选后端执行 `migrate --check`、Django `check` 和模型迁移漂移检查，全部通过。当前迁移截至 `0035_consolidation_provenance`，本次无新增迁移。

首轮资源校验误将未引用、未对外提供路径的 `round-share.svg` 纳入公开资源检查，控制器自动恢复原健康镜像。核实页面实际引用 `round-share.png` 后，将验证范围修正为全部构建资源和明确提供的公共文件，再完成最终发布。首轮日志和回退标记保存在备份目录 `attempt-1/`；未恢复或回灌业务数据库。

## 线上核验

- 正式新旧入口、存活／就绪接口正常；匿名访问会话、项目查询、产值报表、月报与任务接口继续返回 401。共 **11 项 HTTP 检查通过**。
- **90 个新旧公开静态资源**通过 HTTP 内容 SHA-256 核对，包含新页面资源与保留的旧哈希文件。
- **119 个后端 Python 文件**与冻结构建源码哈希一致；只读事务验证交付时间字段、CRM 同步字段、六项性质、销售内容筛选及教学楼／教室数量／空间数量能力。
- 发布前后 **45 张表记录数一致**；**1691 条项目记录、7 条任务记录、7.00 小时有效工时、11 个附件**核对一致。附件大小和逐文件 SHA-256 一致。
- 生产 Django `check` 与 `migrate --check` 通过，没有待执行迁移。未创建生产测试数据、核算确认或发送催办。
- 本次没有可用的真实钉钉客户端登录会话；已登录业务交互、写入和移动端行为沿用此前隔离与模拟接口验证，未冒用身份进行生产操作。

证据：[发布结果](verification/release-2026-11-17/deployment.json)、[HTTP 与资源](verification/release-2026-11-17/production-http.json)、[线上字段与源码](verification/release-2026-11-17/production-capabilities.json)、[数据核对](verification/release-2026-11-17/inventory-summary.json)、[备份恢复验证](verification/release-2026-11-17/restore-check.json)。开发验证见 [项目概况专项](project-overview-2026-11-17.md)、[八项反馈](eight-feedback-2026-11-17.md)、[项目任务页面](project-management-2026-11-09.md) 和 [产值分析](output-analysis-2026-11-09.md)。

## 回退定位

本次私有 `candidate.compose.private.json`、`rollback.compose.private.json`、`publish.py`、完整日志和 `opened` 标记均在上述新盘备份目录。回退仅恢复本应用前后端镜像与容器；已开放后的业务数据不得直接回灌旧备份。首次失败校验与最终成功结果分别保留，不重跑已有 `opened` 的发布批次。
