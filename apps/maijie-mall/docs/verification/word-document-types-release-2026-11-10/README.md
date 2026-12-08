# 方案申报书／建设方案正式发布

发布时间：2026-11-10T10:15:24+08:00（Asia/Shanghai）。[正式商城入口](https://oa.hzmaijie.com:4433/maijie-mall/)。

商城前后端已同步发布，原「方案附件」拆为「方案申报书」「建设方案」，独立计数及保存，沿用 Word 上传、PDF 预览、下载和移除。普通方案、公司／个人模板、项目／产品销售、桌面及手机均适用。旧的未分类文件默认归入方案申报书。分类能力接口已发布，两个入口可正常显示上传控件；旧接口兼容检查的红色误报修正一并上线。

发布前核对了上次发布后的全部商城运行源码，变更仅涉及本次文档分类与提示修正，共享依赖未变化。最终前后端镜像构建通过，保留原钉钉应用、API 同源设置和服务运行配置，无数据库迁移。

最终后端镜像在隔离 PostgreSQL 17 中通过 55 项测试，0 跳过，Django check 及迁移遗漏检查通过。最终打包前端通过 10 类浏览器场景，包含六种方案／模板与销售业务组合、1440×960、1920×1080、1024×768、390×844；验证实际 doc/docx 上传、三页 PDF 预览、刷新、版本／模板保存、复制／改名教室、只读、失败重试、移除隔离、草稿冲突及兼容检查无红色误报。使用隔离商城 API、合成账号和文件，没有在生产方案上写入测试附件。

上线后前后端健康，公网就绪接口 200，匿名鉴权 401。正式 HTML、入口和方案详情资源与候选镜像逐字核对一致；正式后端的附件接口解析正确，分类、原文件和预览接口对匿名请求返回 401。正式镜像在临时目录内实际完成 doc/docx 转换并核对中文字体。运行配置保留，迁移应用状态未变化，其他运行容器无变化：True。

证据：[上线检查](checks.json) · [55 项后端测试](backend-tests.log) · [10 类浏览器结果](browser-results.json) · [桌面](desktop.png) · [手机](mobile.png) · [建设方案桌面](construction-desktop.png) · [建设方案手机](construction-mobile.png) · [Word 预览](desktop-preview.png)。截图使用最终发布包与隔离 API，正式静态资源已核对相同。

发布前备份并验证了数据库、附件、回退镜像和源码：

- 数据库：`/usr/local/mj_program_platform/backups/apps/maijie-mall/word-types-20261110-020316/database.dump`，pg_restore 归档目录校验通过。
- 附件：`/usr/local/mj_program_platform/backups/apps/maijie-mall/word-types-20261110-020316/media.tar.gz`，归档 15339 项并验证可读。
- 回退镜像：`/usr/local/mj_program_platform/backups/apps/maijie-mall/word-types-20261110-020316/previous-images.tar`。
- 源码：`/usr/local/mj_program_platform/backups/apps/maijie-mall/word-types-20261110-020316/source.tar.gz`。

备份 SHA-256 见检查记录。机器运行及回退信息保留在 `/usr/local/mj_program_platform/.runtime/mall-word-types-release-20261110-020316`，受限运行配置不进入 App 交付包。
