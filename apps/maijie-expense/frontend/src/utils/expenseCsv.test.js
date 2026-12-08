import assert from "node:assert/strict";
import test from "node:test";
import { csvCell, expenseCsv } from "./expenseCsv.js";

test("CSV neutralizes formula prefixes including whitespace and controls in text", () => {
  for (const value of ["=1+1", "+SUM(A1)", "-1+2", "@SUM(A1)", " \t=1+1", "\r\n+1", "\u0000=1", "\u00a0@x"]) {
    assert.equal(csvCell(value), `"'${value}"`);
  }
  assert.equal(csvCell(-12.5), '"-12.5"');
  assert.equal(csvCell(0), '"0"');
  assert.equal(csvCell("00123"), '"00123"');
});

test("CSV preserves quotes, newlines and ordinary text alongside real numbers", () => {
  assert.equal(expenseCsv(["说明", "金额"], [['报销, "原票"\n附件', 18.5], ["=2+2", 0]]),
    '"说明","金额"\r\n"报销, ""原票""\n附件","18.5"\r\n"\'=2+2","0"');
});
