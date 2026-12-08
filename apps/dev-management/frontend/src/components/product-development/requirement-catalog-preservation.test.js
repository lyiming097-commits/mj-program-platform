import assert from "node:assert/strict";
import test from "node:test";
import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { restrictArchiveRequirementTree } from "./requirement-product-directory-filter.js";
import {
  collectRequirementMindMapItems, filterRequirementMindMapTree,
  separateRequirementMindMapProposals,
} from "./requirement-mind-map-layout.js";
import { buildCustomRequirementSourceTree } from "./custom-product-tree.js";
import { buildCustomSoftwareDefectSourceTree } from "./software-defect-product-tree.js";
import { buildSoftwareDefectPartitions } from "./software-defect-partition.js";

const catalog = [
  { productArchiveId: 1, name: "甲产品", productDomain: "硬件", categoryA: "设备", categoryB: "终端", isActive: true },
  { productArchiveId: 2, name: "空产品", productDomain: "硬件", categoryA: "设备", categoryB: "终端", isActive: true },
  { productArchiveId: 3, name: "其他域产品", productDomain: "其他域", categoryA: "设备", categoryB: "终端", isActive: true },
];
const records = [
  { id: 1, title: "匹配请求", stage: "未排期", requirementType: "优化", productArchiveId: 1, productDomain: "硬件", productCategoryA: "设备", productCategoryB: "终端", product: "甲产品" },
  { id: 2, title: "匹配提议", stage: "待审核", requirementType: "优化", originApp: "maijie-mall", productArchiveId: 1, productDomain: "硬件", productCategoryA: "设备", productCategoryB: "终端", product: "甲产品" },
  { id: 3, title: "历史记录", stage: "已完成", requirementType: "修复", productArchiveId: 99, productDomain: "历史域", productCategoryA: "退市", productCategoryB: "终端", product: "历史产品" },
];

function structure(tree) {
  const visit = (node) => ({
    id: node.id || node.key, kind: node.kind, productCount: node.productCount,
    children: (node.catalogChildren || node.categoriesA || node.categoriesB || node.products || []).map(visit),
  });
  return Array.isArray(tree) ? tree.map(visit) : visit(tree);
}

test("archive keyword and dimension projection retains IDs, hierarchy, order and historical products", () => {
  const tree = separateRequirementMindMapProposals(buildRequirementProductTree(records, catalog, catalog));
  const snapshot = structuredClone(tree);
  const shape = structure(tree);
  for (const [query, predicate, expected] of [
    ["", (item) => ["待审核", "未排期"].includes(item.stage), [1, 2]],
    ["匹配", (item) => item.requirementType === "优化" && item.stage === "未排期", [1]],
    ["提议", () => true, [2]],
    ["不存在", () => true, []],
  ]) {
    const result = filterRequirementMindMapTree(tree, query, { preserveCatalog: true, requirementPredicate: predicate });
    assert.deepEqual(structure(result), shape);
    assert.deepEqual(collectRequirementMindMapItems(result).map((item) => item.id), expected);
    assert.equal(result.reduce((sum, node) => sum + node.count + node.proposalCount, 0), expected.length);
    assert.ok(result.some((node) => node.name === "历史域"), "historical requirement-only catalog survives default stages");
    assert.equal(result.reduce((sum, node) => sum + node.proposalCount, 0), expected.includes(2) ? 1 : 0);
  }
  assert.deepEqual(tree, snapshot, "projection never mutates the full catalog");
  assert.deepEqual(filterRequirementMindMapTree(tree, "不存在"), [], "explicit pruning mode omits unmatched catalog paths");
});

test("archive scope still limits the preserved catalog to its selected path", () => {
  const tree = separateRequirementMindMapProposals(buildRequirementProductTree(records, catalog, catalog));
  const scoped = restrictArchiveRequirementTree(tree, { source: "archive", domain: "硬件", categoryA: "设备", categoryB: "终端" });
  const result = filterRequirementMindMapTree(scoped, "不存在", { preserveCatalog: true });
  assert.deepEqual(structure(result), structure(scoped));
  assert.equal(result.length, 1);
  assert.equal(result[0].name, "硬件");
  assert.deepEqual(collectRequirementMindMapItems(result), []);
});

const customTree = { id: 10, name: "自建目录", nodes: [
  { id: 1, name: "产品域", kind: "domain", parentId: null, sortOrder: 0 },
  { id: 2, name: "目录", kind: "directory", parentId: 1, sortOrder: 0 },
  { id: 3, name: "甲产品", model: "MODEL-A", kind: "product", parentId: 2, sortOrder: 0 },
  { id: 4, name: "空产品", kind: "product", parentId: 2, sortOrder: 1 },
  { id: 5, name: "历史产品", kind: "product", parentId: 2, sortOrder: 2, active: false, effectiveActive: false },
  { id: 6, name: "空目录", kind: "directory", parentId: 1, sortOrder: 1 },
] };
const customRecords = [
  { id: 1, title: "匹配请求", stage: "未排期", requirementType: "优化", customScopeNodeId: 3 },
  { id: 2, title: "目录请求", stage: "已完成", requirementType: "修复", customScopeNodeId: 2 },
  { id: 3, title: "历史请求", stage: "已完成", requirementType: "修复", customScopeNodeId: 5 },
].map((item) => ({ ...item, productSource: "custom", customTreeId: 10 }));

for (const [label, build] of [["hardware", buildCustomRequirementSourceTree], ["software", buildCustomSoftwareDefectSourceTree]]) {
  test(`${label} custom catalog preserves empty and inactive nodes for combined filters and zero results`, () => {
    const full = build(customTree, customRecords);
    const snapshot = structuredClone(customTree);
    for (const [query, items, expected] of [
      ["", customRecords.filter((item) => item.stage === "未排期"), [1]],
      ["匹配", customRecords.filter((item) => item.requirementType === "优化"), [1]],
      ["不存在", customRecords, []],
    ]) {
      const result = build(customTree, items, { searchQuery: query, pruneEmpty: true, preserveCatalog: true });
      assert.deepEqual(structure(result), structure(full));
      assert.deepEqual(collectRequirementMindMapItems(result).map((item) => item.id), expected);
      assert.equal(result.requirementCount, expected.length);
      assert.equal(result.productCount, 3);
    }
    const scoped = build(customTree, [], { scopeNodeId: 3, searchQuery: "不存在", pruneEmpty: true, preserveCatalog: true });
    assert.equal(scoped.productCount, 1);
    assert.equal(scoped.children[0].children[0].children[0].id, "custom:3");
    assert.deepEqual(collectRequirementMindMapItems(scoped), []);
    assert.equal(build(customTree, [], { pruneEmpty: true }).children.length, 0, "default callers keep pruning");
    assert.deepEqual(customTree, snapshot);
  });
}

test("software partitions keep zero-result products and existing direct-directory entries with stable layout", () => {
  const options = { preserveCatalog: true, catalogRequirements: customRecords };
  const full = buildSoftwareDefectPartitions(customTree, customRecords, options);
  const partitionShape = (projection) => {
    const visit = (node) => ({ key: node.key, color: node.accentColor, entry: node.entry?.key, rows: node.rows?.map((row) => ({ order: row.sortOrder, nodes: row.items.map(visit) })) });
    return projection.rows.map((row) => ({ order: row.sortOrder, nodes: row.items.map(visit) }));
  };
  for (const [items, query, expected] of [[customRecords.slice(0, 1), "", [1]], [customRecords, "MODEL-A", [1]], [[], "不存在", []]]) {
    const result = buildSoftwareDefectPartitions(customTree, items, { ...options, pruneEmpty: true, searchQuery: query });
    assert.deepEqual(partitionShape(result), partitionShape(full));
    assert.deepEqual([...result.entries.keys()], [...full.entries.keys()]);
    assert.equal(result.entries.get("directory:2").items.length, 0);
    assert.equal(result.entries.has("directory:6"), false, "no new direct-demand entrance for a previously empty directory");
    assert.deepEqual(result.items.map((item) => item.id), expected);
    assert.equal(result.count, expected.length);
  }
  const scoped = buildSoftwareDefectPartitions(customTree, [], { ...options, scopeNodeId: 3, searchQuery: "不存在" });
  assert.deepEqual([...scoped.entries.keys()], ["product:3"]);
});
