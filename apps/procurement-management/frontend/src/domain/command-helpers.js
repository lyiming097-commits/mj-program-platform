import { roleName, today } from "./constants.js";
export class ProcurementError extends Error {
  constructor(message, fields = {}) {
    super(message);
    this.fields = fields;
  }
}
export const requireValue = (valid, message, field = "") => {
  if (!valid)
    throw new ProcurementError(message, field ? { [field]: message } : {});
};
export const validDate = (value) =>
  /^\d{4}-\d{2}-\d{2}$/.test(value || "") &&
  Number.isFinite(new Date(value).getTime()) &&
  new Date(value).toISOString().slice(0, 10) === value;
export const positive = (value) =>
  Number.isFinite(Number(value)) && Number(value) > 0;
export const nonnegative = (value) =>
  value !== "" &&
  value != null &&
  Number.isFinite(Number(value)) &&
  Number(value) >= 0;
export const receipt = (state, prefix) =>
  `${prefix}-${today().replaceAll("-", "")}-${String(state.sequence++).padStart(3, "0")}`;
export const log = (task, state, text, metadata = {}) =>
  task?.activity.unshift({
    id:crypto.randomUUID(),
    time: new Date().toISOString(),
    by: roleName(state.context.role),
    text,
    ...metadata,
  });

export function taskFor(state, id) {
  const task = state.tasks.find((t) => t.id === id);
  requireValue(task, "未找到关联任务，请重新打开。");
  requireValue(
    task.accountId === state.context.account,
    "请切换至该任务所属账套。",
  );
  requireValue(!task.cancelled, "该需求已撤销，不能继续办理。");
  return task;
}
export function purchaseFor(state, id) {
  const purchase = state.purchases.find((p) => p.id === id);
  requireValue(purchase, "采购记录不存在。");
  requireValue(
    purchase.accountId === state.context.account,
    "请切换至采购记录所属账套。",
  );
  return purchase;
}
export function validateProducts(products) {
  requireValue(products?.length, "请至少增加一项产品。", "products");
  products.forEach((p, i) => {
    requireValue(p.name?.trim(), "请选择产品。", `products.${i}.name`);
    requireValue(
      positive(p.quantity),
      "数量必须大于 0。",
      `products.${i}.quantity`,
    );
    requireValue(
      nonnegative(p.price),
      "单价不能小于 0。",
      `products.${i}.price`,
    );
    requireValue(validDate(p.due), "请选择有效交货日期。", `products.${i}.due`);
  });
}
