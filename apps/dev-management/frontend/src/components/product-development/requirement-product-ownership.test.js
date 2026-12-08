import assert from "node:assert/strict";
import test from "node:test";
import { customOwnershipCardContext } from "./requirement-product-ownership.js";

const domain = { id: 10, kind: "domain", name: "产品域", path: [{ id: 10, name: "产品域" }] };
const directory = { id: 20, parentId: 10, kind: "directory", name: "目录", path: [...domain.path, { id: 20, name: "目录" }] };
const tree = { id: 7, name: "软件目录", active: true, nodes: [
  domain, directory,
  { id: 21, parentId: 20, kind: "product", name: "同名产品", sortOrder: 2, model: "M21", internalCode: "C21", effectiveActive: true,
    path: [...directory.path, { id: 21, name: "同名产品" }] },
  { id: 22, parentId: 20, kind: "product", name: "同名产品", sortOrder: 1, abbreviation: "简称22", hasCover: true, coverThumbnailUrl: "/covers/22", effectiveActive: true },
  { id: 23, parentId: 20, kind: "product", name: "停用产品", effectiveActive: false },
  { id: 24, parentId: 20, kind: "directory", name: "下级目录" },
  { id: 25, parentId: 24, kind: "product", name: "深层产品", effectiveActive: true },
  { id: 26, parentId: 10, kind: "product", name: "产品域直属产品", effectiveActive: true },
] };
const scope = (nodeId) => ({ source: "custom", treeId: 7, nodeId });

test("custom ownership cards show only direct active products in directory order", () => {
  const context = customOwnershipCardContext(scope(20), tree);
  assert.deepEqual(context.products.map((product) => product.customProductId), [22, 21]);
  assert.equal(context.products[0].abbr, "简称22");
  assert.equal(context.products[0].hasCoverImage, true);
  assert.equal(context.products[0].coverThumbnailUrl, "/covers/22");
  assert.equal(context.products[1].kingdeeCode, "C21");
  assert.equal(context.products[1].model, "M21");
  assert.equal(context.products[1].customTreeId, 7);
  assert.equal(context.pathLabel, "软件目录 / 产品域 / 目录");
  assert.deepEqual(context.directoryScope, scope(20));
  assert.equal(context.selectedProductId, null);
  assert.deepEqual(customOwnershipCardContext(scope(10), tree).products.map((product) => product.customProductId), [26]);
  assert.deepEqual(customOwnershipCardContext(scope(24), tree).products.map((product) => product.customProductId), [25]);
});

test("choosing a custom product keeps its siblings and the directory-common target", () => {
  const context = customOwnershipCardContext(scope(21), tree);
  assert.deepEqual(context.products.map((product) => product.customProductId), [22, 21]);
  assert.equal(context.selectedProductId, 21);
  assert.equal(context.selectedProduct.customProductId, 21);
  assert.equal(context.selectedProduct.isActive, true);
  assert.deepEqual(context.directoryScope, scope(20));
  assert.equal(context.contextKey, customOwnershipCardContext(scope(20), tree).contextKey);
});

test("missing and inactive current custom products retain a disabled snapshot without leaking it to other scopes", () => {
  const initialRequirement = { productSource: "custom", customTreeId: 7, customScopeNodeId: 99,
    productScopeLevel: "customProduct", product: "历史产品", productKingdeeCode: "OLD99",
    productPath: [...directory.path, { id: 99, name: "历史产品" }],
    customProduct: { model: "OLD-M", hasCover: true, coverThumbnailUrl: "/covers/99" } };
  const context = customOwnershipCardContext(scope(99), tree, initialRequirement);
  assert.equal(context.selectedProduct.name, "历史产品");
  assert.equal(context.selectedProduct.model, "OLD-M");
  assert.equal(context.selectedProduct.kingdeeCode, "OLD99");
  assert.equal(context.selectedProduct.disabled, true);
  assert.equal(context.selectedProduct.isHistorical, true);
  assert.deepEqual(context.directoryScope, scope(20));
  assert.equal(customOwnershipCardContext(scope(20), tree, initialRequirement).selectedProduct, null);
  assert.equal(customOwnershipCardContext({ ...scope(99), treeId: 8 }, tree, initialRequirement).selectedProduct, null);
  assert.equal(customOwnershipCardContext(scope(23), tree).selectedProduct.disabled, true);
  assert.equal(customOwnershipCardContext(scope(99), null, initialRequirement).selectedProduct.disabled, true);
});

test("custom tree roots, unknown parents and inactive trees cannot become card selection targets", () => {
  assert.equal(customOwnershipCardContext({ source: "archive", productId: 21 }, tree), null);
  assert.equal(customOwnershipCardContext({ source: "custom", treeId: 7 }, tree), null);
  const empty = customOwnershipCardContext(scope(20), { ...tree, nodes: [domain, directory] });
  assert.deepEqual(empty.products, []);
  assert.deepEqual(empty.directoryScope, scope(20));
  const unknown = customOwnershipCardContext(scope(99), tree);
  assert.deepEqual(unknown.products, []);
  assert.equal(unknown.directoryScope, null);
  const inactive = customOwnershipCardContext(scope(21), { ...tree, active: false });
  assert.deepEqual(inactive.products, []);
  assert.equal(inactive.directoryScope, null);
  assert.equal(inactive.selectedProduct.disabled, true);
  const otherTree = customOwnershipCardContext(scope(20), { ...tree, id: 8 });
  assert.deepEqual(otherTree.products, []);
  assert.equal(otherTree.directoryScope, null);
});
