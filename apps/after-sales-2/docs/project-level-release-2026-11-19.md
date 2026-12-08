# 项目等级正式发布（2026-11-19）

已获用户正式发布授权，于 **2026-11-19 15:41:09（上海时间）** 完成迈杰服务项目等级前后端上线。

正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>。

## 现在如何使用

项目管理打开项目，进入“项目信息 → 基本信息 → 编辑资料 → 更多资料”，分别选择“重要等级”“金额等级”，点击“保存资料”。两项可单独填写、清除，完整时生成九种组合；部分填写显示另一项待完善。原业务编辑器、列表、详情、筛选及桌面 CSV 使用相同规则。

重要等级为常规、特殊、重要，金额等级为小、中、大。金额小为不足50万元，中为50万元至不足150万元，大为150万元及以上，仅作为人工选择说明，不按 CRM 金额自动分档、校验或覆盖。

## 实际发布范围

以2026-11-19 14:24:47的正式版本为基线，仅合入已审定项目等级15个运行文件：后端6个、前端9个。共享包和其他应用不包含在本轮候选中。后端以当前正式镜像叠加6个模块，镜像内文件比对确认其余文件完全不变，陈子耀（`0557471237729016`）个人自审策略及任务接口原样保留。

复用 `PATCH /api/after-sales-2/projects/{id}`、`presalesProjectInfo` 和 `expectedDraftVersion`。新增 JSON 分项 `projectImportanceLevel`、`projectAmountLevel`，两项齐全时派生兼容 `projectLevel`。历史六组合读取时解析，旧客户端普通保存不丢失部分等级，非法值与冲突字段拒绝保存，保留项目维护权限、CRM 范围、审计和409输入保护。

没有新增接口、表或迁移，没有回填历史等级、改写审核快照或CRM数据。启动日志明确“No migrations to apply”。

## 验证与上线结果

- 显式指定 `server.env.docker` 的统一隔离构建和配置预检通过，实际 JS 含生产公开登录配置、等级分项及服务端个人例外能力。合并后的候选经过重新验证，未使用会覆盖个人例外的旧预览包直接发布。
- 实际候选后端在无生产卷、无生产凭据的内部网络 PostgreSQL17.4中168项测试全部通过，包含等级、资料、查询、CSV、CRM同步、个人自审、任务权限及3项真实行锁并发测试；模型迁移检查无变化。临时数据库容器及网络已清理。
- 实际构建产物模拟浏览器项目管理28项通过，包含等级保存、部分填写、清空、旧后端、失败重试、409、未保存保护、筛选恢复、固定列、任务及390px原手机入口。开发服务器下两轮回归出现网络变化错误及固定列断言失败，原日志均保留；改用实际候选静态产物运行同一套业务断言并阻断外部请求后，完整28项通过。未改产品代码或放宽断言。
- 实际构建产物等级保存／部分等级／旧后端兼容专项通过，个人自审构建产物5项通过；所有业务接口模拟，不写生产测试数据或发送真实催办。
- 无网络候选 Nginx验证254个新旧静态文件，哈希和读取权限全部通过；保留旧哈希资源，兼容已打开页面。
- 公网17项入口、健康及匿名权限边界检查通过；253个公网静态文件与候选 SHA-256一致。
- 生产后端使用只读数据库连接验证真实项目详情序列化、新分项能力声明及九种等级规则，未保存真实项目；个人例外名单仍仅含指定 userId。前后端、数据库和渲染服务健康。
- 切换和上线检查耗时 **44.94秒**；其他99个运行容器的ID、镜像和启动时间不变，平台运行配置未改写。

前端镜像：`sha256:ef6f9a02473b0a59e93d669629549f89c4905533e470284cc2861112fe674fe3`。后端镜像：`sha256:941430d9e51c7ff014ef4b29603cc4aaf1ff0a16181bd6d7e4e3c6746e80453f`。正式标签分别为`mj_program/after-sales-2-frontend:server`和`mj_program/after-sales-2-backend:server`。

本轮没有代操作真实用户钉钉会话。真实写入、审核及冲突交互证据来自隔离后端或模拟浏览器；生产验证为部署版本、静态资源、只读详情序列化、能力、匿名授权边界和健康检查。

## 备份与回退

新盘备份：`backups/apps/after-sales-2/release-project-level-20261119-072703/`。写入前、切换前和归档前核实底层`/dev/sda` XFS及UUID `b6a8a116-d267-4755-b300-758729d7750b`。

批次包含在线数据库dump、12个上传文件、旧前后端镜像、生产后端源码、旧静态文件、冻结候选源码、私有运行配置、文件清单及SHA-256。数据库和镜像归档可读性检查通过。在线备份期间业务继续运行，备份不是停写后的原子快照。

回退使用本批次`rollback.compose.private.json`，仅恢复本应用前后端及原正式镜像标签，不直接回灌数据库。已写入的等级分项必须保留，回退旧界面会失去分项编辑和部分等级展示；发生故障先保存新业务数据，再评估处理。成功批次已写`opened`，禁止重跑`publish.py`。

## 证据

[发布结果](verification/release-project-level-2026-11-19/deployment.json)、[生产能力](verification/release-project-level-2026-11-19/production-capabilities.json)、[上线健康](verification/release-project-level-2026-11-19/post-release-check.json)、[公网检查](verification/release-project-level-2026-11-19/production-http.json)、[备份检查](verification/release-project-level-2026-11-19/backup-validation.json)、[源代码范围](verification/release-project-level-2026-11-19/source-selection.json)、[PostgreSQL测试](verification/release-project-level-2026-11-19/candidate-backend-postgres.log)、[浏览器回归](verification/release-project-level-2026-11-19/candidate-project-management-dist-browser.log)。

模拟截图：[1440px编辑](verification/release-project-level-2026-11-19/screenshots/edit-1440.png)、[1024px编辑](verification/release-project-level-2026-11-19/screenshots/edit-1024.png)、[1920px编辑](verification/release-project-level-2026-11-19/screenshots/edit-1920.png)、[部分等级](verification/release-project-level-2026-11-19/screenshots/partial-1024.png)。
