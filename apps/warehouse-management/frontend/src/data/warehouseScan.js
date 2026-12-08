import { batchBarcode, documentBarcode, locationBarcode, materialBarcode } from "./warehouseSelectors.js";

const normalized = (value) => String(value || "").trim().toUpperCase();

// Legacy codes may identify several companies. Never choose the first match.
export function scanBarcode(state, text, warehouseId = "") {
  const code = normalized(text);
  if (!code) return null;
  const matches = new Map();
  const remember = (kind, record) => matches.set(`${kind}:${record.id}`, { kind, record, companyId: record.companyId || state.meta?.companyId || 'all' });
  const boundLots = new Set();
  const match = (...values) => values.some(value => value && normalized(value) === code);
  for (const label of state.barcodeLabels || []) {
    if (!match(label.code)) continue;
    if (label.targetType === "lot") boundLots.add(`${label.companyId}:${label.targetId}`);
    const rows = label.targetType === "material" ? state.materials : label.targetType === "location" ? state.locations : [];
    const record = rows?.find(row => row.id === String(label.targetId) && (label.targetType === 'material' || row.companyId === label.companyId));
    if (record) remember(label.targetType, record);
  }
  for (const [kind, rows] of [["inbound", state.inbound], ["outbound", state.outbound], ["count", state.counts], ["transfer", state.transfers]]) {
    for (const row of rows || []) if (match(documentBarcode(row), `DOC-${row.number || row.documentNo}`)) remember(kind, row);
  }
  for (const row of state.locations || []) {
    const parent = state.warehouses.find(item => item.id === row.warehouseId);
    if (parent && match(locationBarcode(state, parent.id, row.code), `LOC-${parent.code}-${row.code}`)) remember("location", row);
  }
  for (const row of state.materials || []) {
    const legacy = (state.companies || []).filter(company => !row.companyId || row.companyId === company.id).map(company => `MAT-${company.code}-${row.code}`);
    if (match(materialBarcode(row), row.code, ...legacy)) remember("material", row);
  }
  const stocks = (state.stock || []).filter(row => (!warehouseId || row.warehouseId === warehouseId)
    && (match(batchBarcode(row), row.batch && `LOT-${row.code}-${row.batch}`, row.batch) || boundLots.has(`${row.companyId}:${row.lotId}`)));
  const companies = new Set([...matches.values()].map(item => item.record.companyId).concat(stocks.map(row => row.companyId)).filter(Boolean));
  if (companies.size > 1 || matches.size > 1 || (matches.size && stocks.length)) throw new Error("条码对应多个记录，请先选择公司或使用含公司编码的条码。");
  if (matches.size) return matches.values().next().value;
  return stocks.length === 1 ? { kind: "stock", record: stocks[0] }
    : stocks.length > 1 ? { kind: "batch", record: stocks[0], records: stocks } : null;
}

export function inventoryScanPath(result) {
  const params = new URLSearchParams({ companyId: result.companyId || result.record.companyId || 'all' });
  if (["material", "batch"].includes(result.kind)) params.set("materialId", result.record.materialId || result.record.id);
  if (result.kind === "batch") params.set("batch", result.record.batch);
  if (result.kind === "location") {
    params.set("warehouse", result.record.warehouseId);
    params.set("location", result.record.id);
  }
  return `/warehouse-management/inventory/?${params}`;
}

export function applyInventoryScan(filters, result) {
  if (result.kind === "material") filters.materialId = result.record.id;
  else if (result.kind === "batch") { filters.materialId = result.record.materialId; filters.batch = result.record.batch; }
  else if (result.kind === "location") { filters.warehouse = result.record.warehouseId; filters.location = result.record.id; }
}
