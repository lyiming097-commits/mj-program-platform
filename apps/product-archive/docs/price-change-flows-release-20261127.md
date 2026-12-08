# 产品档案价格流程正式发布（2026-11-27）

2026-11-27 11:58:48（北京时间）正式发布完成，版本 `price-change-flows-20261127-035108`。正式入口为 https://oa.hzmaijie.com:4433/product-archive/ ，进入“价格修改”使用新流程。发布状态以备份目录的 `evidence/publication-status.json`（`published: true`）为据。

## 本轮范围

桌面价格修改改为每行一条流程、每条可包含多个产品；发起及详情使用抽屉，无需标题和变更说明。选品使用居中大弹窗，沿用产品列表的产品域、二／三／四级分类列及筛选，支持跨分类、跨页选择；选入产品以左图右侧价格字段的卡片编辑。

流程设置采用左侧阶段标签、右侧人员配置的弹窗。可配置发起范围，一级、二级审批人各一位；二级审批人发起时直接进入二级，仍须明确通过才发布。两级审批、退回、撤回、冲突核对和整批原子发布生效。手机原入口保留。完整规则和历史预览验收见[流程说明](price-change-flows-preview-20261127.md)。

新流程配置初始为空，需管理员在页面“流程设置”中配置可发起人员及两级审批人。本轮未代为配置，旧价格流程配置、草稿、队列和历史版本不自动迁移或合并为新流程。

发布采用已上线版本的隔离源码基线，仅叠加本轮产品档案流程文件，以及共享抽屉可选的 `restoreFocusPreventScroll`；未整体发布工作区其他应用或共享组件改动。范围证据为 `evidence/source-scope.json`。正式前端通过以下入口构建，并完成同一配置预检：

```bash
python3 scripts/frontend-release.py build --app product-archive \
  --env-file server.env.docker --source-root <本轮冻结源码目录>
```

## 版本与迁移

| 项目 | 正式版本 |
| --- | --- |
| 后端镜像 | `mj_program/product-archive-backend:price-change-flows-20261127-035108` |
| 前端镜像 | `mj_program/product-archive-frontend:price-change-flows-20261127-035108` |
| 数据库迁移 | `0090_price_change_flows`，已执行，三张新表存在 |
| 上一后端 | `mj_program/product-archive-backend:material-files-20261124-175148` |
| 上一前端 | `mj_program/product-archive-frontend:test-files-nested-20261124-180634` |

迁移仅新增 `product_archive_price_change_settings`、`product_archive_price_change_flow`、`product_archive_price_change_approval`，不迁移旧数据。仅替换产品档案前后端容器；其他 138 个既有容器 ID 和镜像均未变化。应用 manifest 与运行时 Compose 的镜像引用已一致更新。

## 验证结果

- 正式编译产物浏览器测试 17/17 通过，零失败、零跳过；使用隔离接口夹具，无源码注入、预览模块请求或生产业务写入。源码预览阶段另有 18 项浏览器记录，包含预览隔离用例，保留于流程说明。
- 隔离 PostgreSQL 17.4 流程 API 测试 21/21 通过；并发测试 5/5 通过，覆盖重复终审、重叠批次锁顺序、真实行锁与旧价格冲突、批次原子可见性、撤回与终审竞争。
- 隔离 0089→0090 迁移保留产品、旧草稿、旧流程设置及旧发布记录，新表为空；模型与迁移一致。临时 PostgreSQL 容器已清理，测试未写生产数据库或发送通知。
- 生产迁移、Django 检查及 Nginx 配置检查通过；前端、后端及 PostgreSQL 均 `healthy`，重启次数均为 0。
- 线上 3 个 HTML 入口及 33 个静态资源与候选产物一致，入口保留 `no-store`；bootstrap、流程配置及流程列表匿名访问均返回 401。

对应证据：`compiled-smoke.json`、`backend-validation.json`、`production-migration.json`、`public-verification.json`、`final-health.json`，均位于下述备份目录的 `evidence/`。

## 备份与回滚

备份目录：`backups/apps/product-archive/price-change-flows-20261127-035108/`。实际位于新盘 `/data/disk1/backups/mj_program_platform/`；写入前验证底层为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

保留 `previous/database.dump`、切换前的 `previous/cutover-database.dump`、`previous/images.tar.zst`、`candidate-source.tar.gz`，以及原镜像引用、容器配置和每个服务独立的部署／回滚 Compose 文件。切换前数据库备份已验证可读取，SHA256 为 `5666fb2ff16b143dc9298ea421b158ae6f919f2d6787eeb83d3261804ac23ecc`；其他备份摘要见 `evidence/backup-verification.json`。本轮未变更附件。

如需回滚，按前端、后端顺序使用备份目录中的 `frontend-rollback.private.json`、`backend-rollback.private.json`，各自通过 `docker compose -p mj_program --project-directory /usr/local/mj_program_platform -f <文件> up -d --no-deps --no-build --wait <对应服务>` 恢复上一镜像，再仅恢复 manifest 和运行时 Compose 中这两项镜像引用，完成健康、入口、资源和登录保护检查。保留新增表及上线后的业务数据，不直接用旧数据库备份覆盖在线写入；私有 Compose 文件含运行配置，不公开其内容。

## 预览边界

后续按用户明确要求，新版“价格修改”已移除页面内存模拟分支。[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=product-archive)刷新后直接调用本次已发布的设置、流程及审批 API，与正式入口读取同一份真实业务数据；保存和审批沿用既有权限、事务及审计，无需退出预览。本次修正只涉及新版页面源码，不改旧手机流程、全局预览路由或其他页面，也未再次替换正式镜像。

历史状态：11:58:48 发布时，统一预览中的新版流程仍使用内存模拟，刷新重置，模拟配置和审批未写入生产；该行为现已停用。原模拟内容不自动迁移为真实配置或流程。上文测试及发布证据对应当次正式版本。

本次修正验证：显式使用 `server.env.docker` 的构建通过，产物为 `/tmp/product-price-real-api-build-20261127`；相关辅助函数单元测试 9/9 通过。只读请求实际统一预览 Vite（`127.0.0.1:22009`）的新版组件，确认不再含 `simulator`、`createPriceChangePreview` 或“预览设置已保存”，并包含真实 GET／POST／PATCH／PUT 调用；预览服务保持 `active`。浏览器定向回归 4/4 通过，零失败，耗时 42.48 秒，其余 14 项按名称未选择。覆盖 `MJ_FRONTEND_PREVIEW=1` 下配置 PUT／草稿 POST 失败保留输入、成功后刷新持久化，发起人→一级→二级经真实隔离 API 发布且终审前不改价格，无预览徽标或模拟成功提示，并通过 1024 桌面及 390 手机原入口回归。证据为 `.codex-artifacts/product-price-real-api-20261127/evidence/browser-result.json`，同目录保留 3 张截图；临时 Vite 和接口夹具已清理，未向生产提交测试业务写入。未替换正式镜像：正式入口此前已经调用真实接口，本次修正的是运行中的开发预览分支。

后续界面调整：新版价格流程移除列表和抽屉中的成功横幅及其临时提示状态，保存和审批完成后不再插入占位提示；错误提示和真实流程状态继续保留。本项显式使用 `server.env.docker` 的构建通过，产物为 `/tmp/product-price-no-success-banner-build-20261127`；实际统一预览 Vite（`127.0.0.1:22009`）源码响应已无 `pc-notice` 和成功提示文案，错误与业务状态仍保留。完整浏览器回归 18/18 通过，零失败、零跳过，耗时 114.77 秒；保存配置前后筛选栏与表头的位置、尺寸完全一致，成功后无 `pc-notice` 或成功文案，草稿保存、审批、真实 API 调用及失败保留输入均通过。证据为 `.codex-artifacts/product-price-no-success-notice-20261127/evidence/browser-result.json`；本项记录不改变上文正式发布证据。
