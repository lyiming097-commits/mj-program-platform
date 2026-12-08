# 原型结构与需求移除与迁移

2026-11-23，当前源码及独立开发环境完成移除；本轮不发布生产容器、不迁移生产数据库。

## 移除与保留

移除“原型结构与需求”全部视图、节点及需求维护、通用结构树设置、项目和回收站的关联卡片、关联导航保护及专用上传队列。操作日志所需选择器、浮层过渡迁入本应用 `ui/`，不依赖已删除模块。移除无其他用途的 Vue Flow 依赖。

保留学校／内部项目、部门及个人可见范围、项目和版本回收站、版本与附件维护、提议、权限配置、独立关联账号、语音输入、附件预览和全局附件任务面板。手机入口及布局保持。旧原型模块继续禁用，仅拆除其树／节点／需求外键，原旧原型版本、二进制附件和记录不删除。

保留 `AuditLog`、有效人员和代理快照、字段前后值及历史筛选标签。日志不查询被删除的业务模型；删除本模块的数据不会级联清理审计。

## 旧接口和链接

以下路径不再注册，返回 404：

- `/api/prototype-management/software-requirements/` 下全部业务接口；
- `/api/prototype-management/school/projects/{UUID}/structure-tree/`；
- `/api/prototype-management/internal-prototypes/projects/{UUID}/structure-tree/`；
- `/api/prototype-management/internal/project-purges/` 回调。

BFF 白名单在转发前拒绝旧结构树路径，不把它们透传学校服务。学校业务接口及授权不变，无新业务 API。

前端旧 `software-requirements/` 页面按当前身份替换历史记录进入默认项目页；仅有内部项目查看能力时进入内部项目。旧 `settings/general/` 管理员进入学校设置，应用查看／编辑进入关联账号，仅自动查看人员回到内部项目。失效页面参数全部清除，正常项目地址仅清除 `tree_edit`，保留查询和详情定位。

启动时清理本应用专属的 `mj-prototype-management.software-requirements.*` 和 `mj-prototype-management.mind-map-expansion.v1:*` 浏览器草稿。不会清理其他应用的存储、正常项目导航记忆或会话。

## 增量迁移

内部 `prototype_management_api.0017_remove_structure_requirements` 先校验备份，再拆外键并删除八个模型及对应表：`CustomProductTree`、`CustomProductNode`、`ProductComment`、`ProductCommentAcceptance`、`SoftwareDefect`、`Attachment`、`SoftwareDefectAttachment`、`SchoolProjectStructureTree`。历史迁移链和所需最小 callable 保留。

源服务 `projects.0010_remove_structure_cleanup_callback` 移除 `ProjectPurgeTask.platform_done`。项目／版本清理继续使用持久化文件任务；历史未完成任务不再等待内部回调，文件清理成功即可结束。回调地址配置、服务入口和认证白名单一并删除。

内部迁移不可逆。空库可直接正常初始化；只要旧模块或旧外键仍有业务数据，缺少有效备份清单就拒绝删表。不会通过 `--fake` 绕过保护。迁移在 PostgreSQL 事务内锁定旧表，复核备份与当前记录和文件摘要完全一致后才执行。备份期间发生变化需暂停旧写入并重新备份。

## 后续生产执行

以下为后续发布步骤，本轮没有执行。先冻结两端当前源码、配置和镜像，确认数据库及附件均备份到新盘。`findmnt -T /usr/local/mj_program_platform/backups` 必须显示 `/dev/sda` 对应的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。先在隔离库恢复并演练，不用镜像回滚代替数据恢复。

1. 在维护窗口停止本应用业务写入及源清理 worker，保持数据库运行；校验服务、媒体卷和数据库身份。使用 `pg_dump -Fc` 分别备份源服务和内部数据库，执行 `pg_restore --list` 校验并做隔离恢复验证。备份整份内部媒体卷作为额外恢复保障。
2. 使用候选内部后端的一次性容器，继承生产数据库、媒体卷及受信服务配置，关闭自动迁移；将新盘备份目录挂载为固定路径 `/retirement-backup`。**准备、迁移、清理必须使用相同容器内备份路径、数据库配置和媒体根目录**。候选镜像应包含本次命令；不要在旧镜像直接执行。
3. 在该容器运行下列命令准备清单。目录必须新建，避免覆盖旧备份：

   ```bash
   python manage.py retire_structure_requirements --prepare \
     --database-backup /retirement-backup/internal-db.dump \
     --directory /retirement-backup/structure-removal
   ```

4. 核对 `manifest.json` 的数据库身份、行数和文件清单；备份包括 `module-data.json`、`attachments.tar` 及 SHA256。只收录已核实的需求附件和节点封面，路径必须在 `prototype-management/software-requirements/` 下，拒绝穿越和符号链接。缺失文件显式标记，不扫描、删除整个媒体目录。
5. 在相同挂载和配置下应用内部迁移：

   ```bash
   PROTOTYPE_STRUCTURE_REMOVAL_MANIFEST=/retirement-backup/structure-removal/manifest.json \
     python manage.py migrate --noinput
   ```

6. 数据库迁移提交后，执行专属文件清理；失败使用相同清单重试：

   ```bash
   python manage.py retire_structure_requirements --cleanup \
     --manifest /retirement-backup/structure-removal/manifest.json
   ```

   `cleanup-progress.json` 持久化已删除项及错误，文件锁防止同时清理；删除前再比较摘要。已清理项跳过，不存在项可幂等完成；原缺失路径新出现文件或原文件内容变化时拒绝删除。备份归档不删除。
7. 用源候选后端应用 `projects.0010` 及其依赖，随后按既有范围更新源后端、清理 worker、内部 BFF 和两端前端。前端生产构建仍遵循平台显式环境配置及冻结源码流程。数据库、Auth、Portal、网关及其他应用不重建。
8. 核验健康、旧接口 404、历史审计和保留业务权限／附件；启动源文件清理 worker，旧任务可用 `process_project_cleanup --retry-all` 处理。不要清空任务表。

清单中的路径是运行示例，备份文件名和容器配置应在发布时根据实际冻结产物生成。备份清单和数据库转储包含私有信息，应使用 0700 目录和 0600 文件，不通过 Web 提供。

## 恢复

删表及附件清理后，**只回滚镜像不能恢复数据**。需停止写入、保持恢复点一致，协调恢复内部数据库及其附件备份，再切换兼容代码；源清理任务恢复也必须匹配源数据库。不得用旧备份覆盖发布后的业务写入，也不得只恢复其中一份存储。保留本次备份直至正式确认恢复不再需要。

## 开发交付

- 内部热开发：`http://172.16.100.21:5197/prototype-management/`
- 独立后台／校方热开发：`http://172.16.100.21:5173/`
- 开发后端：8004／8003；沿用现有登录和业务权限。
- 开发库已应用内部 0017、源 projects 0010，专属文件清理已完成。
- 新盘备份：`/usr/local/mj_program_platform/backups/prototype-structure-removal-20261123-023701/`。包含两端源码快照、开发数据库转储及清单；仅用于开发恢复，不是生产备份。
- 验收见 [移除验收](structure-requirements-removal-verification.md)。
