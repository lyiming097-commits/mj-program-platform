# 原型版本管理后端结构

后端参考开发管理的业务模块分组，保留本 App 的单一 Django App、独立权限和数据存储。业务实现仅位于本 App，不导入开发管理内部源码或访问其数据库。

## 模块职责

`backend/prototype_management_api/` 的目录组成：

```text
access/                  权限模型、判定、配置及组织/配置版本校验
platform_api/            健康、会话、需求元数据和人员目录接口
prototypes/              原型、迭代版本、数据库附件及活动记录
software_requirements/   原型需求（历史 API 名 software-defects）
catalogs/                软件目录树、节点、排序、复制、封面和评论
attachments/             软件需求媒体附件、存储、预览、下载和限速
audit/                   软件需求/目录审计写入、归一化和展示
shared/                  认证、中间件、异常、HTTP、分页、身份及 Auth 客户端
tests/                   领域回归、共享测试辅助及重组前契约基线
migrations/              原有统一迁移历史
models.py                汇总领域模型供 Django 自动发现
urls.py                  聚合业务路由，保留原接口前缀
```

业务模块内的 `views.py` 处理 HTTP、授权和响应；`serializers.py` 负责输入校验和响应序列化；`services.py` 及按职责命名的服务负责业务写入、事务、行锁和审计。纯读取、路径与引用查询放在 `queries.py`；业务审计快照放在各领域的 `snapshots.py`。沿用已有 Django 函数视图和 DRF ViewSet，不统一改写接口框架。

## 主要业务分层

- 原型：原型写入在 `services.py`，版本写入在 `version_services.py`。`attachments.py` 负责文件格式、内容、大小和最终附件集合限制，以及 PostgreSQL 二进制读写。服务先完成现有输入校验，再在事务中锁定原型，核对修订号、对象归属及删除状态；记录、附件、修订号和活动记录同批成功或回滚。列表读取避免加载附件二进制内容。
- 权限：`permission_service.py` 保留查看/编辑/管理、部门继承、排除和代理规则；`capabilities.py` 提供需求及附件访问范围适配；`permissions.py` 提供 DRF 与管理员入口保护。配置读取和保存由 `services.py` 锁定配置修订号；视图保留 Auth 目录读取及组织版本校验顺序。
- 目录：目录树、节点、排序、复制、封面分别由 `tree_services.py`、`node_services.py`、`ordering_services.py`、`copy_services.py`、`cover_services.py` 承担；评论继续使用独立服务。形状与名称校验在 `validators.py`，需求归属的锁定和校验在 `scopes.py`。复制保持新目录/节点编号、层级、封面、评论及受理记录的既有规则，异常清理已生成媒体文件。
- 审计：`audit/services.py` 只依赖审计模型、归一化、展示和通用身份，不读取目录写入服务。需求、目录及附件先生成各自快照，再传入审计写入；原型仍使用 `PrototypeActivity`，两套记录不合并。

## 依赖方向

视图可以依赖权限、序列化、查询和服务。服务可以依赖本领域模型、校验、查询、快照、审计及必要的其他领域服务；软件需求服务依赖目录归属校验和媒体附件服务。

序列化和快照读取目录路径时只依赖目录查询层；目录查询和校验不得导入目录写入服务。审计写入不得反向依赖软件需求、目录或附件服务。`shared` 不依赖业务领域，业务模块直接导入自己的模型，不经根模型汇总形成间接依赖。

不为了隐藏循环依赖而增加函数内导入。保留已有为可选依赖、惰性 ORM 查询等需要的局部导入；静态依赖检查也应包含函数内导入。

## 兼容边界

- 只注册 `prototype_management_api` 一个 Django App；移动模型时保留名称、标签、表名、字段、约束和默认值，不注册领域子 App。
- API 地址、路由名称、尾斜杠兼容、方法、字段、错误码、状态码和文件响应头保持原样。原型附件下载仍位于顶层 `attachments/{id}/download`；软件媒体附件、目录、评论和需求接口仍位于 `software-requirements/` 前缀。
- 原型附件继续保存在 PostgreSQL，软件需求附件和封面继续使用现有媒体存储；不合并两种附件模型或限额。
- `software_requirements/requirements/development_periods.py` 是唯一保留的旧迁移兼容入口。其 `current_development_year` 定义被迁移 `0003` 和软件需求模型默认值引用，禁止删除、改名或改为新路径的重导出。其他日期工具在 `software_requirements/development_periods.py`。
- `migrations/` 的现有文件保持原样。本次没有数据库结构变更或新增迁移；`makemigrations --check --dry-run` 必须报告无变化。

## 验证与运行

从仓库根运行本 App 虚拟环境的 `manage.py check`、`makemigrations --check --dry-run` 和 `test prototype_management_api --noinput`。测试以领域文件组织，共用请求和图片辅助在 `tests/helpers.py`；事务回滚的故障注入应指向实际负责写入的服务。

`tests/fixtures/backend_contracts.json` 保存重组前 89 条路由和 14 个模型的完整迁移状态；契约测试对照实际 Django 注册结果，并校验历史默认函数和既有错误响应。DRF 自动添加的 HEAD 与 GET 按实际等效动作比较，避免首次请求引起的动作字典变化影响契约检查。

SQLite 适用于快速回归，PostgreSQL 验证包含权限配置、版本上传、版本编辑和架构图的四组并发测试。测试应使用唯一临时数据库，完成后清理；不得连接业务表运行迁移。容器重建、部署和重启均需用户另行明确授权。
