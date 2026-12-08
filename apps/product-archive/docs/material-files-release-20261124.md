# 生产资料与开发资料附件正式发布（2026-11-24）

2026-11-24 17:59（北京时间）正式发布完成。用户确认预览后明确要求部署，仅切换产品档案前后端；发布版本为 `material-files-20261124-175148`。

## 页面与附件

- “开发版本”名称为“生产资料”；列表继续隐藏“原理图”列，详情恢复原理图，沿用字段查看权限。
- 生产资料新增“测试文件”附件字段。
- 紧接生产资料新增同级“开发资料”页签，包含“开发资料”附件字段。
- 两个字段分别支持多选上传、下载、移除、保存与取消；每字段最多20个附件，单文件不超过30MB。上传中阻止保存、取消与关闭；失败或保存冲突保留草稿。
- 桌面调整，手机入口和表单保持原有行为。两个附件字段不进入 Excel 导出。

## 数据与权限

生产数据库已应用 `0089_product_material_files`。附件元数据保存于现有产品 JSON，实体文件使用独立的产品及字段路径；没有新增表或列。

新字段加入现有域启用配置；系统管理员默认可编辑，普通权限组默认隐藏，已配置选择保留。其他人员按既有字段权限管理入口配置。上传、保存、下载和清理均检查产品范围及字段权限，继续使用签名文件访问、产品 revision 与操作审计。权限接口已声明新附件能力，预览中的待启用提示不再出现。

## 发布基线与备份

- 前端基于生产版本 `production-materials-20261124-171435` 的冻结源码，只加入本次页面和附件改动。
- 后端基于实际运行的 `commodity-20261123-008` 镜像，只覆盖 `views.py`、`file_cleanup.py`、`development_version_fields.py`、新迁移及附件测试；已发布的商品归属和价格逻辑保留。
- 两个镜像均为 `mj_program/product-archive-<frontend|backend>:material-files-20261124-175148`；运行参数、网络、Secret 绑定和附件卷保持一致。manifest 与 runtime 配置的目标镜像引用已同步。
- 发布文件及备份：`backups/apps/product-archive/material-files-20261124-175148/`。写入前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`，实际位于指定新盘。
- `previous/database.dump`、`previous/cutover-database.dump` 为发布准备及切换前 PostgreSQL 备份，均已验证目录可读；`attachments.tar.zst` 保存附件，`images.tar.zst` 保存原前后端镜像；源码、容器配置与回滚 compose 一并留存。
- 通用备份入口被其他应用未兼容的 manifest 配置校验阻断，因此通过实际生产 PostgreSQL 容器执行原生 `pg_dump -Fc` 与 `pg_restore --list`，没有修改该应用配置。

## 验证结果

- 候选后端在隔离 PostgreSQL 上执行 HTTP 合约、开发版本及附件测试：67项通过。修正了新测试中直接关闭流响应导致测试事务连接被关闭的问题，改为消费流响应。
- 在隔离 PostgreSQL 恢复生产备份后执行迁移：仅新增0089，逐项验证域字段、权限组和 revision 变化；36张业务表内容哈希一致。Django检查及模型漂移检查通过。
- 正式前端使用 `scripts/frontend-release.py build --app product-archive --env-file server.env.docker --source-root <冻结源码>` 构建，发布前再次执行同一配置预检。
- 正式构建浏览器验证通过1440、1024、受限权限及390手机场景，包含原理图详情、多附件保存与重开下载。全部业务请求为隔离 mock，未创建生产测试记录。候选源码的列配置和导出测试11项通过。
- 上线前后36张业务表哈希一致；权限迁移与预期逐项匹配，迁移计划为空。
- 前后端健康，重启数为0；140个其他运行容器的ID与镜像未变化。
- 公网首页、index及深层路由返回实际候选 HTML 且带 `no-store`；33个编译资源逐个哈希校验通过；匿名业务、附件上传及清理入口返回401/403，健康接口200；前端及网关 Nginx 配置检查通过。

证据位于发布目录的 `evidence/`：`publication-status.json`、`public-verification.json`、`backend-validation.json`、`compiled-smoke.json`、`backup-verification.json`、`source-scope-proof.json` 及对应日志。

## 回滚

`frontend-rollback.private.json`、`backend-rollback.private.json` 保存原镜像和实际运行配置，`publish.py` 在发布失败时自动恢复服务镜像。0089只追加兼容的权限配置，代码回滚不自动覆盖实时数据库，避免覆盖上线后的业务操作；数据库恢复须按实际故障范围另行处理。

正式入口：https://oa.hzmaijie.com:4433/product-archive/
