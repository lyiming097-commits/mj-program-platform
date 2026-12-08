const SPECIAL_DOCUMENT_CATEGORY_CODES = new Set([
  "BUSINESS_TRAVEL",
  "TRAVEL_TRAFFIC",
  "AIR_TRAVEL",
  "RAIL_TRAVEL",
  "HIGH_SPEED_RAIL",
  "LONG_DISTANCE_BUS",
  "ACCOMMODATION",
  "SELF_DRIVING",
]);

export function expenseCategoryDocumentType(category = {}) {
  if (["普通报销单", "专用报销单"].includes(category.documentType)) return category.documentType;
  return SPECIAL_DOCUMENT_CATEGORY_CODES.has(String(category.code || "").toUpperCase()) ? "专用报销单" : "普通报销单";
}

export { CATALOG_CATEGORY_DEFINITIONS as EXPENSE_CATEGORY_DEFINITIONS } from "../utils/expenseCategories.js";
import { CATALOG_CATEGORY_DEFINITIONS as EXPENSE_CATEGORY_DEFINITIONS } from "../utils/expenseCategories.js";

export const EXPENSE_CATEGORIES = EXPENSE_CATEGORY_DEFINITIONS.map((category) => category.name);

export const INVOICE_TITLES = [
  ["杭州迈杰教育科技有限公司", "91330110685829101A", "0571-57898509", "招商银行股份有限公司杭州余杭支行", "0606"],
  ["杭州德昌视讯科技有限公司", "9133011068909048XK", "0571-57889226", "招商银行股份有限公司杭州余杭支行", "0907"],
  ["杭州宝诺智能科技有限公司", "91330110MA27X5FG7A", "0571-57889225", "招商银行股份有限公司杭州余杭支行", "0302"],
  ["杭州智学未来科技有限公司", "91330110MABNJFH86U", "0571-57898509", "招商银行杭州余杭支行", "0908"],
  ["浙江优学时代教育装备有限公司", "91330185MACAQLTH04", "0571-57898509", "招商银行股份有限公司杭州余杭支行", "0110"],
].map(([name, taxNumber, phone, bank, accountSuffix], index) => ({
  id: `invoice-title-${index + 1}`,
  name,
  taxNumber,
  phone,
  bank,
  accountSuffix,
  enabled: true,
}));
