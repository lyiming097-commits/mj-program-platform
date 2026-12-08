# 物料分级管理

物料档案使用全局共享、深度可扩展的分类树。公司仓库、库存、批次和单据仍按原公司规则办理；分类不代替产品组成目录，不改变物料 ID、基本单位、库存成本或来源快照。

## 使用入口

“设置 → 通用设置 → 物料档案”左侧显示分类树，右侧为服务端分页表。1440×960 下左右排列；1024×768 下分类树默认折叠，点击“物料分类”展开筛选面板。表格在自身容器内滚动。

- “全部物料”不限制分类；“待归类”只包含尚无分类关联的档案，即使旧分类文字不为空。
- 选择父分类包含直属及所有后代物料；分类、公司和搜索条件变化均重置分页。导出使用相同条件读取全部匹配页。
- 分类搜索匹配编码、名称、完整路径，并保留匹配节点的上级。重名分类通过编码区分，选择和维护始终使用真实 ID。
- 管理员可新增分类、子分类，编辑名称、排序、启停状态。分类编码和上级创建后不可更改；有子分类或物料引用时不能删除，可停用。
- 分类或任一祖先停用后，不能新增子分类、手工建档或新归类；已归类物料仍按物料自身启停状态参与业务。停用节点继续可查询和编辑恢复。
- 手工新增物料必须选择有效分类，编码显示“保存后自动生成”。编辑时编码只读，可更换有效分类，编码保持不变；已归类档案不通过清空选择器解除归属。

库存台账、库龄查询、自由选料和可调拨库存使用同一个本地分类选择器，显示编码和完整路径。已有来源指定物料的选择器保留来源约束；已选物料和跨页明细不会因筛选而被静默替换。

分类维护沿用管理员全局权限，在“全部公司”也可维护。公司默认仓库和库存写入仍要求具体公司；普通用户只能读取分类和物料档案。

## 模型与编号

`MaterialCategory` 保存 `code`、`name`、`parent`、`sort_order`、`status`、`number_counter` 和创建／更新时间。编码全局唯一，为保留前导零的点号分段文本；子分类编码必须恰好承接父分类下一段。名称允许重复，层级和路径由服务端计算，不保存固定三级结构。

`Material.category_node` 为可空外键；旧 `category` 文字继续保存。有分类关联时 API 的 `category` 展示当前分类名称，否则保留旧文字。分类变化不重写任何历史单据行的业务快照。

手工编码为“分类编码 + 点号 + 至少四位递增流水号”，例如 `1.1.01.10000`。分配同时考虑：

1. 分类保存的最高计数器。
2. 数据库中该前缀下的直接数字末段物料编码，包括未归类的旧档案和上游编码。
3. 直接子分类的数字末段，避免分类和物料编号冲突。
4. 显式导入 Excel 时预留的全部数字末段，包括没有导入的 32,284 条末级资料。

计数器只增不减，不按当前物料数量编号，删除或换类后不回收编号。前导零分类 `01.01` 可生成 `01.01.0001`，9999 后自然扩展为 10000。编码超过 128 字符或编号容量用完时返回明确错误，不截断。

分类结构变更、手工创建、采购建档和导入使用同一 PostgreSQL 事务级目录锁；编号分配、物料写入和计数器提交在同一事务内，失败回滚。手工创建保存 UUID 创建令牌及内容签名，同键同内容返回原物料，同键不同内容返回 409。

采购同步优先按上游编码的父分类或唯一分类路径／名称匹配有效分类；不匹配、重名不明确或分类停用时仍按上游编码正常建档，保留待归类。已经存在的人工分类和来源绑定不被后续同步覆盖。

## API

以下路径均相对 `/api/warehouse-management/`，不带尾斜杠；响应沿用 `ok`、`item`／`items`、`pagination` 封装和字符串 ID。

| 资源／动作 | 契约 |
| --- | --- |
| `GET master-data/material-categories` | 共享分类列表，可分页、搜索；读取不要求公司 |
| `POST master-data/material-categories` | 管理员；`code`、`name`，可选 `parentId`、`sortOrder`、`status` |
| `GET/PATCH/DELETE master-data/material-categories/{id}` | PATCH／DELETE 必须提供当前 `version`；PATCH 只允许改名称、排序、启停，不重设编码或上级 |
| 分类响应 | `id`、`parentId`、`code`、`name`、`status`、`sortOrder`、`depth`（根为 1）、`path`、`effectiveActive`、`version`；不暴露可写计数器 |
| `POST master-data/materials` | 管理员；必须提供有效 `categoryId`、稳定 UUID `key`；沿用名称、规格、单位、阈值等字段，不接受自填 `code` 或公司字段 |
| `PATCH master-data/materials/{id}` | 保留原版本校验；可改 `categoryId`，不能改原编码。未换类的停用分类不妨碍普通档案编辑 |
| 物料响应 | 增加 `categoryId`、`categoryCode`、`categoryPath`，未归类分别为 `null`、空字符串、空字符串 |

分类查询条件适用于物料、库存余额、库存流水、库龄、候选和库存报表：

| 条件 | 含义 |
| --- | --- |
| `categoryId=<真实 ID>` | 指定分类；`includeDescendants` 默认 true |
| `includeDescendants=false` | 只查询该节点直属物料，不包含后代 |
| `uncategorized=true` | 只查询分类外键为空的物料，与具体 `categoryId` 互斥 |
| 旧 `category` 文本条件 | 保持兼容，匹配当前关联分类名称；未归类时匹配旧分类文字 |

条件在分页、候选及汇总之前执行；导出逐页读取同一条件，物料和库存 CSV 追加分类编码、完整路径。界面只保留一个分类展示入口，不重复显示原文字和新路径。

常见错误：`CATEGORY_REQUIRED`、`CATEGORY_INACTIVE`、`INVALID_CATEGORY`、`INVALID_CATEGORY_PARENT`、`CATEGORY_IMMUTABLE`、`RESOURCE_IN_USE`、`MATERIAL_CODE_READ_ONLY`、`IDEMPOTENCY_CONFLICT`、`REVISION_CONFLICT`、`PREVIEW_CONFLICT`。普通用户写入仍返回 403。

## Excel 显式导入

数据库增量迁移 `warehouse_master_data.0006` 仅创建分类结构和物料元数据字段，不读取 Excel、不新增资料、不记账。热开发环境按现有启动流程自动应用增量迁移；执行本地迁移前先备份并运行关系及余额／流水检查。

导入是独立维护命令，默认只预览：

```bash
python manage.py import_warehouse_material_categories /path/20261102物料明细.xls
```

核对报告中的分类数、未导入末级数、逐物料归类、告警和 `previewDigest`，再用同一个文件及刚生成的摘要执行：

```bash
python manage.py import_warehouse_material_categories /path/20261102物料明细.xls \
  --apply --expected-digest <刚生成的previewDigest>
```

摘要覆盖文件内容及当前分类／物料状态，文件或档案变化后必须重新预览，不使用本文中的历史摘要代替。整批创建分类、预留编号和回填归属在一个事务内完成。

归类优先级固定：Excel 末级物料编码精确匹配 → 唯一完整分类路径 → 唯一分类名称。不近似匹配、不按第一条重名节点归类；已有人工关联始终保留。停用分类及祖先不接收新的导入归类。重复执行不覆盖已有分类名称、排序、启停和人工归属，也不降低计数器。

本次文件的 152 条分类全部保留，包括 `A` 费用目录。32,284 条末级资料只供识别关系、匹配现有物料和预留编号，不新建物料或费用业务。67 条空“全名”不影响编码关系；`9.1.12.0012（禁用）` 列入非标准编码报告并保持原样。

以上为原“只导分类”命令的契约。2026-11-04 用户授权实际物料建档后，另增独立的 `import_warehouse_materials` 命令；完整导入口径及验证见 [物料档案导入](material-catalog-import.md)，不改变此处旧命令行为。

## 实现索引

- [分类领域模块](../backend/warehouse_management_api/master_data/categories/)：模型、树与查询、编号锁、维护、Excel 预览和导入分别负责。
- [分类 API](../backend/warehouse_management_api/master_data/categories/views.py)、[物料 API 字段](../backend/warehouse_management_api/master_data/serializers.py)、[采购建档](../backend/warehouse_management_api/integrations/procurement/importer.py)。
- [分类树](../frontend/src/components/settings/MaterialCategoryTree.vue)、[共用选择器](../frontend/src/components/common/WarehouseCategorySelect.vue)、[分类映射](../frontend/src/data/materialCategories.js)。
- [PostgreSQL 测试](../backend/warehouse_management_api/tests/test_material_categories.py)、[真实增量迁移测试](../backend/warehouse_management_api/tests/test_global_material_migration.py)、[浏览器测试](../frontend/tests/browser/material-categories.spec.js)。
- [验收记录](material-categories-acceptance.md)、[数据库结构](../warehouse_management.dbml)。
