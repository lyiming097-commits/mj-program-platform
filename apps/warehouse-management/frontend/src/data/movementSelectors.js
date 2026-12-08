import { availableQuantity } from "./warehouseSelectors.js";
import { transferNextAction } from "./operationFlow.js";
import { quantityUnits } from '../utils/quantities.js';
import { purchaseLineProgress, purchaseOrderStatus, feedingLineProgress, salesLineProgress } from './sourceProgress.js';
export { purchaseLineProgress, purchaseOrderStatus, feedingLineProgress, salesLineProgress } from './sourceProgress.js';
export {
  productionLineProgress,
  productionReceiptStatus,
} from "./receivingProgress.js";

function includes(value, query) {
  return String(value || "")
    .toLocaleLowerCase()
    .includes(
      String(query || "")
        .trim()
        .toLocaleLowerCase(),
    );
}

export function movementParty(kind, record) {
  return kind === "outbound" ? record?.target : record?.party;
}

export function movementRequiresPutaway(record) {
  return (
    Boolean(record) &&
    (record.workflowVersion >= 2 ||
      (!record.purchaseOrderId && !record.productionTaskId))
  );
}

export function movementPutawaySignature(record) {
  return JSON.stringify([
    record?.warehouse || "",
    (record?.items || []).map((item) => [
      item.code,
      Number(item.quantity),
      item.batch || "",
    ]),
  ]);
}

function movementStateAction(kind, record) {
  if (!record) return null;
  if (kind === "transfer") {
    const next = transferNextAction(record);
    return next ? { ...next, short: next.label } : null;
  }
  if (kind === "inbound" && record.status === "待质检")
    return {
      next: "待上架",
      label: "收货质检",
      short: "质检",
      action: "quality",
    };
  if (
    kind === "inbound" &&
    record.status === "待上架" &&
    movementRequiresPutaway(record)
  ) {
    return record.putawayAssignment
      ? { next: "已完成", label: "完成入库", short: "入库", action: "advance" }
      : { next: "已完成", label: "作业分配", short: "分配", action: "putaway" };
  }
  if (
    kind === "outbound" &&
    record.type === "销售出库" &&
    !["已出库", "已完成"].includes(record.status)
  ) {
    if (!record.salesDeliveryPushId) return null;
    if (record.status === "待审核")
      return {
        next: "待出库",
        label: "仓库审核",
        short: "审核",
        action: "advance",
      };
    if (record.status === "待出库")
      return record.prepared
        ? {
            next: "已出库",
            label: "确认出库",
            short: "出库",
            action: "advance",
          }
        : {
            next: "待出库",
            label: "办理备货",
            short: "备货",
            action: "prepare",
          };
    return null;
  }
  if (kind === "inbound" && record.purchaseOrderId) {
    if (record.workflowVersion >= 2) return null;
    return record.status === "已完成"
      ? null
      : { next: "已完成", label: "确认入库", short: "入库", action: "advance" };
  }
  const transitions = {
    inbound: {
      草稿: {
        next: "待上架",
        label: "确认收货",
        short: "收货",
        action: "advance",
      },
      待上架: {
        next: "已完成",
        label: "完成上架",
        short: "上架",
        action: "advance",
      },
    },
    outbound: {
      待审核: {
        next: "待拣货",
        label: "审核通过",
        short: "审核",
        action: "advance",
      },
      待拣货: {
        next: "已出库",
        label: "确认出库",
        short: "出库",
        action: "advance",
      },
      已出库: {
        next: "已完成",
        label: "完成归档",
        short: "归档",
        action: "advance",
      },
    },
  };
  return transitions[kind]?.[record.status] || null;
}

export function movementNextAction(kind, record) {
  const next = movementStateAction(kind, record);
  if (!next || !Array.isArray(record.availableActions)) return next;
  const command =
    kind === "transfer"
      ? next.action
      : next.action !== "advance"
        ? next.action
        : kind === "inbound"
          ? record.status === "草稿"
            ? "verify-arrival"
            : "post"
          : record.status === "待审核"
            ? "approve"
            : record.status === "已出库"
              ? "archive"
              : "post";
  return record.availableActions.includes(command) ? next : null;
}

export function movementFieldValue(kind, record, key) {
  if (key === "party") return movementParty(kind, record);
  if (key === "warehouse")
    return `${record?.warehouse || ""} · ${record?.location || ""}`;
  if (key === "quantity") return Number(record?.quantity || 0);
  if (key === "itemCount")
    return Number(record?.itemCount || record?.items?.length || 0);
  return record?.[key] ?? "";
}

function movementSearchValue(kind, record, key) {
  if (key === "id")
    return `${record.number || record.id} ${record.source || ""} DOC-${record.companyCode || ""}-${record.number || record.id}`;
  if (key === "recordType") return record.type;
  if (key === "warehouse") return record.warehouseId;
  if (key === "material")
    return (record.items || [])
      .map(
        (line) =>
          `${line.code || ""} ${line.name || ""} ${line.spec || ""} ${line.batch || ""}`,
      )
      .join(" ");
  return movementFieldValue(kind, record, key);
}

export function movementMatchesFilters(kind, record, filters = {}) {
  const start = String(filters.dateStart || "").trim();
  const end = String(filters.dateEnd || "").trim();
  const rangeStart = start && end && end < start ? end : start;
  const rangeEnd = start && end && end < start ? start : end || start;
  if (rangeStart && String(record.date || "") < rangeStart) return false;
  if (rangeEnd && String(record.date || "") > rangeEnd) return false;
  for (const key of ["id", "material", "party", "source", "owner"]) {
    if (
      filters[key] &&
      !includes(movementSearchValue(kind, record, key), filters[key])
    )
      return false;
  }
  for (const key of ["recordType", "status"]) {
    if (filters[key] && movementSearchValue(kind, record, key) !== filters[key])
      return false;
  }
  if (
    filters.warehouse &&
    record.warehouseId !== filters.warehouse &&
    !(record.items || []).some(
      (line) =>
        line.warehouseId === filters.warehouse ||
        includes(
          `${line.warehouseName || ""} ${line.location || ""}`,
          filters.warehouse,
        ),
    ) &&
    !includes(record.warehouse, filters.warehouse)
  )
    return false;
  for (const key of ["location", "code", "name", "spec", "unit", "quantity"]) {
    if (
      filters[key] &&
      !(record.items || []).some((line) => includes(line[key], filters[key]))
    )
      return false;
  }
  const handled = new Set([
    "id",
    "material",
    "party",
    "source",
    "owner",
    "recordType",
    "status",
    "warehouse",
    "location",
    "code",
    "name",
    "spec",
    "unit",
    "quantity",
    "dateStart",
    "dateEnd",
  ]);
  for (const [key, value] of Object.entries(filters)) {
    if (
      value &&
      !handled.has(key) &&
      !includes(movementFieldValue(kind, record, key), value)
    )
      return false;
  }
  return true;
}

export function selectMovementRecords(state, kind, filters = null) {
  const rows = kind === "outbound" ? state.outbound : state.inbound;
  return rows
    .filter(
      (record) => !filters || movementMatchesFilters(kind, record, filters),
    )
    .sort(
      (a, b) =>
        String(b.date).localeCompare(String(a.date)) ||
        String(b.id).localeCompare(String(a.id)),
    );
}

export function movementMonths(state) {
  return [
    ...new Set(
      [...state.inbound, ...state.outbound]
        .map((row) => String(row.date || "").slice(0, 7))
        .filter(Boolean),
    ),
  ]
    .sort()
    .reverse();
}

export function movementDateGroups(state, kind, month, filters = null) {
  const groups = new Map();
  selectMovementRecords(state, kind, filters)
    .filter((row) => !month || String(row.date || "").startsWith(month))
    .forEach((row) => {
      if (!groups.has(row.date)) groups.set(row.date, []);
      groups.get(row.date).push(row);
    });
  return [...groups.entries()].map(([date, records]) => ({
    date,
    records,
    count: records.length,
    quantity: records.reduce((sum, row) => sum + Number(row.quantity || 0), 0),
  }));
}

export function movementQuerySummary(kind, filters = {}, state = {}) {
  const labels = {
    id: "单据号",
    recordType: "业务类型",
    status: "单据状态",
    warehouse: "仓库",
    material: "物料",
    party: kind === "inbound" ? "往来方" : "去向",
    source: "来源单据",
    owner: "经办人",
  };
  const rows = [];
  const start = String(filters.dateStart || "").trim();
  const end = String(filters.dateEnd || "").trim();
  if (start)
    rows.push(`日期：${end && end !== start ? `${start} 至 ${end}` : start}`);
  Object.entries(labels).forEach(([key, label]) => {
    if (String(filters[key] || "").trim())
      rows.push(
        `${label}：${key === "warehouse" ? state.warehouses?.find((row) => row.id === filters[key])?.name || "" : String(filters[key]).trim()}`,
      );
  });
  return rows;
}

export function productionFeedingStatus(state, task) {
  const progress = (task.feedingLines || []).map((line) =>
    feedingLineProgress(state, task, line),
  );
  if (!progress.length) return "未配置投料";
  if (progress.every((row) => quantityUnits(row.remaining) === 0n)) return "已全部领料";
  if (progress.some((row) => quantityUnits(row.issued) > 0n)) return "部分领料";
  return "待领料";
}

export function salesRequestProgress(state, request) {
  const progress = (request.lines || []).map((line) =>
    salesLineProgress(state, request, line),
  );
  if (progress.length && progress.every((row) => quantityUnits(row.remaining) === 0n))
    return "全部出库";
  if (progress.some((row) => quantityUnits(row.issued) > 0n)) return "部分出库";
  return "未出库";
}

export function movementStocks(state, warehouse, code) {
  return state.stock.filter(
    (row) =>
      row.warehouseId === warehouse &&
      row.materialId === code &&
      availableQuantity(row) > 0 &&
      !["已锁定", "已封存", "待处理"].includes(row.status),
  );
}
