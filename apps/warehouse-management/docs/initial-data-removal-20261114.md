# 移除初始数据设置及导入接口

2026-11-14，状态：已随仓储、采购联合发布正式上线；前端、后台及采购同步 worker 已统一切换。完整发布及数据核对见 [正式发布记录](settings-publication-20261114.md)。

通用设置保留物料档案、公司管理、仓库设置、库位设置、条码管理五项。旧 `tab=initialData` 统一归一到 `group=common&tab=materials`，保留 URL 的公司范围、其他参数和 hash。删除原页面、手工表单、导入工具栏、预览／确认动作、专用状态、文件解析、模板下载及专用样式；移除 SheetJS `@e965/xlsx`，同步 npm 锁文件。

## 接口及历史数据

应用 API 前缀为 `/api/warehouse-management/`。

| 请求 | 新版行为 |
| --- | --- |
| `GET inventory/initial-imports` | 保留公司过滤、分页与历史摘要 |
| `GET inventory/initial-imports/{id}` | 保留完整历史行及序列化 |
| `POST inventory/initial-imports` | 405；不再创建手工或 Excel 预览 |
| `POST inventory/initial-imports/{id}/confirm` | 路由删除，返回 404 |
| 期初记录其他写方法 | 405 |

普通用户和管理员均不能通过这些 HTTP 接口导入或确认。未登录的列表、详情及创建请求返回 401。既有未确认预览保留；不增加生产导入入口，不清理记录，不修改模型及迁移。历史库存余额、流水、来源关联和只读原单组件保留。内部 `application/initial_stock_import.py` 仅保留原有测试、开发验收调用。物料档案离线 XLS 导入脚本不变。

## 验证记录

运行目录：`.runtime/warehouse-remove-initial-data-20261114T072838Z/`。截图中的公司和库存为隔离测试数据；没有通过浏览器写入生产数据。

| 验证 | 结果及证据 |
| --- | --- |
| Node.js 22 前端单元测试 | 356 项通过；`frontend-tests.log` |
| Node.js 22 全新锁文件安装及生产构建 | 通过；`clean-install.log`、`clean-build.log` |
| Python 3.11 Django check | 通过；`backend-check.log` |
| `makemigrations --check --dry-run` | No changes detected；`backend-migrations.log` |
| 独立 PostgreSQL 17.4 后台测试 | 58 项通过；`backend-tests.log`、`backend-validation.json` |
| 桌面浏览器回归 | 两组测试通过，均覆盖 1440×960、1024×768；`browser-final.log` |
| 统一预览及正式服务状态 | `preview-health.json`、`production-unchanged.json` |

后台测试覆盖期初写入关闭、管理员不可绕过、已导入历史／未确认预览可读、公司过滤和停用公司历史可查、匿名拒绝，并逐表比较拒绝请求前后的全部业务数据（含物料、余额、流水、编号及幂等记录）。保留并运行内部期初建数、公司隔离、库存流水完整性、物料离线导入、全局物料及采购绑定测试。测试数据库使用专用 Docker 网络和临时 PostgreSQL，不连接生产库；完成后已清理。

浏览器在隔离 API 响应下验证五项设置切换、键盘 Home／End、旧链接及刷新恢复、保留公司范围和 hash、物料分页／代码名称搜索／分类筛选／停用展示、物料编辑草稿取消及放弃、历史期初库存流水展示。保留的期初原单组件另行挂载验证只读详情。现有采购绑定回归验证保存即启用、有效仓库、409 草稿保护和保存后刷新失败恢复。旧开发环境的写入型 E2E 仅更新废弃用例和库存 fixture、检查语法，本轮未连接正式服务执行；库存 fixture 改为现有其他入库流程，不再借期初导入接口建数。

截图文件：

- `screenshots/settings-retired-initial-1440.png`、`screenshots/settings-retired-initial-1024.png`
- `screenshots/historical-stock-ledger-1440.png`、`screenshots/historical-stock-ledger-1024.png`
- `screenshots/historical-initial-source-1440.png`、`screenshots/historical-initial-source-1024.png`
- `screenshots/binding-enabled-1440.png`、`screenshots/binding-enabled-1024.png`

## 预览和正式切换

统一预览验收后，用户已授权正式发布；本次已切换正式前端、后台和采购同步 worker。完整备份、镜像、迁移及只读验收边界见 [正式发布记录](settings-publication-20261114.md)。初始数据移除自身无结构迁移；合并发布另包含采购快照缓存迁移，不应把整个发布误写为“无迁移”。

历史期初资料、配置和库存继续保留，未导入或清理正式业务数据，不增加手机业务入口。回滚先核对迁移后的结构兼容，再恢复对应配置和镜像；数据库恢复单独结合备份及后续写入处理，不自动覆盖正式库。
