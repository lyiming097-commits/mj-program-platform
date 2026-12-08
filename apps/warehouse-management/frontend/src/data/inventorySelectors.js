import {
  agingDays,
  quantityGroups,
  availableQuantity,
  stockValue,
} from "./warehouseSelectors.js";

function includes(value, query) {
  return String(value ?? "").toLocaleLowerCase().includes(String(query ?? "").trim().toLocaleLowerCase());
}

function unique(values) {
  return [...new Set(values.filter(Boolean))];
}

export function inventoryCompanyId(row) {
  return String(row?.companyId || "").trim();
}

export function selectInventoryCompanies(state) {
  return (state.companies || []).map(row => ({ id: row.id, label: row.name }));
}

export function selectInventoryWarehouses(state, filters = {}) {
  return (state.warehouses || []).filter((warehouse) => (
    !filters.companyId
    || filters.companyId === "all"
    || inventoryCompanyId(warehouse) === filters.companyId
  ));
}

export function selectInventoryScopeRows(state, filters = {}) {
  return (state.stock || []).filter((row) => (
    (!filters.companyId || filters.companyId === "all" || inventoryCompanyId(row) === filters.companyId)
    && (!filters.warehouse || filters.warehouse === "all" || row.warehouseId === filters.warehouse)
  ));
}

export function selectWarehouseValues(state, filters = {}) {
  const stock = selectInventoryScopeRows(state, { companyId: filters.companyId });
  return [
    { id: "all", name: "全部仓库", code: "ALL", rows: stock },
    ...selectInventoryWarehouses(state, filters).map(warehouse => ({
      ...warehouse, rows: stock.filter(row => row.warehouseId === warehouse.id),
    })),
  ].map(({ rows, ...warehouse }) => ({
    ...warehouse, count: rows.length,
    value: rows.reduce((sum, row) => sum + stockValue(row), 0),
    availableByUnit: quantityGroups(rows, availableQuantity),
  }));
}

export function selectInventoryFilterOptions(state, filters = {}) {
  const scopedRows = selectInventoryScopeRows(state, filters);
  return {
    locations: (state.locations || []).filter(row => scopedRows.some(stock => stock.locationId === row.id)),
    batches: unique(scopedRows.map((row) => row.batch)),
    products: [...(state.productTree || [])],
  };
}

export function selectInventoryCategories(state, filters = {}) {
  const rows = selectInventoryScopeRows(state, filters);
  const counts = new Map();
  for (const row of rows) counts.set(row.category, (counts.get(row.category) || 0) + 1);
  return [
    { id: "all", label: "全部", count: rows.length },
    ...unique(rows.map((row) => row.category)).map((category) => ({
      id: category,
      label: category,
      count: counts.get(category) || 0,
    })),
  ];
}

export function selectInventoryMetrics(rows) {
  return {
    materialCount: new Set(rows.map((row) => row.materialId)).size,
    available: rows.reduce((sum, row) => sum + availableQuantity(row), 0),
    availableByUnit: quantityGroups(rows, availableQuantity),
    value: rows.reduce((sum, row) => sum + stockValue(row), 0),
  };
}

export function inventoryResultSummary(rows, conditions = []) {
  const available = rows.reduce((sum, row) => sum + availableQuantity(row), 0);
  return {
    count: rows.length,
    available,
    conditions: conditions.slice(0, 3),
  };
}

export function selectInventoryAgingRows(state, mode = "risk", filters = {}) {
  const rows = (state.stock || []).filter((row) => (
    (!filters.companyId || filters.companyId === "all" || inventoryCompanyId(row) === filters.companyId)
    && (!filters.material || includes(`${row.code} ${row.name}`, filters.material))
    && (!filters.warehouse || row.warehouseId === filters.warehouse)
    && (!filters.location || row.locationId === filters.location)
  )).map((row) => {
    const ageDays = row.ageDays ?? agingDays(state, row);
    const movement30d = Number(row.movement30d || 0);
    const value = stockValue(row);
    const highFrequency = row.highFrequency ?? (ageDays <= 45 && movement30d >= 10);
    const longIdle = row.longIdle ?? (ageDays >= 120 && movement30d <= 2);
    const abnormal = row.abnormal ?? (longIdle || !["正常"].includes(row.status) || value >= 50000);
    const suggestion = row.status === "已封存"
      ? "已封存"
      : row.status === "已锁定"
        ? "已锁定"
        : longIdle
          ? "建议调拨待处理"
            : highFrequency
              ? "高周转"
              : "正常观察";
    return { row, ageDays, movement30d, value, highFrequency, longIdle, abnormal, suggestion };
  });
  const matchesMode = {
    risk: (item) => item.abnormal,
    fast: (item) => item.highFrequency,
    aged: (item) => item.longIdle,
    all: () => true,
  }[mode] || ((item) => item.abnormal);
  return rows.filter(matchesMode).sort((left, right) => {
    if (mode === "fast") return right.movement30d - left.movement30d || left.ageDays - right.ageDays;
    if (mode === "aged") return right.ageDays - left.ageDays || left.movement30d - right.movement30d;
    return Number(right.abnormal) - Number(left.abnormal) || right.value - left.value;
  });
}

export function selectInventoryAgingSummary(state, filters = {}) {
  const all = selectInventoryAgingRows(state, "all", { companyId: filters.companyId });
  const aged = all.filter((item) => item.longIdle);
  const fast = all.filter((item) => item.highFrequency);
  const risk = all.filter((item) => item.abnormal);
  return {
    totalValue: all.reduce((sum, item) => sum + item.value, 0),
    agedValue: aged.reduce((sum, item) => sum + item.value, 0),
    fastValue: fast.reduce((sum, item) => sum + item.value, 0),
    riskCount: risk.length,
  };
}
