import { FARE_FORMULA_EXCLUSIONS, expenseCalculationCategory } from "./expenseCategories.js";
// Keep in sync with backend/maijie_expense_api/other_invoice_tax.py.
export const ROAD_WATER = "公路、水路实名客票";
export const BRIDGE_TOLL = "桥、闸通行费发票";
export const AIR = "航空运输电子客票";
export const VAT_TYPES = ["增值税专用发票", "增值税电子普通发票", "通行费电子普通发票"];
export const NEW_TYPES = [ROAD_WATER, BRIDGE_TOLL];
export const OTHER_AUTO_SOURCES = ["vat_rate_formula", "air_net_formula", "road_water_formula", "bridge_toll_formula"];
const rates = ["0", "1", "1.5", "2", "3", "5", "6", "9", "13"];
export const TAX_RATE_OPTIONS = [{ value: "", label: "未识别，请核对票面" }, ...[...rates].reverse().map(value => ({ value, label: `${value}%` })), { value: "exempt", label: "免税" }, { value: "non_taxable", label: "不征税" }, { value: "mixed", label: "多税率，按票面税额" }];
const amount = value => /^\d{1,10}(?:\.\d{1,2})?$/.test(String(value)) ? String(value) : "";
export function normalizeOtherTax(value = {}) {
  const meta = value && typeof value === "object" ? value : {};
  return {
    invoiceType: [...VAT_TYPES, ...NEW_TYPES, AIR].includes(meta.invoiceType) ? meta.invoiceType : "",
    rate: [...rates, "mixed", "exempt", "non_taxable"].includes(String(meta.rate)) ? String(meta.rate) : "",
    rateSource: ["printed", "manual"].includes(meta.rateSource) ? meta.rateSource : "",
    ...Object.fromEntries(["domesticBusinessConfirmed", "namedPassengerConfirmed", "bridgeTollConfirmed", "airElectronicConfirmed"].map(key => [key, meta[key] === true])),
    ...Object.fromEntries(["airTaxableNet", "airNonTaxable"].map(key => [key, amount(meta[key])])),
  };
}
// Form defaults only. Normalization and calculation must retain explicit false.
export function withAirConfirmationDefaults(value, previous = {}) {
  if (value?.invoiceType !== AIR) return value;
  return {
    ...value,
    ...Object.fromEntries(["airElectronicConfirmed", "domesticBusinessConfirmed"].map(key => [
      key, previous?.invoiceType === AIR && typeof previous[key] === "boolean" ? previous[key] : true,
    ])),
  };
}

export function initializeAirConfirmations(item) {
  if (item.invoiceType !== AIR || item.requiresInvoice === false) return item;
  const previous = item.invoiceTaxMeta?.otherTax;
  const other = previous?.invoiceType === AIR ? previous : { invoiceType: AIR };
  const next = withAirConfirmationDefaults(other, other);
  if (previous === other && next.airElectronicConfirmed === other.airElectronicConfirmed
      && next.domesticBusinessConfirmed === other.domesticBusinessConfirmed) return item;
  return { ...item, invoiceTaxMeta: { ...item.invoiceTaxMeta, otherTax: next } };
}

export function otherFormula(item, meta = item.invoiceTaxMeta || {}) {
  const other = normalizeOtherTax(meta.otherTax), gross = Math.round(Number(item.invoiceAmount) * 100);
  if (other.invoiceType !== item.invoiceType || !Number.isFinite(gross) || gross <= 0 || meta.formulaBlocked || /红字|负数|退票|退款|作废/.test(item.description || "")) return null;
  let tax, source = "vat_rate_formula";
  if (VAT_TYPES.includes(item.invoiceType)) {
    if (![...rates, "exempt", "non_taxable"].includes(other.rate) || !other.rateSource) return null;
    tax = ["exempt", "non_taxable"].includes(other.rate) ? 0 : Math.round(gross * Number(other.rate) / (100 + Number(other.rate)));
  } else {
    if (FARE_FORMULA_EXCLUSIONS.has(expenseCalculationCategory(item))) return null;
    if (item.invoiceType === ROAD_WATER) {
      if (!["", "3"].includes(other.rate) || !other.domesticBusinessConfirmed || !other.namedPassengerConfirmed || !(meta.travelDate >= "2019-04-01")) return null;
      tax = Math.round(gross * 3 / 103); source = "road_water_formula";
    } else if (item.invoiceType === BRIDGE_TOLL) {
      if (!["", "5"].includes(other.rate) || !other.bridgeTollConfirmed) return null;
      tax = Math.round(gross * 5 / 105); source = "bridge_toll_formula";
    } else if (item.invoiceType === AIR) {
      if (!other.domesticBusinessConfirmed || !other.airElectronicConfirmed || !other.airTaxableNet || !other.airNonTaxable || !["", "9"].includes(other.rate)) return null;
      const base = Math.round(Number(other.airTaxableNet) * 100), excluded = Math.round(Number(other.airNonTaxable) * 100);
      tax = Math.round(base * 9 / 100); source = "air_net_formula";
      if (base <= 0 || Math.abs(base + tax + excluded - gross) > 5) return null;
    } else return null;
  }
  return { tax: tax / 100, source };
}
export function otherTaxCompatibilityError(items, version) {
  return !(version >= 3) && items.some(item => NEW_TYPES.includes(item.invoiceType) || item.invoiceTaxMeta?.otherTax || OTHER_AUTO_SOURCES.includes(item.invoiceTaxMeta?.taxSource) || OTHER_AUTO_SOURCES.includes(item.invoiceTaxMeta?.netSource))
    ? "其他票种的税额自动计算目前仅供预览，配套后端发布后才能保存这些调整。" : "";
}
