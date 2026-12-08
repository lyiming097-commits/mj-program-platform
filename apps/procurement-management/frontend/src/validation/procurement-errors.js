/** Match API serializer paths to the existing editor draft, without reclassifying business errors. */
export function procurementFieldErrors(kind, fields) {
  const aliases = kind === 'demand' ? {
    title: 'name', requesterUserId: 'requester', departmentId: 'department', customerName: 'customer',
    requestedBuyerUserId: 'requestedBuyer', requestedDueDate: 'due', relatedTaskId: 'relatedOrderId',
    detailTemplateKey: 'template', lines: 'products', itemCode: 'code', itemName: 'name',
    unitPrice: 'price', isCustom: 'custom',
  } : kind==='purchaseOrder' ? {supplierProfileId:'supplier',buyerUserId:'buyer',lines:'orderLines',products:'orderLines',unitPrice:'price',requestedDueDate:'due'} : ['review', 'receive'].includes(kind) ? {
    purchaserUserId: 'purchaser',
  } : {};
  return Object.fromEntries(Object.entries(fields).map(([key, message]) => [
    key.split('.').map(part => aliases[part] || part).join('.'), message,
  ]));
}
