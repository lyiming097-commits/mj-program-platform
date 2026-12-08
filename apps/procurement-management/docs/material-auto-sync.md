# 物料自动同步

产品档案维护来源物料，采购保存稳定的本地 Item 引用。`0014_material_auto_sync` 增加两张同步表，并把主档及业务行快照的规格字段扩展至 500 字符；`0015_remaining_material_specs` 补齐装配目标与供应商协议的规格字段。迁移不回写历史业务内容。实际结构见 `procurement-tasks-implemented.dbml`。

## 调度与来源

`procurement-management-material-worker` 复用后端镜像、采购数据库和采购后端内部服务身份，等待后端就绪后运行；不连接产品档案数据库。内部凭据经 manifest 的 `auth.internalService.additionalServices` 挂载，不新增 Auth 身份。该字段要求同步更新本次随附的平台清单生成器。

首次运行全量同步，此后每 300 秒增量，每 24 小时全量对账。每页默认 500 条，每轮固定 `syncUntil`，按 `(updated_at,id)` 分页；增量从上次完成时间回看 5 分钟，以全量对账补偿并发提交或来源时间异常。它是最终一致同步，不能把更新时间游标视为数据库提交序列。

产品档案 `GET /api/internal/product-catalog/materials/` 只允许采购内部服务身份；支持 `materialIds`、`updatedSince`、`syncUntil`、`cursor`、`limit`。响应为 `items/syncUntil/nextCursor`，包含软删除墓碑。每项仅包含稳定 ID、更新时间、编码、名称、规格、单位、分类、供给类型和废弃标志。物料读取强制新鲜请求，不接受过期缓存写入。

## 更新与冲突

- 同编码、同单位且未绑定其他来源时复用原 UUID；来源编码或单位改变、同编码异单位、来源归属冲突会阻断相关新拆料。
- 来源维护名称、规格、供给类型和启用状态；品牌、系列等采购字段及复用物料的原 kind 保留。新组件映射为半成品，其余为物料；自制/外购/委外分别映射 make/buy/outsource。缺单位或供给类型无效时记录质量错误，不猜测默认值。
- 废弃物料禁用已绑定 Item；不存在本地 Item 的墓碑只保存绑定状态。恢复时复用原 ID 或首次创建。分页遗漏或服务失败不删除、不批量禁用物料。
- 已观察和已应用版本分别记录；旧来源版本不能覆盖新版本。同步有数据库互斥、任务租约、逐页事务和断点游标；网络或数据库失败保留最后成功页，数据质量错误逐条记录后继续。
- 手工导入不能覆盖已绑定物料的来源字段。历史采购单、拆料、生产与库存事实继续使用原快照。

## 拆料和页面

BOM 详情和导出 GET 始终只读。预览、生成、确认三个 POST 先验证原业务权限，再在业务锁之外读取来源和同步物料；提交时重新校验权限、行版本、物料绑定、库存及来源签名。任务拆料读取时，`deleted=true` 或 `materialStatus=废弃` 的节点连同全部下级排除，包括仍启用的子件；其余节点沿用原来源路径和展开数量。过滤在按 BOM 同步及库存读取之前完成，新快照仅保存有效结构；全部排除按无有效 BOM 阻断。后台物料同步仍接收废弃墓碑，历史快照和执行记录保持原值。同步失败、身份冲突、过滤后仍遇到物料禁用或过期 BOM 均不能确认。本次规则与验证见 [废弃分支排除](bom-deprecated-branches-20261116.md)，正式发布状态以该记录为准。

详情与预览的 `materialSync.status` 为 pending、ready、blocked 或 unavailable；包含问题列表与最近整轮同步时间。独立 BOM 清单管理前端及其详情轮询已于 2026-11-14 移除（待正式发布），后端只读详情、导出、同步 worker 和任务内拆料继续保留。任务内拆料仍显示来源和同步状态。冲突应回到产品档案核对；本轮不提供重新绑定或绕过确认的界面。

## 运行与排障

以下命令在已加载本 App 数据库和 Secret 的后端环境执行：

```bash
python manage.py sync_product_archive_materials --dry-run
python manage.py sync_product_archive_materials
python manage.py sync_product_archive_materials --full
python manage.py sync_product_archive_materials --watch --interval 300
```

`--dry-run` 仅读取全量来源并报告数量，不创建同步状态、不写主档。`--full` 在当前续传轮次完成后可再次执行；已有未完成轮次优先续传。

`material_sync_states` 保存 checkpoint、分页窗口、cursor、counts、last_success_at 和 last_error。`material_sync_bindings` 保存来源 ID、本地 Item、观察/应用版本、来源快照、状态和冲突原因。worker 输出每轮结果；心跳文件 `/tmp/procurement-material-sync.heartbeat` 用于容器存活检查，来源故障在状态表和日志中报告，下个周期重试。

开发启动时重新生成开发运行时，再在现有开发 Compose 组合下启动 `procurement-management-material-worker`；使用采购 `compose.dev.yaml` 的源码挂载。worker 不使用 runserver 自动重载，修改同步 Python 代码后只重启该 worker。修改 manifest 后重新生成运行时并重建该 worker。生产部署与生产导入需另行安排。

## 验证

后端同步、BOM 与接口测试覆盖复用、幂等、增量续传、删除恢复、冲突、失败阻断及长规格；PostgreSQL 测试验证并发和业务事务外的远程请求。前端浏览器回归覆盖独立入口撤下、旧地址沿用未知路径处理，以及桌面/手机任务内拆料。

```bash
CHROMIUM_PATH=/path/to/chromium PROCUREMENT_TEST_EVIDENCE=/path/to/evidence node --test tests/bom-management-removal.browser.test.mjs tests/bom-layout.browser.test.mjs
node tests/material-sync.live.mjs
```

在采购前端目录运行。live 脚本使用开发登录，只查询 `127.0.0.1:18081` 的 BOM 和物料状态，不创建采购业务单据。

## 2026-10-28 开发验收记录（历史独立页面）

- 开发库已应用 `0014`、`0015`。首次全量读取 510 条来源记录，创建 500 个有效物料，保留 10 条废弃墓碑；无资料冲突。原有 286 个采购 Item 保留。
- `DEMO-PA-P-000001` 的 10 行物料全部按来源 ID 匹配，`materialSync=ready`，`qualityIssues=[]`，原来的 10 条缺失提示消失。
- 开发 worker 重启后为 `running healthy`，增量运行完成且 `last_error` 为空。重启前后 Item 均为 786、绑定均为 510、同步审计均为 500，无重复建档或审计。
- 采购后端隔离 PostgreSQL 全套 168 项通过；补齐装配及协议长规格迁移后，再运行同步、并发、拆料、来源客户端和供应商相关 48 项，全部通过。产品档案内部接口相关 44 项在 SQLite 与隔离 PostgreSQL 均通过。
- 前端单元测试 129 项、同步浏览器测试 2 项、真实 Django 浏览器回归 8 项通过，构建通过；保留既有大包体积提示。回归同时修复了根组件 Toast 使用备用实例和 BOM 预览状态更新重复请求，审批测试显式指定账套以隔离个人偏好。
- `18081` 实际页面验证刷新、连续停留 31 秒无重加载、1440×900 和 390×844 无页面横向溢出。截图保存在 `docs/evidence/material-auto-sync/bom-1440.png`、`bom-390.png`。
- 平台清单与脚手架相关 54 项完成（3 项可选检查跳过）；两端 Django check、迁移一致性检查通过。`appctl.py check --skip-secrets` 校验 21 个 App 清单通过，未在此检查本机 Secret 文件。

此次仅在本地开发容器应用迁移并运行同步 worker，没有生产部署或生产数据导入。
