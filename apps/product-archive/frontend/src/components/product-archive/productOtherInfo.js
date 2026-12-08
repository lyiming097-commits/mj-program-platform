export const PRODUCT_OTHER_INFO_ROWS = Object.freeze([
  Object.freeze({
    presenceKey: "hasDebuggingFee",
    presenceLabel: "是否有调试费",
    amountKey: "debuggingFee",
    amountLabel: "调试费",
  }),
  Object.freeze({
    presenceKey: "hasInstallationFee",
    presenceLabel: "是否有安装费",
    amountKey: "installationFee",
    amountLabel: "安装费",
  }),
]);

export const PRODUCT_OTHER_INFO_FIELD_KEYS = Object.freeze(
  PRODUCT_OTHER_INFO_ROWS.flatMap(row => [row.presenceKey, row.amountKey]),
);

export function normalizeFeePresence(value) {
  if (typeof value === "boolean") return value;
  if (value === 1) return true;
  if (value === 0 || value === null || value === undefined) return false;
  const normalized = String(value).trim().toLocaleLowerCase();
  return ["1", "true", "yes", "y", "是", "有"].includes(normalized);
}

export function sanitizeFeeAmountInput(value) {
  const raw = String(value ?? "").trim().replace(/，/g, ".").replace(/,/g, ".");
  if (!raw || raw.startsWith("-")) return "";
  const match = raw.match(/^\d+(?:\.\d*)?/);
  if (!match) return "";
  const [integer, decimals] = match[0].split(".");
  return decimals === undefined ? integer : `${integer}.${decimals.slice(0, 2)}`;
}

export function normalizeProductOtherInfo(product = {}) {
  const result = {};
  PRODUCT_OTHER_INFO_ROWS.forEach(row => {
    const enabled = normalizeFeePresence(product?.[row.presenceKey]);
    result[row.presenceKey] = enabled;
    result[row.amountKey] = enabled ? sanitizeFeeAmountInput(product?.[row.amountKey]) : "";
  });
  return result;
}
