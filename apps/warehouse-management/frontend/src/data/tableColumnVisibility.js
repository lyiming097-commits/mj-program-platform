// Shared screen-only column projection. Backend configuration still decides
// whether a field exists; this module only decides whether an enabled field is
// shown in the compact table view.
export const COLUMN_VISIBILITY = Object.freeze({
  ALWAYS: "always",
  STANDARD: "standard",
  ADVANCED: "advanced",
});

const ALWAYS_KEYS = new Set(["number", "type", "date", "actions"]);
const STANDARD_KEYS = new Set([
  "status",
  "party",
  "target",
  "source",
  "owner",
  "itemCount",
  "code",
  "name",
  "spec",
  "unit",
  "quantity",
  "receivedQuantity",
  "issuedQuantity",
  "registeredQuantity",
  "acceptedQuantity",
  "rejectedQuantity",
  "remainingQuantity",
  "pendingQuantity",
  "warehouse",
  "location",
  "warehouseName",
  "locationCode",
  "batch",
  "batchNo",
  "barcode",
  "materialCode",
  "materialName",
  "specification",
  "transactionType",
  "documentNo",
  "rowType",
  "inboundQuantity",
  "outboundQuantity",
  "closingQuantity",
  "openingQuantity",
  "last",
  "lastMovement",
  "difference",
  "scope",
  "from",
  "to",
  "item",
  "warehouseName",
  "status",
]);

function keyOf(column) {
  if (Array.isArray(column)) return column[0] || "";
  return column?.valueKey || column?.sourceKey || column?.key || "";
}

export function columnVisibility(column) {
  if (Array.isArray(column) && column[3]) return column[3];
  if (column?.visibility) return column.visibility;
  const key = keyOf(column);
  if (ALWAYS_KEYS.has(key)) return COLUMN_VISIBILITY.ALWAYS;
  if (STANDARD_KEYS.has(key)) return COLUMN_VISIBILITY.STANDARD;
  return COLUMN_VISIBILITY.ADVANCED;
}

export function visibleColumns(columns, { expanded = false, include = () => true } = {}) {
  return (Array.isArray(columns) ? columns : []).filter((column) =>
    include(column) && (expanded || columnVisibility(column) !== COLUMN_VISIBILITY.ADVANCED),
  );
}

export function hasAdvancedColumns(columns, { include = () => true } = {}) {
  return (Array.isArray(columns) ? columns : []).some((column) =>
    include(column) && columnVisibility(column) === COLUMN_VISIBILITY.ADVANCED,
  );
}

export function columnKey(column) {
  return keyOf(column);
}
