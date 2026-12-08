import assert from "node:assert/strict";
import test from "node:test";

import {
  buildProductCategoryAOptions,
  buildProductCategoryBOptions,
  buildProductOptions,
  mergeProductCardOptions,
  nextProductScope,
  productCategoryAPathValue,
  productCategoryBPathValue,
  requirementCoversProduct,
} from "./product-catalog-selection.js";

const products = [
  { productArchiveId: 11, productDomain: "域甲", categoryA: "共同二级", categoryB: "共同分类", name: "同名产品", kingdeeCode: "KD-11", isActive: true },
  { productArchiveId: 22, productDomain: "域乙", categoryA: "共同二级", categoryB: "共同分类", name: "同名产品", kingdeeCode: "KD-22", isActive: true },
  { productArchiveId: 33, productDomain: "域甲", categoryA: "独立二级", categoryB: "独立分类", name: "独立产品", kingdeeCode: "KD-33", isActive: true },
];

test("product card options keep the catalog order when the selected archive product changes", () => {
  const expectedIds = [11, 22, 33];
  for (const selectedProduct of [products[0], products[1], products[2], products[1]]) {
    assert.deepEqual(
      mergeProductCardOptions(products, selectedProduct).map((product) => product.productArchiveId),
      expectedIds,
    );
  }
});

test("product card options append one missing historical archive product", () => {
  const historicalProduct = { productArchiveId: 99, name: "历史产品" };
  const mergedProducts = mergeProductCardOptions([...products, products[1]], historicalProduct);
  assert.deepEqual(
    mergedProducts.map((product) => product.productArchiveId),
    [11, 22, 33, 99],
  );
  assert.equal(mergedProducts.at(-1).disabled, true);
  assert.equal(mergeProductCardOptions(products, products[1]).filter(
    (product) => product.productArchiveId === 22,
  ).length, 1);
});

test("product card options preserve custom product order and ignore invalid IDs", () => {
  const customProducts = [
    { customProductId: 71, name: "产品甲" },
    { customProductId: "72", name: "产品乙" },
    { customProductId: 73, name: "产品丙" },
    { customProductId: 72, name: "产品乙重复项" },
    { customProductId: 0, name: "无效产品" },
  ];
  const historicalProduct = { customProductId: 79, name: "历史自定义产品" };

  assert.deepEqual(
    mergeProductCardOptions(customProducts, customProducts[2], "customProductId")
      .map((product) => Number(product.customProductId)),
    [71, 72, 73],
  );
  const withHistoricalProduct = mergeProductCardOptions(
    customProducts,
    historicalProduct,
    "customProductId",
  );
  assert.deepEqual(
    withHistoricalProduct.map((product) => Number(product.customProductId)),
    [71, 72, 73, 79],
  );
  assert.equal(withHistoricalProduct.at(-1).disabled, true);
  assert.deepEqual(
    withHistoricalProduct
      .filter((product) => product.name.includes("产品"))
      .map((product) => Number(product.customProductId)),
    [71, 72, 73, 79],
  );
});

test("four-level options keep duplicate names unambiguous", () => {
  const categoryAOptions = buildProductCategoryAOptions(products);
  const categoryBOptions = buildProductCategoryBOptions(products);
  const productOptions = buildProductOptions(products);
  assert.equal(new Set(categoryAOptions.map((option) => option.value)).size, 3);
  assert.deepEqual(categoryAOptions.filter((option) => option.selectedLabel === "共同二级").map((option) => option.label), ["域甲 / 共同二级", "域乙 / 共同二级"]);
  assert.equal(new Set(categoryBOptions.map((option) => option.value)).size, 3);
  assert.equal(new Set(productOptions.map((option) => option.value)).size, 3);
  assert.match(productOptions[0].keywords, /KD-11/);
});

test("options narrow by the selected full parent path", () => {
  assert.deepEqual(buildProductCategoryAOptions(products, { productDomain: "域乙" }).map((option) => option.label), ["域乙 / 共同二级"]);
  assert.deepEqual(buildProductCategoryBOptions(products, { productDomain: "域甲", productCategoryA: "共同二级" }).map((option) => option.label), ["域甲 / 共同二级 / 共同分类"]);
  assert.deepEqual(buildProductOptions(products, { productDomain: "域甲", productCategoryA: "独立二级", productCategoryB: "独立分类" }).map((option) => option.value), ["33"]);
});

test("selecting a category or product fills every parent and authoritative snapshot", () => {
  const categoryResult = nextProductScope(products[2], "categoryA", productCategoryAPathValue(products[1]), products);
  assert.deepEqual(categoryResult, { productArchiveId: null, productDomain: "域乙", productCategoryA: "共同二级", productCategoryB: "", product: "", productKingdeeCode: "" });

  const productResult = nextProductScope({}, "product", "22", products);
  assert.deepEqual(productResult, { productArchiveId: 22, productDomain: "域乙", productCategoryA: "共同二级", productCategoryB: "共同分类", product: "同名产品", productKingdeeCode: "KD-22" });
});

test("parent changes retain only a product on the same complete path", () => {
  const current = nextProductScope({}, "product", "11", products);
  assert.deepEqual(nextProductScope(current, "domain", "域乙", products), { productArchiveId: null, productDomain: "域乙", productCategoryA: "", productCategoryB: "", product: "", productKingdeeCode: "" });
  assert.deepEqual(nextProductScope(current, "categoryB", productCategoryBPathValue(current), products), current);
  assert.deepEqual(nextProductScope(current, "product", "", products), { ...current, productArchiveId: null, product: "", productKingdeeCode: "" });
});

test("historical snapshots remain visible but disabled", () => {
  const snapshot = { productArchiveId: 99, productDomain: "历史域", productCategoryA: "历史二级", productCategoryB: "历史分类", product: "历史产品", productKingdeeCode: "KD-HISTORY" };
  const categoryOptions = buildProductCategoryBOptions(products, { productDomain: "历史域", productCategoryA: "历史二级", snapshot });
  const productOptions = buildProductOptions(products, { productDomain: "历史域", productCategoryA: "历史二级", productCategoryB: "历史分类", snapshot });
  assert.equal(categoryOptions[0].disabled, true);
  assert.equal(productOptions[0].disabled, true);
  assert.equal(productOptions[0].value, "99");
  assert.match(productOptions[0].label, /历史记录/);
});

test("requirements cover products at their selected catalog level", () => {
  assert.equal(requirementCoversProduct({
    productScopeLevel: "product",
    productArchiveId: 999,
  }, {
    productArchiveId: null,
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
  }), false);
  assert.equal(requirementCoversProduct({
    productScopeLevel: "productDomain",
    productDomain: "域甲",
  }, products[0]), true);
  assert.equal(requirementCoversProduct({
    productScopeLevel: "categoryA",
    productDomain: "域甲",
    productCategoryA: "共同二级",
  }, products[0]), true);
  assert.equal(requirementCoversProduct({
    productScopeLevel: "categoryB",
    productDomain: "域甲",
    productCategoryA: "共同二级",
    productCategoryB: "共同分类",
  }, products[0]), true);
  assert.equal(requirementCoversProduct({
    productScopeLevel: "product",
    productArchiveId: 11,
  }, products[0]), true);
  assert.equal(requirementCoversProduct({
    productScopeLevel: "categoryA",
    productDomain: "域乙",
    productCategoryA: "共同二级",
  }, products[0]), false);
  assert.equal(requirementCoversProduct({
    productScopeLevel: "product",
    productArchiveId: 22,
  }, products[0]), false);
});

test("custom requirements match only descendant products in the same tree", () => {
  const product = {
    productSource: "custom",
    customTreeId: 7,
    customProductId: 73,
    productPath: [
      { id: 70, kind: "domain", name: "教学终端" },
      { id: 71, kind: "directory", name: "演讲产品" },
      { id: 73, kind: "product", name: "尊贵款讲台" },
    ],
  };

  assert.equal(requirementCoversProduct({
    productSource: "custom",
    productScopeLevel: "customDomain",
    customTreeId: 7,
    customScopeNodeId: 70,
  }, product), true);
  assert.equal(requirementCoversProduct({
    productSource: "custom",
    productScopeLevel: "customDirectory",
    customTreeId: 7,
    customScopeNodeId: 71,
  }, product), true);
  assert.equal(requirementCoversProduct({
    productSource: "custom",
    productScopeLevel: "customProduct",
    customTreeId: 7,
    customScopeNodeId: 73,
  }, product), true);
  assert.equal(requirementCoversProduct({
    productSource: "custom",
    productScopeLevel: "customDirectory",
    customTreeId: 8,
    customScopeNodeId: 71,
  }, product), false);
  assert.equal(requirementCoversProduct({
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 73,
  }, product), false);
});
