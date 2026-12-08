import assert from "node:assert/strict";
import test from "node:test";
import {
  nextRequirementTreeExpansion, normalizeRequirementTreeSettings,
  pruneRequirementSourceTree, requirementSourceCatalogIds,
} from "./requirement-tree-display.js";
import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { buildRequirementMindMapSourceTree, collectRequirementMindMapItems, filterRequirementMindMapTree, separateRequirementMindMapProposals } from "./requirement-mind-map-layout.js";
import { buildCustomRequirementSourceTree } from "./custom-product-tree.js";
import { buildCustomSoftwareDefectSourceTree } from "./software-defect-product-tree.js";
import { buildSoftwareDefectPartitions } from "./software-defect-partition.js";
import { projectRequirementMindMapContent } from "./requirement-mind-map-content.js";

const catalog = [1, 2, 3].map((id) => ({ productArchiveId: id, name: `产品${id}`, productDomain: "产品域", categoryA: "系列", categoryB: "目录" }));
const records = [
  { id: 1, title: "建议", originApp: "maijie-mall", stage: "待审核", productArchiveId: 1, productDomain: "产品域", productCategoryA: "系列", productCategoryB: "目录", product: "产品1" },
  { id: 2, title: "历史需求", stage: "未排期", productArchiveId: 99, productDomain: "历史域", productCategoryA: "系列", productCategoryB: "目录", product: "历史产品" },
];
const full = buildRequirementMindMapSourceTree(separateRequirementMindMapProposals(buildRequirementProductTree(records, catalog, catalog)));
const products = (source) => {
  const ids = [];
  function visit(node) {
    if (node.kind === "product") ids.push(node.productArchiveId || node.customScopeNodeId);
    (node.catalogChildren || []).forEach(visit);
  }
  visit(source);
  return ids;
};

test("tree display defaults on while default stage selection is opt-in", () => {
  assert.deepEqual(normalizeRequirementTreeSettings(), { pruneAfterFilter: true, expandAfterFilter: true, selectDefaultStages: false });
  for (const pruneAfterFilter of [true, false]) for (const expandAfterFilter of [true, false]) for (const selectDefaultStages of [true, false]) {
    const settings = { pruneAfterFilter, expandAfterFilter, selectDefaultStages };
    assert.deepEqual(normalizeRequirementTreeSettings(settings), settings);
  }
  assert.deepEqual(normalizeRequirementTreeSettings({ pruneAfterFilter: false, expandAfterFilter: "invalid", selectDefaultStages: "invalid" }), { pruneAfterFilter: false, expandAfterFilter: true, selectDefaultStages: false });
});

test("archive pruning keeps direct proposals, historical records, matching comments and their ancestors without mutating content", () => {
  const snapshot = structuredClone(full);
  const counts = { "archive:2": { count: 2 } };
  const pruned = pruneRequirementSourceTree(full, { showComments: true, commentsReady: true, commentCounts: counts });
  assert.deepEqual(products(pruned), [1, 2, 99]);
  assert.equal(pruned.productCount, 3);
  assert.deepEqual(collectRequirementMindMapItems(pruned), collectRequirementMindMapItems(full));
  assert.deepEqual(full, snapshot);
  assert.deepEqual(products(pruneRequirementSourceTree(full, { showComments: false })), [1, 99]);
  assert.deepEqual(products(pruneRequirementSourceTree(full, { showComments: true, commentsReady: false })), [1, 2, 3, 99], "unknown and failed comment counts keep candidate products");
});

test("content modes prune using matching content only, with no comment nodes or batch selection changes", () => {
  const counts = { "archive:2": { count: 1 } };
  for (const [mode, expected] of [["proposal", [1]], ["requirement", [99]], ["comment", [2]], ["all", [1, 2, 99]]]) {
    const source = projectRequirementMindMapContent(full, mode, "待审核");
    const result = pruneRequirementSourceTree(source, { showComments: ["all", "comment"].includes(mode), commentsReady: true, commentCounts: counts });
    assert.deepEqual(products(result), expected, mode);
    assert.deepEqual(collectRequirementMindMapItems(result), collectRequirementMindMapItems(source));
  }
  const empty = projectRequirementMindMapContent(full, "comment", "待审核");
  assert.deepEqual(pruneRequirementSourceTree(empty, { showComments: true, commentsReady: true }).children, []);
  const filtered = buildRequirementMindMapSourceTree(filterRequirementMindMapTree(separateRequirementMindMapProposals(buildRequirementProductTree(records, catalog)), "不存在", { preserveCatalog: true }));
  assert.deepEqual(pruneRequirementSourceTree(filtered).children, []);
});

const customTree = { id: 20, name: "自建目录", nodes: [
  { id: 1, name: "产品域", kind: "domain", parentId: null },
  { id: 2, name: "目录", kind: "directory", parentId: 1 },
  { id: 3, name: "同名产品", kind: "product", parentId: 2 },
  { id: 4, name: "同名产品", kind: "product", parentId: 2 },
  { id: 5, name: "空目录", kind: "directory", parentId: 1 },
] };
const customRecords = [{ id: 10, title: "直属目录需求", productSource: "custom", customTreeId: 20, customScopeNodeId: 2 }];

test("custom trees preserve directory requirements, stable product identities and linked hardware content", () => {
  for (const build of [buildCustomRequirementSourceTree, buildCustomSoftwareDefectSourceTree]) {
    const source = build(customTree, customRecords, { preserveCatalog: true });
    const pruned = pruneRequirementSourceTree(source, { showComments: true, commentsReady: true, commentCounts: { "custom:4": { count: 1 } } });
    assert.deepEqual(requirementSourceCatalogIds(pruned), ["custom:1", "custom:2", "custom:4"]);
    assert.equal(pruned.productCount, 1);
    assert.equal(collectRequirementMindMapItems(pruned)[0].id, 10);
  }
  const linked = buildCustomSoftwareDefectSourceTree(customTree, [], { preserveCatalog: true, archiveRequirements: [{ id: 42, title: "硬件需求", softwareProductIds: [3] }] });
  assert.deepEqual(products(pruneRequirementSourceTree(linked)), [3]);
  assert.equal(pruneRequirementSourceTree(linked).archiveRequirementCount, 1);
});

test("automatic expansion runs once per filter epoch and includes branches loaded later", () => {
  const state = {};
  const source = buildCustomRequirementSourceTree(customTree, customRecords, { preserveCatalog: true });
  assert.deepEqual(nextRequirementTreeExpansion(state, null, "stage", true), []);
  assert.deepEqual(nextRequirementTreeExpansion(state, source, "stage", true), ["custom:1", "custom:2"]);
  assert.deepEqual(nextRequirementTreeExpansion(state, structuredClone(source), "stage", true), [], "refreshes and manual collapsing do not reset seen nodes");
  const loaded = buildCustomRequirementSourceTree(customTree, [...customRecords, { ...customRecords[0], id: 11, customScopeNodeId: 3 }], { preserveCatalog: true });
  assert.deepEqual(nextRequirementTreeExpansion(state, loaded, "stage", true), ["custom:3"]);
  assert.deepEqual(nextRequirementTreeExpansion(state, loaded, "stage", false), []);
  assert.deepEqual(nextRequirementTreeExpansion(state, loaded, "stage", true), ["custom:1", "custom:2", "custom:3"]);
  assert.deepEqual(nextRequirementTreeExpansion(state, loaded, "search", true), ["custom:1", "custom:2", "custom:3"]);
  assert.deepEqual(nextRequirementTreeExpansion(state, loaded, "", true), []);
});

test("software partition pruning uses the same matched records and counts as the complete catalog", () => {
  const options = { preserveCatalog: true, searchQuery: "直属", catalogRequirements: customRecords };
  const full = buildSoftwareDefectPartitions(customTree, customRecords, options);
  const pruned = buildSoftwareDefectPartitions(customTree, customRecords, { ...options, pruneFiltered: true });
  assert.deepEqual([...pruned.entries.keys()], ["directory:2"]);
  assert.equal(pruned.count, full.count);
  assert.deepEqual(pruned.items, full.items);
  assert.deepEqual(buildSoftwareDefectPartitions(customTree, [], { ...options, pruneFiltered: true }).rows, []);
});
