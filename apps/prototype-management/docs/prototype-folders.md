> 发布状态更新：2026-11-24 13:40:01（北京时间） 已随 `folder-preview-speed-20261124-053233` 发布，详见 [发布记录](folder-preview-acceleration-release-20261124.md)。下文包含发布前开发记录。

> 2026-11-24 开发更新：[文件夹预览加速](folder-preview-acceleration.md)，批量读取、300 MiB 内存池与 Worker。以下发布／迁移记录为历史状态，本轮未发布生产。

> 生产状态更新：2026-11-24 已随 `all-pending-20261124-022418` 发布，新增迁移已应用；下文为原开发交付说明。

# 静态原型文件夹上传与入口选择

适用：内部平台、独立管理后台、校方桌面；两个离线 HTML 同步提供。仅开发环境启用新模型，本次没有更新生产容器、网关、域名、端口或预览服务。

## 使用

版本新增／修改的原型附件区保留原文件上传，增加“上传文件夹”。选择一个目录后，查看文件数及总大小，搜索并选择任意 `.html` / `.htm`，勾选确认入口；可以先“试预览”，再发布新版本或保存修改。推荐入口不代替用户确认。已有文件夹可调整入口、替换、撤销替换或移除；正式生效仍以版本保存和 revision 为准。

每个文件夹最多 500 MB、5,000 个文件，占一个逻辑附件名额；版本最多 20 个逻辑附件。路径进行 NFC 和分隔符规范化，拒绝绝对路径、穿越、重复规范化路径、无 HTML 的目录及无效文件大小。浏览器目录选择不保留空目录。文件分批上传，每批最多 20 个；暂存与实际版本保存分别处理，版本保存响应前不提示成功。失败和 409 保留表单及浏览器文件引用；不确定结果要求返回原版本核对。

校方继续只有原型预览入口；管理员可按需将整个文件夹下载为 ZIP。ZIP 仅为下载格式，没有恢复 ZIP 上传或解析功能。手机端没有新增上传或预览入口。

## 同地址沙箱

沿用应用公开引导页与 `allow-scripts allow-modals allow-forms` 的不透明来源 iframe，不开放 same-origin、父窗口、顶层导航或业务接口。父页面按文件 ID 经过鉴权读取资源，通过窗口来源、随机通道、启动标识和文档代次校验后传入沙箱；令牌和服务凭据不进入沙箱。

资源 URL 在实际消费资源的沙箱内生成，兼容 credentialless 分区；没有让原型直接请求业务资源。按需读取，原始资源缓存上限 64 MB，活动资源上限 512 MB／10,000 个 URL，关闭或身份变化释放缓存、请求及 URL。跨页面及重新加载后重新启动隔离文档；从预览打开提议时保持原 iframe。

支持中文／空格路径、查询参数和 Hash、多 HTML 和脚本导航、相对与根路径、HTML base、CSS url／import、图片、字体、音视频、静态模块、循环模块、动态 import、Import Map、import.meta.url、本地 GET／HEAD fetch 和异步 XHR，以及虚拟 History／SPA。仅无扩展名且不存在的页面回退到所选入口；不存在的脚本、图片等报告缺失，不回退 HTML。嵌套 HTML iframe 最多 5 层。ES 模块加载器随工程和离线 HTML 打包，不使用 CDN。IndexedDB、Storage 和 Locks 使用现有每文档内存兼容层，不读写应用来源存储；跨完整页面跳转不承诺保留原型自己的临时存储。

上传的是已经构建完成的静态网站，不执行 Node、Java 或服务端程序，不安装依赖。真实业务后端、Service Worker、服务器重写、外部接口和依赖真实站点来源的能力不支持。静态依赖应放在所选文件夹内；没有按缺失文件名猜测其他目录。截图、录屏仍受浏览器共享能力与安全上下文限制。

## API

以下路径分别挂载在 `/api/v1/`、`/api/internal/prototype-proposal/v1/`；BFF 对应 `/api/prototype-management/school/` 与 `/api/prototype-management/internal-prototypes/`。

| 方法与路径 | 内容 |
| --- | --- |
| POST `projects/{id}/prototype-folders/` | `{name, files:[{path,size}]}`，返回 201 和暂存清单 |
| GET `prototype-folders/{id}/` | 本人、项目范围内的未提交暂存状态 |
| POST `prototype-folders/{id}/files/` | multipart：`file_ids` JSON 数组与同顺序的 `files`，每批 1–20 个；同 ID／同摘要幂等，不同内容冲突 |
| DELETE `prototype-folders/{id}/` | 放弃本人未提交暂存，204 |
| POST `projects/{id}/versions/` | 新增 `prototype_folders:[{staging_id,entry_path}]` |
| PATCH `versions/{id}/` | 新增同上；`folder_entries:[{attachment_id,entry_path}]` 修改现有入口；仍需 revision |
| GET `attachments/{id}/manifest/` | 已保存、当前有权访问的文件清单 |
| GET `attachments/{id}/files/{file_id}/content/` | 当前附件中的单个文件，不接受磁盘路径 |
| GET `attachments/{id}/content/` | 管理端整个文件夹的 ZIP 下载 |

清单含 ID、相对路径、size、type、SHA-256、uploaded；附件增加 `storage_type=file|folder`、`entry_path`、`file_count`。暂存和资源读取复用实时项目范围、草稿、回收站及有效身份检查；仅自动查看人员只能读取有权访问的已发布项目资源。回收站读取须带 `project_scope=deleted`。新增／替换／入口调整要求版本编辑权限；暂存绑定上传人与项目，不能挪用他人暂存或其他项目文件。

OpenAPI 由现有 schema 端点生成，已给新增准备、批次、清单及资源接口补充 schema。源端与受信接口共用业务服务；BFF 仅转发，不重复保存附件。

## 数据与迁移

`attachments/0004_prototype_folder_upload.py`：历史 Attachment 新增默认 `storage_type=file`；新增 PrototypeFolder、PrototypeFolderFile 和持久化 AttachmentCleanupTask。物理文件名由服务端 UUID 生成；浏览器相对路径不作为磁盘路径。提交后的集合不可原地修改；仅入口随版本事务更新，替换另建集合。

版本事务取得项目与版本锁、验证 revision 后再关联本人暂存；缺失文件／无效入口回滚。附件替换移除通过同事务清理意图记录；软删除保留文件。项目／版本彻底删除收集整个目录资源；24 小时未提交暂存由既有 `process_project_cleanup` 工作流清理，删除失败可重试。操作日志记录文件夹与入口变化，不包含文件内容。

迁移仅应用于 `mj-proposal-ui-dev-backend` 对应的隔离开发 PostgreSQL；生产未迁移。后续部署时应先应用增量迁移，再更新源端、BFF 和两端前端，不需要网关调整。

## 离线文件与开发预览

输出：`exports/校方原型管理系统.html`、`exports/内部原型管理系统.html`。双击运行，选择“本地系统管理员”等管理身份后维护版本；选择校方身份查看已发布内容。演示数据包含虚构静态站点。用户选取文件夹清单与文件分别保存在独立命名空间及 IndexedDB，持久化失败阻止文件夹保存并保留输入；不会假报成功。

开发前端：校方／独立端 `http://127.0.0.1:5173/`；内部端沿用既有开发入口（`5197` 的 `/prototype-management/`）。使用原登录及开发环境账号，不放开业务权限。API 开发端口沿用源端 8003、BFF 8004。本次没有新增应用服务端口。

验收范围与证据见 [prototype-folders-verification.md](prototype-folders-verification.md)。
