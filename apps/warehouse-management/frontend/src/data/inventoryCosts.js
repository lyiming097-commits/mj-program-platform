// Procurement and inherited lot costs retain six exact decimal places.
export function costError(value) {
  if (value === null || value === undefined || String(value).trim() === '') return '请填写库存单位成本（可填写 0）';
  const match = /^(\d+)(?:\.(\d+))?$/.exec(String(value).trim());
  if (!match || (match[2] || '').replace(/0+$/, '').length > 6) return '库存单位成本须为非负数，最多六位小数';
  if (BigInt(match[1]) >= 10n ** 16n) return '库存单位成本超出允许范围';
  return '';
}

export function costText(value) {
  if (costError(value)) return value ?? '未提供';
  const [whole, fraction = ''] = String(value).trim().split('.');
  return `${BigInt(whole)}.${fraction.padEnd(6,'0').slice(0,6)}`;
}

export function sourceCost(line = {}) {
  const value = line.unitCost ?? line.sourceUnitPrice ?? line.price ?? line.unitPrice ?? '';
  return value === '' ? '' : costText(value);
}

export function zeroCostLines(lines = []) {
  return lines.filter(line => line.selected !== false && (line.quantity === undefined || Number(line.quantity) > 0) && !costError(line.unitCost) && /^0+(?:\.0+)?$/.test(String(line.unitCost)));
}

export function zeroCostDescriptor(descriptor = {}, lines = [], companyName = '') {
  const zeros = zeroCostLines(lines);
  if (!zeros.length) return descriptor;
  return {...descriptor, title: '确认按零成本办理吗？', confirmText: '确认按零成本办理',
    message: `${descriptor.message || ''} 以下明细的库存单位成本为 0，库存数量增加后对应库存金额仍为 0。`,
    summary: [...(descriptor.summary || []), ...zeros.map(line => ({
      label: `${line.companyName || companyName || '当前公司'} · ${line.documentNo || line.number || '本次登记'}`,
      value: `${line.code || line.materialCode || ''} ${line.name || line.materialName || '物料'} · 批次 ${line.batchNo || line.batch || '提交时生成'} · 数量 ${line.quantity ?? '—'} ${line.unit || ''} · 库存单位成本 0`,
    }))]};
}

export function confirmationSnapshot(companyId, lines, form) {
  const fields = form ? [...form.querySelectorAll('input,select,textarea')].map(node => [node.name, node.type, node.value, node.checked, node.disabled]) : [];
  return JSON.stringify({companyId, lines, fields});
}

export function formCostLines(form) {
  return [...(form?.querySelectorAll('[data-inventory-cost]') || [])].map(node => JSON.parse(node.dataset.inventoryCost)).filter(line => line.selected !== false);
}

export function recordCostLines(record, kind = 'inbound') {
  return (record?.items || record?.lines || []).map(line => ({...line, recordId:record.id, version:record.version, companyId:record.companyId, companyName: kind === 'transfer' ? record.toCompanyName || record.companyName : record.companyName,
    documentNo: record.number, unitCost: line.unitCost ?? line.sourceUnitCost,
    quantity: kind === 'count' ? line.differenceQuantity : (kind === 'inbound' && record.purchaseOrderId && record.workflowVersion >= 2 ? line.acceptedQuantity : line.quantity),
  })).filter(line => Number(line.quantity) > 0);
}
