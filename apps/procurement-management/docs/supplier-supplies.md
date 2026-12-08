# 供应商供货关系与制单建议

2026-11-17 调整：桌面和手机已移除“历史供货商品”，其专用后端接口、视图和聚合查询也已删除。历史采购数据保留，通过采购订单及往来流水查询；供货关系入口继续使用。前端进入统一预览，后端使用隔离环境验证，尚未正式发布，见[移除说明](supplier-products-removal-20261117.md)。

2026-11-15 供应商往来共享已发布，见 [供应商往来共享](supplier-shared-20261115.md)。供货关系与往来目录均为全账套共用。新增待发布的 [共享物料与参考价](supplier-materials-shared-20261115.md)：支持待关联、来源证据及四位含税参考价，新单优先共享价，再回退制单账套的实际历史价；当前生产尚未导入本次供应商物料。

桌面入口为“供应商往来 → 供货关系”，维护可供货范围。历史采购明细继续通过采购订单和往来流水查询。

## 维护与权限

关系及首选在采购 App 全部账套共用，可对往来目录中选中的供应商维护关系。应用管理员、采购主管、采购人员可新增和编辑；系统白名单沿用平台权限计算，代理按有效身份计算，服务端逐接口鉴权。批次维护命令仅限真实应用管理员。

供应商往来页面统一先展示物料及其供应商关系；桌面和手机共用同一物料列表与详情抽屉。点击供应商名称打开 `SupplierRelationsContent.vue` 详情，复用往来概览、订单、流水、约定、结算和维护能力。原按供应商目录、目录筛选、折叠状态和 `supplier-relations/summary` 汇总请求已删除。`SupplierSupplyPanel.vue` 仅负责详情内供货关系表格、操作和编辑抽屉。默认结算规则继续在详情办理。

物料首屏由物料接口独立加载；打开供应商后才按需并发读取概览、订单、流水及约定详情。页面不再请求供应商汇总接口，不等待全量业务资源。独立供货目录的前端状态及请求入口已删除。关系查询、保存和首选不带账套，选择同一供应商时仍操作同一份关系记录。手机与桌面复用物料列表及供应商详情布局，保留未保存保护、深链和浏览器前进后退。

选择供应商后，可搜索编码、名称或型号并连续选择多个启用物料，一次最多添加 100 项。支持修改备注、启停和设置／取消首选，列表使用表头筛选，筛选及分页保存在 URL。停用需要确认，并同时取消首选。抽屉沿用平台未保存和提交中离开保护，错误保留草稿及重试用的操作 ID。

关系类型 `purchase`（普通供货）与 `outsource`（委外加工）独立维护。`supplier_supplies` 不含账套外键，供应商＋物料＋类型唯一；数据库条件唯一索引限制每个物料、每种类型最多一个启用首选。切换首选先锁定物料，所有变更及原首选取消均记录版本和审计。`supplier_supply_commands` 的操作 ID 全局唯一，幂等不绑定账套。

## API

统一前缀 `/api/procurement-management/`，沿用已有列表分页、`item` 返回包装及错误格式。

| 方法与路径 | 用途 |
| --- | --- |
| `GET supplier-relations/supply-suppliers` | 供应商基础目录查询，支持 `q`、`supplierId`、`cooperation`、`settlementMethod`、`page`、`pageSize`；返回 `unfilteredTotal` 及 `filterOptions.cooperationStatuses/settlementMethods`。页面左侧目录统一使用既有往来汇总 |
| `GET supplier-relations/supply-items` | 启用物料目录，`q` 搜索编码／名称／型号，`unit` 精确筛选，支持分页 |
| `GET supplier-relations/supplies` | 关系分页列表，支持 `supplierId`、`itemCode`、`itemName`、`model`、`unit`、`kind`、`enabled`、`isPreferred`、`source`、`association`；声明参考价能力 |
| `GET supplier-relations/supplies/{id}` | 关系详情及原表来源、采购价格依据 |
| `POST supplier-relations/supplies` | 批量创建：`operationId`、`supplierId`、`itemIds`、`kind`、`enabled`、`isPreferred`、`note`，可选 `referencePrice`、`referencePriceDate` |
| `PATCH supplier-relations/supplies/{id}` | 更新：`operationId`、`expectedVersion`，以及 `enabled`／`isPreferred`／`note`／参考价；待关联项可提交同单位 `itemId` |
| `POST supplier-relations/supplies/resolve` | 按账套、采购类型和多条物料返回建议及共享可用供应商选项 |

推荐请求示例：

```json
{
  "ledgerId": "账套 UUID",
  "kind": "purchase",
  "items": [
    { "key": "line-1", "itemId": "物料 UUID" },
    { "key": "line-2", "itemCode": "M-0001", "unit": "件" }
  ]
}
```

每次最多查询 500 行，`key` 不得重复。`itemId` 优先，否则按编码＋单位精确匹配。每行返回 `itemId`、`key`、`candidates`、`recommendedSupplierProfileId` 和 `reason`；候选包含供应商 ID、共享合作档案 ID、名称、首选标记及可用历史单价。理由为 `preferred`、`single`、`multiple`、`none` 或 `item_unmatched`。无建议时推荐 ID 为空字符串。

## 自动填写

供应商关系与物料均须启用，供应商必须具有共享合作档案，并满足既有公共供应商合作规则。有效首选优先，否则仅一家有效候选时自动填写；多家无首选或无有效候选时留空并提示。人工仍可选择公共规则允许、但未登记关系的供应商。

桌面成品采购、零部件采购、独立／备库采购合同和委外合同入口均接入建议。BOM 明细按采购类型分组批量查询。保存单据及已有执行引用保留原值；人工选择、主动清空和人工单价不被后续建议覆盖。请求以草稿对象、账套、物料身份及序号校验，旧响应不改写新草稿。

新单先使用有效共享参考价（包含零），没有共享价时历史单价按当前账套、采购类型、物料和最终供应商共同匹配；价格来源通过 `priceSource` 展示。价格不决定新单默认供应商。读取失败可手动选择或重试；采购确认及保存仍由既有接口执行全部业务校验。手机保留现有入口、布局和交互。

## 初始化、下单与清理

迁移 `0044` 建表，`0045` 从普通采购和委外的 `ordered` 订单初始化；草稿、待审批、仅审批通过及已取消订单均排除。优先使用精确物料外键，否则按编码＋单位匹配，缺失档案跳过并输出统计，不创建虚拟档案。日期采用实际下单时间，缺失时取原单据／已下单合同的日期；不用导入时间。不同供应商最新日期并列或全部缺失时不推断首选。重复运行不重复创建，也不重设已存在关系组的人工选择。

普通采购和委外“确认下单”事务内补充缺失关系，来源为 `order`；只补关系，不覆盖首选，不恢复停用记录。匹配缺失记录审计，数据库失败随下单一同回滚。合同及历史采购单供应商保持原值。

2026-11-06 已自动迁移开发库，初始化 43 条关系和 43 个首选。验收使用临时 SQLite／媒体目录及独立 PostgreSQL 测试数据库，结束自动清理。闭环开发数据清理同时移除其专用供应商派生的、未经人工修改的自动关系和对应审计；人工维护后的关系继续受引用保护。

## 验证记录

- 2026-11-06 供货关系沿用原有往来目录：供货关系 6 项浏览器回归和原有目录 UI 专项 1 项通过，前端构建通过。逐行核对名称、合作状态、金额、单数、筛选结果及无独立分页，并覆盖具体／全部账套、空目录、刷新失败重试、同一组 DOM、折叠、未保存保护、刷新直达、前进／后退及 1440／1024／900／390 宽度。截图为 `evidence/supplier-supplies/directory-filters-1440.png`、`directory-filters-1024.png` 和 `mobile-390.png`。验收使用自动清理的临时数据库。
- 2026-11-06 公共布局合并：公共目录、信息头、导航和筛选控件在页签切换后保持同一组 DOM，Tab 横纵位置稳定，目录折叠状态保留。供货关系目录后续按其他往来页签统一数据和展示口径，原独立目录的浏览器契约已替换；供货关系表格仍独立加载和保存。验收使用隔离数据库，结束自动清理；截图位于 `evidence/supplier-supplies/`。
- 2026-11-06 目录筛选修复：供货关系 4 项浏览器回归及原有目录筛选、路由、折叠与窄屏专项通过；供应商关系后端 11 项专项、Django check 和前端构建通过。覆盖切换保留筛选、真实请求、无结果、清空、全部账套、刷新、两种桌面宽度和手机；后端覆盖同档案组合匹配、人工结算默认值、分页前筛选及财务选项可见范围。截图为 `evidence/supplier-supplies/directory-filters-1440.png`、`directory-filters-1024.png` 和 `mobile-390.png`。
- 后端 450 项业务测试通过，35 项按环境条件跳过；关系专项 9 项包含权限、幂等、版本冲突、类型隔离、精确匹配、历史日期、停用保留和下单回滚。
- 隔离 PostgreSQL 11 项专项测试通过，包含并发切换首选、并发相同操作及数据库唯一约束，测试库已销毁。
- 新入口已通过全部账套维护、未保存保护、停用确认、刷新直达、前进／后退、1440／1024 桌面和 390 手机回归；独立采购的主动清空不被迟到响应覆盖。截图保存在 `evidence/supplier-supplies/`。
- 合同自动保存、零部件采购表单、委外生产、下推仓库和范围筛选的 12 项既有浏览器回归通过；新增 3 项验收通过，覆盖 BOM 批量建议、采购／委外隔离、失败重试后的人工供应商清空及单价保护、全部账套维护和独立采购异步竞争。
- 前端构建通过。全量单元测试 242 项中 241 项通过；既有禁用提示检查仍指出 `ReservationCancellationDialog.vue` 和 `ProcurementPermissionChoices.vue` 两处，本轮未修改这两个文件；本轮新增控件没有该类缺项。

主要回归文件：`business_tests/test_supplier_supplies.py`、`business_tests/test_supplier_supplies_postgresql.py`、`frontend/tests/supplier-recommendations.test.js`、`frontend/tests/supplier-supplies.integration.test.mjs`、`frontend/tests/supplier-preparation-defaults.integration.test.mjs`。

本轮仅改采购 App，不部署；不增加报价、交期或加工工序匹配管理。
