import assert from "node:assert/strict";
import test from "node:test";

import { selectProductCatalogCardFit } from "./product-catalog-card-fit.js";

function fit(textWidths, width = 120) {
  return selectProductCatalogCardFit({
    availableWidths: { title: width, identity: width, fullName: width },
    textWidths,
  });
}

test("short Chinese product copy keeps the normal type scale", () => {
  assert.equal(fit({ title: 72, identity: 68, fullName: 96 }), "normal");
});

test("long Chinese and mixed product names step down through compact and dense scales", () => {
  assert.equal(fit({ title: 126, identity: 90, fullName: 126 }), "compact");
  assert.equal(fit({ title: 148, identity: 132, fullName: 130 }), "dense");
});

test("unbroken model codes and historical suffixes wrap when minimum type is insufficient", () => {
  assert.equal(fit({ title: 90, identity: 260, fullName: 210 }), "wrapped");
});

test("fit state responds to the actual available card width", () => {
  const textWidths = { title: 112, identity: 94, fullName: 110 };
  assert.equal(fit(textWidths, 120), "normal");
  assert.equal(fit(textWidths, 104), "compact");
  assert.equal(fit(textWidths, 72), "wrapped");
});
