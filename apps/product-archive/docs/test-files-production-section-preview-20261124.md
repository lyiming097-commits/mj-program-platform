# 测试文件归入生产资料（2026-11-24）

根据用户截图修正详情中的字段层级：测试文件位于生产资料卡片内、原理图下方。独立测试文件卡片及侧边导航项已合并到生产资料；开发资料保持同级模块。

产品列表、资料维护、生产资料详情、编辑表单及关联产品详情统一这一层级。列表的测试文件列继续保留，列设置中归入生产资料；从附件列点击仍定位测试文件字段。上传、保存、下载、取消、字段权限和既有附件数据沿用原实现。

仅有测试文件查看权限而无开发版本查看权限时，生产资料区块仍显示该字段。手机页面不新增资料入口或字段。此调整仅涉及前端，无后端或数据库迁移。

2026-11-24 18:08（北京时间）用户确认后已正式发布。前端版本为 `test-files-nested-20261124-180634`；后端保持 `material-files-20261124-175148`，数据库迁移仍为0089。本次无后端或数据库变更。

预览入口：https://oa.hzmaijie.com:4433/__preview/start?app=product-archive

验证：生产配置构建通过；开发版本与附件浏览器10项、列配置与导出11项通过。补充核对产品列表、资料维护及仅有测试文件权限的展示。所有测试采用 mock API，没有改动生产业务数据。

日志：`.runtime/product-archive-testfiles-nested-*.log`；截图：`.runtime/product-archive-testfiles-nested-evidence/production-materials.png`、`schematic-details.png`。

## 正式发布验证

- 从实际生产版本 `material-files-20261124-175148` 的冻结源码构建，只覆盖7个本次界面文件及2个相关测试文件。
- 通过 `scripts/frontend-release.py build --app product-archive --env-file server.env.docker --source-root <隔离源码>` 构建，发布前配置预检通过。
- 正式构建在1440、1024、受限权限及390手机场景验证通过；检查测试文件在生产资料内、独立卡片及导航移除、查看与编辑层级一致、多附件保存重开、原理图详情保留。浏览器请求使用隔离 mock。候选列设置与导出测试11项通过。
- 备份目录：`backups/apps/product-archive/test-files-nested-20261124-180634/`，写入前确认指定新盘挂载。数据库备份经 `pg_restore --list` 验证；现用前端镜像、源码和实际部署配置留存，提供回滚配置。
- 前端镜像运行配置保持一致；切换后前端健康且重启数0，后端、数据库及其他容器未变化。
- 公网首页、index与深层路由匹配候选 HTML，均带 no-store；33个编译资源逐个哈希通过；匿名业务接口401/403，前端和网关 Nginx 检查通过。
- manifest 与 runtime 的前端镜像引用已同步；无关工作区修改保留。

发布证据：上述目录的 `evidence/publication-status.json`、`public-verification.json`、`compiled-smoke.json`、`source-scope-verification.json`、`backup-verification.json`、`final-health.json`。

正式入口：https://oa.hzmaijie.com:4433/product-archive/
