/** Inline payment editors are drafts, not financial records. */
export const paymentDraftKeys = [
  'supplier','supplierInput','selectedCandidateIds','candidateIds','selectedOrderIds',
  'amountByOrder','paymentMethod','account','note','nonOrderSupplier',
  'nonOrderSupplierInput','nonOrderSubject','nonOrderAmount','nonOrderMethod',
  'nonOrderAccount','nonOrderNote',
];

export function committedModuleSnapshot(snapshot, baseline) {
  const next=structuredClone(snapshot);
  if(next.data?.paymentState&&baseline?.paymentState){
    for(const key of paymentDraftKeys){
      if(key in baseline.paymentState)next.data.paymentState[key]=structuredClone(baseline.paymentState[key]);
      else delete next.data.paymentState[key];
    }
  }
  return next;
}
