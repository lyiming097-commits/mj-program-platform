import assert from "node:assert/strict";
import test from "node:test";

import { normalizeProductCatalogResponse } from "./product-catalog-response.js";

test("catalog response normalization supports taxonomy and paged results", () => {
  const result = normalizeProductCatalogResponse({
    source: "product-archive",
    fetchedAt: "2026-09-07T08:00:00Z",
    taxonomy: [{ productDomain: "教育", productCount: "12" }],
    items: [{
      productArchiveId: "42",
      name: " 控制终端 ",
      abbr: " 中控 ",
      model: " X1 ",
      brand: " 迈杰 ",
      hasCoverImage: true,
      productDomain: " 教育 ",
      categoryA: " 智慧教室 ",
      categoryB: " 控制终端 ",
      isActive: true,
    }],
    page: "2",
    pageSize: "50",
    total: "61",
    totalPages: "2",
  });

  assert.equal(result.taxonomy[0].productCount, 12);
  assert.equal(result.items[0].productArchiveId, 42);
  assert.equal(result.items[0].name, "控制终端");
  assert.deepEqual(
    [result.items[0].abbr, result.items[0].model, result.items[0].brand, result.items[0].hasCoverImage],
    ["中控", "X1", "迈杰", true],
  );
  assert.deepEqual([result.page, result.pageSize, result.total, result.totalPages], [2, 50, 61, 2]);
});
