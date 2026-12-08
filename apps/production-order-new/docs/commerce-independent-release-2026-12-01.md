# 商务管理系统改名与阶段独立办理正式发布

2026-12-01 14:59:01（北京时间）完成正式部署。范围为商务管理系统前后端、维护与采购对接进程、门户前端，以及 CRM 后端的三条系统名称提示；门户注册信息同步为“商务管理系统”。认证后端使用原容器、原镜像和原配置重启一次以刷新旧注册文件挂载，跨系统通知显示名称同步生效；未发布 Auth 代码或发送消息。

## 行为

- 应用侧栏、浏览器标题、合同预览署名、门户入口／页签、兼容初始化信息和跨系统提示统一名称。技术 ID、路由及已有单据业务用语保持。
- 合同录入、拆单可在订单确认核验前独立办理；预订单可登记生产，采购发布不再依赖订单确认／拆单已完成。各阶段自己的保存、完成、重启及数据保留规则继续有效。
- 本阶段必填、完成条件、岗位与对象范围、版本冲突、已发货产品及正式采购版本保护继续执行。取消、结单与既有归档关闭限制没有放宽。采购同步开关未改变，采购事实与商务人工完成仍互相独立。
- 修正提前登记合同后订单金额被申请估算覆盖，以及再次保存原产品行误触发新增的既有问题。

## 验证与保留

- 从当前已发布源码隔离构建。商务 App 仅合入本轮变更；门户仅合入一行显示名称；CRM 仅合入三条提示。其他工作树修改保留。
- 商务及门户均用统一入口显式指定 `server.env.docker` 构建并通过配置检查；24 个应用清单及本机 Secret 校验通过。
- 商务生产候选镜像 PostgreSQL 全量 **559 项通过，无跳过**；订单备份已恢复至隔离 PostgreSQL，数据库及模型检查正常，无待执行迁移。CRM 候选镜像合同对接 **22 项通过**。
- 候选与正式页面均通过 **23 组阶段操作**及工作区保存验证；门户候选 **27 项导航回归通过**，6 项不属该范围而跳过。浏览器业务 API 全部由隔离 mock 和网络守卫拦截，未写生产测试单据。
- 两个候选 nginx 镜像经无生产网络的实际容器验证，非 root nginx 用户可读取网页及主脚本。正式 6 个服务运行正常，配置、挂载和网络地址保持；194 个静态文件与候选一致，公网入口及主脚本摘要一致，匿名业务访问仍拒绝。
- 切换前后商务数据库 **75 张表全部字段摘要一致**，**3 个附件文件一致**；没有数据库结构变更。门户只同步已授权的应用显示名称／描述元数据。

首次切换发现候选前端构建继承私有备份的 umask，静态文件权限为 0600，nginx 返回 403。发布恢复旧版并保留数据；随后修正镜像中公共静态文件／目录权限为 0644／0755，补充两个实际候选容器的非 root 读取检查后重新发布成功。没有削弱健康检查或改动业务断言。首次切换日志、回退记录和备份均保留。

## 镜像

| 镜像 | 标签 | ID |
| --- | --- | --- |
| production-order-new-backend | `mj_program/production-order-new-backend:commerce-independent-20261201-064410` | `sha256:8c6ac7a3ba6a7ac598f31ddabd3d40682bc33b7365fcbacec315937def45c8f5` |
| crm-backend | `mj_program/crm-backend:commerce-independent-20261201-064410` | `sha256:8edc2ea8891c624b63f0eca8b696d86a4cf857fd7942e9e0dd93a03eccd720aa` |
| production-order-new-frontend | `mj_program/production-order-new-frontend:commerce-independent-20261201-064410` | `sha256:7c0457205f00a3f9813488858879ba25babcf72a0fc21b397521ac23e5bfa132` |
| portal-frontend | `mj_program/portal-frontend:commerce-independent-20261201-064410` | `sha256:ff57e7d198abc379b19578d3aff63ed5752f3493219bbf8aa6f5647a59109ce7` |

商务维护与采购对接 worker 共用商务后端镜像。持久运行配置、对应清单和 `:server` 标签已更新至发布版本。

## 备份与回退

备份：`/usr/local/mj_program_platform/backups/apps/production-order-new/commerce-independent-release-20261201-064410`。写入前核对 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。包含三个相关数据库的压缩逻辑备份、商务与 CRM 附件、四个旧镜像、线上源码与静态文件、隔离源码及私有运行配置；旧镜像归档已核对四个完整镜像 ID。

证据：`/usr/local/mj_program_platform/.codex-artifacts/commerce-independent-release-20261201-064410`。主要记录为 `published.json`、`verification.json`、`data-verification.json`、`registry-verification.json`、`rehearsal.json`、`frontend-container-check.json`、`production-browser.json` 、`auth-registry-refresh.json`、`final-entry-probes.json` 和测试日志。

回退时使用备份中的 `rollback.private.json` 恢复相应旧服务镜像，并还原本次变更的运行配置／manifest 镜像引用及门户名称元数据；不要回灌旧数据库覆盖上线后的用户数据。隔离测试 PostgreSQL、网络和候选容器均已清理；统一预览继续使用正式 API 与原登录权限。

没有真实用户会话，本次未冒充员工写生产业务做岗位验收。
