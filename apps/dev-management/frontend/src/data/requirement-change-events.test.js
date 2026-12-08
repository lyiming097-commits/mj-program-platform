import assert from "node:assert/strict";
import test from "node:test";
import { withCustomProductLocation } from "./requirement-change-events.js";

const product = { id: 4, treeId: 8, name: "当前产品名称", effectiveActive: true,
  path: [{ id: 81, name: "新目录" }, { id: 4, name: "当前产品名称" }] };

test("product moves update all matching project products while preserving drafts and snapshots", () => {
  const attachments = [{ id: 1 }];
  const before = { id: 1, customProductId: 4, customTreeId: 7, product: "历史名称", name: "项目草稿", attachments,
    products: [{ customProductId: 4, customTreeId: 7, product: "历史名称" }, { customProductId: 5, customTreeId: 7 }] };
  const after = withCustomProductLocation(before, product);
  assert.equal(after.name, "项目草稿");
  assert.equal(after.attachments, attachments);
  assert.equal(after.product, "历史名称");
  assert.equal(after.customTreeId, 8);
  assert.equal(after.customProduct.id, 4);
  assert.equal(after.products[0].customTreeId, 8);
  assert.equal(after.products[1], before.products[1]);
  assert.equal(before.customTreeId, 7);
  assert.notEqual(after.productPath[0], product.path[0]);
});

test("product-scope requirements follow the location; directory scopes and unrelated records stay unchanged", () => {
  const requirement = { id: 3, customScopeNodeId: 4, customTreeId: 7, title: "需求草稿" };
  assert.deepEqual(withCustomProductLocation(requirement, product), { ...requirement, customTreeId: 8, productPath: product.path });
  const directory = { id: 3, customScopeNodeId: 81, customTreeId: 7 };
  assert.equal(withCustomProductLocation(directory, product), directory);
});
