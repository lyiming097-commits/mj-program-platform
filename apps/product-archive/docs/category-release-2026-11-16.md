# 产品分类独立发布（2026-11-16）

发布时间：2026-11-16T16:15:27.801510+08:00（北京时间）。用户明确要求仅部署分类修复，价格修改的新改动暂不发布。正式版本：`categories-20261116-075657`，产品档案前后端均已健康运行。

## 发布范围

- 以实际线上镜像及其归档源码为基线提取分类修复。前端只修改 `ProductArchiveWorkspace_web.vue` 与 `ProductArchiveSystemSettingsPage_web.vue` 中的分类逻辑和界面；后端只替换 `product_archive/views.py` 中的分类读取、保存、并发及权限检查。
- 重新构建基线的 33 个前端文件与实际线上编译文件逐字节一致；24 个价格相关前端源文件保留原版本。后端最终镜像的 185 个 Python 文件中仅上述 views 文件变化，函数差异限定在 4 个分类相关函数。
- 价格修改的新备注、筛选、编辑等工作区改动未纳入发布；既有线上价格功能保留。工作区中的未发布代码继续保留，后续不能直接用全量工作区覆盖这次独立发布基线。
- 不新增数据库迁移，不导入、删除或改写生产分类及产品数据。分类业务规则与原权限保持生效。

## 验证

- 独立发布源码的 10 项浏览器测试通过；最终后端镜像在隔离 PostgreSQL 17 上运行 52 项测试全部通过，包含真实并发读写。
- 最终生产编译镜像在回环地址通过连续新增、改名及连续版本号检查，全部 API 使用隔离 mock。Django 检查及迁移一致性检查通过。
- 正式前后端容器健康；公网入口和深层路径返回对应发布 HTML，全部编译资源与镜像字节一致，入口禁缓存规则及匿名 API 的 401/403 登录保护保持生效。
- 切换前后核对分类、产品、配置修订、权限组、价格及迁移表的数据摘要一致。其他平台业务容器身份及镜像保持不变。

首轮公网核验因服务器默认 Python 缺少 HTTPS 支持而触发镜像自动回退；服务健康和数据摘要检查当时均通过。确认旧镜像健康后，使用支持 HTTPS 的应用虚拟环境完成公网预检并重新发布，最终全部通过。首轮记录保留在 `evidence/first-attempt-status.json`，没有恢复数据库。

## 备份与回退

备份目录：`backups/apps/product-archive/categories-20261116-075657/`。备份和切换前确认实际存储为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。数据库 custom-format 归档通过 `pg_restore --list`；附件归档通过 gzip 与 tar 校验，两个旧镜像、旧源码、独立发布源码及私有运行配置均已保留。

必要时在平台发布锁内使用本目录 `rollback.private.json` 恢复产品档案前后端旧镜像，核对健康与网关，并同步这两个服务的镜像引用。此次无新迁移，通常无需数据库回灌；不要用全库恢复覆盖发布后业务写入。

证据：`evidence/publication-status.json`、`baseline-scope-verification.json`、`price-source-hashes.json`、`backend-image-scope.json`、`browser-tests.log`、`backend-tests.log`、`compiled-smoke.json`、`business-before.json`、`business-after.json`、`public-verification.json`。

正式入口：<https://oa.hzmaijie.com:4433/product-archive/>。已打开的页面刷新后使用新分类逻辑。
