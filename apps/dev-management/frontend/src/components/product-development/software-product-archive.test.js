import assert from "node:assert/strict";
import test from "node:test";
import { archiveLinkFromSelection, archiveLinkKey, archiveLinkPath, archiveLinkProduct, archiveRequirementsBySoftwareProduct, softwareRequirementCounts } from "./software-product-archive.js";
import { buildCustomSoftwareDefectSourceTree } from "./software-defect-product-tree.js";
import { buildSoftwareDefectPartitions } from "./software-defect-partition.js";

const tree = { id: 7, name: "软件目录", nodes: [
  { id: 1, kind: "domain", name: "软件域" },
  { id: 2, parentId: 1, kind: "directory", name: "软件分类" },
  { id: 3, parentId: 2, kind: "product", name: "软件产品甲" },
  { id: 4, parentId: 2, kind: "product", name: "软件产品乙" },
  { id: 5, parentId: 1, kind: "product", name: "零结果产品" },
] };
const software = [{ id: 1, title: "原软件需求", productSource: "custom", customTreeId: 7, customScopeNodeId: 3 }];
const archive = [{ id: 1, title: "关联硬件需求", productSource: "archive", productScopeLevel: "product", productArchiveId: 501,
  productDomain: "硬件域", productCategoryA: "终端", productCategoryB: "设备", product: "硬件产品", softwareProductIds: [3, 3, 4, 999] }];
const options = { preserveCatalog: true, archiveRequirements: archive };
const flatten = (node) => [node, ...(node.catalogChildren || []).flatMap(flatten)];

test("archive link identities use full directory paths or stable product IDs", () => {
  const first = archiveLinkFromSelection({ source: "archive", domain: "甲", categoryA: "同名" });
  const second = archiveLinkFromSelection({ source: "archive", domain: "乙", categoryA: "同名" });
  assert.notEqual(archiveLinkKey(first), archiveLinkKey(second));
  assert.equal(archiveLinkPath(first), "甲 / 同名");
  const products = [{ productArchiveId: 501, name: "硬件", isActive: true }];
  const product = archiveLinkFromSelection({ domain: "甲", productId: 501 }, products);
  assert.equal(archiveLinkKey(product), archiveLinkKey({ ...product, productDomain: "改名" }));
  assert.equal(archiveLinkFromSelection({ source: "custom", domain: "甲" }), null);
  assert.equal(archiveLinkFromSelection({ source: "archive" }), null);
  assert.equal(archiveLinkFromSelection({ domain: "甲", productId: 502 }, products), null);
  assert.equal(archiveLinkFromSelection({ domain: "甲", productId: 501 }, [{ ...products[0], isActive: false }]), null);
});

test("archive projection deduplicates references without rewriting original ownership", () => {
  const before = structuredClone(archive);
  const projected = archiveRequirementsBySoftwareProduct(tree, [...archive, ...archive]);
  assert.deepEqual([...projected.keys()], [3, 4]);
  assert.equal(projected.get(3).length, 1);
  assert.equal(projected.get(3)[0].productSource, "archive");
  assert.equal(projected.get(3)[0].productArchiveId, 501);
  assert.equal(projected.get(3)[0].viewKey, "archive-requirement:hardware:3:1");
  assert.notEqual(projected.get(3)[0].viewKey, projected.get(4)[0].viewKey);
  assert.deepEqual(archive, before);
  assert.deepEqual(softwareRequirementCounts([...software, ...projected.get(3), ...projected.get(4)]), {
    softwareRequirementCount: 1, archiveRequirementCount: 1, requirementCount: 2,
  });
});

test("linked product cards resolve stable IDs and current metadata without changing association drafts", () => {
  const links = [501, 502].map((id) => ({ productScopeLevel: "product", productArchiveId: id, product: "旧名称", productDomain: "旧路径" }));
  const products = [501, 502].map((id) => ({
    productArchiveId: id, name: "同名产品", abbr: `简称${id}`, model: `型号${id}`,
    productDomain: `档案域${id}`, categoryA: "设备", categoryB: "终端",
    hasCoverImage: true, lifecycle: "量产", isActive: true,
  }));
  const before = structuredClone({ links, products });
  const cards = links.map((link) => archiveLinkProduct(link, products, { loaded: true }));
  assert.deepEqual(cards.map((card) => [card.productArchiveId, card.name, card.model, card.productDomain]), [
    [501, "同名产品", "型号501", "档案域501"], [502, "同名产品", "型号502", "档案域502"],
  ]);
  assert.ok(cards.every((card) => card.hasCoverImage && card.lifecycle === "量产" && !card.isHistorical));
  assert.equal(archiveLinkProduct({ productScopeLevel: "categoryB", productDomain: "档案域501" }, products), null);
  assert.deepEqual({ links, products }, before);
});

test("linked product cards retain historical snapshots and distinguish unavailable catalog data", () => {
  const link = { productScopeLevel: "product", productArchiveId: 599, product: "历史产品", productDomain: "硬件域", productCategoryA: "设备", productCategoryB: "终端" };
  const pending = archiveLinkProduct(link);
  assert.equal(pending.name, "历史产品");
  assert.equal(pending.categoryB, "终端");
  assert.equal(pending.isHistorical, false, "loading or failed catalog reads do not mark links invalid");
  assert.equal(archiveLinkProduct(link, [], { loaded: true }).isHistorical, true);
  assert.equal(archiveLinkProduct({ ...link, available: false }).isActive, false);
  assert.equal(archiveLinkProduct({ ...link, available: false }).isHistorical, true);
});

test("mind map keeps native first and distinct references, while aggregate counts deduplicate", () => {
  const before = structuredClone({ tree, software, archive });
  const result = buildCustomSoftwareDefectSourceTree(tree, software, options);
  const nodes = flatten(result);
  assert.equal(result.requirementCount, 2);
  assert.equal(result.archiveRequirementCount, 1);
  const product = nodes.find((node) => node.rawNodeId === 3);
  assert.deepEqual(product.requirementChildren.map((node) => node.id), ["requirement:1", "archive-requirement:hardware:3:1"]);
  assert.equal(nodes.find((node) => node.rawNodeId === 4).requirementCount, 1);
  assert.equal(nodes.find((node) => node.rawNodeId === 5).requirementCount, 0);
  assert.deepEqual({ tree, software, archive }, before);
});

test("search, dimension results and selected scope keep the catalog and correct source counts", () => {
  const all = buildCustomSoftwareDefectSourceTree(tree, software, options);
  for (const extra of [{ searchQuery: "无结果" }, { archiveRequirements: [], searchQuery: "关联硬件需求" }]) {
    const filtered = buildCustomSoftwareDefectSourceTree(tree, software, { ...options, ...extra });
    assert.deepEqual(flatten(filtered).map((node) => node.id), flatten(all).map((node) => node.id));
    assert.equal(filtered.requirementCount, 0);
  }
  const onlyArchive = buildCustomSoftwareDefectSourceTree(tree, software, { ...options, searchQuery: "关联硬件需求" });
  assert.equal(onlyArchive.requirementCount, 1);
  assert.equal(onlyArchive.archiveRequirementCount, 1);
  assert.equal(buildCustomSoftwareDefectSourceTree(tree, [], { ...options, searchQuery: "硬件域" }).requirementCount, 1);
  const scoped = buildCustomSoftwareDefectSourceTree(tree, software, { ...options, scopeNodeId: 4 });
  assert.deepEqual(flatten(scoped).map((node) => node.rawNodeId).filter(Boolean), [1, 2, 4]);
  assert.equal(scoped.requirementCount, 1);
});

test("partition entries and totals distinguish equal software and hardware IDs", () => {
  const projection = buildSoftwareDefectPartitions(tree, software, options);
  assert.equal(projection.count, 2);
  assert.equal(projection.entries.get("product:3").softwareRequirementCount, 1);
  assert.equal(projection.entries.get("product:3").archiveRequirementCount, 1);
  assert.deepEqual(projection.entries.get("product:3").items.map((item) => item.title), ["原软件需求", "关联硬件需求"]);
  assert.equal(projection.entries.get("product:4").items.length, 1);
  const filtered = buildSoftwareDefectPartitions(tree, [], { ...options, searchQuery: "无结果" });
  assert.equal(filtered.count, 0);
  assert.equal(filtered.entries.get("product:3").items.length, 0);
  assert.equal(filtered.entries.get("product:5").items.length, 0);
});
