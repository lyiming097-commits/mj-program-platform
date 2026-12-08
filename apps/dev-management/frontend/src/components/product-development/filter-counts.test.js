import assert from "node:assert/strict";
import test from "node:test";
import { countFacet, optionsWithCounts, requirementDirectoryKeys } from "./filter-counts.js";
import { countRequirementFilters, commentFilterRows, isCountedArchiveProduct, maxRequirementResultCount } from "./requirement-filter-counts.js";

test("requirement result badges use the greatest ready count and exclude eliminated products", () => {
  assert.equal(maxRequirementResultCount(82, 85), 85);
  assert.equal(maxRequirementResultCount(82, null), 82);
  assert.equal(maxRequirementResultCount(null, undefined), null);
  assert.equal(isCountedArchiveProduct({ isActive: true, lifecycle: "成熟产品" }), true);
  assert.equal(isCountedArchiveProduct({ isActive: true, lifecycle: "淘汰产品" }), false);
  assert.equal(isCountedArchiveProduct({ isActive: false, lifecycle: "成熟产品" }), false);
  assert.equal(isCountedArchiveProduct({ isActive: true, lifecycle: "成熟产品", status: "已下架" }), false);
});

test("facets ignore only their own filter and preserve zero and unknown counts", () => {
  const items = [{ status: "open", risk: "low" }, { status: "done", risk: "low" }, { status: "open", risk: "high" }];
  const matches = (item, omit) => (omit === "status" || item.status === "open") && (omit === "risk" || item.risk === "low");
  const facet = countFacet(items, matches, item => item.status, "status");
  assert.equal(facet.total, 2);
  assert.deepEqual(optionsWithCounts(["all", "open", "done", "missing"], facet, "all").map(option => option.count), [2, 1, 1, 0]);
  assert.equal(optionsWithCounts(["open"], null)[0].count, null);
});

test("directory membership includes ancestors once and distinguishes trees and archive IDs", () => {
  assert.deepEqual(requirementDirectoryKeys({ productSource: "custom", customTreeId: 2, customScopeNodeId: 4, productPath: [{ id: 1 }, { id: 4 }, { id: 4 }] }), ["custom:2", "custom:2:node:1", "custom:2:node:4"]);
  assert.deepEqual(requirementDirectoryKeys({ productDomain: "域", productCategoryA: "分类", productCategoryB: "目录", productArchiveId: 5 }).slice(-1), ["archive:product:5"]);
});

test("requirements, proposals and comments are exclusive, and other dimensions retain comments", () => {
  const items = [
    { id: 1, requirementType: "A", stage: "待审核", originApp: "maijie-mall", filterDirectoryKeys: ["root", "one"] },
    { id: 2, requirementType: "B", stage: "未排期", filterDirectoryKeys: ["root", "two"] },
  ];
  const input = { items, comments: [{ keys: ["root", "one"], count: 4 }], selections: { types: ["A"], stages: [] }, directoryKey: "root", types: ["A", "B"], stages: ["待审核", "未排期"] };
  const all = countRequirementFilters(input);
  assert.equal(all.result, 5);
  assert.equal(all.demandResult, 1);
  assert.equal(all.types.total, 6);
  assert.equal(all.types.values.B, 5);
  assert.deepEqual(all.content.values, { proposal: 1, requirement: 0, comment: 4 });
  assert.equal(countRequirementFilters({ ...input, content: "comment" }).result, 4);
  assert.equal(countRequirementFilters({ ...input, content: "comment" }).demandResult, 1);
  assert.equal(countRequirementFilters({ ...input, content: "requirement" }).result, 0);
  assert.equal(countRequirementFilters({ ...input, directoryKey: "two" }).directory.values.one, 5);
});

test("a linked archive requirement under multiple products counts once per scope", () => {
  const row = { id: 1, isLinkedArchiveRequirement: true, requirementType: "A", stage: "未排期" };
  const counts = countRequirementFilters({ items: [
    { ...row, filterDirectoryKeys: ["tree", "domain", "product:1"] },
    { ...row, filterDirectoryKeys: ["tree", "domain", "product:2"] },
    { ...row, isLinkedArchiveRequirement: false, filterDirectoryKeys: ["tree"] },
  ], selections: { types: [], stages: [] }, directoryKey: "domain" });
  assert.equal(counts.result, 1);
  assert.equal(counts.directory.values.domain, 1);
  assert.equal(counts.directory.values.tree, 2);
});

test("comment aggregation uses product identities without counting catalog placeholders", () => {
  const product = { key: "p", isProduct: true, scope: { source: "archive", productId: 8 }, children: [] };
  const rows = commentFilterRows([{ key: "archive", children: [product, product, { key: "empty", children: [] }] }], { "archive:8": { count: 3 } });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].count, 3);
  assert.deepEqual([...rows[0].keys], ["archive", "p"]);
});

test("all facets reuse one search match per logical requirement", () => {
  const rows = Array.from({ length: 200 }, (_, id) => ({ id, requirementType: "A", stage: "未排期", filterDirectoryKeys: ["root"] }));
  let calls = 0;
  const counts = countRequirementFilters({ items: [...rows, ...rows], directoryKey: "root", selections: { types: [], stages: [] }, matchesSearch: item => { calls += 1; return item.id % 2 === 0; } });
  assert.equal(counts.result, 100);
  assert.equal(counts.types.total, 100);
  assert.equal(counts.stages.total, 100);
  assert.equal(counts.directory.values.root, 100);
  assert.equal(calls, 200);
});
