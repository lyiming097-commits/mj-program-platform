import assert from "node:assert/strict";
import test from "node:test";

import {
  expandedCatalogBranches,
  normalizeRequirementMindMapExpansion,
  resolveRequirementMindMapExpandedIds,
  requirementMindMapArchiveScopeAncestorIds,
  requirementMindMapBranchKey,
  requirementMindMapCustomScopeAncestorIds,
  toggleRequirementMindMapExpandedId,
} from "./requirement-mind-map-expansion.js";

test("expanded node ids are normalized in memory and malformed values are ignored", () => {
  const domain = requirementMindMapBranchKey("domain", ["教育/数字化"]);
  const categoryA = requirementMindMapBranchKey("category-a", ["教育/数字化", "智慧教室"]);

  assert.deepEqual(
    normalizeRequirementMindMapExpansion([domain, categoryA, domain, "unknown:value"]),
    [domain, categoryA],
  );
  assert.deepEqual(normalizeRequirementMindMapExpansion(null), []);
});

test("only visible expanded paths request lazy catalog branches", () => {
  const domain = requirementMindMapBranchKey("domain", ["教育"]);
  const categoryA = requirementMindMapBranchKey("category-a", ["教育", "智慧教室"]);
  const categoryB = requirementMindMapBranchKey("category-b", ["教育", "智慧教室", "控制终端"]);
  const collapsedDomainCategory = requirementMindMapBranchKey("category-a", ["医疗", "影像"]);

  assert.deepEqual(expandedCatalogBranches([
    domain,
    categoryA,
    categoryB,
    collapsedDomainCategory,
  ]), {
    categoryA: [{ productDomain: "教育", categoryA: "智慧教室" }],
    categoryB: [{ productDomain: "教育", categoryA: "智慧教室", categoryB: "控制终端" }],
  });
});

test("archive directory scopes expand ancestors but keep the selected level collapsed", () => {
  const domain = requirementMindMapBranchKey("domain", ["教育"]);
  const categoryA = requirementMindMapBranchKey("category-a", ["教育", "智慧教室"]);
  const categoryB = requirementMindMapBranchKey("category-b", ["教育", "智慧教室", "控制终端"]);

  assert.deepEqual(requirementMindMapArchiveScopeAncestorIds({ source: "archive" }), []);
  assert.deepEqual(requirementMindMapArchiveScopeAncestorIds({
    source: "archive",
    domain: "教育",
  }), []);
  assert.deepEqual(requirementMindMapArchiveScopeAncestorIds({
    source: "archive",
    domain: "教育",
    categoryA: "智慧教室",
  }), [domain]);
  assert.deepEqual(requirementMindMapArchiveScopeAncestorIds({
    source: "archive",
    domain: "教育",
    categoryA: "智慧教室",
    categoryB: "控制终端",
  }), [domain, categoryA]);
  assert.deepEqual(requirementMindMapArchiveScopeAncestorIds({
    source: "archive",
    domain: "教育",
    categoryA: "智慧教室",
    categoryB: "控制终端",
    productId: 18,
  }), [domain, categoryA, categoryB]);
  assert.deepEqual(requirementMindMapArchiveScopeAncestorIds({
    source: "custom",
    domain: "教育",
    categoryA: "智慧教室",
  }), []);
});

test("custom directory scopes expand arbitrary ancestors without expanding the selected node", () => {
  const nodes = [
    { id: 10, parentId: null, kind: "domain" },
    { id: 11, parentId: 10, kind: "directory" },
    { id: 12, parentId: 11, kind: "directory" },
    { id: 13, parentId: 12, kind: "product" },
  ];

  assert.deepEqual(requirementMindMapCustomScopeAncestorIds(nodes), []);
  assert.deepEqual(requirementMindMapCustomScopeAncestorIds(nodes, 10), []);
  assert.deepEqual(requirementMindMapCustomScopeAncestorIds(nodes, 11), ["custom:10"]);
  assert.deepEqual(
    requirementMindMapCustomScopeAncestorIds(nodes, 12),
    ["custom:10", "custom:11"],
  );
  assert.deepEqual(
    requirementMindMapCustomScopeAncestorIds(nodes, 13),
    ["custom:10", "custom:11", "custom:12"],
  );
  assert.deepEqual(requirementMindMapCustomScopeAncestorIds(nodes, 999), []);
});

test("automatic filter expansion can be collapsed and expanded without losing manual expansion", () => {
  const domain = requirementMindMapBranchKey("domain", ["教育"]);
  const categoryA = requirementMindMapBranchKey("category-a", ["教育", "智慧教室"]);
  const product = requirementMindMapBranchKey("product", ["教育", "智慧教室", "控制终端", "中控主机"]);
  const automatic = new Set([domain, categoryA, product]);
  const manual = new Set([domain]);

  assert.deepEqual(
    resolveRequirementMindMapExpandedIds(manual, automatic, new Set()),
    [domain, categoryA, product],
  );

  const collapsed = toggleRequirementMindMapExpandedId(
    categoryA,
    manual,
    automatic,
    new Set(),
  );
  assert.deepEqual(
    resolveRequirementMindMapExpandedIds(
      collapsed.manualExpandedIds,
      automatic,
      collapsed.collapsedAutomaticIds,
    ),
    [domain, product],
  );

  const reopened = toggleRequirementMindMapExpandedId(
    categoryA,
    collapsed.manualExpandedIds,
    automatic,
    collapsed.collapsedAutomaticIds,
  );
  assert.deepEqual(
    resolveRequirementMindMapExpandedIds(
      reopened.manualExpandedIds,
      automatic,
      reopened.collapsedAutomaticIds,
    ),
    [domain, categoryA, product],
  );

  assert.deepEqual(
    resolveRequirementMindMapExpandedIds(
      collapsed.manualExpandedIds,
      new Set(),
      collapsed.collapsedAutomaticIds,
    ),
    [domain],
  );
});
