import { warehouseSum } from '../data/server/warehouse-decimals.js';

const quantities = {
  qualified: 'qualifiedOnHand', onHand: 'qualifiedOnHand', occupied: 'reservedQuantity',
  pending: 'pendingInspectionQuantity', planned: 'plannedQuantity', available: 'freeQuantity',
};

// A display projection only: never replace the shared inventory used by commands.
export function companyInventoryRows(rows, companyId) {
  if (!companyId || companyId === 'all') return rows;
  return rows.flatMap(row => {
    const positions = (row.positions || []).filter(position => position.companyId === companyId);
    if (!positions.length) return [];
    const warehouseExact = Object.fromEntries(Object.entries(quantities).map(([field, source]) =>
      [field, warehouseSum(positions.map(position => position[source] || '0'))]));
    return [{ ...row, ...Object.fromEntries(Object.entries(warehouseExact).map(([key, value]) => [key, Number(value)])),
      warehouseExact: { ...row.warehouseExact, ...warehouseExact }, globalWarehouseExact: row.warehouseExact, positions }];
  });
}

export function warehouseCompanyOptions(companies = []) {
  return [{ value: 'all', label: '全部公司' }, ...companies.map(company => ({
    value: company.id, label: company.name + (company.status === '停用' ? '（已停用）' : ''),
    description: company.code, searchText: `${company.id} ${company.code} ${company.name}`,
  }))];
}

export function inventoryExport(rows, columns, companyName) {
  return {
    columns: [{ key: 'inventoryCompany', label: '库存公司范围' }, ...columns],
    rows: rows.map(row => ({ ...row, ...row.warehouseExact, inventoryCompany: companyName })),
  };
}
