import { validateListResponse } from "../data/listResponse.js";

const ROOT = "/api/warehouse-management/";
const QUANTITIES = new Set(["quantity", "quantityDelta", "lockedQuantity", "onHandQuantity", "safetyQuantity", "actualQuantity", "acceptedQuantity", "rejectedQuantity", "preparedQuantity", "actualIssuedQuantity", "registeredQuantity", "requestedQuantity", "countedQuantity", "unitCost", "unitPrice", "safetyStock", "capacity", "occupied"]);

export function toWire(value) {
  if (Array.isArray(value)) return value.map(toWire);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(Object.entries(value).map(([key, item]) => {
    if (QUANTITIES.has(key) && typeof item === "number") {
      if (!Number.isFinite(item) || Math.abs(item) > Number.MAX_SAFE_INTEGER) throw new Error("数值超出前端安全范围，请使用十进制文本");
      return [key, String(item)];
    }
    return [key, toWire(item)];
  }));
}

export function createWarehouseApi({ apiGet, apiPost, apiPatch, apiDelete }) {
  const path = (part, filters = {}) => {
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "" && value !== "all") query.set(key, typeof value === "object" ? JSON.stringify(value) : String(value));
    });
    return `${ROOT}${part}${query.size ? `?${query}` : ""}`;
  };
  const id = (value) => encodeURIComponent(String(value));
  const post = (part, payload) => apiPost(path(part), toWire(payload));
  const command = (resource, recordId, action, payload) => post(`operations/${resource}/${id(recordId)}/${action}`, payload);
  const commands = {
    salesShipment: (p) => command("sales-requests", p.requestId, "ship", p),
    purchaseReceipt: (p) => command("purchase-orders", p.orderId, "receive", p),
    outsourcedReceipt: (p) => command("outsourced-orders", p.orderId, "receive", p),
    productionReceipt: (p) => command("production-tasks", p.taskId, "receive", p),
    requisitionPost: (p) => command("requisitions", p.id, "post", p),
    adjustStock: (p) => post("inventory/adjustments", p),
    lockStock: (p) => post(`inventory/balances/${id(p.id)}/lock`, p),
    unlockStock: (p) => post(`inventory/balances/${id(p.id)}/unlock`, p),
  };
  return {
    list: async (resource, filters = {}) => validateListResponse(
      await apiGet(path(resource, filters)),
      { paginated: filters.page !== undefined || filters.pageSize !== undefined },
    ),
    candidates: (resource, filters = {}) => apiGet(path("candidates", { resource, ...filters })),
    detail: (resource, recordId, filters = {}) => apiGet(path(`${resource}/${id(recordId)}`, filters)),
    balances: (filters = {}) => apiGet(path("inventory/balances", filters)),
    ledger: (filters = {}) => apiGet(path("inventory/ledger", filters)),
    overview: (filters = {}) => apiGet(path("overview", filters)),
    aging: (filters = {}) => apiGet(path("inventory/aging", filters)),
    create: (resource, payload) => post(resource, payload),
    patch: (resource, recordId, payload) => apiPatch(path(`${resource}/${id(recordId)}`), toWire(payload)),
    remove: (resource, recordId, payload = {}) => apiDelete(path(`${resource}/${id(recordId)}`), { body: payload }),
    command,
    runCommand: (name, payload) => {
      if (!commands[name]) throw new Error(`未知仓储命令：${name}`);
      return commands[name](payload);
    },
  };
}
