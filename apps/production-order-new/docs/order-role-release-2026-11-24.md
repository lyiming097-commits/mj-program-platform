# 岗位权限、双入口与共用表单正式发布

已于 2026-11-24 14:14（北京时间）按用户“部署”指令正式上线。入口：<https://oa.hzmaijie.com:4433/production-order-new/#/orders>。

## 当前行为

- 设置 → 权限分配增加“商务人员”和“销售人员”，各自独立配置部门、含下级部门、人员和排除人员；与既有逐人岗位配置兼容。
- 订单列表按岗位显示两个按钮：销售“订单申请”、商务“订单审核”，兼岗同时显示两个。已有管理者及管理员的业务能力继续按原规则生效，不自动给任何人分配权限。
- 申请、审核共用完整订单资料表单。申请全部非必填，支持保存空白、部分字段和未完成产品；审核保留现有必填。本人尚未审核的申请可修改，审核后申请只读并显示当前正式资料。
- 合同编号、合同种类、双方盖章附件仍放在后续“合同录入”。本次同时上线阶段徽标精简和“订单审核”名称。
- 代理按有效身份判断岗位与订单范围，真实操作者仍进入审计。权限保存成功后重新读取会话，刷新当前入口。

## 范围与验证

仅重建生产订单前端、后端和维护进程。以上一次生产隔离源码和实际运行镜像为基线，校验 131 个后端运行文件；候选纳入 13 个后端运行文件、5 个测试文件和 8 个前端文件，共 26 个。前端共享依赖和后端基础镜像沿用生产版本，保留其他工作树修改。数据库、CRM、Auth、Gateway 等核对范围内容器未重建；原环境、Secret 挂载、卷、网络、固定 IP 和健康检查保持一致。

- 源码后端全量 480 项：478 通过、2 跳过；候选镜像内权限、申请、订单保存相关 110 项全部通过。测试使用隔离 SQLite，不作为 PostgreSQL 并发测试。
- 正式前端使用 `scripts/frontend-release.py check/build --app production-order-new --env-file server.env.docker --source-root ...`，生产配置预检通过；24 个 App manifest 校验通过，包含 Secret 文件检查。保留既有大分包提示。
- 候选与正式公网资源各通过申请/岗位矩阵、权限设置、审核必填三组完整浏览器回归。每轮 26 个全新浏览器 context，无预览 cookie，所有业务 API 使用 Mock，未模拟 API 由网络守卫阻断；没有向生产写入测试订单或权限。候选查看 1440×900 双入口与 1024×768 表单/权限截图。
- 候选只读连接 PostgreSQL 确认仅有 `0055_business_permission_choices`；该迁移只改变字段 choices 元数据，不修改业务表或数据。模型迁移一致性通过，正式迁移已完成，无待执行迁移。
- 公网 3 份静态资源与构建逐字节一致，旧入口脚本保留；健康检查、Django check、Nginx 配置和未登录 API 401 验证通过。正式后端 166 个应用 Python 文件哈希与审定源码一致。
- 切换前后核对 67 张表的数量及内容摘要，仅迁移历史增加 0055；订单、权限与其他业务表内容未变。3 份历史附件路径和 SHA-256 完整保留。
- 正式镜像内部 GET 分支检查确认 `applicationFullDraft`、`businessRolePermissions` 都为 true；此检查模拟权限/目录辅助函数并禁止 SQL，明确不代替真实用户账号的授权验收。

管理员可进入设置 → 权限分配配置商务/销售；本次发布保留原有分配，不自动新增岗位。

## 备份与回滚

后端/维护镜像：`mj_program/production-order-new-backend:order-role-20261124`，镜像 ID `sha256:150937faa263eca070ae7ce5116570fd38f241d90f27c3c75fca33b913e4cab8`。

前端镜像：`mj_program/production-order-new-frontend:order-role-20261124`，镜像 ID `sha256:1b1d3a7627193d3ec0e67a21d228ab3ce0870ad0155843bba28a30481257654d`。验收后同步各自 `:server` 标签。

备份目录 `backups/apps/production-order-new/order-role-release-20261124/`，实际位于 `/data/disk1/backups/mj_program_platform`，已核对 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。包含切换前数据库 dump、附件、旧镜像、实际运行源码、前后隔离源码、私有运行配置、数据摘要和 SHA-256 清单。数据库 dump 经 `pg_restore --list` 检查，镜像/附件/源码归档和初始备份校验和通过。

切换持有平台应用互斥锁，失败自动使用 `rollback.private.json` 恢复本应用三个服务；本次验收通过，未回滚。手动回滚应持有相同锁，通过该私有文件执行仅本应用服务的 `docker compose -p mj_program -f <备份目录>/rollback.private.json up -d --no-build --no-deps --wait <服务名>`，核对健康后同步旧 `:server` 标签。0055 只有 choices 元数据，旧代码兼容；回退代码无需覆盖上线后的业务数据。不得公开包含环境信息的私有配置。

发布证据：`.codex-artifacts/order-role-release-20261124/`；发布前验证：`.codex-artifacts/order-role-permissions-20261124/`。未指定交付包基线，未编造 tag/commit 或打包无关工作。
