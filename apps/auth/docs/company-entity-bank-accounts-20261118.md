# 我司主体多银行账户

状态：2026-11-18 14:52（北京时间）按用户“后台管理单独部署”指令完成正式发布。只替换 Auth 前后端，迁移已生效。

桌面后台管理的我司主体列表新增公司序号，列顺序为序号、公司名称、税号、账户、开户行、行号、地址、电话。每个银行账户一行，同一公司的基础资料用 rowspan 合并；无银行资料的历史主体仍占一行。搜索继续按主体名称、税号、ID、全拼和首字母过滤，返回该主体全部银行行。

详情保留主体资料分组，新增银行账户子表单，可新增、编辑和移除行。账户、开户行必填，行号选填。第一行用于旧合同和订单默认取数。草稿包含银行增删改，沿用关闭/取消/外部导航/刷新保护；提交中禁止重复操作，失败或版本冲突保留草稿。

Auth 的 bank_accounts JSON 字段保存有序子表单，变更与主体 revision 和审计同事务。迁移 0032 回填历史银行资料，导入命令同步处理子表单。旧单值投影及受控资料权限保持兼容，旧客户端修改基础资料不会清空其他银行账户。详细契约见 `docs/PLATFORM_BASE_DATA_API.md`。

预览入口：`https://oa.hzmaijie.com:4433/__preview/start?app=auth`，进入后台管理 → 我司主体。预览继续使用生产 API 的登录、权限和审计；旧接口没有多银行能力标记时禁止新版表单保存，不能将试填视为持久化。本次已完成新盘备份、后端迁移、标准前端构建和上线检查，正式接口返回多银行能力，保存已启用。

验证：

- Auth 内存 SQLite：`test_platform_company_entities`、`test_import_platform_company_entities` 共 14 项通过；覆盖多账户保存/删除、首行兼容、迁移回填、导入、重复/空值校验、版本冲突、非管理员/代理/同源权限及审计。
- `makemigrations --check --dry-run`：无遗漏迁移。此项不代替正式 PostgreSQL 迁移验收。
- 浏览器 `company-entities.browser.test.mjs`：全 API mock，覆盖合并行、搜索、行新增/移除、重复校验、保存重载、冲突草稿、busy、银行字段单独修改的离开保护、旧接口禁止提交和 1440/1024 桌面布局。
- `settings-feedback.browser.test.mjs` 的 6 个场景通过，包含主体保存失败保留草稿、保存成功反馈及桌面/手机反馈隔离。
- 采用 `frontend-release.py build --app auth --env-file server.env.docker` 构建到 `.codex-artifacts/company-entity-banks/dist`，构建和 4 个登录场景验证通过，未发布产物。
- 截图：`.codex-artifacts/company-entity-banks/list-1440.png`、`list-1024.png`、`detail.png`、`edit-1024.png`。全部浏览器操作使用模拟 API，没有修改真实主体资料。
- 统一预览服务健康检查正常，Auth 入口保持登录校验；未使用真实用户会话进入或提交数据。页面交互和截图来自本地 Vite 的隔离模拟 API 验证，生产多账户保存待正式发布后验证。


## 正式发布记录

- 发布基线：前端沿用 11 月 17 日线上登录修复源码，只覆盖主体面板；后端沿用运行镜像，只覆盖主体模型、接口、导入命令和 0032 迁移。没有把工作树其他未发布修改打入镜像。
- 新盘备份：`backups/apps/auth/company-banks-20261118/`，已核对 `/dev/sda` XFS UUID。包含旧镜像、旧前后端源码、候选源码、原运行配置，以及发布前两份 Auth 数据库备份；备份通过 pg_restore 完整性检查。
- 隔离 PostgreSQL 从备份恢复后演练 0032，原主体资料摘要保持一致，历史银行资料全部回填，14 项主体和导入测试通过。数据库字段设置空数组默认值，额外验证旧模型插入可以工作，必要时可回滚应用镜像而不删除新银行资料。
- 使用 `frontend-release.py build --app auth --env-file server.env.docker --source-root <隔离源码目录>` 构建，并通过候选镜像登录门禁及候选主体页面浏览器回归。
- 正式迁移：6 个主体，6 行原银行资料，ID、税号、原银行资料及其他主体字段摘要保持一致。受控资料接口返回子表单和兼容首行字段；最小目录仍只有四个允许字段，匿名主体接口返回 401。
- Auth 前后端健康，公网 HTML 和入口 JS 与候选产物一致；旧静态资源保留。保留原环境、挂载、安全配置及网络地址，生产运行配置文件摘要未变。数据库、Auth worker、CRM、生产订单和门户等容器 ID 均未变化，网关仅 nginx 检查及 reload。
- 正式页面的主体浏览器回归通过；所有交互写请求均由隔离浏览器模拟 API 拦截，没有为验证增删真实主体或银行账户。
- 上线证据：`.codex-artifacts/auth-company-banks-release-20261118/production-verification.json`、`rehearsal.log`、`candidate-image-gate.log`、`production-company-browser.log`、`production-login-browser.log`。新入口 `/auth/assets/index-B2fl-OAj.js`，后端镜像 `2c6f78106981`，前端镜像 `07bdd081f041`；标准 `:server` 标签已同步。


## 表头布局调整（预览，待发布）

按最新截图将地址移到税号右侧，电话紧随地址，右侧银行三列调整为账户、行号、开户行；新增跨三列的“银行账户”分组表头，其他五列表头跨两行。每个账户一行及同一公司资料合并的规则保持一致。本次仅修改桌面列表布局。

验证：标准前端构建及 4 个登录场景通过；主体浏览器回归通过，使用模拟 API 覆盖搜索、账户编辑保存、合并行和横向拖动。已核对 1920/1440/1024 桌面截图，窄窗口在表格区域内横向滚动，页面无横向溢出。日志位于 `.codex-artifacts/company-header-preview/`，完整表头截图为 `.codex-artifacts/company-entity-banks/list-1920.png`。统一预览入口保留登录校验，本次未正式部署。
