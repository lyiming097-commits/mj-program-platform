import assert from "node:assert/strict";
import test from "node:test";
import { archiveScopeIdentity, isSoftwareArchiveScope, softwareArchiveCatalog } from "./archive-requirement-classification.js";
import { archiveRequirementsBySoftwareProduct, softwareRequirementCounts, softwareRequirementKey } from "./software-product-archive.js";
import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { buildRequirementMindMapSourceTree } from "./requirement-mind-map-layout.js";
import { buildSoftwareArchiveTree } from "./software-defect-archive-tree.js";

test("archive classification uses exact direct scope identities, not paths or descendants", () => {
  const scope = { productScopeLevel: "categoryA", productDomain: "设备", productCategoryA: "终端" };
  const scopes = [scope, { productScopeLevel: "product", productArchiveId: 8 }];
  assert.equal(isSoftwareArchiveScope(scope, scopes), true);
  assert.equal(isSoftwareArchiveScope({ ...scope, productScopeLevel: "categoryB", productCategoryB: "下级" }, scopes), false);
  assert.equal(isSoftwareArchiveScope({ ...scope, productDomain: "其他域" }, scopes), false);
  assert.equal(isSoftwareArchiveScope({ productScopeLevel: "product", productArchiveId: 8, productDomain: "历史名称" }, scopes), true);
  assert.equal(isSoftwareArchiveScope({ ...scope, productSource: "custom" }, scopes), false);
  assert.equal(isSoftwareArchiveScope({ productScopeLevel: "categoryA", productDomain: "自制设备", productCategoryA: "教学软件系列产品" }, []), false);
  assert.equal(archiveScopeIdentity(scope), archiveScopeIdentity({ ...scope, productCategoryB: "无关快照" }));
});

test("software archive catalog retains only associated scopes and preserves real historical records", () => {
  const products = [{ productArchiveId: 8, name: "同名", productDomain: "设备", categoryA: "终端", categoryB: "甲", isActive: true },
    { productArchiveId: 9, name: "同名", productDomain: "设备", categoryA: "终端", categoryB: "甲", isActive: true }];
  const scopes = [{ productScopeLevel: "product", productArchiveId: 8 }, { productScopeLevel: "productDomain", productDomain: "目录直属" }];
  const before = structuredClone({ products, scopes });
  const catalog = softwareArchiveCatalog(products, [], scopes);
  assert.deepEqual(catalog.items.map((item) => item.productArchiveId), [8]);
  const historical = { id: 10, recordKind: "software", productSource: "archive", productScopeLevel: "categoryA", productDomain: "历史域", productCategoryA: "历史分类" };
  const root = buildSoftwareArchiveTree([historical], products, [], scopes);
  assert.deepEqual(root.catalogChildren.map((node) => node.title), ["目录直属", "设备", "历史域"]);
  assert.equal(root.requirementCount, 1);
  assert.equal(root.catalogChildren.find((node) => node.title === "目录直属").catalogChildren.length, 0);
  assert.deepEqual({ products, scopes }, before);
});

test("archive nodes label mixed actual kinds neutrally, including domain-direct software", () => {
  const hardware = { id: 1, title: "硬件", productScopeLevel: "categoryA", productDomain: "任意域", productCategoryA: "普通系列" };
  const software = { id: 1, title: "软件", recordKind: "software", productSource: "archive", productScopeLevel: "productDomain", productDomain: "任意域" };
  const tree = buildRequirementMindMapSourceTree(buildRequirementProductTree([hardware]), { readOnlySoftwareRequirements: [software] });
  assert.equal(tree.catalogChildren[0].requirementLabel, "需求");
  assert.equal(tree.catalogChildren[0].requirementChildren[0].item.recordKind, "software");
  assert.equal(tree.catalogChildren[0].catalogChildren[0].requirementLabel, "硬件需求");
  assert.equal(tree.requirementCount, 1);
  assert.equal(tree.softwareRequirementCount, 1);
});

test("actual software references participate in software counts, deduplicated across products and kinds", () => {
  const tree = { nodes: [{ id: 1, kind: "product" }, { id: 2, kind: "product" }] };
  const software = { id: 3, recordKind: "software", productSource: "archive", softwareProductIds: [1, 1, 2] };
  const hardware = { ...software, recordKind: "hardware" };
  const map = archiveRequirementsBySoftwareProduct(tree, [software, hardware, software]);
  assert.equal(map.get(1).length, 2);
  assert.notEqual(map.get(1)[0].viewKey, map.get(2)[0].viewKey);
  assert.notEqual(softwareRequirementKey(map.get(1)[0]), softwareRequirementKey(map.get(1)[1]));
  assert.deepEqual(softwareRequirementCounts([...map.get(1), ...map.get(2), software]), {
    softwareRequirementCount: 1, archiveRequirementCount: 1, requirementCount: 2,
  });
});
