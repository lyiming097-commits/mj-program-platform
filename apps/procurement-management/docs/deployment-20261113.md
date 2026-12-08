# 首次安装与门户接入（2026-11-13）

当前阶段：用户确认“发布”后，采购应用与门户入口已于 2026-11-13 08:20:54 UTC（北京时间 16:20:54）一起正式发布，版本为 `procurement-20261113-072937`。`portal.visible=true`，采购已从统一预览 `pendingApps` 移除，正式采购前端、后端及两个同步服务均健康。

## 入口和权限

- [采购应用预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)
- [门户预览](https://oa.hzmaijie.com:4433/__preview/start?app=portal)：在“订单管理”打开“采购订单管理”。同一应用复用标签页，支持 `/?app=procurement-management` 深链及刷新恢复，不在“其他应用”重复出现。
- [正式门户入口](https://oa.hzmaijie.com:4433/?app=procurement-management)，独立页面为 `/procurement-management/`，API 为 `/api/procurement-management/`。

预览使用既有登录和预览资格，不增加允许人员。系统白名单按源码规则获得业务身份；普通用户仍需采购岗位。代理权限取被代理人的身份，审计保留实际操作者。账套与岗位由业务管理员后续维护，本次没有创建或批量授权。

## 安装范围

源码包：`program_resource/procurement-management-source-20261113.zip`。

SHA-256：`df363aeabc280a8fee248e127545e6f61327cb686bf57db5c29751f9c8adb03d`。

安装到 `apps/procurement-management/`，使用独立 PostgreSQL、媒体卷及 Secret。没有执行快照导入、原型种子、开发场景或权限生成命令。首次正式物料同步创建 3,118 条物料，识别 4 条废弃墓碑，阻塞 0 条。采购订单、采购任务、账套、应用管理员规则和采购岗位规则均为 0。

采购后端、物料同步和仓储同步服务健康。仓储目前没有采购账套可同步，保持正常调度；已经验证有服务鉴权的库存只读查询。没有建立模拟账套或仓储绑定。

安装时发现两个线上依赖缺口，已完成必要接入：

1. 产品档案缺少 `GET /api/internal/product-catalog/materials/`。新增只读接口，复用 Auth 服务鉴权，仅允许 `procurement-management-backend`；提供物料基本字段、废弃墓碑、固定时间窗口、增量、ID 过滤和签名分页。以当时线上 `fallback-20261113-032400` 镜像为基线，仅加入接口、测试和路由，不执行产品档案迁移，不发布其前端及其他工作区修改。
2. 仓储后端允许 Host 未包含 `warehouse-management-backend`。仅补充该内网服务名，保留原线上镜像与业务配置，不执行迁移。

Auth、Gateway、Portal 后端沿用发布前线上镜像。Portal 前端从安装前源码重建，191 个基线构建文件与原线上完全一致，再仅加入采购名称、分类和占位项替换；正式已切换至验证过的候选镜像，保留旧静态资源。

## 验证和证据

证据及备份位于 `backups/apps/procurement-management/initial-install-20261113-072937/`。写入前核实底层为 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。

| 检查 | 结果与证据 |
| --- | --- |
| ZIP CRC、路径与源码内容 | 通过；`source.sha256` |
| 采购、门户前端构建；采购前端单元测试 | 通过；343 项单元测试 |
| Portal 浏览器导航、分类、去重、标签及深链 | 29 项通过；`portal-navigation-tests.log` |
| 产品物料接口及既有内部目录、价格接口 | 47 项通过；`product-material-api-tests.log` |
| 统一预览基础回归 | 3 项通过；`frontend-preview-tests.log` |
| PostgreSQL 全迁移链和模型检查 | 0001–0067 通过；生产 `check`、`makemigrations --check --dry-run` 通过 |
| PostgreSQL 授权、物料、仓储、预留及并发等回归 | 108 项覆盖：107 项首轮通过，剩余跨账套错误码预期修正后，两项并发测试重测通过；`postgres-deployment-checks.log`、`postgres-concurrency-recheck.log` |
| 白名单、无岗位及代理身份浏览器验证 | 对应用例通过；`procurement-deployment-browser-tests.log`；未登录跳转单独见 `procurement-anonymous-browser-tests.log` |
| 正式 API、预览登录保护及正式门户基线 | 通过；`live-preview-smoke.json`、`preview-login-required.png` |
| 空业务库、首次物料同步及服务鉴权 | 通过；`production-smoke.json`；缺失/错误产品接口凭据均返回 403 |
| 容器健康及共享镜像基线 | `service-health.json` |
| 正式 HTTPS 页面、资源、API 与登录保护 | 通过；`public-release-verification.json`；采购就绪接口 200，未登录业务及门户接口 401 |
| 正式浏览器入口、分类去重、标签复用和深链刷新 | 通过；`public-browser-verification.json`；实际匿名登录跳转，门户交互使用正式资源及浏览器内隔离 API/嵌入页，不创建生产会话、不更改权限 |
| 发布后业务数据、同步接口及服务镜像 | 通过；`production-smoke-after-release.json`、`release-service-verification.json`；物料 3,118 条，其余业务与权限规则仍为空；共享服务镜像保持发布前基线 |

没有宣称源码自带全量业务回归全部通过。初始 SQLite 全套 1,005 项中有 9 个开发场景生成器错误及 3 个失败：开发生成器落后于模型、实时库存和齐料约束，另有查询预算、结算理由和装配测试前置条件问题。已修正本次相关测试前置条件，没有削弱生产库存、齐料、结算或不可变历史约束。原全量浏览器业务套件为 4 项通过、5 项失败，包含旧页面选择器及测试数据假设。原始日志保留在 `sqlite-backend-tests.log`、`procurement-browser-tests.log`，完整业务流程验收仍需单独补齐。

## 正式发布与回退

根 `AGENTS.md` 要求：“前端修改先在统一前端预览中快速查看；用户确认完毕后再一次性正式部署。”已先完成统一预览，用户明确回复“发布”后执行正式切换。

已执行证据目录中的 `publish-release.py`：再次核实新盘、取得平台部署锁，备份配置、数据库和附件；确认门户线上镜像匹配已验证构建基线；开放 manifest、移除 pending，经平台生成器更新路由和注册表；一次性切换采购前端与门户候选镜像，复核服务健康、注册表及正式页面。发布标记为 `production-published.json`，正式前备份为 `formal-before-20261113-081842/`，包括运行镜像、受影响源码、Auth/Portal/采购数据库及采购媒体卷。

已备妥配置、源码和镜像基线，以及 Auth、Portal、产品档案数据库备份。后端安装、产品物料接口和仓储 Host 调整分别保留回退配置。正式发布失败时恢复原注册表、配置、入口和镜像，保留采购新建数据卷，不删除业务数据。
