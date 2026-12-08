/** Prevent the preview from using legacy task ownership rules. */
export function taskResponsibilityReason(state) {
  return state.server && state.server.access?.features?.productAssignmentsOnly !== true
    ? '产品采购分工功能需要配套后端更新；当前可查看，暂不能审批、接收或生成任务采购单。' : '';
}

export function receiptPurchaserReason(state) {
  return state.server?.access?.features?.receiptPendingReassignment === true
    ? '' : '改派需配套后端更新。当前可接收已分配给本人的产品。';
}

export function receiptOwnProductsReason(state) {
  return state.server && state.server.access?.features?.receiptOwnProductsOnly !== true
    ? '仅本人产品接收功能需要配套后端更新；当前可查看本人待接收产品，暂不能提交接收。' : '';
}
