
export function partsSupplierGroups(parts, suppliers) {
  const labels = new Map(suppliers.map(supplier => [supplier.value, supplier.label]));
  const groups = new Map();
  for (const part of parts) {
    const supplierId = part.supplierProfileId || '';
    if (!groups.has(supplierId)) groups.set(supplierId, {
      key: `parts-supplier:${supplierId || 'unassigned'}`,
      label: supplierId ? labels.get(supplierId) || '供应商信息不可用' : '未选择供应商',
      rows: [],
    });
    groups.get(supplierId).rows.push(part);
  }
  return [...groups.values()];
}

export function partsSupplierContracts(parts, purchases) {
  const byId = new Map(purchases.map(purchase => [purchase.id, purchase]));
  const contracts = new Map();
  for (const part of parts) {
    for (const purchaseId of part.purchaseIds?.length ? part.purchaseIds : part.purchaseId ? [part.purchaseId] : []) {
    const purchase = byId.get(purchaseId);
    const key = purchase?.documentId || purchase?.server?.id || purchaseId;
    if (!contracts.has(key)) contracts.set(key, {
      key, number: purchase?.number || '采购单信息待刷新', purchaseId, lines: [],
    });
    const contract = contracts.get(key);
    if (!contract.lines.some(line => line.id === purchaseId)) contract.lines.push(purchase || {
      id: purchaseId, name: part.name, code: part.code, unit: part.unit,
      quantity: part.plannedPurchaseQuantity,
    });
    }
  }
  return [...contracts.values()];
}

