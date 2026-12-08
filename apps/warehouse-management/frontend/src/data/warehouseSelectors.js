const DAY_MS = 24 * 60 * 60 * 1000;
import { quantityText } from '../utils/quantities.js';
import { availableQuantityUnits } from './stockAvailability.js';
export { scanBarcode } from "./warehouseScan.js";

export function availableQuantity(row) {
  return Number(quantityText(availableQuantityUnits(row)));
}

export function stockValue(row) {
  return Number(row?.onHand || 0) * Number(row?.unitCost || 0);
}

export function materialBarcode(material) {
  return `MAT-${typeof material === "object" ? material.code : material}`;
}

export function batchBarcode(code, batch) {
  if (typeof code === "object") return code.batchBarcode || (code.batch ? `LOT-${code.companyCode}-${code.code}-${code.batch}` : materialBarcode(code));
  return batch ? `LOT-${code}-${batch}` : materialBarcode(code);
}

export function documentBarcode(id) {
  if (typeof id === "object") return id.barcode || `DOC-${id.companyCode}-${id.number || id.documentNo}`;
  return `DOC-${id}`;
}

export function warehouseBarcode(code) {
  if (typeof code === "object") return `WH-${code.companyCode}-${code.code}`;
  return "WH-" + code;
}

export function locationBarcode(state, warehouseId, locationCode) {
  const warehouse = state.warehouses.find((row) => row.id === warehouseId);
  return warehouse ? `LOC-${warehouse.companyCode}-${warehouse.code}-${locationCode}` : "";
}

export function agingDays(state, row) {
  const current = new Date(`${state.meta.businessDate}T00:00:00+08:00`);
  const received = new Date(`${row.receivedDate || state.meta.businessDate}T00:00:00+08:00`);
  return Math.max(0, Math.floor((current - received) / DAY_MS));
}

export function isAgingRisk(state, row) {
  return (agingDays(state, row) >= 120 && Number(row.movement30d || 0) <= 2)
    || stockValue(row) >= 50000;
}

export function quantityGroups(rows, value = (row) => Number(row.quantity || 0)) {
  const groups = new Map();
  for (const row of rows) {
    const unit = row.unit || "未指定单位";
    groups.set(unit, (groups.get(unit) || 0) + value(row));
  }
  return [...groups].sort(([a], [b]) => a.localeCompare(b)).map(([unit, quantity]) => ({ unit, quantity }));
}

export function selectOverview(state) {
  const today = state.meta.businessDate;
  const inboundLoaded = state.collectionStatus ? state.collectionStatus.inbound === "loaded" : true;
  const outboundLoaded = state.collectionStatus ? state.collectionStatus.outbound === "loaded" : true;
  const inboundRows = inboundLoaded ? state.inbound : (state.overviewPendingInbound || []);
  const outboundRows = outboundLoaded ? state.outbound : (state.overviewPendingOutbound || []);
  const completedInbound = inboundRows.filter((row) => row.date === today && row.status === "已完成");
  const postedOutbound = outboundRows.filter((row) => row.date === today && ["已出库", "已完成"].includes(row.status));
  const metrics = {
    stockValue: state.stock.reduce((sum, row) => sum + stockValue(row), 0),
    todayInbound: completedInbound.reduce((sum, row) => sum + Number(row.quantity || 0), 0),
    todayOutbound: postedOutbound.reduce((sum, row) => sum + Number(row.quantity || 0), 0),
    agingRisk: state.stock.filter((row) => isAgingRisk(state, row)).length,
    todayInboundByUnit: quantityGroups(completedInbound.flatMap((row) => row.items || [])),
    todayOutboundByUnit: quantityGroups(postedOutbound.flatMap((row) => row.items || [])),
  };
  if (state.serverOverview?.metrics) Object.assign(metrics, state.serverOverview.metrics);
  const trend = state.serverOverview?.trend?.length ? state.serverOverview.trend : Array.from({ length: 7 }, (_, index) => {
    const date = new Date(`${today}T00:00:00+08:00`);
    date.setDate(date.getDate() - (6 - index));
    const key = date.toLocaleDateString("sv-SE");
    return {
      date: key,
      label: `${String(date.getMonth() + 1).padStart(2, "0")}.${String(date.getDate()).padStart(2, "0")}`,
      inbound: state.inbound.filter((row) => row.date === key).length,
      outbound: state.outbound.filter((row) => row.date === key).length,
    };
  });
  const activities = [...(inboundLoaded ? state.inbound : []).map((row) => ({ ...row, kind: "inbound", summary: `${row.type} · ${row.party}` })), ...(outboundLoaded ? state.outbound : []).map((row) => ({ ...row, kind: "outbound", summary: `${row.type} · ${row.target}` })), ...(state.collectionStatus?.transfers === "loaded" ? state.transfers : []).map((row) => ({ ...row, kind: "transfer", summary: `${row.from} -> ${row.to}` })), ...(state.collectionStatus?.counts === "loaded" ? state.counts : []).map((row) => ({ ...row, kind: "count", date: row.planDate, summary: `${row.warehouse} · ${row.scope}` }))]
    .sort((a, b) => String(b.date).localeCompare(String(a.date)) || String(b.id).localeCompare(String(a.id)))
    .slice(0, 6);
  return {
    metrics,
    trend,
    activities,
    // Compatibility snapshots only. The overview work queues use server pages.
    pendingInbound: state.overviewPendingInbound || [],
    pendingOutbound: state.overviewPendingOutbound || [],
    occupancy: state.warehouses.map((warehouse) => ({
      ...warehouse,
      locations: state.locations.filter((location) => location.warehouseId === warehouse.id).length,
    })),
  };
}

function includes(value, query) {
  return String(value || "").toLocaleLowerCase().includes(String(query || "").trim().toLocaleLowerCase());
}

export function purchaseLineRemaining(state, orderId, lineId) {
  const order = state.purchaseOrders.find((row) => row.id === orderId);
  const line = order?.lines.find((row) => row.id === lineId);
  if (!line) return 0;
  const currentReceived = state.inbound
    .filter((row) => row.purchaseOrderId === orderId && row.stockPosted)
    .flatMap((row) => row.items || [])
    .filter((row) => row.purchaseLineId === lineId)
    .reduce((sum, row) => sum + Number(row.quantity || 0), 0);
  return Math.max(0, Number(line.quantity || 0) - Number(line.historicalReceived || 0) - currentReceived);
}

export function selectMovements(state, kind, filters = {}) {
  const rows = kind === "outbound" ? state.outbound : state.inbound;
  return rows.filter((row) => {
    const party = kind === "outbound" ? row.target : row.party;
    return (!filters.keyword || includes(`${row.number} ${row.source} ${party} ${row.items?.map((line) => `${line.code} ${line.name} ${line.batch}`).join(" ")}`, filters.keyword))
      && (!filters.type || row.type === filters.type)
      && (!filters.status || row.status === filters.status)
      && (!filters.warehouse || row.warehouseId === filters.warehouse);
  }).sort((a, b) => String(b.date).localeCompare(String(a.date)) || String(b.id).localeCompare(String(a.id)));
}

export function selectInventory(state, filters = {}) {
  const productCodes = filters.product && filters.product !== "all"
    ? new Set([filters.product, ...(state.productTree.find((row) => row.id === filters.product)?.children || [])])
    : null;
  return state.stock.filter((row) => {
    const available = availableQuantity(row);
    const keyword = String(filters.keyword || filters.material || "").trim();
    return (!keyword || includes(`${row.code} ${row.name} ${row.spec} ${materialBarcode(row)} ${batchBarcode(row)}`, keyword))
      && (!filters.warehouse || filters.warehouse === "all" || row.warehouseId === filters.warehouse)
      && (!filters.location || filters.location === "all" || row.locationId === filters.location)
      && (!filters.status || filters.status === "all" || row.status === filters.status)
      && (!filters.category || filters.category === "all" || row.category === filters.category)
      && (!filters.batch || filters.batch === "all" || includes(row.batch, filters.batch))
      && (!productCodes || productCodes.has(row.materialId))
      && (filters.minAvailable === "" || filters.minAvailable === undefined || available >= Number(filters.minAvailable))
      && (filters.maxAvailable === "" || filters.maxAvailable === undefined || available <= Number(filters.maxAvailable));
  });
}

export function selectInventoryMetrics(rows) {
  return {
    materialCount: new Set(rows.map((row) => row.materialId)).size,
    available: rows.reduce((sum, row) => sum + availableQuantity(row), 0),
    availableByUnit: quantityGroups(rows, availableQuantity),
    value: rows.reduce((sum, row) => sum + stockValue(row), 0),
  };
}

export function selectOperations(state, kind, filters = {}) {
  const rows = kind === "transfers" ? state.transfers : state.counts;
  return rows.filter((row) => {
    return (!filters.number || includes(`${row.number || row.id}`, filters.number))
      && (!filters.item || includes(`${row.item || ""} ${row.code || ""}`, filters.item))
      && (!filters.scope || includes(row.scope || "", filters.scope))
      && (!filters.owner || includes(row.owner || "", filters.owner))
      && (!filters.fromWarehouse || row.fromWarehouseId === filters.fromWarehouse)
      && (!filters.toWarehouse || row.toWarehouseId === filters.toWarehouse)
      && (!filters.warehouse || [row.warehouseId, row.fromWarehouseId, row.toWarehouseId].includes(filters.warehouse))
      && (!filters.status || row.status === filters.status)
      && (!filters.dateStart || String(row.date || row.planDate || "") >= filters.dateStart)
      && (!filters.dateEnd || String(row.date || row.planDate || "") <= filters.dateEnd);
  }).sort((a, b) => String(b.date || b.planDate).localeCompare(String(a.date || a.planDate)));
}

export function findRecord(state, kind, id) {
  const rows = { inbound: state.inbound, outbound: state.outbound, stock: state.stock, transfer: state.transfers, count: state.counts }[kind] || [];
  return rows.find((row) => String(row.id) === String(id)) || null;
}
