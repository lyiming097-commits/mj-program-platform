# 物料管理

App ID：`material-management`。正式入口：<https://oa.hzmaijie.com:4433/material-management/>。

本轮将产品档案的 BOM 管理整体迁出为独立系统：复用原产品 BOM、物料档案、物料组合、BOM 权限与分组页面，使用本 App 独立 PostgreSQL 承接原数据。切换后旧 BOM 管理入口下线，不再维护两份 BOM。

产品主档仍由产品档案维护，通过带当前用户身份的只读产品目录 API 关联，保留原产品范围和字段权限。物料、BOM、节点、组合、权限与历史记录保留源编号和完整字段；不直接连接其他 App 数据库。平台登录、代理身份和操作审计继续生效。手机保留电脑端使用提示。

新增迁移表由 `0007_migrated_bom_module` 创建，已有简化版 UUID 表保留以便对账。迁移检测后续业务编辑，拒绝覆盖；导入在事务内完成并逐字段核验。新库核验完成前禁止业务修改，激活后旧 UUID 接口停止使用。

2026-12-01 已按用户授权正式部署并完成生产数据切换。物料管理独立数据库已接管 BOM，产品档案旧管理入口已下线，产品主档及相关 BOM 只读展示保留。发布范围、最终摘要和验证见 [正式发布记录](docs/bom-module-release-20261201.md)。

详细范围、演练数据、证据、切换与回退命令见 [BOM 模块迁移](docs/bom-module-migration-20261201.md)。

## 开发验证

```bash
npm --prefix apps/material-management/frontend run build
node --test apps/material-management/frontend/tests/bom-migration.browser.test.mjs
PYTHONPATH=packages/platform-backend .local/venvs/material-management/bin/python apps/material-management/backend/manage.py check
PYTHONPATH=packages/platform-backend .local/venvs/material-management/bin/python apps/material-management/backend/manage.py makemigrations --check --dry-run
PYTHONPATH=packages/platform-backend .local/venvs/material-management/bin/python apps/material-management/backend/manage.py test material_management_api
```

内存 SQLite 不能代替 PostgreSQL 迁移验收。浏览器自动化使用隔离接口，不写生产数据。原 `materials.browser.test.mjs` 针对已替代的简化版界面，仅作历史记录；当前页面的验收入口是 `bom-migration.browser.test.mjs`。

正式候选构建显式指定生产配置；隔离源码必须使用 `--source-root`：

```bash
python3 scripts/frontend-release.py build --app material-management --env-file server.env.docker --source-root <隔离源码根目录>
```

备份只写 `backups/` 对应的新盘，写入前验证挂载 UUID；不打包 Secret、快照、数据库、缓存或 node_modules。正式发布前核对 [App 约束](AGENTS.md) 和 [平台规范](../../skills/mj-platform-standards/SKILL.md)。
