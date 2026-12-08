# 旧版历史只读对比

状态：2026-11-17 独立历史环境已建立；经用户确认，**正式桌面门户入口已发布**，仍指向受限历史环境，未扩大查看资格或新增业务授权。见 [门户入口发布记录](portal-release-20261117.md)。

- 预览：<https://oa.hzmaijie.com:4433/__preview/after-sales-history/>
- 正式桌面门户及统一预览的“其他应用”分组显示“旧版售后对比（只读）”，点击使用门户独立标签页；关闭历史预览开关后，入口随预览模块清单一起移除。正式门户仅加载这一项受限入口，其他待发布应用不会带出；手机不新增入口。
- 当前新版：<https://oa.hzmaijie.com:4433/after-sales-2/>
- 预览接口：`/__preview/after-sales-history/api/`，代理至隔离后端的旧接口契约。
- 预览沿用已有系统管理员/单独预览资格；业务请求还需旧版角色、当前新版应用访问权限及当前 CRM 对象权限。不设置 `mj_frontend_preview` Cookie，不切换新版标签页。
- 普通查看人员正式开放前必须提供 Auth userId、业务角色和 CRM 范围。仅获得链接不能访问；不能借用管理员身份测试。

## 基线与隔离

使用 2026-11-09 正式合并冻结的数据库和附件；使用冻结记录中固定的正式镜像：

- 后端：`sha256:8d5bcb72cf65b756e4e715914176f9f8606819867a75b4cd4e7f488c7297a50a`
- 前端：`sha256:f3c84e8a36203aa071a2304354ce74ac6aef2d5e654662013d79d04576fbd7c9`

`prepare.py` 校验原归档的 SHA-256，提取对应源码作为追溯材料；实际后端由正式镜像加 settings/只读覆盖层启动，前端对正式编译产物进行路径和只读提示适配，不从包含未发布功能的当前源码重新构建业务页面。构建仍经统一生产配置入口，校验原产物中的钉钉企业 ID 与显式生产配置一致；不复制 Secret 到前端。

本次候选目录：`backups/apps/after-sales-history/candidate-20261117/`。数据库、附件、源码追溯材料及操作回退文件均位于数据盘。2026-12-01 起备份入口使用 disk1～4 的统一存储池，准备和启动前运行 `python3 scripts/check-backup-storage.py backups`；不再按单盘 XFS 校验备份入口。当前候选的 `database/` 已单独绑定 disk1 的原 XFS 目录并配置开机挂载，运行中的 PostgreSQL 不经过 mergerfs；新候选的运行数据库也应使用独立数据库卷或直接 XFS 挂载。布局和验收见 [服务器备份存储](../../../docs/operations/backup-storage.md)。

后端只接隔离应用网、隔离数据库网。独立出口代理连接现有 Auth/CRM/新版边缘网络，仅允许身份内省、组织只读查询、CRM 项目 GET 和新版 session GET。原业务同步、通知、渲染任务均不启动。前端仅在宿主机 `127.0.0.1:18179` 监听，由统一预览服务鉴权后转发。

2026-11-17 修复真实登录循环：冻结版本的 `after-sales-backend` 内部身份已退役，历史实例改用当前注册的 `after-sales-2-backend` 身份及其既有只读凭据挂载，仅用于现有出口白名单内的 Auth/组织校验；不挂载当前业务数据库凭据，不新增用户权限。启动器检查真实 Auth 接受服务凭据、拒绝故意无效的用户 token。前端将业务/服务 403 保留为应用错误，不再按登录失效清除会话并跳转。见 [故障修复记录](auth-fix-20261117.md)。

## 只读契约

- 数据库 `history_reader` 只具备连接、schema usage 和表 SELECT 权限；即使关闭默认只读事务仍无法 UPDATE。运行容器不挂载数据库所有者密码。
- 附件以只读方式挂载，不提供静态公开下载；仍经过旧版附件目标权限校验。
- 后端拒绝 POST/PUT/PATCH/DELETE 等业务写操作，返回 `403 HISTORICAL_READ_ONLY`。旧版公共演示/小程序也不能绕过管理端鉴权进入历史数据。
- CRM 列表仅查询当前可见 ID，缓存仅限单次请求；详情检查当前 CRM 对象权限。不会导入、刷新、推进历史项目或启动后台同步。
- 项目、节点、附件、任务、工单的写能力返回 false；前端额外禁用变更控件和权限维护，拦截剩余自动保存及跨应用业务写请求。
- 其他系统的当前金额、产品目录、商城等未冻结外部资料不接入历史展示，显示原组件缺失/不可用状态；不混充为历史数据。Auth 登录请求仍走原有流程。
- 业务访问审计输出至独立历史后端容器日志，不写历史业务表。

## 重建与验证

只能使用新的候选目录准备；已有候选不覆盖。启动器拒绝容器名称冲突、其他候选数据库或非空未完成恢复的数据库。

```bash
python3 apps/after-sales/history/prepare.py --directory backups/apps/after-sales-history/<新批次>
python3 scripts/frontend-release.py check --app after-sales-history --env-file server.env.docker --compose-file backups/apps/after-sales-history/<新批次>/compose.private.json
python3 scripts/frontend-release.py build --app after-sales-history --env-file server.env.docker --compose-file backups/apps/after-sales-history/<新批次>/compose.private.json --source-root backups/apps/after-sales-history/<新批次>/source --out-dir backups/apps/after-sales-history/<新批次>/dist
python3 apps/after-sales/history/start.py --directory backups/apps/after-sales-history/<新批次>
```

后端覆盖层位于候选的 `overlay/`。修改后重新复制覆盖层并仅重载历史后端；前端适配修改必须复制到候选源码，再经上述统一构建入口生成产物。

```bash
docker exec -i mj_after_sales_history_backend python - < apps/after-sales/history/tests/backend_probe.py
docker exec -i mj_after_sales_history_backend python - < apps/after-sales/history/tests/auth_connectivity.py
node --test apps/after-sales/history/tests/browser.test.mjs apps/after-sales/history/tests/preview-proxy.test.mjs scripts/frontend-preview.test.mjs
python3 -m unittest platform_runtime.tests.test_frontend_preview
```

`backend_probe.py` 使用冻结数据的只读连接、仅在测试进程中模拟身份/CRM；不会生成真实登录会话或向生产发送模拟身份。10 项用例覆盖未登录、无角色/代理隔离、当前权限撤销、CRM 拒绝、写接口、数据库 SELECT-only、历史列表详情统计、附件读取与链接转换。测试前后比较全部业务表的行数与内容摘要。

浏览器测试使用真实历史编译产物、模拟业务数据；验证列表、详情、只读控件、写请求阻断、新版新标签链接和无全站预览 Cookie。截图与测试日志在本次候选目录。真实人员钉钉登录和最终可见范围仍需人工验收。

## 开放与下线

当前预览由 `.runtime/after-sales-history-preview.json` 的 `enabled` 控制；配置不合法或缺失默认关闭。服务每次读取开关，无需为了关闭重启整个预览服务。开启不增加预览白名单。

正式 `/after-sales-history/` 与 `/api/after-sales-history/` **尚未发布**。用户确认页面并给出人员范围后，另行准备正式路径产物及 App manifest/网关接入，完成必要备份、配置预检、权限和登录验证再开放。旧版授权必须在独立副本通过受控管理步骤配置，保留原角色/排除规则；正式系统角色及 CRM 范围由原管理员流程处理。正式权限可能赋予新版业务操作能力，不能称为新版只读授权。

下线顺序：将 `enabled` 改为 false；确认预览页面/API 返回 404；仅停止本批次 Compose 服务。数据库和归档保留，不执行 `down --volumes`，不回灌新版数据。旧 `/after-sales/` 迁移引导及新版服务无需修改。

```bash
docker compose --env-file server.env.docker -f backups/apps/after-sales-history/candidate-20261117/compose.private.json stop
```

本次仅为预览服务新增独立代理分支，未调整其他应用路由。预览主脚本的变更前等效副本保存在候选 `preview-rollback/`，是从当前文件去除本次新增 import/分支得到；回退时先检查是否存在后续其他修改，不盲目覆盖。
