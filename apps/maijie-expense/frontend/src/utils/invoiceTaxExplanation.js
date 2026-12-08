import { invoiceTaxSourceLabel, normalizeTaxMeta } from "./railInvoiceTax.js";

const money = value => value !== null && value !== undefined && String(value).trim() !== "" && Number.isFinite(Number(value))
  ? Math.round(Number(value) * 100) : null;
const decimal = cents => (cents / 100).toFixed(2);

// Explain the saved calculation source; never recalculate or modify the claim.
export function invoiceTaxExplanation(item = {}) {
  if (item.requiresInvoice === false) return { source: "无需发票", formula: "", calculation: "", note: "该费用不涉及发票税额抵扣。" };
  const meta = normalizeTaxMeta(item.invoiceTaxMeta);
  const gross = money(item.invoiceAmount), net = money(item.amountWithoutTax), savedTax = money(item.taxAmount);
  let formula = "", expression = "", expected = null;
  const rateFormula = (rate, baseLabel) => {
    const divisor = String(1 + Number(rate) / 100);
    formula = `${baseLabel} ÷ ${divisor} × ${rate}%`;
    if (gross !== null) {
      expression = `${decimal(gross)} ÷ ${divisor} × ${rate}%`;
      expected = Math.round(gross * Number(rate) / (100 + Number(rate)));
    }
  };
  if (["rail_formula", "rail_electronic_formula"].includes(meta.taxSource)) rateFormula(9, "票价");
  else if (meta.taxSource === "road_water_formula") rateFormula(3, "票面金额");
  else if (meta.taxSource === "bridge_toll_formula") rateFormula(5, "通行费金额");
  else if (meta.taxSource === "vat_rate_formula") {
    const rate = meta.otherTax?.rate;
    if (["exempt", "non_taxable"].includes(rate)) formula = "票面标注免税或不征税，税额为 0";
    else if (rate !== undefined && rate !== "" && Number.isFinite(Number(rate))) rateFormula(rate, "价税合计");
  } else if (meta.taxSource === "air_net_formula") {
    formula = "（不含税票价 + 燃油附加费）× 9%";
    const base = money(meta.otherTax?.airTaxableNet);
    if (base !== null) { expression = `${decimal(base)} × 9%`; expected = Math.round(base * 9 / 100); }
  } else if (meta.taxSource === "derived") {
    formula = "价税合计 − 不含税金额";
    if (gross !== null && net !== null) { expression = `${decimal(gross)} − ${decimal(net)}`; expected = gross - net; }
  }
  const note = meta.taxSource === "printed" ? "发票税额取自票面识别结果。"
    : meta.taxSource === "manual" ? "发票税额采用已保存的人工填写值。"
      : !meta.taxSource ? "未记录税额计算来源，请核对原始票据。"
        : expected !== null && savedTax !== null && expected !== savedTax ? "公式结果与已保存的发票税额不一致，请核对原始票据。"
          : formula && expected === null && !["exempt", "non_taxable"].includes(meta.otherTax?.rate) ? "计算所需金额未填写完整。" : "";
  return { source: invoiceTaxSourceLabel(item, "taxAmount") || "来源待确认", formula,
    calculation: expected === null ? "" : `${expression} = ${decimal(expected)} 元`, note };
}
