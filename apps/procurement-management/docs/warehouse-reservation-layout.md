# 仓储备料事实紧凑布局

桌面“仓储备料事实”由每笔预留独立表格改为共用表头、按预留单分组的五列表格。预留单号、状态及取消入口集中一行，仓库与库位优先同行；已预留、已领用／已发出、已释放均带各行实际单位，取消独立单位列。关联单据横向排列，长内容换行；常规明细行约 40px，长数量及单位缺失等情况允许增高以完整显示信息。

复用 `DataTable` 的表头、横向拖动、键盘滚动和触控行为，新增可选 `body` 插槽供分组正文使用；原有调用继续使用默认正文，加载态优先。`WarehouseReservationTable.vue` 单独负责桌面分组和数量展示，`WarehouseReservationFacts.vue` 保留区块折叠、口径说明、处理中提示及手机列表。

不同预留、批次和单位不合并、不求和；十进制数量仅去除末尾零，不转为浮点数或截断精度。混合库存预留与调拨时逐行标明“已领用”或“已发出”。原有取消权限、处理中禁用及原始记录传递保持一致，旧出库记录继续不在桌面重复展示。

固定口径说明通过标题旁按钮查看，支持键盘及 Escape，操作不会触发父区块折叠。预留处理中和错误信息仍直接展示。窄分栏仅在表格内部横向滚动，预留编号、状态、取消入口及关联单据跟随可视宽度排布；手机沿用原列表、说明及按钮。

2026-11-10 验证：

- 前端 `npm run build`。
- `warehouse-reservation-layout.browser.test.mjs`：5 项场景覆盖 1440、1024px 桌面与 390px 手机，共用表头、单据分组、混合类型／单位、六位小数及超过安全整数的数量、取消授权与处理中禁用、说明入口、折叠、760／560／400px 分栏、长编号、键盘和拖动横向浏览。
- 既有 `task-production-orders.browser.test.mjs`、`contract-inbound-progress.browser.test.mjs`、`preparation-progress.browser.test.mjs` 共 11 项场景通过，检查折叠、关联生产任务、合同及备料进度回显。
- 隔离浏览器使用测试数据，无开发库数据写入；前端变更不涉及数据库迁移。

截图：[1440px](evidence/warehouse-reservation-layout/desktop-1440.png)、[1024px](evidence/warehouse-reservation-layout/desktop-1024.png)、[400px 分栏](evidence/warehouse-reservation-layout/narrow-400.png)、[390px 手机](evidence/warehouse-reservation-layout/mobile-390.png)。
