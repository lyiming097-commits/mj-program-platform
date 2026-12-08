
/** Return the current line's blocking reason; an empty reason permits dispatch. */
export function warehouseDispatchReason(state, purchaseId) {
  if (!purchaseId) return '尚未生成采购单，请先保存采购登记并生成采购单。';
  const purchase = state.purchases.find(row => row.id === purchaseId);
  const order = purchase?.server;
  if (!order || order.ledgerId !== state.context.account && !((state.context.account==='all'))) return '采购明细不属于当前账套，请重新选择。';
  if (order.kind !== 'purchase') return '此入口仅用于普通采购，委外采购在确认下单后自动发布到仓库。';
  if (order.status === 'draft') return '采购单仍为草稿，请先提交采购审批并确认下单。';
  if (order.status === 'pending') return '采购单正在等待采购审批，审批通过并确认下单后才可下推仓库。';
  if (order.status === 'returned') return '采购单已被退回，请修改后重新审批并确认下单。';
  if (order.status === 'approved') return '采购单已审批通过，请先确认下单，再下推仓库。';
  if (order.status === 'cancelled') return '采购单已取消，不能下推仓库。';
  if (order.status !== 'ordered') return '采购单尚未通过采购审批，请先完成审批并确认下单。';
  if (!order.orderedContractId) return '采购单缺少确认下单的合同，请刷新并核对下单结果。';
  if (purchase.warehouseDocument || purchase.collaboration?.released || order.warehousePublication?.lineIds?.includes(order.lineId)) {
    return '该采购明细已下推仓库，请查看同步状态和仓库回执。';
  }
  return '';
}
