# 公司模板共享附件正式发布

发布时间：2026-11-12T08:55:21.672948+08:00（Asia/Shanghai）。[正式商城入口](https://oa.hzmaijie.com:4433/maijie-mall/)。

公司模板的效果图、系统拓扑、强电接线图、弱电接线图、方案申报书、建设方案已统一归属模板；切换任何教室、未选择教室及没有教室时均可使用。个人模板、普通方案维持原有附件归属及入口。前后端已同步发布，新契约启用后公司模板恢复按原业务权限编辑。

发布前对比上次线上源码，所有未应用差异均为本次共享附件实现、保存兼容及其回归，无其他业务源码、依赖或运行配置变化。复用现有后端依赖层并复制完整当前商城源码构建镜像；前端按原钉钉应用和同源 API 参数完整构建。没有数据库字段变更、迁移或文件搬运。

最终后端镜像在隔离 PostgreSQL 17 通过 60 项测试，0 跳过；包含草稿真实行锁并发、旧数据归并、清空不复活、跨范围复制套用、Excel 替换、权限和附件访问。Django check 和迁移遗漏检查通过。11 项前端单元测试通过。最终前端镜像通过 12 类浏览器场景，覆盖两种销售类型的普通方案、公司和个人模板，1440×960、1920×1080、1024×768、390×844；实际 doc/docx 上传、三页 PDF、图纸上传预览移除、刷新保存、空模板、只读及冲突均通过。测试使用隔离数据和文件。

正式前后端健康，公网就绪接口为 200，匿名业务请求为 401。正式 HTML、入口及方案详情静态资源与候选镜像逐字一致，后端全部 Python 源码指纹一致，迁移状态未变化，其他运行容器未变化。使用已有管理员身份投影，在数据库强制 READ ONLY 事务内检查现有公司及个人模板的详情契约和附件能力，确认公司模板返回 attachment_scope=template、共享字段和 company_template_shared_attachments=true；原始模板数据未被读取转换改写。此内部契约检查只替代会更新 last_seen_at 的身份解析，不等同于浏览器登录生产写入回归；实际上传、保存和冲突链路由最终镜像隔离回归验证，未向生产模板写入测试附件。

证据：[上线检查](checks.json) · [60 项后端测试](backend-tests.log) · [12 类浏览器结果](browser-results.json)。最终镜像截图见本目录；生产静态资源已核对一致。

发布前备份并校验数据库、完整附件、回退镜像和源码，SHA-256 见上线检查：

- 数据库：`/usr/local/mj_program_platform/backups/apps/maijie-mall/company-attachments-20261112-004424/database.dump`，pg_restore 归档目录校验通过。
- 附件：`/usr/local/mj_program_platform/backups/apps/maijie-mall/company-attachments-20261112-004424/media.tar.gz`，完整 gzip/tar 遍历校验通过。
- 回退镜像：`/usr/local/mj_program_platform/backups/apps/maijie-mall/company-attachments-20261112-004424/previous-images.tar`，两份镜像 manifest 校验通过。
- 源码：`/usr/local/mj_program_platform/backups/apps/maijie-mall/company-attachments-20261112-004424/source.tar.gz`。

受限运行配置和回退脚本保存在 `/usr/local/mj_program_platform/.runtime/mall-company-attachments-release-20261112-004424`，不进入 App 交付包。
