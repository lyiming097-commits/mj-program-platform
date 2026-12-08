# BOM 清单管理只读接口

2026-11-14：独立 BOM 清单管理前端入口及页面已撤下（待正式发布），以下后端接口、鉴权与导出能力继续保留；任务内 BOM 拆料及自动物料同步不受影响。

接口前缀：`/api/procurement-management/bom-management/`。

采购 App 不维护 BOM 主数据。接口通过采购后端调用产品档案内部目录服务，当前产品档案 BOM 只读；采购本地只保存已执行拆料的来源快照。

## 产品目录

`GET products`

支持 `ledgerId`、`q`、`category`、`maintenanceStatus`、`page` 和 `pageSize`。返回 `items`、`page`、`pageSize`、`total`、`totalPages`、`summary`、`source`、`cacheStatus` 和 `stale`。

产品项包含产品档案 ID、金蝶编码、名称、型号、单位、分类、BOM 接入状态、当前 revision 和历史拆料数量。

`cacheStatus=stale` 表示产品档案暂时不可用，当前数据来自短期过期缓存，只允许查看和导出。

## 产品 BOM 详情

`GET products/{archiveProductId}?ledgerId=...`

返回：

- `product`：产品档案产品摘要。
- `source`：产品档案 ID、`kingdeeCode`、BOM revision、缓存状态。
- `lines`：产品档案 `treeRows` 展平后的层级明细，数量使用十进制字符串。
- `qualityIssues`：缺少 BOM 或采购本地物料映射失败等提示。
- `history`：当前用户可见的历史采购拆料快照。

物料通过产品档案稳定物料 ID 对应本地同步绑定，再校验编码、单位、启用状态及冲突。GET 始终只读；不存在绑定时返回待自动同步提示。详情新增 `materialSync`，包含 `status`（`pending/ready/blocked/unavailable`）、`lastSyncedAt`、`message` 与 `issues`。后台运行方式见 [物料自动同步](material-auto-sync.md)。

## CSV 导出

`GET products/{archiveProductId}/export?ledgerId=...`

服务端按当前产品档案 BOM 输出 UTF-8 BOM CSV。导出不创建或更新采购业务记录；产品档案服务不可用时可以使用短期缓存读取。

## 拆料来源快照

`BomRun` 保存产品档案产品 ID、`kingdeeCode`、BOM revision、来源签名、缓存状态和完整 BOM 树快照；`BomRunLine` 保存来源节点 ID、层级路径、物料快照和库存事实。

经写权限校验的 `POST bom-runs/preview`、`POST bom-runs`、`POST bom-runs/{id}/confirm` 会在业务加锁事务之外批量读取新鲜物料并自动补齐主档。确认重新检查权限、版本、绑定状态、来源签名和缓存状态；过期来源不能确认。产品没有 BOM 或物料无法匹配时，预览返回 `canConfirm=false` 和 `blockingIssues`，确认返回 409。
