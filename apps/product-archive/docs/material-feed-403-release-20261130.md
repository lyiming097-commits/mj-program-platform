# 生产排程物料目录 403 修复与正式发布

2026-11-30 15:49:29（北京时间）完成后端切换，15:50:20 完成首次完整目录同步，15:50:41 完成随后一轮增量同步。产品档案后端版本为 `material-feed-403-20261130-073105`，镜像 ID 为 `sha256:5dc9a6a1663a980f2388ffa6bab4b0237784dde6aab8b7a37d1318eb4d3d625c`。

## 根因与修复

正式物料接口在 Auth 验证服务身份后，只允许采购、仓储两个调用方，生产排程被拒绝为 `403 INTERNAL_SERVICE_FORBIDDEN`。工作区已有生产排程配套实现，但此前没有进入正式产品档案镜像。

本次以最新正式版本 `price-ignore-20261130-072445` 为基线，仅替换 `product_archive/internal_materials.py`。比对全部 207 个 Python 文件，其他文件一致；前端、生产排程、采购、Auth、门户及各 worker 镜像未更换。没有新增数据库迁移。

构建期间发现产品档案另一次发布已完成，因此废弃初始旧基线候选，重新冻结最新正式版本、备份并完成隔离回归；没有用旧候选覆盖新价格功能。实际切换持有平台发布互斥锁，容器比对确认仅 `mj_product_archive_backend` 变化。

## 内部接口契约

- 保留 `GET /api/internal/product-catalog/materials/`，允许 `procurement-management-backend`、`warehouse-management-backend`、`production-scheduling-backend`；每次请求在线核验 Auth 服务身份，未扩大其他目录接口权限。
- 生产排程取得 `catalogVersion`、`catalogCount`，沿用 `syncUntil`、签名游标、每页最多 500 条及目录变化重读规则。
- 生产排程行字段保持 `id、updatedAt、materialCode、materialName、materialSpec、unit、materialCategory、supplyType、deleted`，不含价格、来源工时和仓储专属科目。
- 沿用现有生产排程客户端和同步 worker，原失败记录正常重试完成；未清空同步历史或伪造成功状态。

## 正式数据验收

| 项目 | 结果 |
| --- | --- |
| 来源目录完整读取 | 31,716 条，正式服务身份请求返回 200 |
| 有效自制物料 | 11,778 条，与来源一致 |
| 待补单位 | 10,805 条，来源及本地单位均为空，不生成空单位 Item |
| 需核对 | 0 条 |
| 首次同步 | 新增 11,778 条来源目录，成功提交完整水位 |
| 随后增量同步 | 成功，新增／更新均为 0，无重复记录 |
| 后续自动同步 | 沿用 600 秒间隔，当前无活动失败运行 |
| 页面使用的目录查询 | 来源目录总数 11,778，第一页可序列化 20 条 |

产品档案 44 张业务表的数量及内容摘要保持一致；生产排程原有 44 条 Item 的内容摘要保持一致。执行任务仍为 2 条，工序目录和物料路线仍为 0，未生成生产任务、默认工序、路线或办理事实。

## 测试与上线检查

- 最终候选通过 12 项物料接口 PostgreSQL 测试，包含新增的每页真实鉴权调用链、缺凭据、错误凭据、其他服务越权及身份不匹配检查。
- 生产排程现有镜像通过 14 项 PostgreSQL 同步及并发回归，覆盖失败续传、租约、重复同步、本地单位和原工艺保护。
- 两 App 隔离 HTTP 联调通过首次全量、重复全量、增量三轮；49 次读取对应 49 次 Auth 协议校验，每页不超过 500 条。隔离 Auth 为测试夹具，正式服务身份另外完成受控只读核验。
- 正式生产排程身份读取物料为 200，读取未授权产品目录仍为 403；公网内部物料路由为 404。
- 正式前端入口为 200，目录用户接口与统一预览匿名请求为 401。没有使用真实用户会话提交业务，也没有将这些检查表述为已登录浏览器全流程验收。
- manifest（含 Secret 文件）、生产发布配置预检、健康检查及 `migrate --check` 通过；前端没有改动或重新构建。

证据：[测试、接口和数据核对](evidence/material-feed-403-20261130-073105/)。

## 备份与回退

备份位于 `backups/apps/product-archive/material-feed-403-20261130-073105/`，已核验 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。包含两端同步前数据库、最新正式基线数据库、约 8.5GB 原附件、正式及候选镜像、源码和私有运行配置。数据库通过完整 `pg_restore --file=/dev/null` 解析，附件及镜像通过归档完整读取，SHA-256 见 `backup-checksums.json`。

回退仅恢复 `backend-before.private.json` 对应的产品档案后端镜像，并同步恢复该后端的 manifest、运行时镜像引用；不回灌旧数据库、不删除已同步目录。回退后物料读取会重新被拒绝，现有 worker 保留目录并明确提示失败。私有运行资料不作为公开附件分发。

本次关闭 `PS-MATERIAL-FEED-RELEASE-001`，无新增技术债务。单位、工序、路线及工时仍需业务人员维护，不属于本次接口修复；不恢复自动排程或自动下达。

[正式生产排程](https://oa.hzmaijie.com:4433/?app=production-scheduling) · [统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)
