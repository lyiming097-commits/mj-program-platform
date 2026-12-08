# 不可操作入口源码位置清单

与 [盘点结论及逐业务提示要求](disabled-action-feedback-audit.md) 配套，2026-10-26 源码快照。此清单由 Vue 模板 AST 提取并结合公共组件及父级调用人工核对。

状态：以下为修复前的位置与计数，行号可能随实现移动。当前覆盖通过遍历全部 Vue 模板检查，不固定为 154 处；最新批量组件、公共接口、区域提示及浏览器证据见 [修复验收](disabled-action-feedback-acceptance.md)。

表中的“现有属性”仅记录源码属性，不等于已具备禁用原因、更不等于点击会弹 Toast。父级加载、错误、资格说明可能另行存在。条件必须结合组件调用者理解；例如设置的 busy 可能包含全部公司只读。

## 原生按钮：154 处

包括135处显式disabled、8处仅fieldset禁用、11处仅inert禁用。循环、条件分支和兼容模板按源码位置计数，不按运行时实例数计数。父级跨文件 inert 传播不展开计数。

| 序号 | 位置 | 按钮／无障碍名称 | 禁用条件及父级机制 | 现有属性 |
| --- | --- | --- | --- | --- |
| 1 | [components/actions/ManualMovementLines.vue:39](../frontend/src/components/actions/ManualMovementLines.vue#L39) | 删除物料 | `disabled: draft.items.length === 1` | 未声明按钮级 title／说明关联 |
| 2 | [components/actions/TransferStockPicker.vue:53](../frontend/src/components/actions/TransferStockPicker.vue#L53) | 全选当前页可用库存 | `disabled: selectionDisabled \|\| list.result.value.loading \|\| !rows.length` | 未声明按钮级 title／说明关联 |
| 3 | [components/actions/TransferStockPicker.vue:53](../frontend/src/components/actions/TransferStockPicker.vue#L53) | 清空已选 | `disabled: !draft.items.length` | 未声明按钮级 title／说明关联 |
| 4 | [components/actions/WarehouseRecordActions.vue:328](../frontend/src/components/actions/WarehouseRecordActions.vue#L328) | 返回上一条 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 5 | [components/actions/WarehouseRecordActions.vue:329](../frontend/src/components/actions/WarehouseRecordActions.vue#L329) | {{backLabel}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 6 | [components/actions/WarehouseRecordActions.vue:330](../frontend/src/components/actions/WarehouseRecordActions.vue#L330) | 关闭详情 | `disabled: busy \|\| Boolean(action) \|\| currentEntry?.modal` | 未声明按钮级 title／说明关联 |
| 7 | [components/actions/WarehouseRecordActions.vue:335](../frontend/src/components/actions/WarehouseRecordActions.vue#L335) | 重试 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 8 | [components/actions/WarehouseRecordActions.vue:343](../frontend/src/components/actions/WarehouseRecordActions.vue#L343) | 关闭 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 9 | [components/AdminPermissionSettings.vue:716](../frontend/src/components/AdminPermissionSettings.vue#L716) | {{saveButtonText}} | `disabled: loading \|\| saving \|\| !permissionDirty \|\| conflict` | 未声明按钮级 title／说明关联 |
| 10 | [components/AdminPermissionSettings.vue:735](../frontend/src/components/AdminPermissionSettings.vue#L735) | 重新加载 | `disabled: saving` | 未声明按钮级 title／说明关联 |
| 11 | [components/AdminPermissionSettings.vue:785](../frontend/src/components/AdminPermissionSettings.vue#L785) | \`添加${group.label}管理员\` | `inert: saving \|\| loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 12 | [components/AdminPermissionSettings.vue:809](../frontend/src/components/AdminPermissionSettings.vue#L809) | \`移除${sourceDisplayName(source)}\` | `inert: saving \|\| loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 13 | [components/AdminPermissionSettings.vue:835](../frontend/src/components/AdminPermissionSettings.vue#L835) | \`恢复${row.name}\` | `inert: saving \|\| loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 14 | [components/AdminPermissionSettings.vue:915](../frontend/src/components/AdminPermissionSettings.vue#L915) | \`排除${row.name}\` | `inert: saving \|\| loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 15 | [components/common/WarehouseDialog.vue:46](../frontend/src/components/common/WarehouseDialog.vue#L46) | 关闭 | `disabled: effectiveBusy \|\| companyScope?.loading.value` | 未声明按钮级 title／说明关联 |
| 16 | [components/common/WarehouseDialog.vue:53](../frontend/src/components/common/WarehouseDialog.vue#L53) | 取消 | `disabled: effectiveBusy \|\| companyScope?.loading.value` | 未声明按钮级 title／说明关联 |
| 17 | [components/common/WarehouseDialog.vue:54](../frontend/src/components/common/WarehouseDialog.vue#L54) | {{confirmText}} | `disabled: effectiveBusy \|\| confirmDisabled \|\| state.refreshRequired \|\| (companyScope && !companyScope.ready.value)` | 未声明按钮级 title／说明关联 |
| 18 | [components/common/WarehouseOperationFeedback.vue:16](../frontend/src/components/common/WarehouseOperationFeedback.vue#L16) | 重新加载数据 | `disabled: state.workingCount > 0` | 未声明按钮级 title／说明关联 |
| 19 | [components/common/WarehousePagination.vue:15](../frontend/src/components/common/WarehousePagination.vue#L15) | 上一页 | `disabled: loading \|\| disabled \|\| page <= 1` | 未声明按钮级 title／说明关联 |
| 20 | [components/common/WarehousePagination.vue:17](../frontend/src/components/common/WarehousePagination.vue#L17) | 下一页 | `disabled: loading \|\| disabled \|\| page >= pages` | 未声明按钮级 title／说明关联 |
| 21 | [components/common/WarehouseRecordDrawer.vue:41](../frontend/src/components/common/WarehouseRecordDrawer.vue#L41) | 关闭详情 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 22 | [components/common/WarehouseRecordDrawer.vue:60](../frontend/src/components/common/WarehouseRecordDrawer.vue#L60) | 打印调拨单 | `disabled: busy\|\|state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 23 | [components/common/WarehouseRecordDrawer.vue:63](../frontend/src/components/common/WarehouseRecordDrawer.vue#L63) | 打印条码 | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 24 | [components/common/WarehouseRecordDrawer.vue:64](../frontend/src/components/common/WarehouseRecordDrawer.vue#L64) | 库存调整 | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 25 | [components/common/WarehouseRecordDrawer.vue:65](../frontend/src/components/common/WarehouseRecordDrawer.vue#L65) | {{record.status === '已锁定' ? '解除锁定' : '锁定库存'}} | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 26 | [components/common/WarehouseRecordDrawer.vue:66](../frontend/src/components/common/WarehouseRecordDrawer.vue#L66) | {{nextLabel}} | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 27 | [components/inventory/InventoryAgingDialog.vue:16](../frontend/src/components/inventory/InventoryAgingDialog.vue#L16) | 关闭库龄分析 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 28 | [components/inventory/InventoryAgingPanel.vue:257](../frontend/src/components/inventory/InventoryAgingPanel.vue#L257) | 待处理 | `disabled: Boolean(transferRestriction(item, destination(item, '待处理库'))) ; inert: list.result.value.loading ? true : undefined` | title: transferRestriction(item, destination(item, '待处理库')) |
| 29 | [components/inventory/InventoryAgingPanel.vue:267](../frontend/src/components/inventory/InventoryAgingPanel.vue#L267) | 封存 | `disabled: Boolean(transferRestriction(item, destination(item, '封存库'))) ; inert: list.result.value.loading ? true : undefined` | title: transferRestriction(item, destination(item, '封存库')) |
| 30 | [components/inventory/InventoryAgingPanel.vue:277](../frontend/src/components/inventory/InventoryAgingPanel.vue#L277) | {{item.row.status === "已锁定" ? "解除锁定" : "锁定"}} | `disabled: busy \|\| state.meta.companyId === 'all'; inert: list.result.value.loading ? true : undefined` | title: state.meta.companyId === 'all' ? '请先选择具体公司' : '' |
| 31 | [components/inventory/InventoryDetailDrawer.vue:48](../frontend/src/components/inventory/InventoryDetailDrawer.vue#L48) | 关闭详情 | `disabled: busy \|\| suspended` | 未声明按钮级 title／说明关联 |
| 32 | [components/inventory/InventoryDetailDrawer.vue:74](../frontend/src/components/inventory/InventoryDetailDrawer.vue#L74) | 打印条码 | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 33 | [components/inventory/InventoryDetailDrawer.vue:75](../frontend/src/components/inventory/InventoryDetailDrawer.vue#L75) | 库存调整 | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 34 | [components/inventory/InventoryDetailDrawer.vue:76](../frontend/src/components/inventory/InventoryDetailDrawer.vue#L76) | {{record.status === '已锁定' ? '解除锁定' : '锁定库存'}} | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 35 | [components/inventory/InventoryLedger.vue:335](../frontend/src/components/inventory/InventoryLedger.vue#L335) | 打印物料条码 | `disabled: loading \|\| state.meta.companyId === 'all'; inert: loading ? true : undefined` | title: state.meta.companyId === 'all' ? '请先选择具体公司' : '打印物料条码'; aria-describedby: state.meta.companyId === 'all' ? 'warehouse-inventory-scope-note' : undefined |
| 36 | [components/inventory/InventoryLedger.vue:345](../frontend/src/components/inventory/InventoryLedger.vue#L345) | 详情 | `disabled: loading; inert: loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 37 | [components/inventory/InventoryScopeToolbar.vue:65](../frontend/src/components/inventory/InventoryScopeToolbar.vue#L65) | 导出台账 | `disabled: exporting` | title: exporting ? '正在导出台账' : '导出当前筛选结果' |
| 38 | [components/inventory/InventoryScopeToolbar.vue:66](../frontend/src/components/inventory/InventoryScopeToolbar.vue#L66) | 库存调整 | `disabled: state.meta.companyId==='all'` | title: state.meta.companyId==='all' ? '请先选择具体公司' : '调整当前库存'; aria-describedby: state.meta.companyId==='all' ? 'warehouse-inventory-scope-note' : undefined |
| 39 | [components/inventory/InventoryTrace.vue:104](../frontend/src/components/inventory/InventoryTrace.vue#L104) | 导出当前流水 | `disabled: loading \|\| list.exporting.value \|\| Boolean(list.result.value.error) \|\| !list.result.value.pagination.total` | 未声明按钮级 title／说明关联 |
| 40 | [components/inventory/InventoryTrace.vue:162](../frontend/src/components/inventory/InventoryTrace.vue#L162) | {{entry.sourceDocumentNo}} | `disabled: resolvingId === entry.id; inert: loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 41 | [components/movements/MovementDetailDrawer.vue:235](../frontend/src/components/movements/MovementDetailDrawer.vue#L235) | 打印 {{inbound?'入库':'出库'}} 单 | `disabled: busy\|\|state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 42 | [components/movements/MovementDetailDrawer.vue:236](../frontend/src/components/movements/MovementDetailDrawer.vue#L236) | 确认实际耗用并倒冲 | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 43 | [components/movements/MovementDetailDrawer.vue:237](../frontend/src/components/movements/MovementDetailDrawer.vue#L237) | 修改质检 | `disabled: busy \|\| state.meta.companyId==='all' \|\| !record.availableActions?.includes('quality')` | title: record.availableActions?.includes('quality') ? '' : record.actionDisabledReasons?.quality \|\| record.disabledReason \|\| '当前单据不允许修改质检结果' |
| 44 | [components/movements/MovementDetailDrawer.vue:238](../frontend/src/components/movements/MovementDetailDrawer.vue#L238) | 采购退货 | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 45 | [components/movements/MovementDetailDrawer.vue:239](../frontend/src/components/movements/MovementDetailDrawer.vue#L239) | 核对实际到货 | `disabled: busy \|\| state.meta.companyId==='all' \|\| !actionAllowed('verify-arrival')` | title: record.actionDisabledReasons?.['verify-arrival'] \|\| '' |
| 46 | [components/movements/MovementDetailDrawer.vue:240](../frontend/src/components/movements/MovementDetailDrawer.vue#L240) | {{record.putawayAssignment ? "修改作业分配" : "作业分配"}} | `disabled: busy \|\| state.meta.companyId==='all' \|\| !actionAllowed('putaway')` | title: record.actionDisabledReasons?.putaway \|\| '' |
| 47 | [components/movements/MovementDetailDrawer.vue:241](../frontend/src/components/movements/MovementDetailDrawer.vue#L241) | {{nextLabel}} | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 48 | [components/movements/MovementDetailDrawer.vue:242](../frontend/src/components/movements/MovementDetailDrawer.vue#L242) | 扫码复核 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 49 | [components/movements/MovementDetailDrawer.vue:243](../frontend/src/components/movements/MovementDetailDrawer.vue#L243) | 关闭 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 50 | [components/movements/MovementDialog.vue:48](../frontend/src/components/movements/MovementDialog.vue#L48) | 关闭 | `disabled: effectiveBusy \|\| companyScope?.loading.value; inert: embedded && suspended ? true : undefined` | 未声明按钮级 title／说明关联 |
| 51 | [components/movements/MovementDialog.vue:55](../frontend/src/components/movements/MovementDialog.vue#L55) | 重新加载页面 | `disabled: effectiveBusy; inert: embedded && suspended ? true : undefined; inert: suspended ? true : undefined` | 未声明按钮级 title／说明关联 |
| 52 | [components/movements/MovementDialog.vue:57](../frontend/src/components/movements/MovementDialog.vue#L57) | {{embedded ? '返回详情' : '取消'}} | `disabled: effectiveBusy; inert: embedded && suspended ? true : undefined; inert: suspended ? true : undefined` | 未声明按钮级 title／说明关联 |
| 53 | [components/movements/MovementDialog.vue:58](../frontend/src/components/movements/MovementDialog.vue#L58) | {{confirmText}} | `disabled: effectiveBusy \|\| confirmDisabled \|\| state.refreshRequired \|\| (companyScope && !companyScope.ready.value); inert: embedded && suspended ? true : undefined; inert: suspended ? true : undefined` | 未声明按钮级 title／说明关联 |
| 54 | [components/movements/MovementLinesTable.vue:323](../frontend/src/components/movements/MovementLinesTable.vue#L323) | \`打开${row.number \|\| '当前单据'}详情\` | `disabled: loading; inert: loading ? true : undefined` | title: 打开单据详情 |
| 55 | [components/movements/MovementLinesTable.vue:358](../frontend/src/components/movements/MovementLinesTable.vue#L358) | {{actual ? next(row)?.short : "办理"}} | `disabled: loading \|\| readOnly \|\| (!actual && !row.canWork); inert: loading ? true : undefined` | title: readOnly ? '请先选择具体公司' : !actual && !row.canWork ? row.disabledReason \|\| '来源无效或无剩余数量，请在记录中继续办理' : ''  |
| 56 | [components/movements/MovementSourceDrawer.vue:93](../frontend/src/components/movements/MovementSourceDrawer.vue#L93) | {{backLabel}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 57 | [components/movements/MovementSourceDrawer.vue:93](../frontend/src/components/movements/MovementSourceDrawer.vue#L93) | 关闭来源详情 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 58 | [components/movements/MovementSourceDrawer.vue:95](../frontend/src/components/movements/MovementSourceDrawer.vue#L95) | {{source.sourceType==='purchase'?'订单详情':'单据详情'}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 59 | [components/movements/MovementSourceDrawer.vue:95](../frontend/src/components/movements/MovementSourceDrawer.vue#L95) | {{kind==='outbound'?'办理出库':'登记 / 继续收货'}} | `disabled: readOnly\|\|busy\|\|!source.canWork` | title: readOnly ? '全部公司仅供查看，请选择具体公司' : (source.disabledReason \|\| '办理当前来源'); aria-describedby: readOnly \|\| source.disabledReason ? 'wm-source-work-note' : undefined |
| 60 | [components/movements/MovementSourceDrawer.vue:95](../frontend/src/components/movements/MovementSourceDrawer.vue#L95) | {{kind==='inbound'?'入库':'出库'}} 记录 （ {{recordList.result.value.pagination.total}} ） | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 61 | [components/movements/MovementSourceDrawer.vue:95](../frontend/src/components/movements/MovementSourceDrawer.vue#L95) | 退货记录 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 62 | [components/movements/MovementSourceDrawer.vue:109](../frontend/src/components/movements/MovementSourceDrawer.vue#L109) | 生产退料 | `disabled: readOnly\|\|busy` | title: readOnly ? '全部公司仅供查看，请选择具体公司' : '生产退料' |
| 63 | [components/movements/MovementSourceDrawer.vue:109](../frontend/src/components/movements/MovementSourceDrawer.vue#L109) | 办理 {{kind==='inbound'?'入库':'出库'}} | `disabled: readOnly\|\|busy\|\|!source?.canWork` | title: readOnly ? '全部公司仅供查看，请选择具体公司' : (source?.disabledReason \|\| '办理当前来源'); aria-describedby: readOnly \|\| source?.disabledReason ? 'wm-source-work-note' : undefined |
| 64 | [components/movements/MovementSourceDrawer.vue:109](../frontend/src/components/movements/MovementSourceDrawer.vue#L109) | 关闭 | `disabled: busy` | title: busy ? '正在处理当前来源' : '关闭来源详情' |
| 65 | [components/movements/ProductionIssueDialog.vue:108](../frontend/src/components/movements/ProductionIssueDialog.vue#L108) | 重置 | `fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 66 | [components/movements/ProductionIssueDialog.vue:108](../frontend/src/components/movements/ProductionIssueDialog.vue#L108) | 查询 | `fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 67 | [components/movements/ProductionIssueDialog.vue:109](../frontend/src/components/movements/ProductionIssueDialog.vue#L109) | {{eligibility(row).canWork?'生产投料':'查看投料'}} | `disabled: busy; fieldset: busy\|\|uncertain\|\|committed; inert: sourceList.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 68 | [components/movements/ProductionIssueDialog.vue:115](../frontend/src/components/movements/ProductionIssueDialog.vue#L115) | 生成 / 继续领料单 | `disabled: busy\|\|!generationEligibility.canWork; fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 69 | [components/movements/ProductionIssueDialog.vue:116](../frontend/src/components/movements/ProductionIssueDialog.vue#L116) | {{row.number}} · {{row.status}} | `disabled: relatedList.result.value.loading; fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 70 | [components/movements/ProductionIssueDialog.vue:123](../frontend/src/components/movements/ProductionIssueDialog.vue#L123) | 拆分批次 | `disabled: !formEditable; fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 71 | [components/movements/ProductionIssueDialog.vue:123](../frontend/src/components/movements/ProductionIssueDialog.vue#L123) | 移除 | `disabled: !formEditable; fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 72 | [components/movements/ProductionIssueDialog.vue:124](../frontend/src/components/movements/ProductionIssueDialog.vue#L124) | {{row.number}} · {{describeQuantities(row.items)}} · {{row.status}} | `disabled: recordsList.result.value.loading; fieldset: busy\|\|uncertain\|\|committed` | 未声明按钮级 title／说明关联 |
| 73 | [components/movements/ProductionIssueDialog.vue:131](../frontend/src/components/movements/ProductionIssueDialog.vue#L131) | {{embedded ? '返回详情' : '关闭'}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 74 | [components/movements/ProductionIssueDialog.vue:132](../frontend/src/components/movements/ProductionIssueDialog.vue#L132) | 打印领料记录 | `disabled: busy\|\|state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 75 | [components/movements/ProductionIssueDialog.vue:133](../frontend/src/components/movements/ProductionIssueDialog.vue#L133) | 保存备货草稿 | `disabled: busy\|\|!can('save')` | 未声明按钮级 title／说明关联 |
| 76 | [components/movements/ProductionIssueDialog.vue:134](../frontend/src/components/movements/ProductionIssueDialog.vue#L134) | 备货完成 | `disabled: busy\|\|!can('prepare')` | 未声明按钮级 title／说明关联 |
| 77 | [components/movements/ProductionIssueDialog.vue:135](../frontend/src/components/movements/ProductionIssueDialog.vue#L135) | 返回备货调整 | `disabled: busy\|\|!can('reopen')` | 未声明按钮级 title／说明关联 |
| 78 | [components/movements/ProductionIssueDialog.vue:136](../frontend/src/components/movements/ProductionIssueDialog.vue#L136) | 本次无货，保存待补领 | `disabled: busy\|\|!can('defer')` | 未声明按钮级 title／说明关联 |
| 79 | [components/movements/ProductionIssueDialog.vue:137](../frontend/src/components/movements/ProductionIssueDialog.vue#L137) | 确认实领出库 | `disabled: busy\|\|!can('post')` | 未声明按钮级 title／说明关联 |
| 80 | [components/movements/ProductionReceiptDialog.vue:173](../frontend/src/components/movements/ProductionReceiptDialog.vue#L173) | 重置 | `fieldset: busy \|\| uncertain \|\| committed` | 未声明按钮级 title／说明关联 |
| 81 | [components/movements/ProductionReceiptDialog.vue:173](../frontend/src/components/movements/ProductionReceiptDialog.vue#L173) | 查询任务 | `fieldset: busy \|\| uncertain \|\| committed` | 未声明按钮级 title／说明关联 |
| 82 | [components/movements/ProductionReceiptDialog.vue:176](../frontend/src/components/movements/ProductionReceiptDialog.vue#L176) | {{taskEligibility(task).canWork ? "查看物料 / 办理入库" : "查看物料"}} | `fieldset: busy \|\| uncertain \|\| committed; inert: sourceList.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 83 | [components/movements/ProductionReceiptDialog.vue:209](../frontend/src/components/movements/ProductionReceiptDialog.vue#L209) | {{record.number \|\| record.id}} · {{record.status}} | `disabled: relatedList.result.value.loading; fieldset: busy \|\| uncertain \|\| committed` | 未声明按钮级 title／说明关联 |
| 84 | [components/movements/PurchaseReceiptDialog.vue:186](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L186) | 重置 | `fieldset: busy \|\| uncertain \|\| committed` | 未声明按钮级 title／说明关联 |
| 85 | [components/movements/PurchaseReceiptDialog.vue:186](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L186) | 查询订单 | `fieldset: busy \|\| uncertain \|\| committed` | 未声明按钮级 title／说明关联 |
| 86 | [components/movements/PurchaseReceiptDialog.vue:192](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L192) | {{orderEligibility(order).canWork ? "查看物料 / 办理入库" : "查看物料"}} | `fieldset: busy \|\| uncertain \|\| committed; inert: sourceList.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 87 | [components/movements/PurchaseReceiptDialog.vue:206](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L206) | {{record.number \|\| record.id}} · {{record.warehouse}} / {{record.location}} · {{record.status}} | `disabled: relatedList.result.value.loading; fieldset: busy \|\| uncertain \|\| committed` | 未声明按钮级 title／说明关联 |
| 88 | [components/movements/PurchaseReturnRecords.vue:196](../frontend/src/components/movements/PurchaseReturnRecords.vue#L196) | 导出退货记录 | `disabled: list.exporting.value \|\| invalidDateRange` | 未声明按钮级 title／说明关联 |
| 89 | [components/movements/PurchaseReturnRecords.vue:294](../frontend/src/components/movements/PurchaseReturnRecords.vue#L294) | {{row.purchaseOrderNo}} | `inert: list.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 90 | [components/movements/PurchaseReturnRecords.vue:300](../frontend/src/components/movements/PurchaseReturnRecords.vue#L300) | {{row.inboundNo}} | `inert: list.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 91 | [components/movements/PurchaseReturnRecords.vue:306](../frontend/src/components/movements/PurchaseReturnRecords.vue#L306) | {{row.outboundNo}} | `inert: list.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 92 | [components/movements/PurchaseReturnRecords.vue:323](../frontend/src/components/movements/PurchaseReturnRecords.vue#L323) | 查看 | `inert: list.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 93 | [components/movements/PurchaseReturnRecords.vue:434](../frontend/src/components/movements/PurchaseReturnRecords.vue#L434) | 打印退货单 | `disabled: busy \|\| readOnly` | 未声明按钮级 title／说明关联 |
| 94 | [components/movements/PurchaseReturnRecords.vue:441](../frontend/src/components/movements/PurchaseReturnRecords.vue#L441) | {{record.status === "待下推" ? "下推采购" : "确认实际退回"}} | `disabled: busy \|\| readOnly` | 未声明按钮级 title／说明关联 |
| 95 | [components/movements/PurchaseReturnRecords.vue:449](../frontend/src/components/movements/PurchaseReturnRecords.vue#L449) | 关闭 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 96 | [components/movements/SalesShipmentDialog.vue:64](../frontend/src/components/movements/SalesShipmentDialog.vue#L64) | 查看详情 | `inert: sourceList.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 97 | [components/movements/SalesShipmentDialog.vue:73](../frontend/src/components/movements/SalesShipmentDialog.vue#L73) | 办理出库 | `disabled: busy\|\|!salesEligibility(state,selected,push).canWork` | title: salesEligibility(state,selected,push).disabledReason |
| 98 | [components/movements/SalesShipmentDialog.vue:75](../frontend/src/components/movements/SalesShipmentDialog.vue#L75) | {{embedded ? '返回详情' : '关闭'}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 99 | [components/movements/SourceRecordWork.vue:22](../frontend/src/components/movements/SourceRecordWork.vue#L22) | {{next.label}} | `disabled: readOnly\|\|busy` | 未声明按钮级 title／说明关联 |
| 100 | [components/operations/CountDetailDrawer.vue:67](../frontend/src/components/operations/CountDetailDrawer.vue#L67) | 关闭详情 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 101 | [components/operations/CountDetailDrawer.vue:74](../frontend/src/components/operations/CountDetailDrawer.vue#L74) | 保存实盘数量 | `disabled: busy \|\| !dirty \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 102 | [components/operations/CountDetailDrawer.vue:74](../frontend/src/components/operations/CountDetailDrawer.vue#L74) | {{record.status === '待开始' ? '开始盘点' : '完成盘点'}} | `disabled: busy \|\| state.meta.companyId==='all'` | 未声明按钮级 title／说明关联 |
| 103 | [components/overview/OverviewSupportingPanel.vue:64](../frontend/src/components/overview/OverviewSupportingPanel.vue#L64) | {{row.number \|\| row.id}} {{row.summary}} | `disabled: detailsLoading` | 未声明按钮级 title／说明关联 |
| 104 | [components/overview/OverviewWorkspace.vue:84](../frontend/src/components/overview/OverviewWorkspace.vue#L84) | 重试 | `disabled: view.query.loading` | 未声明按钮级 title／说明关联 |
| 105 | [components/overview/OverviewWorkspace.vue:87](../frontend/src/components/overview/OverviewWorkspace.vue#L87) | {{taskSummary(row, view.kind).materialLabel}} {{taskSummary(row, view.kind).contextLabel}} 单据号： {{ta | `disabled: view.query.loading` | 未声明按钮级 title／说明关联 |
| 106 | [components/settings/BarcodeSettingsPanel.vue:33](../frontend/src/components/settings/BarcodeSettingsPanel.vue#L33) | \`编辑${row.type}\` | `disabled: busy \|\| loading` | title: 编辑规则 |
| 107 | [components/settings/BarcodeSettingsPanel.vue:34](../frontend/src/components/settings/BarcodeSettingsPanel.vue#L34) | \`${row.status === '停用' ? '启用' : '停用'}${row.type}\` | `disabled: busy \|\| loading` | title: row.status === '停用' ? '启用规则' : '停用规则' |
| 108 | [components/settings/BarcodeSettingsPanel.vue:35](../frontend/src/components/settings/BarcodeSettingsPanel.vue#L35) | \`打印${row.type}样张\` | `disabled: busy \|\| loading` | title: 打印样张 |
| 109 | [components/settings/BarcodeSettingsPanel.vue:36](../frontend/src/components/settings/BarcodeSettingsPanel.vue#L36) | \`删除${row.type}\` | `disabled: busy \|\| loading` | title: 删除规则 |
| 110 | [components/settings/BarcodeSettingsPanel.vue:52](../frontend/src/components/settings/BarcodeSettingsPanel.vue#L52) | 打印 | `disabled: busy \|\| loading; inert: loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 111 | [components/settings/CompanySettingsPanel.vue:16](../frontend/src/components/settings/CompanySettingsPanel.vue#L16) | 编辑 | `disabled: busy \|\| loading; inert: loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 112 | [components/settings/CompanySettingsPanel.vue:16](../frontend/src/components/settings/CompanySettingsPanel.vue#L16) | {{company.status === '停用' ? '启用' : '停用'}} | `disabled: busy \|\| loading; inert: loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 113 | [components/settings/CompanySettingsPanel.vue:16](../frontend/src/components/settings/CompanySettingsPanel.vue#L16) | 删除 | `disabled: busy \|\| loading; inert: loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 114 | [components/settings/ConfigFieldSettingsPanel.vue:33](../frontend/src/components/settings/ConfigFieldSettingsPanel.vue#L33) | \`编辑${row.label}\` | `disabled: busy \|\| loading` | title: 编辑字段 |
| 115 | [components/settings/ConfigFieldSettingsPanel.vue:34](../frontend/src/components/settings/ConfigFieldSettingsPanel.vue#L34) | \`上移${row.label}\` | `disabled: busy \|\| index === 0` | title: 上移 |
| 116 | [components/settings/ConfigFieldSettingsPanel.vue:35](../frontend/src/components/settings/ConfigFieldSettingsPanel.vue#L35) | \`下移${row.label}\` | `disabled: busy \|\| index === rows.length - 1` | title: 下移 |
| 117 | [components/settings/ConfigFieldSettingsPanel.vue:36](../frontend/src/components/settings/ConfigFieldSettingsPanel.vue#L36) | \`${row.builtIn ? '隐藏' : '删除'}${row.label}\` | `disabled: busy \|\| loading` | title: row.builtIn ? '系统字段只能隐藏' : '删除字段' |
| 118 | [components/settings/InitialStockSettingsPanel.vue:44](../frontend/src/components/settings/InitialStockSettingsPanel.vue#L44) | 导出当前仓库 | `disabled: exporting` | 未声明按钮级 title／说明关联 |
| 119 | [components/settings/InitialStockSettingsPanel.vue:45](../frontend/src/components/settings/InitialStockSettingsPanel.vue#L45) | 清空预览 | `disabled: busy \|\| !previewActive` | 未声明按钮级 title／说明关联 |
| 120 | [components/settings/InitialStockSettingsPanel.vue:46](../frontend/src/components/settings/InitialStockSettingsPanel.vue#L46) | 确认导入 | `disabled: busy \|\| !previewActive \|\| rows.some(row => row.errorMessage)` | 未声明按钮级 title／说明关联 |
| 121 | [components/settings/MasterDataSettingsPanel.vue:43](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L43) | \`编辑物料${row.code}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 编辑 |
| 122 | [components/settings/MasterDataSettingsPanel.vue:44](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L44) | \`${statusAction(row)}物料${row.code}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: statusAction(row) |
| 123 | [components/settings/MasterDataSettingsPanel.vue:45](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L45) | \`打印物料${row.code}条码\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 打印条码 |
| 124 | [components/settings/MasterDataSettingsPanel.vue:46](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L46) | \`删除物料${row.code}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 删除 |
| 125 | [components/settings/MasterDataSettingsPanel.vue:64](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L64) | \`编辑仓库${row.name}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 编辑 |
| 126 | [components/settings/MasterDataSettingsPanel.vue:65](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L65) | \`${statusAction(row)}仓库${row.name}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: statusAction(row) |
| 127 | [components/settings/MasterDataSettingsPanel.vue:66](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L66) | \`打印仓库${row.name}条码\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 打印条码 |
| 128 | [components/settings/MasterDataSettingsPanel.vue:67](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L67) | \`删除仓库${row.name}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 删除 |
| 129 | [components/settings/MasterDataSettingsPanel.vue:86](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L86) | \`编辑库位${row.code}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 编辑 |
| 130 | [components/settings/MasterDataSettingsPanel.vue:87](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L87) | \`${statusAction(row)}库位${row.code}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: statusAction(row) |
| 131 | [components/settings/MasterDataSettingsPanel.vue:88](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L88) | \`打印库位${row.code}条码\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 打印条码 |
| 132 | [components/settings/MasterDataSettingsPanel.vue:89](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L89) | \`删除库位${row.code}\` | `disabled: busy \|\| loading; inert: loading ? true : undefined` | title: 删除 |
| 133 | [components/settings/RuleParameterSettingsPanel.vue:77](../frontend/src/components/settings/RuleParameterSettingsPanel.vue#L77) | \`编辑${row.name}\` | `disabled: busy \|\| loading` | title: 编辑参数 |
| 134 | [components/settings/RuleParameterSettingsPanel.vue:78](../frontend/src/components/settings/RuleParameterSettingsPanel.vue#L78) | \`${row.status === '停用' ? '启用' : '停用'}${row.name}\` | `disabled: busy \|\| loading` | title: row.status === '停用' ? '启用参数' : '停用参数' |
| 135 | [components/settings/RuleParameterSettingsPanel.vue:79](../frontend/src/components/settings/RuleParameterSettingsPanel.vue#L79) | \`删除${row.name}\` | `disabled: busy \|\| loading` | title: 删除参数 |
| 136 | [components/settings/SettingsOverviewPanel.vue:18](../frontend/src/components/settings/SettingsOverviewPanel.vue#L18) | 重试统计 | `disabled: loading` | 未声明按钮级 title／说明关联 |
| 137 | [components/UnsavedChangesDialog.vue:128](../frontend/src/components/UnsavedChangesDialog.vue#L128) | {{cancelText}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 138 | [components/UnsavedChangesDialog.vue:137](../frontend/src/components/UnsavedChangesDialog.vue#L137) | {{confirmText}} | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 139 | [pages/WarehouseMovementPage.vue:344](../frontend/src/pages/WarehouseMovementPage.vue#L344) | 导出当前结果 | `disabled: list.exporting.value` | 未声明按钮级 title／说明关联 |
| 140 | [pages/WarehouseMovementPage.vue:351](../frontend/src/pages/WarehouseMovementPage.vue#L351) | {{kind === "inbound" ? "其他入库" : "其他出库"}} | `disabled: readOnly` | title: readOnly ? '请先选择具体公司' : '' |
| 141 | [pages/WarehouseMovementPage.vue:468](../frontend/src/pages/WarehouseMovementPage.vue#L468) | 批量收货 | `disabled: readOnly \|\| list.result.value.loading \|\| !batchCanWork` | 未声明按钮级 title／说明关联 |
| 142 | [pages/WarehouseMovementPage.vue:476](../frontend/src/pages/WarehouseMovementPage.vue#L476) | 批量质检 | `disabled: readOnly \|\| list.result.value.loading \|\| !selectedReceipts.length` | 未声明按钮级 title／说明关联 |
| 143 | [pages/WarehouseOperationsPage.vue:285](../frontend/src/pages/WarehouseOperationsPage.vue#L285) | 导出 | `disabled: list.exporting.value` | 未声明按钮级 title／说明关联 |
| 144 | [pages/WarehouseOperationsPage.vue:292](../frontend/src/pages/WarehouseOperationsPage.vue#L292) | 新建盘点 | `disabled: state.meta.companyId === 'all'` | title: 新建盘点; aria-describedby: state.meta.companyId === 'all' ? 'wm-operations-scope-note' : undefined |
| 145 | [pages/WarehouseOperationsPage.vue:301](../frontend/src/pages/WarehouseOperationsPage.vue#L301) | 发起调拨 | `disabled: state.meta.companyId === 'all'` | title: 发起调拨; aria-describedby: state.meta.companyId === 'all' ? 'wm-operations-scope-note' : undefined |
| 146 | [pages/WarehouseOperationsPage.vue:404](../frontend/src/pages/WarehouseOperationsPage.vue#L404) | 查看 | `inert: list.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 147 | [pages/WarehouseOperationsPage.vue:410](../frontend/src/pages/WarehouseOperationsPage.vue#L410) | {{row.status === "待开始" ? "开始盘点" : "录入实盘"}} | `disabled: state.workingCount > 0 \|\| state.meta.companyId === 'all' ; inert: list.result.value.loading ? true : undefined` | title: disabledReason(row) \|\| '推进盘点'; aria-describedby: disabledReason(row) ? 'wm-operations-scope-note' : undefined |
| 148 | [pages/WarehouseOperationsPage.vue:534](../frontend/src/pages/WarehouseOperationsPage.vue#L534) | 查看 | `inert: list.result.value.loading ? true : undefined` | 未声明按钮级 title／说明关联 |
| 149 | [pages/WarehouseOperationsPage.vue:540](../frontend/src/pages/WarehouseOperationsPage.vue#L540) | {{transferNextAction(row)?.label}} | `disabled: state.workingCount > 0 \|\| state.meta.companyId === 'all' ; inert: list.result.value.loading ? true : undefined` | title: disabledReason(row) \|\| '推进调拨'; aria-describedby: disabledReason(row) ? 'wm-operations-scope-note' : undefined |
| 150 | [pages/WarehouseOverviewPage.vue:201](../frontend/src/pages/WarehouseOverviewPage.vue#L201) | item.label | `disabled: state.meta.companyId === 'all'` | title: state.meta.companyId === 'all' ? '请先选择具体公司' : '' |
| 151 | [pages/WarehouseSettingsPage.vue:500](../frontend/src/pages/WarehouseSettingsPage.vue#L500) | 参数概况 | `disabled: busy` | 未声明按钮级 title／说明关联 |
| 152 | [pages/WarehouseSettingsPage.vue:507](../frontend/src/pages/WarehouseSettingsPage.vue#L507) | 导出 | `disabled: list.exporting.value` | 未声明按钮级 title／说明关联 |
| 153 | [pages/WarehouseSettingsPage.vue:510](../frontend/src/pages/WarehouseSettingsPage.vue#L510) | 恢复默认字段 | `disabled: busy \|\| configReadOnly` | aria-describedby: configReadOnly ? 'warehouse-settings-scope-note' : undefined |
| 154 | [pages/WarehouseSettingsPage.vue:513](../frontend/src/pages/WarehouseSettingsPage.vue#L513) | {{primaryAction.label}} | `disabled: busy \|\| (configurationTab && configReadOnly)` | aria-describedby: configurationTab && configReadOnly ? 'warehouse-settings-scope-note' : undefined |

## 弹窗确认条件：9 处

与上面的公共确认按钮重叠；业务表单只传布尔条件，未统一传入按钮提示原因。

| 位置 | 容器 | confirm-disabled |
| --- | --- | --- |
| [components/actions/WarehouseActionDialog.vue:375](../frontend/src/components/actions/WarehouseActionDialog.vue#L375) | WarehouseDialog | `committed` |
| [components/movements/BatchReceiptDialog.vue:57](../frontend/src/components/movements/BatchReceiptDialog.vue#L57) | WarehouseDialog | `committed \|\| (!uncertain && Boolean(sourceReason)) \|\| state.meta.companyId === 'all'` |
| [components/movements/OutboundPreparationDialog.vue:24](../frontend/src/components/movements/OutboundPreparationDialog.vue#L24) | WarehouseDialog | `committed\|\|state.meta.companyId==='all'` |
| [components/movements/OutsourcedConsumptionDialog.vue:35](../frontend/src/components/movements/OutsourcedConsumptionDialog.vue#L35) | WarehouseDialog | `committed\|\|state.meta.companyId==='all'\|\|!draft.lines.length` |
| [components/movements/ProductionReceiptDialog.vue:166](../frontend/src/components/movements/ProductionReceiptDialog.vue#L166) | MovementDialog | `committed \|\| (!uncertain && (!eligibility.canWork \|\| Boolean(validation.message)))` |
| [components/movements/ProductionReturnDialog.vue:61](../frontend/src/components/movements/ProductionReturnDialog.vue#L61) | WarehouseDialog | `committed\|\|state.meta.companyId==='all'\|\|!draft.lines.some(row=>row.selected)` |
| [components/movements/PurchaseReceiptDialog.vue:171](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L171) | MovementDialog | `committed \|\| (!uncertain && (!eligibility.canWork \|\| !draft.lines.some(line => line.selected && Number(line.quantity) > 0)))` |
| [components/movements/PurchaseReturnDialog.vue:44](../frontend/src/components/movements/PurchaseReturnDialog.vue#L44) | WarehouseDialog | `committed\|\|!draft.lines.some(line=>line.selected)\|\|state.meta.companyId==='all'` |
| [components/movements/ReceiptQualityDialog.vue:49](../frontend/src/components/movements/ReceiptQualityDialog.vue#L49) | WarehouseDialog | `committed \|\| (!uncertain && Boolean(disabledReason))` |

## 非 Teleport 组件禁用传递：38 处

含共用控件内部转发及分页调用，不能与原生按钮数量相加。Teleport 的 disabled 只改变传送目标，不代表不可操作，已经排除。

| 位置 | 组件／名称 | disabled 条件 |
| --- | --- | --- |
| [App.vue:537](../frontend/src/App.vue#L537) | WarehouseSearchSelect · 公司范围 | `loading \|\| scopeLoading \|\| pageBusy \|\| currentPage === 'permissions'` |
| [components/common/WarehouseCompanyFormScope.vue:15](../frontend/src/components/common/WarehouseCompanyFormScope.vue#L15) | WarehouseSearchSelect · 业务所属公司 | `scope.locked.value \|\| scope.loading.value` |
| [components/common/WarehouseDatePicker.vue:27](../frontend/src/components/common/WarehouseDatePicker.vue#L27) | PlatformDatePicker · ariaLabel | `disabled` |
| [components/common/WarehouseEntitySelect.vue:45](../frontend/src/components/common/WarehouseEntitySelect.vue#L45) | WarehouseSearchSelect · label | `disabled` |
| [components/common/WarehousePagination.vue:14](../frontend/src/components/common/WarehousePagination.vue#L14) | PlatformSelect · 每页条数 | `loading \|\| disabled` |
| [components/common/WarehouseSearchSelect.vue:44](../frontend/src/components/common/WarehouseSearchSelect.vue#L44) | PlatformSearchSelect · ariaLabel | `disabled` |
| [components/common/WarehouseTableFilter.vue:35](../frontend/src/components/common/WarehouseTableFilter.vue#L35) | PlatformTableFilterMenu · ariaLabel | `disabled` |
| [components/movements/BatchReceiptDialog.vue:74](../frontend/src/components/movements/BatchReceiptDialog.vue#L74) | WarehouseSearchSelect · \`${order.number} ${line.code} 仓库\` | `!line.selected` |
| [components/movements/BatchReceiptDialog.vue:75](../frontend/src/components/movements/BatchReceiptDialog.vue#L75) | WarehouseEntitySelect · \`${order.number} ${line.code} 库位\` | `!line.selected\|\|!line.warehouse` |
| [components/movements/OutboundPreparationDialog.vue:26](../frontend/src/components/movements/OutboundPreparationDialog.vue#L26) | WarehouseEntitySelect · \`${line.code} 备货库存\` | `busy` |
| [components/movements/OutsourcedConsumptionDialog.vue:39](../frontend/src/components/movements/OutsourcedConsumptionDialog.vue#L39) | WarehouseEntitySelect · \`${line.materialCode} 耗用库存\` | `busy` |
| [components/movements/ProductionIssueDialog.vue:110](../frontend/src/components/movements/ProductionIssueDialog.vue#L110) | WarehousePagination · 图标／动态入口 | `dirty\|\|busy` |
| [components/movements/ProductionIssueDialog.vue:118](../frontend/src/components/movements/ProductionIssueDialog.vue#L118) | WarehousePagination · 图标／动态入口 | `dirty\|\|busy` |
| [components/movements/ProductionIssueDialog.vue:122](../frontend/src/components/movements/ProductionIssueDialog.vue#L122) | WarehouseEntitySelect · 领料仓库 | `!formEditable` |
| [components/movements/ProductionIssueDialog.vue:123](../frontend/src/components/movements/ProductionIssueDialog.vue#L123) | WarehouseEntitySelect · \`${material(line).code} 备货批次\` | `!formEditable` |
| [components/movements/ProductionReceiptDialog.vue:178](../frontend/src/components/movements/ProductionReceiptDialog.vue#L178) | WarehousePagination · 图标／动态入口 | `dirty \|\| busy` |
| [components/movements/ProductionReceiptDialog.vue:182](../frontend/src/components/movements/ProductionReceiptDialog.vue#L182) | WarehouseSearchSelect · 入库仓库 | `!eligibility.canWork \|\| busy` |
| [components/movements/ProductionReceiptDialog.vue:182](../frontend/src/components/movements/ProductionReceiptDialog.vue#L182) | WarehouseEntitySelect · 上架库位 | `!eligibility.canWork\|\|!draft.warehouse\|\|busy` |
| [components/movements/ProductionReceiptDialog.vue:182](../frontend/src/components/movements/ProductionReceiptDialog.vue#L182) | WarehouseDatePicker · 入库日期 | `!eligibility.canWork` |
| [components/movements/ProductionReceiptDialog.vue:199](../frontend/src/components/movements/ProductionReceiptDialog.vue#L199) | WarehouseSearchSelect · \`${line.code} 入库仓库\` | `!eligibility.canWork \|\| !draft.lines[index].selected \|\| busy` |
| [components/movements/ProductionReceiptDialog.vue:203](../frontend/src/components/movements/ProductionReceiptDialog.vue#L203) | WarehouseEntitySelect · \`${line.code} 上架库位\` | `!eligibility.canWork\|\|!draft.lines[index].selected\|\|!draft.lines[index].warehouse\|\|busy` |
| [components/movements/ProductionReturnDialog.vue:65](../frontend/src/components/movements/ProductionReturnDialog.vue#L65) | WarehouseEntitySelect · 退料仓库 | `busy\|\|committed` |
| [components/movements/ProductionReturnDialog.vue:65](../frontend/src/components/movements/ProductionReturnDialog.vue#L65) | WarehouseDatePicker · 退料日期 | `busy \|\| committed` |
| [components/movements/ProductionReturnDialog.vue:66](../frontend/src/components/movements/ProductionReturnDialog.vue#L66) | WarehouseEntitySelect · \`${line.code} 退料库位\` | `!line.selected\|\|busy\|\|committed` |
| [components/movements/ProductionReturnDialog.vue:67](../frontend/src/components/movements/ProductionReturnDialog.vue#L67) | WarehousePagination · 图标／动态入口 | `busy` |
| [components/movements/PurchaseReceiptDialog.vue:195](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L195) | WarehousePagination · 图标／动态入口 | `dirty \|\| busy` |
| [components/movements/PurchaseReceiptDialog.vue:203](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L203) | WarehouseSearchSelect · \`${line.code} 入库仓库\` | `!draft.lines[index].selected` |
| [components/movements/PurchaseReceiptDialog.vue:203](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L203) | WarehouseEntitySelect · \`${line.code} 上架库位\` | `!draft.lines[index].selected\|\|busy` |
| [components/movements/PurchaseReturnDialog.vue:47](../frontend/src/components/movements/PurchaseReturnDialog.vue#L47) | WarehouseSearchSelect · 退货类型 | `busy\|\|committed` |
| [components/movements/PurchaseReturnDialog.vue:48](../frontend/src/components/movements/PurchaseReturnDialog.vue#L48) | WarehouseEntitySelect · \`${line.code} 原批次库存\` | `!line.selected\|\|busy\|\|committed` |
| [components/movements/PurchaseReturnRecords.vue:350](../frontend/src/components/movements/PurchaseReturnRecords.vue#L350) | WarehousePagination · 图标／动态入口 | `Boolean(selected)` |
| [components/overview/OverviewWorkspace.vue:64](../frontend/src/components/overview/OverviewWorkspace.vue#L64) | WarehousePagination · 图标／动态入口 | `workspace.state.workingCount > 0` |
| [components/settings/InitialStockSettingsPanel.vue:37](../frontend/src/components/settings/InitialStockSettingsPanel.vue#L37) | WarehouseEntitySelect · 导入仓库 | `previewActive \|\| busy` |
| [pages/WarehouseInventoryPage.vue:266](../frontend/src/pages/WarehouseInventoryPage.vue#L266) | WarehousePagination · 图标／动态入口 | `Boolean(action \|\| selected.id)` |
| [pages/WarehouseMovementPage.vue:542](../frontend/src/pages/WarehouseMovementPage.vue#L542) | WarehousePagination · 图标／动态入口 | `Boolean(source \|\| selected.id \|\| batchMode)` |
| [pages/WarehouseOperationsPage.vue:563](../frontend/src/pages/WarehouseOperationsPage.vue#L563) | WarehousePagination · 图标／动态入口 | `Boolean(action \|\| selected.id)` |
| [pages/WarehouseSettingsPage.vue:490](../frontend/src/pages/WarehouseSettingsPage.vue#L490) | SettingsNavigation · 参数概况 | `busy` |
| [pages/WarehouseSettingsPage.vue:589](../frontend/src/pages/WarehouseSettingsPage.vue#L589) | WarehousePagination · 图标／动态入口 | `busy \|\| dialogOpen \|\| Boolean(selectedStockId)` |

## 已有多选提示包装：10 处

这些是已有机制；处于父级 inert 或上层浮层遮挡时仍不应重新开放交互。

| 位置 | 组件 |
| --- | --- |
| [components/actions/TransferStockPicker.vue:57](../frontend/src/components/actions/TransferStockPicker.vue#L57) | WarehouseSelectionHint |
| [components/actions/WarehouseActionDialog.vue:382](../frontend/src/components/actions/WarehouseActionDialog.vue#L382) | WarehouseSelectionHint |
| [components/movements/BatchReceiptDialog.vue:72](../frontend/src/components/movements/BatchReceiptDialog.vue#L72) | WarehouseSelectionHint |
| [components/movements/MovementLinesTable.vue:184](../frontend/src/components/movements/MovementLinesTable.vue#L184) | WarehouseSelectionHint |
| [components/movements/MovementLinesTable.vue:300](../frontend/src/components/movements/MovementLinesTable.vue#L300) | WarehouseSelectionHint |
| [components/movements/ProductionIssueDialog.vue:114](../frontend/src/components/movements/ProductionIssueDialog.vue#L114) | WarehouseSelectionHint |
| [components/movements/ProductionReceiptDialog.vue:185](../frontend/src/components/movements/ProductionReceiptDialog.vue#L185) | WarehouseSelectionHint |
| [components/movements/ProductionReturnDialog.vue:66](../frontend/src/components/movements/ProductionReturnDialog.vue#L66) | WarehouseSelectionHint |
| [components/movements/PurchaseReceiptDialog.vue:203](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L203) | WarehouseSelectionHint |
| [components/movements/PurchaseReturnDialog.vue:48](../frontend/src/components/movements/PurchaseReturnDialog.vue#L48) | WarehouseSelectionHint |

## 可点击记录行：21 处

公共指令在 disabled 时直接返回，现阶段不统一触发原因提示；部分行另处于 inert。纯查询／查看不应被误判为业务写入。

| 位置 | 当前绑定 |
| --- | --- |
| [components/inventory/InventoryAgingPanel.vue:235](../frontend/src/components/inventory/InventoryAgingPanel.vue#L235) | `{ open: () => emit('open-detail', item.row), disabled: busy \|\| list.result.value.loading }` |
| [components/inventory/InventoryLedger.vue:306](../frontend/src/components/inventory/InventoryLedger.vue#L306) | `{ open: () => emit('open-detail', row), disabled: loading \|\| state.workingCount > 0 }` |
| [components/inventory/InventoryTrace.vue:157](../frontend/src/components/inventory/InventoryTrace.vue#L157) | `{ open: event => openSource(entry, event), disabled: !hasLedgerSource(entry) \|\| Boolean(resolvingId) }` |
| [components/movements/MovementLinesTable.vue:293](../frontend/src/components/movements/MovementLinesTable.vue#L293) | `{ open: () => emit('open', row), disabled: loading, keyboard: index === 0 }` |
| [components/movements/ProductionIssueDialog.vue:109](../frontend/src/components/movements/ProductionIssueDialog.vue#L109) | `{ open: () => selectTask(row), disabled: busy }` |
| [components/movements/ProductionReceiptDialog.vue:176](../frontend/src/components/movements/ProductionReceiptDialog.vue#L176) | `{ open: () => selectTask(task), disabled: busy }` |
| [components/movements/PurchaseReceiptDialog.vue:192](../frontend/src/components/movements/PurchaseReceiptDialog.vue#L192) | `{ open: () => selectOrder(order), disabled: busy }` |
| [components/movements/PurchaseReturnRecords.vue:285](../frontend/src/components/movements/PurchaseReturnRecords.vue#L285) | `{ open: () => openReturn(row), disabled: busy, keyboard: index === 0 }` |
| [components/movements/SalesShipmentDialog.vue:64](../frontend/src/components/movements/SalesShipmentDialog.vue#L64) | `{ open: () => selectedId = row.id, disabled: busy }` |
| [components/movements/SalesShipmentDialog.vue:73](../frontend/src/components/movements/SalesShipmentDialog.vue#L73) | `{ open: () => openPush(push), disabled: busy }` |
| [components/overview/OverviewDocumentsDialog.vue:27](../frontend/src/components/overview/OverviewDocumentsDialog.vue#L27) | `{ open: () => emit('open-record', { kind: row.kind \|\| kind, record: row }), disabled: list.result.value.loading \|\| suspended }` |
| [components/settings/BarcodeSettingsPanel.vue:24](../frontend/src/components/settings/BarcodeSettingsPanel.vue#L24) | `{ open: () => emit('edit', row), disabled: busy \|\| loading }` |
| [components/settings/CompanySettingsPanel.vue:16](../frontend/src/components/settings/CompanySettingsPanel.vue#L16) | `{ open: () => emit('edit', company), disabled: busy \|\| loading }` |
| [components/settings/ConfigFieldSettingsPanel.vue:27](../frontend/src/components/settings/ConfigFieldSettingsPanel.vue#L27) | `{ open: () => emit('edit', row), disabled: busy \|\| loading }` |
| [components/settings/InitialStockSettingsPanel.vue:56](../frontend/src/components/settings/InitialStockSettingsPanel.vue#L56) | `{ open: () => emit('open-detail', row), disabled: previewActive \|\| detailBusy \|\| !row.id }` |
| [components/settings/MasterDataSettingsPanel.vue:36](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L36) | `{ open: () => emit('edit', row), disabled: busy \|\| loading }` |
| [components/settings/MasterDataSettingsPanel.vue:58](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L58) | `{ open: () => emit('edit', row), disabled: busy \|\| loading }` |
| [components/settings/MasterDataSettingsPanel.vue:79](../frontend/src/components/settings/MasterDataSettingsPanel.vue#L79) | `{ open: () => emit('edit', row), disabled: busy \|\| loading }` |
| [components/settings/RuleParameterSettingsPanel.vue:71](../frontend/src/components/settings/RuleParameterSettingsPanel.vue#L71) | `{ open: () => emit('edit', row), disabled: busy \|\| loading }` |
| [pages/WarehouseOperationsPage.vue:386](../frontend/src/pages/WarehouseOperationsPage.vue#L386) | `{ open: () => selected = { kind: 'count', id: row.id }, disabled: state.workingCount > 0 }` |
| [pages/WarehouseOperationsPage.vue:510](../frontend/src/pages/WarehouseOperationsPage.vue#L510) | `{ open: () => selected = { kind: 'transfer', id: row.id }, disabled: state.workingCount > 0 }` |

## 其他入口

- [打印预览动态按钮](../frontend/src/utils/printing/window.js#L14)：准备内容、登记发起期间禁用，需同步显示当前阶段原因；准备失败使用现有错误提示。此按钮不在 Vue AST 数量中。
- [设置分类导航](../frontend/src/components/settings/SettingsNavigation.vue#L42)：分类和子标签由 inert 整块禁用，不只是单个按钮属性。
- [期初选择文件](../frontend/src/components/settings/InitialStockSettingsPanel.vue#L40)：label 包装的文件 input 在 busy／loading 时禁用，需解释加载、导入中或公司只读。
- [设置字段启停](../frontend/src/components/settings/ConfigFieldSettingsPanel.vue#L28)：禁用 checkbox 未接入原因包装。
- [权限部门及包含子部门](../frontend/src/components/AdminPermissionSettings.vue#L995)：forcedDepartmentIds 对应强制来源，两个 checkbox 需解释实际授权依据。
- [实体候选适配](../frontend/src/components/common/WarehouseEntitySelect.vue#L29)：当前只把 unavailable 转为 disabled 布尔值，仓库／库位／批次不可选原因没有统一传递。
- [记录行公共指令](../frontend/src/utils/recordRow.js#L36)：禁用时直接返回；后续扩展须保留文本选择、内嵌控件隔离和键盘行为。
- [弹窗主体](../frontend/src/components/common/WarehouseDialog.vue#L49)及[嵌入办理主体](../frontend/src/components/movements/MovementDialog.vue#L51)：effectiveBusy 会使整个主体 inert，插槽中的添加物料、候选选择和查询同样被阻断；原因提示不能放在已 inert 的子树中。
- [App 离开保护](../frontend/src/App.vue#L362)：页面、范围加载或业务处理中会拦截导航等动作，已有页面错误提示但文案统一为“正在保存”，需要按实际阶段细化。未保存确认框已经存在，不应重复创建。

仓储以外的共享 Sidebar／TopBar 内部按钮不纳入源码统计；本地传入的业务范围、busy 与离开保护仍应提供可访问说明，不修改其他 App。
