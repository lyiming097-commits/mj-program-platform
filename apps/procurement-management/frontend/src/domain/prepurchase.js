export function prePurchaseRegistrationReason(state) {
  return state.server && state.server.access?.features?.prePurchaseRegistrationSimplified !== true
    ? '预采购登记精简需要配套后端更新；当前可查看，暂不能提交登记。' : '';
}

// The supplier directory can return six decimal places. Purchase prices preserve six places.
export const normalizeMakingPrice = value => String(value ?? '').replace(/(\.\d{6})0+$/, '$1');

export function makingRequest(rows, form, operationId, signature='', allowedSupplierProfileIds=null) {
  if(!rows.length)throw new Error('请先选择待制单物料。');
  const kinds=new Set(rows.map(row=>row.kind||'purchase'));
  if(kinds.size!==1)throw new Error('普通采购与委外请分开制单。');
  const kind=rows[0].kind||'purchase';
  const ledgers=new Set(rows.map(row=>row.ledgerId));
  if(rows.some(row=>row.purchaserUserId) && new Set(rows.map(row=>row.purchaserUserId || row.handlerUserId)).size!==1)throw new Error('不同采购负责人的余额请分批制单。');
  if(ledgers.size!==1)throw new Error('一次仅允许同一公司账套的物料，请取消跨账套选择。');
  if(!form.supplierProfileId||!form.buyerUserId)throw new Error('请选择供应商和采购负责人。');
  if(allowedSupplierProfileIds && !allowedSupplierProfileIds.includes(form.supplierProfileId))throw new Error('所选供应商不覆盖全部物料，请重新选择可供货供应商。');
  return {...(kind==='outsource'?{kind}:{}),ledgerId:rows[0].ledgerId,operationId,supplierProfileId:form.supplierProfileId,
    buyerUserId:form.buyerUserId,...(form.approverUserId?{approverUserId:form.approverUserId}:{}),note:form.note||'',previewSignature:signature,
    items:rows.map(row=>({prePurchaseId:row.id,expectedVersion:Number(row.version),quantity:String(row.makingQuantity),
      unitPrice:normalizeMakingPrice(row.unitPrice),requiredDate:row.deliveryDate}))};
}

export function documentFilters(search) {
  const params=new URLSearchParams(search),made=params.get('makingView')==='made';
  let filters={};
  try {const parsed=JSON.parse(params.get(made?'madeFilters':'makingFilters')||'{}');if(parsed&&typeof parsed==='object'&&!Array.isArray(parsed))filters=parsed;}catch{}
  if(!made){
    if(params.has('makingOwner'))filters.handlerUserId=params.get('makingOwner');
    if(params.has('makingFrom')||params.has('makingTo'))filters.requiredDate={
      from:params.has('makingFrom')?params.get('makingFrom'):filters.requiredDate?.from||'',
      to:params.has('makingTo')?params.get('makingTo'):filters.requiredDate?.to||''};
  }
  return filters;
}

export function documentQuery(search, ledgerId, {headerFilters=true,kind='purchase'}={}) {
  const params=new URLSearchParams(search),result={page:params.get('makingPage')||'1',pageSize:params.get('makingSize')||'20',
    ...(kind==='outsource'?{kind}:{}),q:params.get('makingSearch')||'',history:params.get('makingHistory')||'pending'};
  if(ledgerId&&ledgerId!=='all')result.ledgerId=ledgerId;
  if(params.get('makingTask'))result.taskId=params.get('makingTask');
  const filters=documentFilters(search);
  if(params.get('makingView')!=='made'){
    if(params.get('makingPurchaser') && params.get('makingPurchaser') !== 'all')result.purchaserUserId=params.get('makingPurchaser');
    if(filters.handlerUserId)result.handlerUserId=filters.handlerUserId;
    if(filters.requiredDate?.from)result.requiredFrom=filters.requiredDate.from;
    if(filters.requiredDate?.to)result.requiredTo=filters.requiredDate.to;
  }
  if(headerFilters&&Object.keys(filters).length)result.filters=JSON.stringify(filters);
  return result;
}
