# 资料管理验证记录（2026-11-25）

正式发布状态：已于北京时间 2026-11-25 17:21:56 配套发布前后端并应用 `0082`。下文保留当时预览阶段的验证与发布边界，最新上线结果见 [全部待发布更改发布记录](2026-11-25-all-unpublished.md)。

## 实现范围

桌面侧栏／标题“资料管理”、兼容版本路径、生产／开发资料页签及 URL／键盘／历史状态；产品独立资料目录、目录创建／重命名／移动／排序／递归删除；共享附件上传队列、预览／下载／删除关联；服务端授权、持久修订、审计、软删除和事务提交后的孤立文件清理。手机入口与原版本管理保持兼容，不新增手机工作区。

新增迁移为 `0082_development_materials`，没有迁移历史版本、部署生产服务或操作生产业务数据。开发资料接口说明见 [开发资料 API](../development-materials-api.md)。

## 已执行验证

| 验证 | 结果与范围 |
| --- | --- |
| Django `check` | 通过，无系统检查问题 |
| `makemigrations --check --dry-run` | 通过，无模型与迁移漂移 |
| PostgreSQL 17.4 迁移及专项／回归 | 62 项通过，含开发资料、附件传输、四类默认主干和版本核验；新模型迁移在全新隔离数据库实际执行 |
| 最终后端资料专项 | 最后补充的存储不可改写／无效修订输入校验后，PostgreSQL 13 项再次通过，包含并发首次创建 |
| SQLite 资料专项 | 12 项通过，1 项 PostgreSQL 行锁测试按设计跳过 |
| 新增开发资料浏览器测试 | 6 个场景通过（测试输出共 7 项，包含父测试） |
| 原生产资料浏览器回归 | 默认主干 27 场景、版本加载 13 场景、独立主干权限 10 场景、版本核验 6 场景通过；涉及 1440、1024、768、767、390 像素视口 |
| 前端单测 | 823 项：816 通过，7 项既有失败；本次页签状态及标题相关测试通过 |
| 前端验证构建 | 通过，输出 `/tmp/dev-management-materials-final-build`，仅验证，不作为正式发布产物 |
| `git diff --check -- apps/dev-management` | 通过 |
| 全仓遮罩静态检查 | 本 App 21 处公共遮罩绑定未报错；全仓仍报告其他 App 的 3 处既有违规（迈杰费用 2 处、原型管理 1 处），未改动其他 App |

PostgreSQL 使用 `dev-materials-test` 独立 Compose 项目，测试配置为现有 `tests/fixtures/main-permissions-postgres.compose.yml`（端口 35463，tmpfs 数据目录）。测试完成后已关闭并移除该测试容器及网络。未使用生产数据库、附件或授权记录。

后端覆盖产品档案／自定义产品隔离、三级目录、同级重名及数据库约束、跨产品移动／循环禁止、排序、空产品持久修订、并发首写、删除确认、递归软删除、共享文件保留、事务／审计回滚、上传／预览／下载／解除关联、500 MiB 配置、真实文件要求和存储路径不可改写。覆盖未登录、只读、无权限、系统管理员、主干授权不能替代开发资料授权，以及共享生产文件的原主干权限。

新增浏览器场景覆盖默认页签、四类生产主干、键盘切换、地址前进后退及刷新、多层目录创建、重命名、移动、上移排序、拖拽、文件上传／预览／下载／删除、目录二次确认递归删除、产品隔离、自定义产品、只读、必填校验、修订冲突保留草稿、取消／放弃草稿、真实 App 外壳的后退保护、上传失败重试、上传中离开保护和取消队列文件。截图人工检查确认 1440×960、1024×768 无页面横向溢出。

## 证据与复现

仓库根目录 `.codex-artifacts/development-materials/`：

- `backend-final.log`：PostgreSQL 62 项回归结果。
- `backend-materials-final.log`：最终 PostgreSQL 13 项资料专项结果。
- `materials-browser-final.log`：最终资料浏览器验收结果。
- `browser-final.log`：版本加载和独立权限最终通过记录；其中资料父测试的一处 mock 目录 meta 缺失已在后续资料测试中补齐并全绿，见上一个日志。
- `frontend-unit.log`、`frontend-build.log`：全量单测及验证构建。
- `materials-1440.png`、`materials-1024.png`：目录与附件界面。
- `app-materials-1440.png`、`app-materials-1024.png`：真实应用外壳中的资料工作区。

后端执行入口为 `.local/venvs/dev-management-materials/bin/python apps/dev-management/backend/manage.py`。配置隔离 PostgreSQL 的 `DB_ENGINE/DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD` 后运行：

```bash
python apps/dev-management/backend/manage.py test \
  dev_management_api.tests.test_development_materials \
  dev_management_api.tests.test_attachment_transfers \
  dev_management_api.tests.test_default_version_branches \
  dev_management_api.tests.test_version_verification --noinput
```

浏览器使用当前仓库 `.codex-artifacts` 的 Playwright 与 App Vite 依赖，API 由隔离上下文 mock，不写生产：

```bash
node --test apps/dev-management/frontend/tests/development-materials.browser.test.mjs
```

既有七项前端失败详见 [技术债务记录](../../TECHNICAL_DEBT.md)，本次没有把权限、数据完整性或核心功能列为延期债务；没有新增临时业务实现。

## 统一预览与发布边界

标题布局调整：桌面产品标题下方不再显示路径、编码和版本数说明；生产／开发资料页签紧接标题右侧，新建主干保留在最右侧。长标题省略并通过悬停显示全名，手机原有标题说明及布局保留。调整后资料浏览器回归 6 场景（含父测试共 7 项）通过；额外使用真实 App 外壳检查长标题在 1440×960、1024×768 的标题／页签位置、键盘切换及无横向溢出，并检查 390×844 手机说明仍存在、无新增页签。截图为 `.codex-artifacts/development-materials/header-production-{1440,1024,390}.png`。前端验证构建通过，输出 `/tmp/dev-management-materials-header-build`，不是正式发布产物。无新增技术债务、临时业务实现或待补功能。

统一预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。本次检查未登录请求返回 401，保留登录、预览资格、业务权限和审计限制，没有绕过认证或扩大授权。

统一前端预览读取当前源码，但连接的是生产 API。新增后端和 `0082` 尚未正式发布，因此现阶段开发资料读写的完整验收使用上述隔离 API／浏览器测试，不能把它宣称为生产 API 联调完成；统一预览中的新目录接口需要配套发布后才能工作。用户可先核对界面／截图，再确认正式发布。

正式发布仍须遵循仓库统一入口：在新盘 `backups/` 核实挂载并完成数据库、附件、镜像、配置备份；使用 `server.env.docker` 和标准 App 发布流程、必要迁移、健康检查及上线验证。生产前端隔离构建须使用 `scripts/frontend-release.py build --app dev-management --env-file server.env.docker --source-root <隔离源码根目录>`。本次没有执行这些生产操作，也没有提交、覆盖或丢弃其他工作树修改。
