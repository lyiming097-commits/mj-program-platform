# 全部待发布更改生产发布记录

发布时间：2026-11-26T10:50:55.580608+08:00（北京时间）。发布标识：`all-pending-20261126-013156`。

## 已发布范围

- 两端完整当前应用源码：内部平台前端与 BFF、校方／独立后台前端、源服务 API 和清理任务。
- 校方建号能力与学校管理员区分移除；桌面项目列表直接操作；内容与附件式提议输入；预览三个页签、侧栏提议、元素注释及批量提议。
- 协作与版本管理工作区：语义版本、路线图、方案文件夹快照、Git 分支、静态预览、审核、采纳与归档、协作成员和活动记录。
- 增加独立 `iteration-worker` 及私有持久卷；修正 worker 执行时重新取得平台身份与实时权限的逻辑。
- 保留已部署的文件夹预览、缓存与批量读取、区域截屏录屏与批注等能力。

发布采用完整冻结源码，保留工作树修改；共享 UI 依赖固定为此前生产版本，不发布其他应用的共享改动。两个历史离线 HTML 未修改、未构建。

## 数据与运行配置

执行以下 5 项迁移：

- `accounts.0010_retire_school_admin`
- `proposals.0008_preview_selection_batch`
- `attachments.0005_iteration_workspace`
- `projects.0013_iteration_workspace`
- `attachments.0006_iteration_workspace`

原有 3 个学校管理员标记清为 false，其旧会话撤销；账号、学校归属与历史记录保留。切换前后账号、项目、版本、提议、附件数量一致，全部历史版本已补齐语义版本。

生产数据库与语音容器未重建。数据库增加专用内部网络连接，worker 仅连接该内部数据库网络和既有内部服务网络；只读根文件系统、去能力、资源限额及私有持久目录已启用，实测公共地址出站连接被阻断。API、清理任务与 worker 共用私有卷 `mj-prototype-proposal-prod_iteration_data`。

内部 BFF 采用 `server.env.docker` 正式参数解析后的配置；已核验公开域名健康检查成功。正式镜像引用已写入 `.env.production` 与平台当前运行注册配置。未修改网关、Auth、Portal 或其他应用配置。

## 验证

- 两端类型检查与正式生产构建通过；内部前端使用平台发布构建入口与 `server.env.docker`。
- 81 项源服务隔离 PostgreSQL 测试、5 项 BFF 测试通过；生产数据库副本执行全部迁移成功。
- 候选与生产 Django 检查、迁移一致性、Git、Nginx 检查通过。
- 两端共 41 个公开静态文件逐项 SHA-256 匹配。两端 API、前端健康，清理任务及构建 worker 正常运行。
- 发布页面使用 Chromium 与全量模拟业务接口核验独立后台学校／内部项目、内部平台学校／内部项目 4 个入口。核验 1440×930、1024×768 下列表直接预览、协作工作区、路线图、页签切回后的 iframe 与未发送内容保留；无页面异常或未适配 API。
- 390×844 仅补查发布入口／登录页面和桌面页签不出现；完整手机组件行为沿用此前开发验收，本次未重新执行完整手机业务流程。未新增 Edge 人工验收或真实屏幕共享验收。
- 生产页面核验仅使用模拟接口，未写入生产验收数据。

## 备份与恢复

源码、双库、附件、旧镜像及精确配置备份均位于新盘：

`/usr/local/mj_program_platform/backups/apps/prototype-management/all-pending-20261126-013156`

切换前额外刷新了双库和附件备份。备份目录实际挂载 XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`。

迁移后不能直接恢复旧源服务镜像：新增约束及非空字段需要兼容新 schema 的后端。可先恢复旧前端与 BFF，同时保留已验证的新源服务及清理任务；必要时暂停 worker。恢复旧数据库／附件需要单独维护窗口、协调备份恢复及处理上线后新增写入，本次没有执行数据恢复。

## 保留边界

正式版本卡片仍使用图标封面；尚未生成实际页面截图缩略图。普通事务异常有 Git 引用补偿；进程掉电时 Git 与数据库的自动对账恢复仍待补充。未重新开展全量功能或真实业务后端联调验收。

## 访问地址

- 校方／独立后台：https://school.hzmaijie.com:4433/
- 内部平台：https://oa.hzmaijie.com:4433/prototype-management/
- 内部统一开发预览：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management
- 校方／独立后台统一开发预览：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal

浏览器脚本和截图：`/tmp/prototype-production-20261126.mjs`、`/tmp/prototype-production-20261126/`。正式发布核验记录见备份目录的 `verification.json`、`production-browser-verification.json`。
