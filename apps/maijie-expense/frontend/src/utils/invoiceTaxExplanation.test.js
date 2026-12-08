import assert from "node:assert/strict";
import test from "node:test";
import { invoiceTaxExplanation } from "./invoiceTaxExplanation.js";

test("saved formula sources explain their actual inputs and rounded result without changing the item", () => {
  for (const [source, invoiceAmount, taxAmount, otherTax, calculation] of [
    ["rail_electronic_formula", 24, 1.98, undefined, "24.00 ÷ 1.09 × 9% = 1.98 元"],
    ["rail_formula", 109, 9, undefined, "109.00 ÷ 1.09 × 9% = 9.00 元"],
    ["road_water_formula", 103, 3, undefined, "103.00 ÷ 1.03 × 3% = 3.00 元"],
    ["bridge_toll_formula", 105, 5, undefined, "105.00 ÷ 1.05 × 5% = 5.00 元"],
    ["vat_rate_formula", 113, 13, { rate: "13" }, "113.00 ÷ 1.13 × 13% = 13.00 元"],
    ["vat_rate_formula", 101.5, 1.5, { rate: "1.5" }, "101.50 ÷ 1.015 × 1.5% = 1.50 元"],
    ["air_net_formula", 1140, 90, { airTaxableNet: "1000", airNonTaxable: "50" }, "1000.00 × 9% = 90.00 元"],
    ["derived", 109, 9, undefined, "109.00 − 100.00 = 9.00 元"],
  ]) {
    const item = { invoiceAmount, amountWithoutTax: 100, taxAmount, deductibleTax: 0, invoiceTaxMeta: { taxSource: source, otherTax } };
    const before = structuredClone(item), result = invoiceTaxExplanation(item);
    assert.equal(result.calculation, calculation, source);
    assert.equal(result.note, "", source);
    assert.deepEqual(item, before);
  }
});

test("printed, manual, unknown and incomplete data never invent a formula result", () => {
  for (const source of ["printed", "manual", "", "unknown"]) {
    const result = invoiceTaxExplanation({ invoiceAmount: 109, taxAmount: 8, invoiceTaxMeta: { taxSource: source } });
    assert.equal(result.formula, ""); assert.equal(result.calculation, ""); assert.ok(result.note);
  }
  const incomplete = invoiceTaxExplanation({ invoiceAmount: "", invoiceTaxMeta: { taxSource: "rail_formula" } });
  assert.equal(incomplete.calculation, ""); assert.match(incomplete.note, /未填写完整/);
  const exempt = invoiceTaxExplanation({ invoiceTaxMeta: { taxSource: "vat_rate_formula", otherTax: { rate: "exempt" } } });
  assert.match(exempt.formula, /税额为 0/); assert.equal(exempt.note, "");
  assert.match(invoiceTaxExplanation({ requiresInvoice: false }).note, /不涉及/);
});

test("a discrepancy with saved tax is disclosed, without treating deductible tax as invoice tax", () => {
  const result = invoiceTaxExplanation({ invoiceAmount: 109, taxAmount: 8, deductibleTax: 0, invoiceTaxMeta: { taxSource: "rail_electronic_formula" } });
  assert.equal(result.calculation, "109.00 ÷ 1.09 × 9% = 9.00 元");
  assert.match(result.note, /已保存的发票税额不一致/);
});
