import { mapMetricValue } from './customer-map-metrics_web.js';

// Names and hierarchy always come from the platform region directory; geometry supplies codes only.
export const MUNICIPALITY_CODES = new Set(['110000', '120000', '310000', '500000']);
export const UNMATCHED_CITY = '__unmatched_city__';

export function customerInProvince(customer, province) {
  if (!province) return false;
  return Boolean(customer.provinceCode) && String(customer.provinceCode) === String(province.code);
}

export function customerCityCode(customer, province) {
  if (MUNICIPALITY_CODES.has(String(province?.code))) return String(province.code);
  const cities = province?.cities || [];
  const city = cities.find(row => customer.cityCode && String(row.code) === String(customer.cityCode));
  return city ? String(city.code) : UNMATCHED_CITY;
}

export function cityMapRows(province, customers, metric) {
  if (!province) return [];
  const cities = MUNICIPALITY_CODES.has(String(province.code)) ? [province] : province.cities || [];
  const rows = new Map(cities.map(city => [String(city.code), {
    code: String(city.code), name: city.name, customerCount: 0, opportunityAmount: 0, dealAmount: 0,
  }]));
  for (const customer of customers) {
    if (!customerInProvince(customer, province)) continue;
    const code = customerCityCode(customer, province);
    if (!rows.has(code)) rows.set(code, { code, name: '未匹配城市', customerCount: 0, opportunityAmount: 0, dealAmount: 0 });
    const row = rows.get(code);
    row.customerCount += 1;
    const amount = Number(customer.currentRevenue || 0);
    const dealAmount = Number(customer.historicalRevenue || 0);
    row.opportunityAmount += Number.isFinite(amount) ? amount : 0;
    row.dealAmount += Number.isFinite(dealAmount) ? dealAmount : 0;
  }
  return [...rows.values()].map(row => ({ ...row, value: mapMetricValue(row, metric) }));
}

export function geometryBounds(geometry) {
  const points = geometry.type === 'Polygon' ? geometry.coordinates.flat(1) : geometry.coordinates.flat(2);
  let west = Infinity, south = Infinity, east = -Infinity, north = -Infinity;
  for (const [x, y] of points) {
    west = Math.min(west, x); east = Math.max(east, x);
    south = Math.min(south, y); north = Math.max(north, y);
  }
  return [[west, north], [east, south]];
}

export function cityFeatureCollection(geometry, province) {
  const cities = new Map((province?.cities || []).map(city => [String(city.code), city.name]));
  return { type: 'FeatureCollection', features: geometry.features.flatMap(feature => {
    const name = feature.properties.wholeProvince ? province.name : cities.get(String(feature.properties.code));
    return name ? [{ ...feature, properties: { ...feature.properties, name } }] : [];
  }) };
}
