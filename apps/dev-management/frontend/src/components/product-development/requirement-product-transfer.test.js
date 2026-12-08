import test from "node:test";
import assert from "node:assert/strict";
import { productTransferSelection, requiresProductTransferStageReset, withRequirementProductScope } from "./requirement-product-transfer.js";

test("transfer selections use actual tree category and permit directories and products", () => {
  const trees = new Map([[1, { productType: "software", nodes: [{ id: 2, kind: "directory" }, { id: 3, kind: "product", effectiveActive: false }] }]]);
  assert.deepEqual(productTransferSelection({ source: "custom", treeId: 1, nodeId: 2 }, trees), {
    kind: "software", payload: { productSource: "custom", customScopeNodeId: 2, productScopeLevel: "customDirectory" },
  });
  assert.equal(productTransferSelection({ source: "custom", treeId: 1 }, trees), null);
  assert.equal(productTransferSelection({ source: "custom", treeId: 1, nodeId: 3 }, trees), null);
  assert.equal(productTransferSelection({ source: "archive" }), null);
  assert.equal(productTransferSelection({ domain: "家居", categoryA: "桌椅" }).payload.productScopeLevel, "categoryA");
  assert.equal(productTransferSelection({ domain: "家居", productId: 15 }).payload.productArchiveId, 15);
});

test("only explicitly associated direct scopes transfer into software", () => {
  const scopes = [{ productScopeLevel: "categoryA", productDomain: "自制设备", productCategoryA: "教学软件系列产品" },
    { productScopeLevel: "product", productArchiveId: 202 }];
  const teachingSeries = productTransferSelection({
    source: "archive",
    domain: "自制设备",
    categoryA: "教学软件系列产品",
  }, new Map(), scopes);
  assert.equal(teachingSeries.kind, "software");
  assert.equal(teachingSeries.payload.productScopeLevel, "categoryA");

  const teachingProduct = productTransferSelection({
    source: "archive",
    domain: "自制设备",
    categoryA: "教学软件系列产品",
    categoryB: "课堂教学",
    productId: 202,
  }, new Map(), scopes);
  assert.equal(teachingProduct.kind, "software");
  assert.equal(teachingProduct.payload.productArchiveId, 202);
  assert.equal(productTransferSelection({ domain: "自制设备", categoryA: "教学软件系列产品", categoryB: "课堂教学" }, new Map(), scopes).kind, "hardware");
  assert.equal(productTransferSelection({ domain: "自制设备", categoryA: "教学软件系列产品" }).kind, "hardware", "a name is not an association");

  assert.equal(productTransferSelection({
    source: "archive",
    domain: "其他设备",
    categoryA: "教学软件系列产品",
  }).kind, "hardware");
  assert.equal(productTransferSelection({
    source: "archive",
    domain: "自制设备",
    categoryA: "其他系列",
  }).kind, "hardware");
  assert.equal(productTransferSelection({
    source: "archive",
    domain: "自制设备",
  }).kind, "hardware");
});

test("only hardware review stages need explicit software stage reset", () => {
  assert.equal(requiresProductTransferStageReset("hardware", "software", "待审核"), true);
  assert.equal(requiresProductTransferStageReset("hardware", "software", "已驳回"), true);
  assert.equal(requiresProductTransferStageReset("hardware", "hardware", "待审核"), false);
  assert.equal(requiresProductTransferStageReset("hardware", "software", "待讨论"), false);
  assert.equal(requiresProductTransferStageReset("software", "hardware", "未排期"), false);
});

test("ordinary edit save keeps the persisted scope without losing changed content or mutating the draft", () => {
  const original = { productSource: "archive", productScopeLevel: "product", productArchiveId: 501,
    customScopeNodeId: null, productDomain: "原域", productCategoryA: "原分类", productCategoryB: "原目录" };
  const draft = { title: "修改后的需求", description: "新说明", productSource: "custom", customTreeId: 7,
    customScopeNodeId: 50, productScopeLevel: "customDomain", productArchiveId: null };
  const saved = withRequirementProductScope(draft, original);
  assert.equal(saved.title, draft.title);
  assert.equal(saved.description, draft.description);
  for (const key of Object.keys(original)) assert.deepEqual(saved[key], original[key]);
  assert.equal(draft.customScopeNodeId, 50);
  assert.equal(original.productSource, "archive");
});
