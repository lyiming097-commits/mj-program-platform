const coreKeys = new Set(['warehouse', 'material', 'status', 'category']);
const materialSources = new Set(['code', 'name', 'spec', 'category']);

export function inventoryColumnFields(fields, kind) {
  const enabled = fields.filter(field => field.enabled !== false);
  const result = [];
  if (kind === 'material') {
    if (enabled.some(field => field.key === 'material')) result.push({ key: 'keyword', kind: 'keyword', label: '物料搜索' });
    const product = enabled.find(field => field.key === 'product' || field.sourceKey === 'product');
    if (product) result.push({ key: 'product', kind: 'product', label: product.fieldLabel || product.label || '产品型号' });
  } else if (enabled.some(field => field.key === 'location')) {
    result.push({ key: 'location', kind: 'location', label: '库位选择' });
  }
  for (const field of enabled) {
    const source = field.sourceKey || 'name';
    if (coreKeys.has(field.key) || field.key === 'product' || source === 'product') continue;
    if (kind === 'material' ? !materialSources.has(source) : source !== 'location') continue;
    result.push({ key: field.key, kind: 'custom', source, label: field.key === 'location' ? '库位文字' : field.fieldLabel || field.label || field.key });
  }
  return result;
}

export function inventoryColumnReset(fields, kind) {
  return {
    filters: kind === 'material' ? { keyword: '', materialId: '', product: '' } : { location: 'all' },
    custom: inventoryColumnFields(fields.map(field => ({ ...field, enabled: true })), kind)
      .filter(field => field.kind === 'custom').map(field => field.key),
  };
}
