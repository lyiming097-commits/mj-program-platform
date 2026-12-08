# 合作设备价格字段归并到 BOM

2026-11-27 17:48:08（北京时间）已正式发布，前后端版本 `cooperative-bom-unify-20261127-093153`，配套迁移0091及0092已执行，见[正式发布记录](cooperative-bom-unify-release-20261127.md)。按用户最终要求，合作设备和自制设备使用相同的标准价格字段、审批及接口；合作设备新建默认 `a0Factor=1`，此时 A0 精确等于 BOM，不对这一段向上取整。例：BOM `18250`／`1234.56`，A0 即 `18250`／`1234.56`。A1 及后续价格链沿用原规则。

## 字段与接口

原表格的“A0基础价”和“修改后A0基础价”是同一个 `priceInfo.a0Base` 的前后对照列，没有第二个独立存储的价格字段。发布前生产 76 条合作设备包含这个 JSON key，BOM 均为空；它不是独立数据库列。本次已将76条金额迁入BOM并删除当前产品旧key，剩余0条；原审计证据保留。字段定义、域配置、权限组及表格偏好中无该 key，其他应用源码没有引用它。

本轮移除两列及卡片摘要；前端计算、旧价格工作区快照、价格冲突基线与权限判断不再依赖它。产品列表、详情、新旧价格流程、版本发布和内部产品目录／商城价格查询统一使用 BOM 及系数；客户端不能再写入独立来源，当前价格响应不返回旧 key。

实时计算器只计算标准 BOM 链。BOM 为空或系数为零／缺失时不再回退独立价格。合作设备系数非 `1`、其他产品域及 A1 后续仍沿用既有公式与分档取整。新建合作设备缺失／空系数时默认 `1`，显式保存的系数不被重置；普通编辑已有档案也不补缺失系数。选入新流程且原 BOM 为空、具备对应权限时，仅草稿 `after` 初始化系数 `1`，`before` 保留原值。

旧审计及已经发布的不可变 JSON 保留原始证据。读取旧价格版本或流程快照时，由后端单一兼容入口转换为标准 BOM 与系数结构，前端无需识别旧 key。普通保存遇到遗留 payload 时先保护并转换原价，再清理该 key；实时计算没有独立来源回退。

## 数据迁移

`0092_cooperative_a0_to_bom` 在一个事务内锁定当前仍含旧 key 的产品：

1. 将原独立 A0 金额复制到 `priceInfo.bomPrice`。
2. 将 `a0Factor` 设为 `1`，删除当前产品中的 `a0Base`。
3. 使用冻结的迁移前后计算规则逐项校验全部自动价相等，保留正式 `a1Approved` 与其他字段。
4. 新增每产品真实维护审计和 BOM 变化记录／说明，不改写旧历史。

无旧 key 时不重复写入。非合作域的有价来源、非法金额、不同值的已维护 BOM、受影响产品的未完成旧草稿／提交／新流程均阻断整批迁移；中途任一审计失败整批回滚。不做无条件反向迁移，回退须使用上线备份和迁移 before/after 审计，先核对没有后续维护。

发布前只读核查确认76条待迁产品无在途流程，合作设备无既有价格发布快照需要改写。正式迁移已完成：1086条产品的全部自动价及A1手工价保持一致，其中76条迁移、1010条产品保持原样；新增维护审计、BOM变化及说明各76条，原历史及无关表不变，见[生产迁移汇总](evidence/cooperative-bom-unify-20261127/production-migration.json)。原导入来源及 2026-11-20 价格纠正审计保留，见[当时的正式完成记录](../../../docs/audits/cooperative-equipment-20261120/a0-correction-completed.md)。

## 验证与发布状态

正式发布验收：候选后端镜像在无网络、无生产Secret挂载环境重跑213项全部通过；原正式编译入口的6项浏览器验证全部通过，其余18项未选，未注入源码或操作生产业务数据。全量1086条价格验证、76条真实详情／列表／内部目录序列化及上线后全表只读复核通过；公网3个HTML入口保持`no-store`，33个静态资源与候选一致，匿名3个业务API仍返回401。前后端及数据库健康，仅产品档案两容器更新，其他114个现存容器ID和镜像不变。见[发布状态](evidence/cooperative-bom-unify-20261127/publication-status.json)、[正式产物浏览器汇总](evidence/cooperative-bom-unify-20261127/compiled-smoke.json)、[公网核对](evidence/cooperative-bom-unify-20261127/public-verification.json)。

以下保留源码阶段验证及恢复演练记录，正式状态以本次发布证据为准：

- 后端最终回归 **213/213 通过**，包括接口与审批发布相关 204 项、数据迁移 9 项；迁移覆盖精确金额、A1 下游保持、幂等、冲突、在途守卫、审计失败回滚和不可变历史，见[后端日志](evidence/cooperative-bom-unify-20261127/cooperative-bom-unify-backend-final-20261127.log)。
- 前端 4 个相关单元测试 **50/50 通过**，见[前端日志](evidence/cooperative-bom-unify-20261127/cooperative-bom-unify-unit-final-20261127.log)。
- 定向浏览器验证 **5/5 通过**，其余 19 项未在本次定向执行中运行。覆盖人员配置、多产品两级审批及整批发布、宽屏表格、隐藏 A0 后的 A1 显示、合作设备默认系数及精确 A0 发布，见[浏览器日志](evidence/cooperative-bom-unify-20261127/cooperative-bom-unify-browser-final-20261127.log)及同目录截图。
- 使用 `scripts/frontend-release.py build --app product-archive --env-file server.env.docker --source-root /usr/local/mj_program_platform` 完成配置构建；产物位于隔离输出目录，未替换正式前端，见[构建日志](evidence/cooperative-bom-unify-20261127/cooperative-bom-unify-build-verified-20261127.log)。
- 将生产备份恢复到独立 PostgreSQL 后完成迁移演练：**1086** 条产品中迁移 **76** 条，另 **1010** 条产品保持不变；全部产品自动价与 A1 手工价保持一致，旧 key 剩余 **0** 条。新增维护审计、BOM 变化及说明各 **76** 条，原历史及无关表保持不变，重复执行数据迁移不再写入。76 条迁移产品的真实详情 API 及详情、列表、内部目录序列化均已核对，见[安全汇总](evidence/cooperative-bom-unify-20261127/migration-verification-summary.json)。
- `makemigrations --check --dry-run` 返回 `No changes detected`，`git diff --check -- apps/product-archive` 通过；前端源码中 `a0Base`、`a0_base`、`A0基础价` 均无引用。统一预览管理进程健康，匿名访问仍跳转 Auth；未使用真实账号执行生产业务写入验证。

迁移准备备份及隔离演练证据位于 `backups/apps/product-archive/cooperative-bom-unify-20261127/rehearsal/`。写入前已确认存储为 `/dev/sda` 对应 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。该目录的备份是只读导出；迁移演练只写独立 PostgreSQL 容器。

本次已在停写窗口内完成切换前备份、配套迁移和前后端发布，正式备份目录为 `backups/apps/product-archive/cooperative-bom-unify-20261127-093153/`，`previous/cutover-database.dump` 已验证；实际存储仍在上述新盘。未执行数据库恢复或价格回滚。

统一预览继续提供与本次冻结应用源码一致的前端并连接同一生产 API，无需切换页面模式；匿名访问仍跳转Auth，未用真实账号进行业务测试写入，见[预览核对](evidence/cooperative-bom-unify-20261127/preview-verification.json)。发布前“新前端连接未迁移API”的临时展示限制已随本次配套发布解除，不恢复前端对旧来源的计算依赖。
