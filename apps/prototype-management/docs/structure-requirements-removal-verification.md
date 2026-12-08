# 移除结构与需求验收

2026-11-23。本轮源码及独立开发环境交付；没有迁移生产库、重建生产容器或写入生产验收记录。

## 结果

| 检查 | 结果 |
| --- | --- |
| 内部现有 `typecheck:school` | 通过 |
| 独立前端 `vue-tsc --noEmit` | 通过 |
| 两端 Vite 生产构建 | 通过，产物在 `/tmp`；仅有既有大分块提示 |
| 两端 Django check | 无问题 |
| 两端 makemigrations 一致性及 migrate --check | 无模型差异、无待应用迁移 |
| 源服务相关 PostgreSQL 测试 | 364 项通过，涵盖项目、版本、回收站、提议、附件、审计及平台集成 |
| 内部相关 PostgreSQL 测试 | 81 项通过，涵盖移除路径、审计、学校 BFF、回收站、部门／个人可见、权限、代理、关联账号、目录和语音 |
| 内部传输／缓存及真实读取适配器测试 | 32 项通过 |
| 浏览器回归 | 内部 14 组、独立端 4 组通过；无脚本错误、业务写入为 0 |
| 开发 HTTP | readiness 200；旧需求接口、清理回调及学校／内部项目关联接口均 404 |

测试使用独立开发 PostgreSQL 中的临时测试库或专用验证库，附件仅在临时隔离目录；Auth 与前端业务在浏览器或测试中模拟，不冒用正式身份。内部测试只运行本次相关模块，没有以恢复旧原型写接口的方式满足旧模块测试。

源服务旧附件大小用例原先仍按 101 MiB 拒绝，与既有 500 MiB 上限不符；本次把测试文件调整为 501 MiB，保持实际业务限制。工作树中同期项目归属／导航改动原样保留，最终检查与构建使用当前工作树。

## 数据升级和文件清理

内部专用隔离库 `prototype_structure_removal_verify`：

1. 空库初始化至旧 0016，插入八类旧业务记录、旧原型外键、审计、权限和保留附件。
2. 无清单升级拒绝执行，原数据和表仍在。
3. 生成数据库转储、模块快照、附件归档及清单；备份后修改树，升级再次拒绝。
4. 恢复备份对应状态后应用 0017，八类旧表及旧原型外键全部拆除；历史日志快照、权限、旧原型记录与旧二进制附件保留。
5. 注入存储删除失败，清理进度记录错误；同一清单重试成功，再执行保持幂等；无关项目附件保留。
6. 路径保护覆盖非专属前缀、穿越、反斜杠及符号链接，不会递归清空媒体卷。

源服务专用隔离库 `prototype_structure_cleanup_verify`：从 projects 0009 创建 `platform_done=false` 的历史未完成任务，保留旧文件列表、3 次重试和旧错误。升级后只去掉回调字段，注入一次文件删除失败，重试后完成，不调用内部结构树服务。

内部独立开发库迁移前：树 1、节点 16、需求 1、项目关联 1；需求附件／评论为 0。备份后应用 0017，旧表全部不存在；`AuditLog` 34 条、权限规则 2 条均保留。已执行专属文件清理（0 个文件），没有清理正常项目／版本／提议附件。源开发已应用 projects 0010，开发清理 worker 已重新加载代码。

新盘备份根目录：`/usr/local/mj_program_platform/backups/prototype-structure-removal-20261123-023701/`。底层 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b` 已核对。两份开发数据库转储通过 `pg_restore --list`；专用隔离库验证了备份校验及升级，生产后续仍需单独执行生产备份与隔离恢复演练。

## 浏览器覆盖

内部 1024×768、1440×960：无已移除导航及关联卡片，正常项目四个页签、版本 HTML 实际交互预览与下载、提议空状态、项目草稿关闭确认及继续编辑、回收站只读详情、操作日志历史记录及迁出的筛选菜单／详情抽屉、Esc 与焦点归还。管理员、编辑、查看及仅内部自动查看身份访问旧页面／通用设置地址时使用 replace 跳转；刷新、tree_edit 清除、外层查询保留、前进后退通过。仅移除本应用旧草稿键，无关存储保留。

独立端 1024×768、1440×960：管理员项目列表、版本、操作记录和日志设置回归；版本附件实际触发浏览器下载。普通校方 1440×960、390×844 项目及版本页正常，原型下载入口仍隐藏。内部 390×844 入口与项目布局回归。浏览器响应均为隔离数据，不保存业务记录。

## 产物和访问

- 开发内部：`http://172.16.100.21:5197/prototype-management/`
- 开发独立端：`http://172.16.100.21:5173/`
- 临时浏览器脚本：`/tmp/structure-removal.browser.mjs`、`/tmp/structure-removal-source.browser.mjs`
- 浏览器报告：`/tmp/structure-removal-browser-report.json`、`/tmp/structure-removal-source-browser-report.json`
- 截图：`/tmp/structure-removal-screenshots/`
- 后端日志：`/tmp/structure-removal-internal-tests.log`、`/tmp/structure-removal-source-tests.log`
- 前端测试：`/tmp/structure-removal-frontend-tests.log`
- 构建：`/tmp/structure-removal-internal-build.log`、`/tmp/structure-removal-source-build.log`
- 升级保护：`/tmp/structure-removal-no-backup.log`、`/tmp/structure-removal-stale-backup.log`、`/tmp/structure-removal-valid-backup.log`
- 历史清理任务升级：`/tmp/structure-removal-source-upgrade.log`
- HTTP：`/tmp/structure-removal-http-check.log`

上述浏览器验证不包含真实平台账户端到端登录；真实服务通道的权限、身份和故障规则由隔离后端测试覆盖。源码尚未正式发布，生产页面仍使用原版本。后续执行见 [迁移与恢复说明](structure-requirements-removal.md)。
