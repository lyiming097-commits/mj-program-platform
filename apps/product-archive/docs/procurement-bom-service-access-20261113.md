# 采购产品目录与 BOM 服务授权修复（2026-11-13）

已于 2026-11-13 16:39（北京时间）正式发布。采购后端读取产品目录、BOM 时原先返回 403，原因为产品档案的 `PRODUCT_ARCHIVE_CATALOG_ALLOWED_SERVICES` 未包含 `procurement-management-backend`。物料接口使用单独白名单，所以此前物料同步正常。

本次仅在产品档案 manifest 的目录白名单中追加采购服务，保留原有 8 个服务。产品创建白名单仍为 `dev-management-backend,maijie-mall-backend`。业务代码、前端、账套、业务岗位与数据库结构均未变更。

## 发布与回退

取得平台部署锁后核实新盘：底层为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。备份及证据位于：

`backups/apps/procurement-management/bom-service-config-20261113-083644/`

其中保存原 manifest、运行配置、私有容器参数、产品档案数据库和当前镜像。数据库备份为 `product-archive.dump`，已用 `pg_restore --list` 检查。

平台生成器核对运行配置差异仅为该环境变量，注册表和网关配置不变。只重建 `product-archive-backend`，固定原线上镜像 `mj_program/product-archive-backend:procurement-material-api-20261113-072937`，镜像 ID 为 `sha256:b036b4ce48933798b4f0bc4145ca9cd691baf6d6614ae2b0d6003c01331a4aca`。迁移、同步建表、静态文件收集保持关闭，没有构建工作树代码；其他容器 ID 均保持不变。

若需要回退，在平台部署锁内恢复备份的 manifest 和运行配置，再用 `rollback.private.json` 仅重建产品档案后端；不恢复数据库或删除数据卷。本次部署脚本在发布验证失败时会自动执行上述回退。

## 验证

| 检查 | 结果 |
| --- | --- |
| 平台 manifest 和 Secret 检查、产品档案后端检查 | 通过；22 个 manifest 校验通过 |
| 采购真实服务凭据读取产品目录 | 成功；自制设备分类共 123 条，首屏返回 30 条 |
| 按产品 ID 和金蝶代码读取同一真实 BOM | 产品 47，金蝶代码 `9.1.12.0160`；465 个节点、5 层结构，两种查询的修订号、层级及物料明细一致 |
| 采购 BOM 管理列表、详情读取链路 | 均为 200；详情 465 行，物料同步状态 `ready`，质量问题为空 |
| 正式物料接口 | 正常返回 |
| 缺失或错误内部服务凭据 | 产品、BOM、物料接口均返回 403 |
| 采购服务创建产品 | 空请求在服务授权阶段返回 403，没有获得创建权限 |
| 正式 HTTPS 健康与登录保护 | 产品档案、采购健康接口均为 200；采购 BOM 未登录访问为 401 |

验证使用真实上游 API 和生产数据的只读查询。采购列表、详情视图在独立管理命令进程中使用隔离的岗位上下文，SQL 事务设为只读；没有伪造线上登录会话或分配岗位，未宣称完成真实用户浏览器验收。

发布前后产品数 1,007、BOM 数 64、BOM 节点数 7,719、迁移记录 102 均一致。采购账套、任务、订单、业务岗位与应用权限规则仍为 0，物料仍为 3,118 条。证据见 `configuration-diff.json`、`verification.json`、`product-state-before.json`、`product-state-after.json`、`https-verification.json` 和 `published.json`。
