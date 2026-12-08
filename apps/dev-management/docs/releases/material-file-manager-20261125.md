# 开发资料网盘式文件管理：预览与验证

## 交付状态

**已于北京时间 2026-11-25 22:46:09 正式发布，生产迁移 `0083` 已应用，上传入口随原业务权限启用。** 发布、备份及公网验证见 [正式发布记录](material-file-manager-release-20261125.md)。以下保留实现阶段的预览及隔离验证记录。

实现阶段交付统一前端预览及配套后端、迁移和隔离验证，当时未正式发布、未对生产数据库执行迁移；实现与发布验收均未向生产资料写入测试数据。

- 预览：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>，按原登录及业务权限进入“资料管理 → 开发资料”。
- 预览连接生产 API；生产仍为既有 `0082` 后端。新接口不存在时，界面读取旧资料并提示后端更新，限制新写入及 ZIP 下载，不模拟保存成功。
- 未登录访问预览入口返回 401；统一预览的本地 Vite 服务正常响应。本次自动化完整操作均连接隔离后端，未使用真实账号改变权限或资料。

## 已实现

文件夹和文件在单列表中显示，支持产品根目录存文件、面包屑、返回上级、当前目录及子目录搜索、路径定位、排序、刷新和 URL 状态。保留左侧产品选择，移除内部目录树、分栏样式及专用树组件。

支持单击选择、双击打开／预览、复选框、Ctrl／Shift 多选和批量操作。右键提供打开／预览、下载、重命名、复制、剪切、移动和删除；空白右键提供上传、新建、粘贴、刷新。复用产品树菜单样式，无行尾三点；支持 Shift+F10、菜单键、方向键、Home／End、Enter、Esc、焦点归还和边缘定位。条目拖到文件夹或面包屑可移动，禁止跨产品、自身和后代。

上传文件夹保留顶层名称、层级和空目录，同名目录合并；文件同名询问保留两份、跳过或替换，可应用到本批。复用 500 MiB 限制、类型校验、上传进度、取消、失败重试及逐项结果。重试使用持久幂等回执。替换在新文件完整存储、校验及事务成功后切换关联；复制复用附件内容，通过独立关联维护展示名。

服务端提供根目录及递归查询、独立文件重命名、原子批量复制／移动／删除、目录上传准备和流式 ZIP64，保留层级及空目录。沿用产品作用域、版本查看／管理权限、受限主干附件授权、工作区修订与锁、审计、引用保护及共享附件清理。草稿、保存中和上传中接入页面离开保护。

## 迁移说明

迁移为 `0083_development_material_file_manager`，依赖已发布 `0082_development_materials`。扩展资料文件关联的工作区、独立展示名、修改信息及根目录支持，新增名称唯一约束与幂等回执表。

已有文件按关联 ID 稳定迁移，同目录重名在扩展名前追加编号，保留关联 ID、附件 ID、原名、存储内容和校验和；修改信息从附件上传信息回填。新增审计记录保存旧关联到工作区、目录和新展示名的映射，查询条件为 `request_id=migration:0083_development_material_file_manager`。历史审计不改写。

已验证 PostgreSQL 从含重复名称的 `0082` 数据迁移到 `0083`，数据、关联及映射保持正确。正式发布前须按平台规范备份数据库、附件、源码、镜像与配置，配套构建后端并应用迁移。新结构包含根目录文件及多份关联，不提供无损逆向迁移；回滚使用发布前配套备份。

## 验证记录

证据目录为仓库根目录 `.codex-artifacts/`。

| 检查 | 结果与证据 |
| --- | --- |
| PostgreSQL 后端专项 | 98 项通过；涵盖产品隔离、根目录文件、权限、递归复制／移动／删除、三种重名处理、批量回滚、修订、审计失败回滚、共享附件、审计内容过滤、ZIP、迁移、并发幂等和既有主干权限回归。`materials-file-manager-postgres.log` |
| 文件管理浏览器 | 5 个流程全部通过（Node TAP 合计 6 项，含父测试）；使用真实 Django 视图、临时 SQLite 和临时附件目录，验证根目录上传、预览／下载、复制改名、整夹上传含空目录、合并重名、应用到本批、替换／跳过、重试、取消队列项、移动、多选、递归删除、草稿与只读保护。额外验证外部目录拖入指定文件夹、下载 ZIP 解压内容、身份切换清空剪贴板、菜单边缘定位／键盘／焦点归还。`materials-file-manager-browser.log` |
| 页面集成及产品树回归 | 16 项通过；生产资料默认／四类主干、页签键盘／刷新／历史、真实 App 返回保护、产品树维护及 1440×960、1024×768、390×844 终端检查。`materials-file-manager-regression.log` |
| 新增纯逻辑及共享上传队列 | 8 项通过。`materials-file-manager-unit.log` |
| 全量前端单元测试 | 831 项，824 通过、7 项既有失败；与 `DM-TEST-20261125-01` 一致，未新增失败。`materials-file-manager-full-unit.log` |
| 前端构建 | 通过，产物只写入 `materials-file-manager-dist/` 用于验证；不作为生产发布产物。`materials-file-manager-build.log` |
| 迁移／差异 | `makemigrations --check --dry-run` 无变更；`git diff --check` 通过 |
| 遮罩规则 | 开发管理未新增违规；全平台检查仍有报销／学校业务其他应用的 3 处已有违规，本次不改动。`materials-file-manager-backdrop.log` |

浏览器截图：

- `materials-file-manager/file-list-1440.png`：文件夹和文件单列表、面包屑。
- `materials-file-manager/uploads-1440.png`：上传结果及副本。
- `materials-file-manager/selection-1024.png`：1024 多选与批量工具栏。
- `materials-file-manager/context-menu-1440.png`：复用右键菜单、边缘定位与焦点。
- `materials-file-manager/folder-download.zip`：浏览器真实下载，解压校验层级、空目录和文件内容。
- `materials-file-manager/preview-backend-compatibility.png`：旧后端的明确限制提示。
- `development-materials/cloud-drive-shell-1440.png`、`cloud-drive-shell-1024.png`、`cloud-drive-shell-390.png`：资料页签、产品区与原手机页面。

可复跑入口：

```bash
# 前端交互测试自行启动并清理隔离 Django、Vite、浏览器及临时数据。
node --test apps/dev-management/frontend/tests/material-file-manager.browser.test.mjs
node --test apps/dev-management/frontend/tests/development-materials.browser.test.mjs apps/dev-management/frontend/tests/version-catalog-maintenance.browser.test.mjs
node --test apps/dev-management/frontend/src/components/product-development/material-file-manager.test.js apps/dev-management/frontend/src/components/product-development/attachment-upload-queue.test.js

# PostgreSQL 使用 tests/fixtures/main-permissions-postgres.compose.yml 的隔离实例。
# 设置该实例的 DB_* 后执行，禁止使用生产数据库。
.local/venvs/dev-management-materials/bin/python apps/dev-management/backend/manage.py test dev_management_api.tests.test_material_file_manager dev_management_api.tests.test_development_materials dev_management_api.tests.test_attachment_transfers dev_management_api.tests.test_custom_product_trees dev_management_api.tests.test_version_main_permissions --noinput
```

## 未完成、限制及后续优先级

- **正式发布已完成：** 前后端、目录后台服务及生产迁移 `0083` 已配套上线，详见正式发布记录。
- **浏览器边界：** Chrome／Edge 的目录读取器可保留空目录；降级文件夹选择无法读取空目录时明确提示。文件选择器与系统拖入通过浏览器提供的句柄／目录条目验证，自动化采用可重复的目录句柄，未操作人工系统文件选择窗口。
- **传输边界：** 上传没有刷新后断点续传；进入服务端处理阶段禁止取消及离开。ZIP 已验证内容和空目录；没有实际传输超过 4 GiB 的文件，ZIP64 由标准库流式机制支持。
- **P2：既有前端测试债务。** 7 项旧测试失败仍由 `DM-TEST-20261125-01` 跟踪，不影响本次专项通过的结论，也不将全量测试表述为全绿。
- **本次新增技术债务：无。** 旧 API 兼容读取是前后端分阶段预览的明确限制；旧目录 CRUD／附件关联保留正式兼容契约，废弃的桌面树组件和调用已移除。没有新增回收站、分享或历史版本。
