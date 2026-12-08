# 资料管理与开发资料接口

桌面导航为“资料管理”，兼容 `/dev-management/versions/`。产品标题右侧默认选择“生产资料”；开发资料页签使用 `materialTab=development`。当前 0085 预览将两区统一为相同工作区：主干、版本树、分支、核验、需求关联、附件及资料夹。产品档案默认主干按稳定类型划分：production 为 structure／circuit／firmware，development 为 schematic；四类专项授权保持原契约。自定义产品仍手动创建主干。在线 App 沿用 1024px 最小桌面画布。

两区的资料夹均按产品独立维护，文件夹和文件共用列表，根目录可直接存文件。单击选择、双击打开／预览，支持复选框、Ctrl／Shift 多选、批量工具栏和右键菜单；菜单复用产品树样式，不设行尾三点。复制、剪切、移动限定当前产品的单个资料区，切换产品、资料区或身份清空剪贴板。目录、递归搜索和排序分别使用 `materialFolder`、`materialSearch`、`materialSort`，并用 `materialProduct` 绑定产品，支持刷新与浏览器历史。

## 产品与权限

产品档案参数为 `productSource=archive&productArchiveId=<正整数>`；自定义产品为 `productSource=custom&customProductId=<正整数>`，两种 ID 互斥。读取校验产品存在，写入额外检查产品及祖先有效；自定义产品沿用目录锁。服务端拒绝跨产品、循环或移动到自身的操作。

读取要求 `version.view`，写入要求 `version.manage`，系统管理员可操作。四类默认主干权限独立生效，原理图移至开发资料后继续使用 schematic 授权。共享附件同时关联受保护主干时继续执行既有读取授权；列表隐藏受限文件并返回数量，涉及受限内容的递归操作和打包下载整体返回 403。开发资料复制、重命名、移动及替换只改变资料关联，不修改其他业务引用或原始附件文件名。

## 新文件管理接口

路径前缀均为 `/api/dev-management/development-materials`。所有产品参数使用上述作用域，写入须带工作区 `expectedRevision`。

| 操作 | 方法与路径 | 主要参数／结果 |
| --- | --- | --- |
| 当前目录／递归搜索 | `GET /entries` | 产品参数、可空 `folderId`、`search`、`sort`；返回 `entries`、完整平铺 `folders`、`revision`、`capabilities`、`restrictedFileCount`、`fileManagerVersion: 1` |
| 创建目录 | `POST /folders` | 产品参数、`name`、可空 `parentFolderId`、`expectedRevision` |
| 目录重命名／移动／排序 | `PATCH /folders/{id}` | `name`／`parentFolderId`／`sortOrder`、`expectedRevision` |
| 文件重命名 | `PATCH /files/{fileId}` | 产品参数、`name`、`expectedRevision` |
| 文件上传 | `POST /files` | multipart：产品参数、可空 `folderId`、真实 `file`、UUID `operationId`、`expectedRevision`；可选 `conflict=keep\|skip\|replace` |
| 合并上传目录 | `POST /directories` | 产品参数、可空 `parentFolderId`、相对 `paths` 数组、UUID `operationId`、`expectedRevision`；返回路径到目录 ID 的 `folders` 映射 |
| 批量复制／移动／删除 | `POST /batch` | 产品参数、`action=copy\|move\|delete`、`items: [{kind: file\|folder, id}]`、可空 `targetFolderId`、UUID `operationId`、`expectedRevision`；删除必须 `confirmed: true`，冲突处理使用 `choices` |
| 独立展示名下载 | `GET /files/{fileId}/download` | 鉴权后沿用附件流式下载，响应名取资料关联名 |
| 文件夹／多项 ZIP | `GET /download` 或 `POST /download` | 产品参数、`items`、可选相对基准 `folderId`；GET 的 `items` 为 JSON 字符串，POST 为数组 |

`entries` 包含 `kind`、`id`、`name`、`parentFolderId`、所在目录名称数组 `path`、大小与修改信息。文件的 `id`／`fileId` 是 **DevelopmentMaterialAttachment 关联 ID**，`attachmentId` 才是底层附件 ID；预览仍使用受认证的 `/attachments/{attachmentId}/preview`。默认文件夹优先、名称升序；其他排序值为 `name-desc`、`size-asc`、`size-desc`、`updatedAt-asc`、`updatedAt-desc`。

目录上传按相对路径合并同名文件夹，可单独提交空目录路径。路径各段与手工命名使用相同校验，拒绝 `.`、`..`、分隔符、控制字符和非法名称。Chrome／Edge 优先使用目录读取器保留空目录；`webkitdirectory` 降级方式不能读取空目录时，界面明确提示。拖入目录保留目录名、嵌套结构和空目录；拖入文件夹条目或面包屑时使用该目标。

文件沿用现有附件类型范围、500 MiB（524288000 字节）单文件上限、传输限速与共享上传队列。逐项保留成功、跳过、失败、取消结果，失败可重试。正在上传及待上传项可取消；文件已传完进入服务端处理阶段后禁止中断并阻止离开，不能把客户端取消等同于事务回滚。刷新不提供断点续传。

## 重名、幂等与事务

同名文件返回 HTTP 409，`code=DEVELOPMENT_MATERIAL_NAME_CONFLICT`，并带 `conflicts: [{key, name, path}]`。上传的 `key` 为 `upload`；批量操作的 key 为源资料文件关联 ID 的字符串。前端展示“保留两份、跳过、替换”，可应用到本批；批量请求使用 `choices: {"<fileId>": "keep|skip|replace"}` 重新提交。同目录复制自动生成副本名，编号放在扩展名前。复制／移动文件夹时自动合并同名目录。

替换先完整上传并校验新附件，再切换资料关联。失败、取消或事务回滚保留旧文件；没有其他引用的旧附件仅在事务提交后清理。复制复用同一 Attachment 内容，通过独立资料关联保存展示名与目录；删除一份不影响其他引用。

工作区事务锁串行化同一资料区的写入，并按全局约定获取附件锁。批量操作任一校验失败整批回滚，不留下先处理项。客户端保留冲突草稿；`DEVELOPMENT_MATERIAL_REVISION_CONFLICT` 返回 409 后刷新核对，不自动覆盖。

目录准备、上传和批量操作在 `DevelopmentMaterialOperation` 保存幂等回执。相同工作区、相同操作 UUID、同一操作者和请求指纹重试，返回原结果及当前修订，不重复生成文件／目录。请求内容不符返回 `DEVELOPMENT_MATERIAL_OPERATION_MISMATCH`。同名决策与修订号不参与上传内容指纹，允许重名询问或网络失败后安全重试。

ZIP 采用服务端流式 ZIP64，保留相对层级与空目录，不把整个文件读入内存；复用存储读取、鉴权和下载限速，响应 `private, no-store`。流开始前校验条目权限、路径安全和附件存在性。大批量可使用 POST，避免 GET URL 长度限制。

## 兼容接口与迁移

旧 `GET /development-materials` 保留平铺目录及文件，补充 `rootFiles`、`restrictedRootFileCount` 和 `fileManagerVersion: 1`。旧目录 CRUD 和 `entityType=developmentMaterialFolder` 的附件上传、关联、解除关联继续服务兼容调用；旧接口新建关联时也填充工作区和独立展示名。桌面网盘不再调用按附件 ID 删除文件的旧方法，专用目录树组件与分栏样式已删除。

迁移 `0083_development_material_file_manager` 在已发布的 `0082` 上扩展文件关联：补充工作区、独立展示名、修改时间与修改人，允许根目录文件；去掉原目录／附件唯一约束，新增目录内及产品根目录的展示名唯一约束；新增幂等回执表。

既有文件按关联 ID 顺序稳定迁移：保留关联 ID、附件 ID、原文件名、校验和和实际内容，同目录重名在扩展名前追加编号；修改信息从原附件上传信息回填。每条旧关联追加迁移审计，`request_id=migration:0083_development_material_file_manager`，记录 `fileId`、`attachmentId`、原名、新名、工作区和目录的映射，原审计不改写。新的业务操作使用 `development_material_file` 审计。根目录文件也计入产品删除引用保护和附件授权／清理。

`0083` 已于 2026-11-25 配套正式发布。具名资料夹与迁移 `0084` 当前为预览，未更改生产数据库；统一预览连接生产 API，资料夹列表接口 404 时明确禁用新建及维护，不影响原主干和默认开发资料。具名资料夹请求不会降级到默认开发资料，避免错读或误写。完整写入使用隔离后端验证。正式发布须先完成预览确认，再备份、配套迁移和上线；回滚按发布规范恢复数据库及附件，不将存在新资料夹的结构直接降级。


## 具名资料夹基础契约（0084，历史预览）

`DevelopmentMaterialWorkspace` 区分 `kind=development`（产品默认开发资料，唯一）与 `kind=collection`（具名资料夹）。资料夹保存名称、创建顺序 `sort_order`、修订、软删除、操作者和时间。相同产品中的有效资料夹名称唯一，命名沿用目录校验。主干按原顺序显示，资料夹按创建顺序附加，四类主干权限独立生效。

| 接口 | 参数与行为 |
| --- | --- |
| `GET /api/dev-management/material-collections` | 产品作用域；返回 `items`（ID、name、sortOrder、revision、productKey、时间、递归 folderCount／fileCount）及 `capabilities` |
| `POST /api/dev-management/material-collections` | 自定义产品作用域、name、可选 UUID operationId；返回 collection，创建后自动打开。产品档案改由统一配置新增，配套后端发布后返回 403／`ARCHIVE_MATERIAL_TOP_LEVEL_MANAGED`，未传 productSource 仍按档案产品处理 |
| `PATCH /api/dev-management/material-collections/{id}` | 产品作用域、name、expectedRevision；409 保留输入，须刷新核对后重新发起 |
| `DELETE /api/dev-management/material-collections/{id}` | 产品作用域、expectedRevision、confirmed；非空还须 confirmRecursive，前端两次确认，返回删除数量 |

全部文件管理接口增加可选 `collectionId`：省略时访问默认开发资料；具名资料夹须明确指定。目录补充工作区 FK，根目录名称约束按工作区隔离；跨产品、跨资料区的目录、文件、目标 ID 和打包条目均拒绝，不支持跨资料区复制、剪切、移动。独立文件下载 URL 同时携带产品／collectionId；兼容附件写入对具名资料夹也须携带 collectionId，缺少或不匹配即拒绝。原始附件预览仍复用独立附件鉴权和共享引用规则。

读取沿用 version.view，创建／维护沿用 version.manage；系统管理员保持既有能力。集合名称变更与默认工作区锁协调，同一集合内的文件写入、改名和删除共享修订；并发冲突返回 `DEVELOPMENT_MATERIAL_REVISION_CONFLICT`。删除会锁定并校验全部附件读取范围，任意受限文件使整次删除回滚；附件内容仅在没有其他关联后于提交时清理。资料夹本身也计入自定义产品删除引用保护。

目录和文件响应补充 collectionId、workspaceName，资料夹名称用于文件管理根面包屑、加载文案、ZIP 文件名及审计快照；资料夹维护使用 material_collection 审计。资料夹修订号覆盖文件操作，删除确认时的计数发生变化会触发409，须重新核对。

页面通过 `materialProduct=archive:<id>|custom:<id>`、`materialCollection=<id>` 保存选中资料夹，自定义产品额外保存 materialTree。原 materialFolder／materialSearch／materialSort 保留；切换产品或资料区清理失效路径，支持刷新、前进后退。草稿、上传及提交阻止不安全切换；过期请求不覆盖新产品或身份。

迁移 `0084_material_collections` 将全部既有目录（含空目录、软删除目录）关联到其原产品的默认工作区。已有工作区、目录、文件关联、附件 ID、名称、存储键、修订及历史审计保持；缺少默认工作区的空目录补建工作区。若原文件关联与目录产品归属不一致，迁移明确失败，须核对后重试；不自动搬运或吞掉数据。迁移不会建立任何演示资料夹。


## 生产／开发资料区（0085，当前预览）

本节覆盖上述 0084 的分区和默认工作区语义，文件操作契约继续沿用。

`VersionBranch` 和 `DevelopmentMaterialWorkspace` 新增 `material_area=production|development`。版本、核验、需求及附件通过原版本线继承资料区，目录／文件通过工作区继承；不支持修改归属或跨区搬移。有效普通主干及资料夹名称按产品、资料区唯一；两区允许同名，目录和文件名仍按单个工作区隔离。

新前端请求显式提交 `materialArea`。版本详情、列表、统计、主干增删改启停、核验和版本写入支持该参数；传入无效枚举／类型返回 400，与实际记录不符返回 404，不修改历史。版本线接口的新建子分支从来源版本继承资料区，明确提交相反资料区时拒绝。API 元数据通过 `versions.materialAreas.version: 1` 声明新能力，并返回 `defaultMains` 稳定类型映射；缺少能力声明时前端保留原界面和开发文件管理，显示后端未配套提示。

| 兼容调用 | 省略参数时行为 |
| --- | --- |
| 版本／版本线／统计查询省略 materialArea | 继续返回原有授权范围中的两区内容，产品档案等旧调用方不遗漏原理图 |
| 新建普通主干省略 materialArea | production |
| 新建子分支省略 materialArea | 继承来源版本所属资料区 |
| 资料夹 CRUD 省略 materialArea | production |
| 文件／目录接口省略 collectionId | 原默认开发资料工作区；软删除后返回 404，不重新生成 |

资料夹列表现在也包含 `kind=development` 的兼容工作区，响应补充 `materialArea` 和 `legacyDefault`。该工作区显示为“原开发资料”，保留原 ID／修订，支持同一套重命名和递归删除。其 kind 仅用于旧文件接口别名及产品锁，不另设专用文件管理界面。旧地址仅带 materialFolder／materialSearch／materialSort 时自动定位其 ID，删除后提示旧地址失效。文件／目录响应、下载地址及新审计快照包含资料区和工作区，兼容附件上传也校验明确提交的资料区、产品及 collectionId。

新建资料夹前使用产品的永久兼容工作区作为名称协调锁，软删除后仍保留锁行；不会恢复已删内容。首次触及尚无工作区的产品时会建立空的“原开发资料”兼容资料夹，确保后续旧接口可安全访问，避免与用户新建同名资料夹冲突；可按正常规则删除。

迁移 `0085_material_areas` 依赖 0084，只追加迁移，不改写旧迁移。按根主干 `default_main_kind=schematic` 将完整版本树归入 development，其余原主干保留 production；不按名称猜测。停用及软删除记录同样迁移。异常父链、来源版本或产品不一致会明确失败，需核对修复后重试。版本、附件、核验、需求关联和原审计不重建，记录 ID、内容及授权策略保留。既有具名资料夹归 production，默认工作区以原 ID 归 development 并命名“原开发资料”。

默认主干初始化使用同一稳定映射，不会在生产资料重新补出原理图。回退前检查两区普通主干／具名资料夹同名冲突，存在冲突时拒绝回退，不合并或删除用户数据。正式回滚仍应恢复配套备份，避免旧应用无法解释新增的分区内容；当前仅完成隔离迁移验证，未运行生产迁移。
