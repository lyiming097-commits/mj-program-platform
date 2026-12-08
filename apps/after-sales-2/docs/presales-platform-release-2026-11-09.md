# 售前项目平台正式发布记录（2026-11-09）

用户明确要求「正式部署」后，于 **2026-11-09 10:12（Asia/Shanghai）** 完成前后端正式发布、数据库迁移及线上核验。

正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>，沿用原平台钉钉登录；桌面侧栏为「售前项目平台」。原售前服务 `/after-sales-2/presales/` 与 PDF 面积展示保留。核算、真实任务回复及个人草稿接口已上线，预览连接相同生产 API。

## 发布范围

- 新独立入口的经营统计、项目管理、任务中心、金额产值与项目/任务完整详情；项目管理各分组支持独立折叠并恢复 URL 状态。
- 原 HTML / PDF 对齐前端及只读扩展接口一并发布：面积汇总、等级与紧急程度筛选、年度十二月报表。
- 只重建 `mj_after_sales_2_backend` 与 `mj_after_sales_2_frontend`；对比发布前全部既有容器 ID、镜像与启动时间，其他容器均未变化。数据库、附件卷、渲染服务和原应用继续使用既有实例。
- 未修改根 Compose、平台网关、Auth、Portal、权限配置或小程序；平台生成运行配置的哈希保持一致。
- 未导入 HTML 示例项目、任务或人员；未执行业务写入测试、核算确认或催办。PDF 面积计分所缺的业务规则仍未实现，与新页面金额核算分开展示。

## 发布镜像

| 服务 | 发布镜像 | 镜像 ID |
| --- | --- | --- |
| 后端 | `mj_program/after-sales-2-backend:presales-platform-20261109-020524` | `sha256:f5365910ba8aeaf9a3bc167ab3e830b3cabd796fe8153f58ecd8ac0a7bc1da51` |
| 前端 | `mj_program/after-sales-2-frontend:presales-platform-20261109-020524` | `sha256:ae7cfec38e065e1debc37418c6821e5a1f63de2a63b1b6fd605ceef8d0d4ccae` |

两项 `:server` 标签已指向上述镜像，保留原生产服务参数、网络、Secret 挂载与数据卷。构建使用冻结的 336 个源码文件，待上线的 27 个本轮变更文件均与开发验证时哈希一致。保留 17 个旧静态资源供已打开页面继续加载；核验中发现并修正旧资源文件读取权限，最终全部通过 HTTP 内容哈希检查。

## 备份与迁移

备份目录：`/usr/local/mj_program_platform/backups/apps/after-sales-2/presales-platform-20261109-020524`。

包含 `database.dump`、`uploads.tar.gz`、`frontend-static.tar.gz`、`backend-app.tar.gz`、`rollback-images.tar`、发布前迁移清单及 `sha256.json`。备份文件为私有权限，不随源码交付。数据库为 PostgreSQL custom-format；数据库目录归档可解析，三个 gzip tar 均已完整读取校验。

数据库备份已实际恢复到不开放宿主端口的隔离 PostgreSQL 17，再用本次后端候选镜像执行迁移和 Django 检查：恢复前 38 张业务/系统表、48 条迁移记录，执行 `0034_presales_platform` 后检查通过且无模型迁移差异。临时数据库容器和专用网络已移除。

生产仅待执行 `0034_presales_platform`，已成功执行。当前 public schema 为 42 张表、49 条迁移记录；新增核算资料、产值确认、任务回复及个人草稿四张表在发布核验时均为 0 行，没有自动回填历史资料或确认。后端 `migrate --check`、`check` 及 readiness 均通过。

## 线上核验及边界

- OA 与 service 域名经现有网关共 32 项读取检查通过；外网 HTTPS 对新页面、readiness 和匿名核算报表另 3 项检查通过，共 35 项。
- 新入口、原入口、前后端存活与就绪正常；匿名访问会话、核算、草稿、回复、月报及手机业务接口均为 401。
- 34 个当前公开静态文件和 17 个保留旧资源的 HTTP 内容哈希与镜像一致；路由解析确认新增核算读写、回复、草稿、月报处理函数已上线。
- Schema 核验使用只读数据库连接；没有生产业务写入。应用角色、CRM 范围、代理、指定审核人、草稿隔离及并发/幂等仍采用开发阶段已通过的隔离测试结果。
- 本次没有可用的真实钉钉客户端登录会话，未实测客户端登录后的点击、业务提交或消息送达。浏览器操作与截图使用此前隔离模拟接口验证，不将其写成生产操作结果。

安全核验记录见 [HTTP 检查](verification/presales-platform-2026-11-09/production-http-verification.json)、[Schema 与路由](verification/presales-platform-2026-11-09/production-schema-verification.json)、[隔离恢复](verification/presales-platform-2026-11-09/restore-test.json)、[迁移演练](verification/presales-platform-2026-11-09/candidate-migration.log) 及 [发布记录](verification/presales-platform-2026-11-09/deployment.json)。开发测试与截图见 [原交付记录](presales-platform-2026-11-09.md)。

## 回退资料

私有运行记录位于 `/usr/local/mj_program_platform/.runtime/after-sales-2-platform-release-20261109-020524`，包含发布前容器状态、镜像回退标签、冻结构建上下文、源码哈希、部署 Compose 与回退 Compose。运行配置包含私有环境参数，禁止作为源码包发送。

回退应用时使用该目录的 `rollback.compose.private.json`，只恢复本应用前后端镜像与容器。`0034` 为新增表，镜像回退不会自动倒退数据库；若另需恢复数据库，须单独核对业务写入与恢复点，不能直接覆盖上线后的数据。本次未执行回退或数据库恢复到生产。
