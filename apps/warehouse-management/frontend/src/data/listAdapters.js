import { adaptWarehouseBundle } from './warehouseResponseAdapters.js';
import { movementSources, actualMovementRecords } from './movementSources.js';

export const LIST_COLLECTIONS = {
  'master-data/material-categories': 'materialCategoryNodes',
  'inventory/balances': 'balances', 'inventory/aging': 'balances',
  'operations/inbound': 'inbound', 'operations/outbound': 'outbound',
  'operations/transfers': 'transfers', 'operations/counts': 'counts',
  'operations/purchase-returns': 'purchaseReturns',
  'master-data/companies': 'companies', 'master-data/warehouses': 'warehouses',
  'master-data/locations': 'locations', 'master-data/materials': 'materials',
  'master-data/material-company-profiles': 'materialCompanyProfiles',
  'master-data/barcode-labels': 'barcodeLabels', 'master-data/barcode-rules': 'barcodeRules',
  'source-documents/purchase-orders':'purchaseOrders', 'source-documents/production-tasks':'productionTasks',
  'source-documents/outsourced-orders':'outsourcedOrders', 'source-documents/sales-requests':'salesRequests',
  'operations/requisitions':'requisitions',
};
export const STATE_COLLECTIONS = { balances: 'stock', requisitions: 'productionRequisitions' };

export function pageRows(state, resource, items, direction = 'inbound') {
  const bundle = { companyId: state.meta.companyId, businessDate: state.meta.businessDate,
    companies: state.companies, warehouses: state.warehouses, locations: state.locations, materials: state.materials,
    materialCompanyProfiles: state.materialCompanyProfiles };
  if (resource === 'overview') {
    for (const row of items) (bundle[row.resource] ||= []).push(row);
    const snapshot = adaptWarehouseBundle(bundle);
    const records = new Map(['inbound', 'outbound', 'balances', 'transfers'].flatMap(collection =>
      (snapshot[STATE_COLLECTIONS[collection] || collection] || []).map(row => [`${collection}:${row.id}`, {...row,kind:collection==='transfers'?'transfer':collection==='balances'?'stock':collection}])));
    return items.map(row => records.get(`${row.resource}:${row.id}`)).filter(Boolean);
  }
  if (resource.startsWith('operations/movement-')) {
    for (const row of items) (bundle[row.resource] ||= []).push(row);
    const snapshot = adaptWarehouseBundle(bundle);
    const sources = resource.endsWith('sources');
    const rows = sources
      ? ['purchase', 'production', 'outsourced', 'sales', 'transfer', 'other'].flatMap(type => movementSources(snapshot, direction, type))
      : actualMovementRecords(snapshot, direction);
    const key = row => `${sources ? row.sourceType : row.kind}:${row.id}`;
    const byKey = new Map(rows.map(row => [key(row), row]));
    return items.map(raw => {
      const lookup = sources ? raw.sourceType : raw.resource === 'transfers' ? 'transfer' : direction;
      const row = byKey.get(`${lookup}:${raw.id}`);
      return row ? { ...row, status: raw.listStatus, recordKey: raw.recordKey } : null;
    }).filter(Boolean);
  }
  const collection = LIST_COLLECTIONS[resource];
  if (!collection) return items.map(row => row.currentStatus === '低于安全线' ? {...row, currentStatus:'正常'} : row);
  bundle[collection] = items;
  return adaptWarehouseBundle(bundle)[STATE_COLLECTIONS[collection] || collection];
}
