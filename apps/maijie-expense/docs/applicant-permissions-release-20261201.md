# 申报人权限正式发布

2026-12-01 13:11:50（北京时间）按用户“发布”指令完成正式前后端发布与 `0029_applicant_role` 迁移。

## 生效行为

- 权限设置新增“申报人”，默认全体在职、启用员工获得权限；本次线上有效目录共 137 人，后续新增有效员工自动纳入。
- 支持关闭全员来源、按部门或人员授权，以及个别人员排除／恢复；草稿保存和提交同时由服务端校验。
- 原有 34 条授权规则、人员授权记录和角色配置内容在迁移前后哈希一致，原角色有效名单一致；配置版本由 10 提升为 11。
- 旧客户端保存权限时收到版本更新提示，避免覆盖全员授权。统一预览继续接入真实后端，可用新能力。

正式入口：`/maijie-expense/release-20261201-applicant/`。保存正在编辑的内容后，关闭重开财务报销或刷新页面加载。

## 发布范围

以 2026-12-01 费用承担人正式发布版本为基线，只叠加申报人权限改动。前端为 `App.vue`、`SettingsAdminRoles.vue`；后端为 `access.py`、`models.py`、`services.py`、`views.py` 中的相关入口及迁移 0029。工作区未发布的 OFD 打印等其他改动未纳入本次镜像。

- 前端镜像：`sha256:8278424e2503bc7e3c5e801224c06a48ff406a9a0f5b27c25df7fe3f645865b8`。
- 后端镜像：`sha256:bfa8cac1dabba4afc2409f9ef0fe9463f847d82839b0ac2c3e4a1726622b690b`。
- 前端通过 `scripts/frontend-release.py build --app maijie-expense --env-file server.env.docker --source-root <本次隔离源码>` 构建；发布前再次完成正式配置预检。
- 仅重建报销前后端，精确更新报销工作台路径，重启 Portal 以加载新注册表；其他应用容器及 Auth 注册表保持一致。

## 验证

- 实际候选后端镜像在隔离 PostgreSQL 中通过 97 项检查：授权、代理、申报、审批编辑锁定、配置、迁移及回退；`check`、`makemigrations --check --dry-run` 通过。
- 实际正式前端产物通过 5 组浏览器场景，覆盖 1440／1024／390、排除恢复、保存刷新、全员来源切换、409、旧后端和撤销申报权限。
- 保留旧 HTML 的真实浏览器 HTTP 缓存回归通过，新 Portal 路径正确切换新版；线上 192 个资源哈希、三个入口 HTML、缓存响应头及旧资源保留检查通过。
- 正式后端五个文件哈希与已测试候选一致，迁移检查无待执行项目。只读核对默认规则、137 人实际有效授权、普通员工 `canApplyExpense` 和角色配置能力版本为 1。
- 服务健康、匿名请求拒绝通过；预览前端包含新能力，携带预览标记的匿名 API 请求仍为 401，真实后端已提供版本 1。
- 原有无关打印文案和旧补贴用例的基线失败见 [开发验证记录](applicant-permissions-preview-20261201.md)，本次未声称全量套件通过。

## 备份和回滚

备份与完整验证证据：`backups/apps/maijie-expense/applicant-permissions-release-20261201/`，位于 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

包括发布前和切换前数据库自定义格式备份、附件压缩包、旧前后端镜像、已发布源码、运行配置、候选镜像及证据哈希。数据库备份目录清单和附件内容完整性已验证。生产 Secret 未复制到前端目录。

回滚入口：

```bash
python3 backups/apps/maijie-expense/applicant-permissions-release-20261201/release.py rollback
```

该入口核对没有后续镜像／注册表发布，停止报销后端，通过新镜像反向执行本次 0029 迁移，再恢复原镜像、工作台入口和注册表。不会整库覆盖期间新增的报销数据；后续出现新的迁移或发布时拒绝直接回滚。

关键证据：`result.json`、`live-verification.json`、`permission-before.json`、`preview-verification.json`、`tested-build.json`、`backend-result.json`、`cache.log`。
