# 默认主干与资料夹统一管理：预览与验证

日期：2026-11-26。交付源码、迁移、统一前端预览和隔离验证，未部署生产、未执行生产迁移，未重新生成离线演示 HTML。

## 预览

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=dev-management)，登录后进入“权限分配 → 版本主干读写权限 → 管理主干”。沿用预览白名单、平台登录和真实业务权限。未登录访问预览返回 401，未放开权限或使用模拟身份绕过登录。

统一预览连接生产 API；新管理 API 尚未随本次部署。页面遇到 404 时明确说明“统一默认项管理服务尚未发布”，不显示可保存的新建入口；原读写权限页继续工作。完整新功能在隔离后端验证。

## 实现范围

- 动态默认主干／资料夹及独立读写名单，按生产／开发资料区混排，跨产品同步、新产品补齐、全局停用后只读。
- 保留四类稳定主干标识和旧权限 API；自定义产品和独立项保留原权限。配置管理权不等于内容权限。
- 显式纳管独立主干、资料夹及旧“原开发资料”，保留原 ID、目录、版本和文件。只替换完全为空的自动实例，非空实例拒绝。
- 完整关联内容授权，包括附件共享、直接访问、文件管理、ZIP 和已有审计读取；写入等待锁后重查撤权。
- 草稿、提交、确认弹窗、键盘页签、失败保留输入、修订冲突及身份旧响应保护。
- 刷新资料夹时等待资料区元数据后再查询，避免元数据较慢时误清理自定义产品的有效资料夹选择；浏览器用延迟响应验证恢复。

接口和迁移详见[默认项 API](../material-definitions-api.md)。迁移为 `0086_material_definitions`，正式发布另按平台备份、显式环境构建及上线验证流程执行。

## 验证记录

后端使用独立 PostgreSQL 17.4 容器和测试数据库，仅组织、产品档案上游读取用测试快照；业务接口、事务、迁移、权限、附件存储和审计均执行真实实现。测试容器不挂载生产数据库、附件或配置。

| 检查 | 结果与覆盖 |
| --- | --- |
| PostgreSQL 后端回归 | 211 项通过，涵盖默认项、资料夹、开发资料、原权限、资料区、初始化、文件管理、核验、删除、跨服务读取和附件传输。 |
| 新功能浏览器 + PostgreSQL | 6 项通过（含父测试），1440×960／1024×768；新增、改名、跨区同步、混排、纳管、名单保存、无角色写入者上传／预览／下载、刷新、停用、只读、键盘、真实 409 保留草稿及新 API 未发布说明。 |
| 既有浏览器回归 | 28 项通过（含父测试）：资料区、资料夹、文件管理及原主干权限；含自定义产品、窄窗口、上传、目录、右键、撤权及离开保护。 |
| 前端相关单元测试 | 7 项通过。 |
| 前端构建 | 通过，产物只写入 `.codex-artifacts/material-definitions-build`，未替换线上文件。 |
| Django 检查／迁移漂移／差异检查 | 通过。 |

预期的 409、404 用于验证冲突与旧后端状态，不是未处理错误。附件验收检查页面实际显示的预览文字及下载文件的完整内容。

主要截图和最终日志收录于 `docs/evidence/material-definitions-20261126/`：

- `management-1440.png`：统一管理、类型、资料区、状态、产品数量及混合顺序。
- `workspace-1024.png`：获独立授权的写入者操作资料夹。
- `unsupported-1024.png`：旧后端明确限制新增管理操作。
- `backend-postgres.log`、`browser-postgres.log`、`browser-regression.log`、`frontend-unit.log`、`build.log`、`migration-check.log`、`django-check.log`、`diff-check.log`。

## 复现

使用全新、隔离的 PostgreSQL 测试容器，将测试连接通过环境变量传给后端测试命令。不能加载 `server.env.docker` 到测试库，也不能指向生产数据库。

```bash
.local/venvs/dev-management-materials/bin/python apps/dev-management/backend/manage.py test \
  dev_management_api.tests.test_material_definitions \
  dev_management_api.tests.test_material_collections \
  dev_management_api.tests.test_development_materials \
  dev_management_api.tests.test_version_main_permissions \
  dev_management_api.tests.test_material_areas \
  dev_management_api.tests.test_default_version_branches \
  dev_management_api.tests.test_material_file_manager \
  dev_management_api.tests.test_version_verification \
  dev_management_api.tests.test_version_main_delete \
  dev_management_api.tests.test_internal_main_versions \
  dev_management_api.tests.test_internal_product_versions \
  dev_management_api.tests.test_attachment_transfers --noinput

node --test apps/dev-management/frontend/tests/material-definitions.browser.test.mjs
node --test --test-concurrency=1 \
  apps/dev-management/frontend/tests/material-areas.browser.test.mjs \
  apps/dev-management/frontend/tests/material-collections.browser.test.mjs \
  apps/dev-management/frontend/tests/material-file-manager.browser.test.mjs \
  apps/dev-management/frontend/tests/version-main-permissions.browser.test.mjs
```

浏览器新增测试默认建立临时 SQLite API；设置独立的 `DB_ENGINE=postgres` 等连接变量时可运行 PostgreSQL。浏览器数据库须全新，夹具会迁移并创建测试记录。服务仅监听回环地址，测试身份头及测试 Cookie 只由隔离夹具识别，不由正式应用加载。产品及组织快照在服务进程内固定，避免并发请求相互恢复替身；原生下载使用测试 Cookie 保持同一身份。

## 交付边界

本次没有新增确认需要延期的技术债务。正式发布及生产迁移待预览确认后执行；未进行生产写入验收。受管资料夹、新增默认项或跨区变更存在时，不支持盲目反向迁移丢弃配置，应按发布前完整备份回滚。
