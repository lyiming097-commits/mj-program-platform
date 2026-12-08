import assert from "node:assert/strict";
import test from "node:test";

import {
  resolveArchiveRequirementProduct,
  resolveArchiveRequirementProducts,
} from "./archive-product-ownership.js";

const oldPathRequirement = {
  productSource: "archive",
  productScopeLevel: "product",
  productArchiveId: 601,
  productDomain: "旧域",
  productCategoryA: "旧分类",
  productCategoryB: "旧系列",
  product: "当前产品",
  productPath: [{ kind: "productDomain", name: "旧域" }],
  productIsDeleted: null,
};

test("a known product ID follows its current directory and activity state", () => {
  const [resolved] = resolveArchiveRequirementProducts([oldPathRequirement], [{
    productArchiveId: 601,
    productDomain: "新域",
    categoryA: "新分类",
    categoryB: "新系列",
    name: "当前产品",
    kingdeeCode: "KD-601",
    isActive: false,
  }]);

  assert.deepEqual(resolved.productPath.map((node) => node.name), ["新域", "新分类", "新系列", "当前产品"]);
  assert.equal(resolved.productIsActive, false);
  assert.equal(resolved.productIsDeleted, false);
});

test("missing products keep their API snapshot without changing deletion certainty", () => {
  const deleted = { ...oldPathRequirement, productIsDeleted: true };
  const unknown = { ...oldPathRequirement, productIsDeleted: null };

  assert.strictEqual(resolveArchiveRequirementProduct(deleted, []), deleted);
  assert.strictEqual(resolveArchiveRequirementProduct(unknown, []), unknown);
});

test("directory-scoped and custom requirements never follow a concrete archive product", () => {
  const directory = { ...oldPathRequirement, productScopeLevel: "categoryB" };
  const custom = { ...oldPathRequirement, productSource: "custom" };
  const catalog = [{ productArchiveId: 601, productDomain: "新域", name: "当前产品" }];

  assert.strictEqual(resolveArchiveRequirementProduct(directory, catalog), directory);
  assert.strictEqual(resolveArchiveRequirementProduct(custom, catalog), custom);
});
