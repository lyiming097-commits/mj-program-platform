import { FARE_FORMULA_EXCLUSIONS, expenseCalculationCategory, isRailExpenseCategory } from "./expenseCategories.js";
import { AIR, OTHER_AUTO_SOURCES, normalizeOtherTax, otherFormula } from "./otherInvoiceTax.js";
export const RAIL_PAPER = "铁路纸质客票";
export const RAIL_ELECTRONIC = "铁路电子客票";
const sources = new Set(["", "printed", "manual", "rail_formula", "rail_electronic_formula", "derived", ...OTHER_AUTO_SOURCES]);
const automatic = new Set(["rail_formula", "rail_electronic_formula", "derived", ...OTHER_AUTO_SOURCES]);
const present = value => value !== null && value !== undefined && String(value).trim() !== "";
const cents = value => present(value) && Number.isFinite(Number(value)) ? Math.round(Number(value) * 100) : null;

export function normalizeTaxMeta(value = {}) {
  const meta = value && typeof value === "object" ? value : {};
  const travelDate = String(meta.travelDate || "");
  const parsed = new Date(`${travelDate}T00:00:00Z`);
  return {
    ...(meta.otherTax && typeof meta.otherTax === "object" ? { otherTax: normalizeOtherTax(meta.otherTax) } : {}),
    travelDate: /^\d{4}-\d{2}-\d{2}$/.test(travelDate) && Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === travelDate ? travelDate : "",
    railPaperConfirmed: meta.railPaperConfirmed === true,
    formulaBlocked: meta.formulaBlocked === true,
    taxSource: sources.has(meta.taxSource) ? meta.taxSource : "",
    netSource: sources.has(meta.netSource) ? meta.netSource : "",
  };
}

export function paperFormulaEligible(item, meta = normalizeTaxMeta(item.invoiceTaxMeta)) {
  return item.requiresInvoice !== false && item.invoiceType === RAIL_PAPER
    && !FARE_FORMULA_EXCLUSIONS.has(expenseCalculationCategory(item))
    && !/退票|退款|红字|负数/.test(item.description || "")
    && cents(item.invoiceAmount) > 0 && meta.railPaperConfirmed && !meta.formulaBlocked
    && meta.travelDate >= "2019-04-01" && meta.travelDate <= "2025-09-30";
}

export function electronicFormulaEligible(item, meta = normalizeTaxMeta(item.invoiceTaxMeta)) {
  return item.requiresInvoice !== false && item.invoiceType === RAIL_ELECTRONIC
    && !FARE_FORMULA_EXCLUSIONS.has(expenseCalculationCategory(item))
    && !/退票|退款|红字|负数|免税|不征税/.test(item.description || "")
    && cents(item.invoiceAmount) > 0 && !meta.formulaBlocked;
}

export function reconcileInvoiceTax(item, { legacyTravelFormulas = false } = {}) {
  if (!item.invoiceTaxMeta) return item;
  const meta = normalizeTaxMeta(item.invoiceTaxMeta);
  const grossCents = cents(item.invoiceAmount);
  const category = expenseCalculationCategory(item);
  const rail = paperFormulaEligible(item, meta) || electronicFormulaEligible(item, meta);
  const formula = item.requiresInvoice === false || grossCents <= 0 ? null : rail
    ? { tax: Math.round(grossCents * 9 / 109) / 100, source: item.invoiceType === RAIL_ELECTRONIC ? "rail_electronic_formula" : "rail_formula" }
    : otherFormula(item, meta);
  const currentFormula = formula && (legacyTravelFormulas || formula.source === "vat_rate_formula"
    || (rail && isRailExpenseCategory(category)) || (item.invoiceType === AIR && category === "飞机"));
  // Keep a previously calculated amount when the same receipt and evidence still support it.
  // An older formula must not fill an empty amount under the current rules.
  const historicalFormula = currentFormula ? null : formula;
  const historicalTax = cents(historicalFormula?.tax);
  let tax = item.taxAmount, net = item.amountWithoutTax;
  if (automatic.has(meta.taxSource) && !(meta.taxSource === historicalFormula?.source && cents(tax) === historicalTax)) {
    tax = ""; meta.taxSource = "";
  }
  if (automatic.has(meta.netSource) && !(meta.netSource === historicalFormula?.source && cents(net) === grossCents - historicalTax)) {
    net = ""; meta.netSource = "";
  }
  const taxCents = cents(tax), netCents = cents(net);
  if (item.requiresInvoice !== false && grossCents > 0) {
    if (taxCents !== null && taxCents >= 0 && taxCents <= grossCents && !present(net) && meta.netSource !== "manual") {
      net = (grossCents - taxCents) / 100; meta.netSource = "derived";
    } else if (netCents !== null && netCents >= 0 && netCents <= grossCents && !present(tax) && meta.taxSource !== "manual" && item.invoiceType !== "航空运输电子客票") {
      tax = (grossCents - netCents) / 100; meta.taxSource = "derived";
    } else if (!present(tax) && !present(net) && meta.taxSource !== "manual" && meta.netSource !== "manual" && currentFormula) {
      tax = formula.tax;
      net = (grossCents - cents(tax)) / 100;
      meta.taxSource = meta.netSource = formula.source;
    }
  }
  if (tax === item.taxAmount && net === item.amountWithoutTax && JSON.stringify(meta) === JSON.stringify(item.invoiceTaxMeta)) return item;
  return { ...item, taxAmount: tax, amountWithoutTax: net, invoiceTaxMeta: meta };
}

export function travelTaxRulesCompatibilityError(items, version) {
  if (version >= 4) return "";
  const differs = items.some(item => {
    const current = reconcileInvoiceTax(item);
    const legacy = reconcileInvoiceTax(item, { legacyTravelFormulas: true });
    return cents(current.taxAmount) !== cents(legacy.taxAmount) || cents(current.amountWithoutTax) !== cents(legacy.amountWithoutTax);
  });
  return differs ? "这笔票据按新版规则保留票面金额，需发布配套后端后保存，当前修改已保留。" : "";
}

export function markInvoiceTaxManual(item, field) {
  const meta = normalizeTaxMeta(item.invoiceTaxMeta);
  meta[field === "taxAmount" ? "taxSource" : "netSource"] = "manual";
  return reconcileInvoiceTax({ ...item, invoiceTaxMeta: meta });
}

export function invoiceTaxSourceLabel(item, field) {
  const source = normalizeTaxMeta(item.invoiceTaxMeta)[field === "taxAmount" ? "taxSource" : "netSource"];
  if (["rail_formula", "rail_electronic_formula"].includes(source)) return field === "amountWithoutTax" ? "票价减去计算税额" : "按票价 ÷ 1.09 × 9% 计算，请核对票面";
  if (OTHER_AUTO_SOURCES.includes(source)) {
    if (field === "amountWithoutTax") return "价税合计减去计算税额";
    if (source === "vat_rate_formula" && ["exempt", "non_taxable"].includes(normalizeTaxMeta(item.invoiceTaxMeta).otherTax?.rate)) return "票面标注免税或不征税，税额为 0";
    return { vat_rate_formula: `按票面税率 ${normalizeTaxMeta(item.invoiceTaxMeta).otherTax?.rate}% 补算，请核对票面`, air_net_formula: "按不含税票价与燃油附加费之和 × 9% 计算", road_water_formula: "按票面金额 ÷ 1.03 × 3% 计算", bridge_toll_formula: "按通行费金额 ÷ 1.05 × 5% 计算" }[source];
  }
  return { printed: "票面识别", manual: "人工填写", derived: "按已知金额差额计算" }[source] || "";
}
