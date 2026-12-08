import { createProcurementState, prototypeAccounts } from "./procurement-fixtures.js";
import { migrateState } from "./migrate-state.js";
import { ROLES } from "../domain/constants.js";

export function procurementStorageKey(identity) {
  return `mj-procurement-preview:v1:${encodeURIComponent(identity || "signed-out")}`;
}

export function createProcurementRepository(storage, identity) {
  const key = procurementStorageKey(identity);
  let warning = "";
  function load() {
    try {
      const raw = storage?.getItem(key);
      if (!raw) return createProcurementState();
      const value = JSON.parse(raw);
      if (
        ![1, 2, 3, 4, 5, 6].includes(value.version) ||
        !["tasks", "purchases", "inventory", "stockDemands"].every((k) =>
          Array.isArray(value[k]),
        ) ||
        ![...prototypeAccounts.map(a=>a.value), "all"].includes(value.context?.account) ||
        !ROLES.some((r) => r.value === value.context?.role) ||
        !value.boms ||
        !Number.isInteger(value.sequence) ||
        value.sequence < 1 ||
        !Object.values(value.boms).every(
          (lines) =>
            Array.isArray(lines) &&
            lines.every(
              (l) =>
                l && typeof l.code === "string" && Number.isFinite(l.baseQty),
            ),
        ) ||
        !value.tasks.every(
          (t) =>
            t &&
            typeof t.id === "string" &&
            prototypeAccounts.some(a=>a.value===t.accountId) &&
            Array.isArray(t.products) &&
            t.products.every(
              (p) =>
                p && typeof p.id === "string" && typeof p.name === "string",
            ) &&
            Array.isArray(t.documents) &&
            t.documents.every((d) => d && Array.isArray(d.lines)) &&
            Array.isArray(t.activity),
        ) ||
        !value.inventory.every(
          (i) =>
            i &&
            typeof i.id === "string" &&
            i.stock &&
            Number.isFinite(i.stock.mj) &&
            Number.isFinite(i.stock.bn),
        ) ||
        !value.purchases.every(
          (p) =>
            p &&
            typeof p.id === "string" &&
            Array.isArray(p.returns) &&
            p.returns.every((r) => r && Array.isArray(r.history)),
        )
      )
        throw new Error("Invalid preview snapshot");
      return migrateState(value);
    } catch {
      warning = "本地缓存不可用，已加载原型初始记录。";
      return createProcurementState();
    }
  }
  function save(value) {
    try {
      if (!storage) throw new Error("No session storage");
      storage.setItem(key, JSON.stringify(value));
    } catch {
      warning = "本地保存失败，请检查浏览器存储空间；本次修改未保存。";
      throw new Error(warning);
    }
  }
  return {
    load,
    save,
    get warning() {
      return warning;
    },
  };
}
