# 订单问题修复与方案窗口正式发布（2026-11-27）

发布时间：2026-11-27 12:27:23（北京时间）。用户明确要求“部署”后，已完成订单前后端、订单维护服务、门户前端和商城前端配套切换。

本轮发布防止迟到详情覆盖当前订单、详情未读完整时误编辑，以及切换身份后的旧草稿/回调串用；拆单保存与锁定拒绝非法数量。“打开方案系统”在门户内复用商城窗口，等待真实路由回执，保留订单草稿和滚动位置，并处理权限拒绝、未保存保护、取消、超时和并发请求。另修正商城 `/maijie-mall/` 静态前缀剥离，避免公开图片路径返回 SPA HTML。

业务流程维持“订单申请 → 订单确认 → 核验 → 既有后续分支”。本轮未执行数据迁移或权限重分配。

## 发布与验证

- 三个前端以各自线上源码快照为基线，仅叠加已审定变更，保留原已发布共享 UI。均使用 `python3 scripts/frontend-release.py build --app <app> --env-file server.env.docker --source-root <isolated-root>`；生产配置检查及 24 应用完整 Secret/manifest 检查通过。
- 后端候选镜像隔离运行 520 项测试，518 通过、2 项 PostgreSQL 行锁用例在 SQLite 下跳过。生产 PostgreSQL 只读迁移预检与上线后迁移计划均无待执行项。
- 候选与公网分别运行订单 8 组浏览器，均通过，分别使用 46 个隔离上下文，覆盖详情请求竞争、身份隔离、人员目录、核验、阶段、必填/合同/金额、工作区保存、真实门户与订单的 4 个方案联动场景。联动中的商城页面为最小夹具，使用实际路由桥接。
- 候选与公网门户均完成本轮全部导航专项：公网 Node 报告 50 项，其中通过 47、失败 0、未命中的父套件跳过 3。包含路由等待、权限拒绝、旧窗口来源、订单请求取消及 CRM 兼容。此前完整导航/审批结果见[开发审计](order-bug-audit-2026-11-27.md)，本次没有将定向验收写成全平台全量验收。
- 候选与公网真实商城 dist 各 3 组通过，覆盖首页/方案权限拒绝、恢复首页、异步权限校验中取消后的迟到拒绝保护。业务 API 全部 Mock；浏览器未声明请求、真实业务写入均为零。
- 公网静态文件逐一与正式产物比对：maijie-mall 114 个、portal 191 个、production-order-new 3 个，全部一致；旧入口 JavaScript 继续可读取。三个 Nginx 配置有效，目标容器健康，受保护接口匿名访问返回 401。
- 后端完整源码 169 个 Python 文件与隔离源码一致，Secret 初始化 `sitecustomize.py` 保留原指纹。Auth、CRM、商城后端、网关等所核对关联容器及其镜像未变；运行环境、Secret/附件卷、网络/IP、启动及健康检查配置保持。
- 只读核对 67 张表；迁移记录增量 0；历史附件完整。业务表变化数量 0。本轮基线与验收结束时数据摘要一致。

## 镜像

订单维护服务与订单后端使用同一候选后端镜像。

| 服务 | 镜像 ID |
| --- | --- |
| production_order_new_backend | `sha256:d29ec65979094ce45972382d0c65977dd0b353f21f3755e201b037c129d959e4` |
| production_order_new_frontend | `sha256:bfd1f4fcf3c2de37085fa901ec0ad7983b49eed7e206fbb6c66b2c407e8d8fcc` |
| maijie_mall_frontend | `sha256:72becc0a3419ef3806f0d811cfb7a90e36708f433579a8fba5dc83ec43e88114` |
| portal_frontend | `sha256:0112bf96dde1715d90801ee7cb0d87af35c464bfb8a76caabaaaa352f5980fc0` |

## 备份与恢复

备份目录：`backups/apps/production-order-new/order-bugfix-release-20261127-040008`，存储于 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。含旧四个镜像 `images-before.tar`、源码、完整订单数据库及切换前补备份、附件、静态资源、受限原运行配置、候选/回滚 Compose、SHA-256 清单。商城工作树恢复点另见 `backups/apps/maijie-mall/MJ-20261127-002-release/`。

切换顺序为商城前端 → 门户前端 → 订单后端/维护/前端；失败恢复使用同目录 `rollback.private.json` 并按逆序恢复这五个服务。恢复前取得 `.runtime/platform-app-mutation.lock`，核对最新业务和运行状态；仅恢复本轮服务，保留其他工作。首次发布在公网逐文件比对时发现既有静态图片路径异常，已自动逆序回滚并确认原镜像健康、67 张表及附件摘要一致；修正商城 Nginx 后在真实候选容器核对全部 114 个静态文件，并完成导航复测，再次发布成功。代码回退不会恢复数据库；数据库或附件恢复必须单独评估新业务写入，禁止直接覆盖。

发布证据：`.codex-artifacts/order-bugfix-release-20261127-040008/`，含 `published.json`、`verification.json`、候选/公网浏览器及网络守卫、商城 `result.json`、`backend-readonly-verification.json`、源码清单与构建日志。证据及最终文档已归档新盘。首次候选准备的 package.json 测试脚本差异、商城验收漏声明只读 Mock、门户网络守卫使用不同测试依赖路径，以及运行配置自定义标签的保留预检，均在切换前完成修正；失败记录保留，没有因此切换服务或放宽产品规则。

正式入口：<https://oa.hzmaijie.com:4433/?app=production-order-new>。
