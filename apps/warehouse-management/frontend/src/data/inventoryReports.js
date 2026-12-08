import { hasAdvancedColumns, visibleColumns } from './tableColumnVisibility.js';

export const INVENTORY_VIEWS = [{ id: 'ledger', label: '库存台账' }];
export function inventoryView() {
  return 'ledger';
}
export function createReportFilters() {
  return {
    materialId: '', materialName: '', specification: '', unit: '',
    warehouseId: '', locationId: '', lotId: '', batch: '',
    category: '', categoryId:'', uncategorized:'', includeDescendants:'', status: '', minAvailable: '', maxAvailable: '',
    planningTrackingNo: '', sort: 'code',
  };
}
function quantityMicros(value, label) {
  const text = String(value).trim();
  if (!/^\d+(?:\.\d{0,6})?$/.test(text)) throw new Error(`${label}须为非负数，最多保留六位小数`);
  const [whole, fraction = ''] = text.split('.');
  const wholeValue = BigInt(whole);
  if (wholeValue >= 100_000_000_000_000n) throw new Error(`${label}超出有效范围`);
  return wholeValue * 1_000_000n + BigInt((fraction + '000000').slice(0, 6));
}
export function reportParameters(filters, businessDate) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(businessDate || ''))) {
    throw new Error('服务端业务日期尚未就绪');
  }
  const minAvailable = filters.minAvailable === '' ? null : quantityMicros(filters.minAvailable, '最小可用数量');
  const maxAvailable = filters.maxAvailable === '' ? null : quantityMicros(filters.maxAvailable, '最大可用数量');
  if (minAvailable !== null && maxAvailable !== null && minAvailable > maxAvailable) {
    throw new Error('最大可用数量不得小于最小可用数量');
  }
  const params = {
    dateStart: businessDate,
    dateEnd: businessDate,
    ...filters,
  };
  return Object.fromEntries(Object.entries(params).filter(([, value]) => value !== '' && value !== 'all' && value !== undefined));
}
export function clearReportFilters(filters) {
  return { ...createReportFilters(), sort: filters.sort || 'code' };
}
export function hasReportFilters(filters) {
  return Object.entries(filters).some(([key, value]) => !['sort','includeDescendants'].includes(key) && value !== '' && value !== 'all' && value !== undefined);
}
export const LEDGER_COLUMNS = [
  ['companyCode', '公司编码', 110, 'standard'], ['companyName', '公司名称', 220, 'standard'],
  ['materialCode', '物料代码', 180, 'standard'], ['materialName', '物料名称', 210, 'standard'], ['specification', '规格型号', 180, 'standard'], ['unit', '基本单位', 100, 'standard'],
  ['warehouseName', '仓库', 180, 'standard'], ['locationCode', '库位', 130, 'standard'], ['batchNo', '批次', 180, 'standard'],
  ['currentOnHandQuantity', '当前现有库存', 170, 'standard'], ['currentLockedQuantity', '当前锁定库存', 170, 'standard'], ['currentAvailableQuantity', '当前可用库存', 170, 'standard'], ['currentInventoryValue', '当前库存金额', 170, 'standard'], ['currentStatus', '当前库存状态', 150, 'standard'],
  ['openingQuantity', '期初结存', 160, 'standard'], ['inboundQuantity', '本期收入', 160, 'standard'], ['outboundQuantity', '本期发出', 160, 'standard'], ['closingQuantity', '期末结存', 160, 'standard'],
  ['currentLastMovementAt', '最近变动', 190, 'standard'], ['balanceId', '库存余额ID', 160, 'advanced'], ['currentUnitCost', '当前库存单位成本', 190, 'advanced'], ['planningTrackingNo', '计划跟踪号', 220, 'advanced'], ['fiscalYear', '会计年度', 100, 'advanced'], ['fiscalPeriod', '会计期间', 100, 'advanced'],
];
export function reportColumns(_type = 'ledger', expanded = false) {
  return visibleColumns(LEDGER_COLUMNS, { expanded });
}
export function reportHasAdvancedColumns(_type = 'ledger') {
  return hasAdvancedColumns(LEDGER_COLUMNS);
}
export function reportValue(row, key) {
  return row[key] === null || row[key] === undefined || row[key] === '' ? '未提供' : row[key];
}
export function reportExport(_type, rows) {
  return { headers: [...LEDGER_COLUMNS.map(([, label]) => label), '分类编码','分类完整路径'], rows: rows.map(row => [...LEDGER_COLUMNS.map(([key]) => reportValue(row, key)),row.categoryCode||'',row.categoryPath||'']) };
}
export function reportSource(row) {
  const kind = { inbound: 'inbound', outbound: 'outbound', transfer: 'transfer', inventory_count: 'count', inventory_adjustment:'adjustment', initial_stock_import:'initialImport' }[row.documentType];
  return kind && row.documentId ? { kind, id: row.documentId } : null;
}
