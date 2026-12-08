// Flat query parameters keep range filters refreshable and compatible with the API.
const rangeFields = {
  supplierCount: { min: 'supplierCountMin', max: 'supplierCountMax' },
  referencePrice: { min: 'referencePriceMin', max: 'referencePriceMax' },
  referencePriceDate: { from: 'referencePriceDateFrom', to: 'referencePriceDateTo' },
};
export const supplyValueFilterKeys = Object.values(rangeFields).slice(1).flatMap(Object.values);

export function supplierFilterValues(filters) {
  return { ...filters, ...Object.fromEntries(Object.entries(rangeFields).map(([column, fields]) =>
    [column, Object.fromEntries(Object.entries(fields).map(([key, parameter]) => [key, filters[parameter] ?? '']))])) };
}

export function supplierFilterChanges(column, value) {
  if (!rangeFields[column]) return { [column]: value };
  return Object.fromEntries(Object.entries(rangeFields[column]).map(([key, parameter]) =>
    [parameter, value?.[key] ?? '']));
}
