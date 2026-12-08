// Read-only fallback for the live preview while the independent API is pending release.
export function legacyStageState(stage, order) {
  const manuallyCompleted = {
    contract: order.orderReviewVerified ?? order.contractLocked,
    split: order.splitLocked,
    archive: order.archived,
  };
  const saved = {
    application: order.application,
    contract: order.companyEntityId || order.productCount || order.contractAmount,
    agreements: order.contractNo || order.contractAttachment?.length || order.hasRegisteredContract,
    split: order.splitProductLines?.length,
    production: order.productionStatus && order.productionStatus !== 'pending',
    shipping: order.shipmentCount || order.shippedProductQuantity,
    invoice: order.invoiceCompletedAmount || order.invoicePendingAmount,
    payment: order.paymentCompletedAmount,
    expense: order.expenseCompletedAmount,
  };
  return manuallyCompleted[stage] ? 'completed' : saved[stage] ? 'current' : 'pending';
}
