# 方案附件正式发布记录

发布时间：2026-11-09T07:52:14.166379+00:00。正式入口：https://oa.hzmaijie.com:4433/maijie-mall/。

已发布商城前后端，支持普通方案、公司／个人模板的 Word 方案附件上传、预览、下载和引用移除。项目销售沿用图纸入口的教室归属：唯一教室直接打开，多教室选择后打开；产品销售归整份方案。桌面和手机均生效。按商城约定同时应用当前 App 尚未上线的其他更改，包含商品款式封面字段迁移 0073。

发布前最终镜像的 Django check、迁移遗漏检查及隔离 PostgreSQL 17 的 54 项后端测试通过，0 跳过；最终前端构建通过。打包后的前端通过 8 类附件浏览器场景，覆盖 1440×960、1920×1080、1024×768 和 390×844，含单教室直接打开、实际 doc/docx 上传和三页 PDF、刷新、只读、失败及冲突。浏览器使用隔离商城 API 和合成数据，没有在生产库写入测试方案或附件。

上线后商城前后端健康，正式 HTML 和入口／详情静态资源与候选镜像逐字一致，API 就绪 200、匿名访问 401。六条 Word 对象接口在正式后端解析成功；未登录的附件及通用媒体路径均被 401 拦截。正式镜像在临时目录内分别将真实 doc 与 docx 转成 PDF，并检查中文字体；没有通过实际用户身份在生产业务对象上执行上传测试。0073 已在服务切换前单独执行并核对应用状态，运行环境、权限、挂载、网络和其他容器 ID／镜像保留。

发布校验曾因原运行配置关闭自动迁移而回退；改为先单独迁移。之后权限校验脚本将媒体路径正确的匿名 401 误判为失败而回退，已将期望值修正为允许 401／403／404；另有一次 Compose 参数兼容检查未切换服务。最终发布和全部上线校验通过。过程记录保留在 /usr/local/mj_program_platform/.runtime/mall-word-release-20261109-073750/attempts/，保护回退没有倒退生产数据，新增可空字段可由旧镜像忽略。

数据库备份：/usr/local/mj_program_platform/backups/apps/maijie-mall/word-attachments-20261109-073750/database.dump；pg_restore 归档目录校验通过。

上传文件备份：/usr/local/mj_program_platform/backups/apps/maijie-mall/word-attachments-20261109-073750/media.tar.gz；归档共 15024 项，校验通过。

旧镜像备份：/usr/local/mj_program_platform/backups/apps/maijie-mall/word-attachments-20261109-073750/previous-images.tar；归档及 SHA-256 校验通过。源码快照：/usr/local/mj_program_platform/backups/apps/maijie-mall/word-attachments-20261109-073750/source.tar.gz。

发布机器运行记录：/usr/local/mj_program_platform/.runtime/mall-word-release-20261109-073750/deployed.json。回退镜像标签及受限运行配置仅保留在机器的 .runtime 中，不纳入 App 交付包。

截图来自最终候选构建与隔离 API（正式资源已核对相同）：[桌面](desktop.png)、[手机](mobile.png)、[桌面预览](desktop-preview.png)、[手机预览](mobile-preview.png)。
