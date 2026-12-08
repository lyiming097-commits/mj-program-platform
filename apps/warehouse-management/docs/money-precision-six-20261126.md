# 采购金额六位精度：仓储配套（2026-11-26）

**已配套正式发布**：`all-pending-20261126-070929`，4 项迁移和 37 个字段已完成，75 张业务及配置表前后摘要一致。见[联合发布记录](../../procurement-management/docs/deployment-all-pending-20261126-070929.md)。下文保留开发时点验证记录。

已完成代码、增量迁移、隔离验证及正式配套发布。采购口径及发布步骤见[采购交付](../../procurement-management/docs/money-precision-six-20261126.md)。

## 范围

采购／委外来源接收、入库／退货、批次及流水单位成本、调整／盘点／调拨直接成本完整保留六位。数量、税率沿用原规则；独立销售原始金额不扩展，承接共享的计划／成本字段配套扩容。

单位成本由四位校验改为六位，接受多余尾随零，只读固定六位；保留零成本确认及整数容量保护。后端按实际金额／价格列容量校验，不修改共用数量上限。库存行估值先 HALF_UP 六位后累加，明细、SQL 汇总和财务一致。

## 字段及迁移

共 37 个字段、14 张表。金额通常 `(20,2) → (24,6)`，单价／成本通常 `(20,4) → (22,6)`，保留整数容量。[逐字段清单](money-precision-six-fields-20261126.json)含前后类型及迁移归属。

- `warehouse_inventory.0011_procurement_money_precision_six`
- `warehouse_inventory.0012_inherited_cost_precision_six`
- `warehouse_operations.0021_procurement_money_precision_six`
- `warehouse_source_documents.0020_procurement_money_precision_six`

仅扩容，不重算或改写历史来源、业务和审计。产生六位数据后保留扩容字段，不降精度回滚。

## 验证

- 隔离 PostgreSQL 52 项通过：六位采购／委外、入库记账、退货、成本继承、零成本、超精度、第二行失败整体回滚及库存估值。
- 353 项前端单元通过，使用 Node 22；系统 Node 20 首次失败来自既有测试要求 `Promise.withResolvers`／`globSync`，未改业务绕过运行时缺项。
- 1 项真实库存成本组件浏览器测试通过：预填、微额、尾零、大额无损、超精度／容量及只读；没有生产 API 写入。
- 隔离旧结构中保存采购入库及两次退货，迁移前后比较 75 张业务表（26 张非空）的逐字段规范化哈希，全部一致；37 个字段容量符合清单。见[迁移结果](evidence/money-precision-six-20261126/warehouse-migration-result.json)。
- Django check、迁移一致性和显式 `server.env.docker` 的统一隔离构建通过。

日志：[evidence/money-precision-six-20261126](evidence/money-precision-six-20261126/)。统一预览保留正式认证与权限：

https://oa.hzmaijie.com:4433/__preview/start?app=warehouse-management

无新增仓储业务技术债务或精度妥协。正式迁移和配套发布已完成，先于采购六位写入上线并完成指定新盘备份；真实授权会话核验仍属 P1，历史清理继续暂停。
