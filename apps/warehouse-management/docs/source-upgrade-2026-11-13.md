# 仓储源码升级：2026-11-13

本次使用服务器收到的 `program_resource/warehouse-management-source-20261113.zip`。SHA-256 为 `deee498f66a9bde01bff458324436238c9935818d155dbcc076fb449340b2dd5`。包内的本地采购对接、演示数据记录不代表本服务器已启用这些配置。

## 版本和数据保护

- 导入 1,265 个源码文件，新增 115、更新 72；保留服务器原有的 8 个物料导入、安装记录和预览验证文件，并合并相关说明。
- 保留统一预览 HMR、前端 Docker 构建辅助文件，以及 worker 的 `DJANGO_DEBUG=0`。后台与 worker 使用同一个独立版本镜像。
- 后台候选镜像：`mj_program/warehouse-management-backend:warehouse-upgrade-20261113-072530`。
- 正式前端镜像：`mj_program/warehouse-management-frontend:warehouse-feedback-20261113-080240`，已包含[侧栏焦点修复](sidebar-focus-2026-11-13.md)和[候选加载提示修复](picker-loading-fix-2026-11-13.md)，与 `warehouse-focus-20261113-080641` 指向同一镜像。用户确认后，已于北京时间 2026-11-13 16:23:44 从 `warehouse-release-20261103-085246` 切换，见[正式发布记录](frontend-publication-2026-11-13.md)。
- 沿用现有门户入口、数据库卷、网络和 Secret；不变更 Auth、Portal、根 Compose 或网关源码。
- 基线为 152 条分类、32,284 条物料（32,279 启用、5 停用），空单位、无待归类；公司、库存、流水、单据和采购绑定均为空。此次不导入或初始化业务数据。

正式后台与 worker 已于北京时间 **2026-11-13 15:48:25** 完成升级，四个仓储服务均健康；正式迁移后的原 63 张业务表摘要一致，新增 8 张表为空，正式前端及 PostgreSQL 容器未重建。

生产 HTTP 已确认健康接口 200、匿名物料接口 401、四个新增内部接口匿名访问 403、受保护预览入口匿名访问 401。

## 必要修正

- 为新增采购成品入库及生产关联补齐公司归属路径，维护工具识别新增领料追溯模型；原有保留事实、外部引用阻断、事务和开发环境限制继续生效。这些维护命令不在正式库执行。
- 库存可用量增加业务预留扣减后，停用公司等不可办理范围不再触发低库存告警；既有库存及流水不改变。
- 更新模型数量断言至 62 张业务表、9 张采购协同表。历史迁移测试固定完整的历史迁移边界，避免新增依赖提前应用被测试的迁移。

## 验证证据

验证目录为 `.runtime/warehouse-upgrade-20261113T072530Z/`。具体部署状态和镜像 ID 另见 `source-install.json` 及备份目录内的 `precutover/result.json`。

- Python 3.11 后台镜像及 Node.js 22 前端镜像构建；前端 356 项单元测试通过。
- 正式数据库备份恢复至独立 PostgreSQL，15 个新增迁移全部通过；原有 63 张业务表按原字段逐表摘要一致。
- `backend-tests-validated.log`：586 项 PostgreSQL 回归，584 通过、2 项采购真实联调驱动按条件跳过；后台检查、迁移一致性、3 项 Python 3.11 维护脚本测试及遮罩检查通过。
- `ui-old-report.json`、`ui-new-report.json`：旧正式前端与新版前端分别连接隔离的新版后台，在 1440×960、1024×768 检查六页、刷新、物料分页、编码及名称搜索、分类和停用展示；没有业务写请求。
- `screenshots/warehouse-new-*.png` 为新版截图。浏览器使用隔离身份及正式备份副本，数据库强制只读；这些截图不代表已完成真实用户的生产登录验收。
- 统一预览 HMR 检查使用 `wss`、4433 端口及仓储专用路径。生产预览资格与业务权限不因本次升级放宽。
- 两项采购真实联调驱动测试需要采购应用配套驱动，未启用；本次不创建采购绑定。

## 备份和恢复

备份位于 `backups/apps/warehouse-management/upgrade-20261113T072530Z/`，底层为 UUID `b6a8a116-d267-4755-b300-758729d7750b` 的 `/dev/sda` XFS 新盘。包括原源码、运行配置、旧镜像、数据库备份与校验值；切换窗口另存冻结数据库及数据摘要。

失败时恢复对应源码、配置和镜像，保留数据库卷。数据库恢复须核查后续写入和业务引用后单独决定，不自动覆盖正式库。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=warehouse-management>。正式地址继续为 `/warehouse-management/`，业务 API 为 `/api/warehouse-management/`。
