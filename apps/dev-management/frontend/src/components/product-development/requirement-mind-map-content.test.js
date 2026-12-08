import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import {
  REQUIREMENT_MIND_MAP_CONTENT_OPTIONS, matchesRequirementMindMapContent,
  projectRequirementMindMapContent, readRequirementMindMapContent,
} from "./requirement-mind-map-content.js";

test("content defaults and URL restoration accept only the four known modes", () => {
  assert.deepEqual(REQUIREMENT_MIND_MAP_CONTENT_OPTIONS.map((option) => option.label), ["全部信息", "只看建议", "只看需求", "只看留言"]);
  assert.equal(readRequirementMindMapContent(), "all");
  assert.equal(readRequirementMindMapContent("?mindMapContent=comment&unrelated=1"), "comment");
  assert.equal(readRequirementMindMapContent("?mindMapContent=unknown"), "all");
  const pending = { originApp: "maijie-mall", stage: "待审核" };
  assert.equal(matchesRequirementMindMapContent(pending, "proposal", "待审核"), true);
  assert.equal(matchesRequirementMindMapContent({ ...pending, stage: "未排期" }, "proposal", "待审核"), false);
  assert.equal(matchesRequirementMindMapContent({ stage: "待审核" }, "requirement", "待审核"), true);
  assert.equal(matchesRequirementMindMapContent(pending, "comment", "待审核"), false);
  const software = { recordKind: "software" };
  assert.equal(matchesRequirementMindMapContent(software, "proposal", "待审核"), false);
  assert.equal(matchesRequirementMindMapContent(software, "requirement", "待审核"), true);
});

test("archive and custom projections retain every catalog node without mutation or comment nodes", () => {
  for (const source of ["archive", "custom"]) {
    const items = [
      { id: 1, originApp: "maijie-mall", stage: "待审核" },
      { id: 2, originApp: "maijie-mall", stage: "排期中" },
      { id: 3, stage: "待审核" },
      { id: 4, recordKind: "software", isReadOnlySoftwareRequirement: true },
    ];
    const requirements = items.map((item) => ({ id: `requirement:${item.id}`, kind: "requirement", item, children: [] }));
    const product = { id: `${source}:1`, kind: "product", productCount: 1, catalogChildren: [], requirementChildren: requirements, children: requirements };
    const empty = { id: `${source}:2`, kind: "product", productCount: 1, catalogChildren: [], requirementChildren: [], children: [] };
    const tree = { id: "root", productCount: 2, catalogChildren: [product, empty], children: [product, empty] };
    const snapshot = structuredClone(tree);
    for (const [mode, ids, counts] of [
      ["all", [1, 2, 3, 4], [1, 2, 1]],
      ["proposal", [1], [1, 0, 0]],
      ["requirement", [2, 3, 4], [0, 2, 1]],
      ["comment", [], [0, 0, 0]],
    ]) {
      const result = projectRequirementMindMapContent(tree, mode, "待审核");
      assert.deepEqual(result.catalogChildren.map((node) => node.id), [product.id, empty.id]);
      assert.deepEqual(result.catalogChildren[0].requirementChildren.map((node) => node.item.id), ids);
      assert.deepEqual([result.proposalCount, result.requirementCount, result.softwareRequirementCount], counts);
      assert.equal(result.productCount, 2);
    }
    assert.deepEqual(tree, snapshot);
  }
});

test("desktop-only selector, scope and URL wiring preserve other views and full comment state", () => {
  const board = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const api = readFileSync(new URL("../../api/dev-management.js", import.meta.url), "utf8");
  const popover = readFileSync(new URL("./ProductCommentPopover.vue", import.meta.url), "utf8");
  assert.match(board, /activeView\.value === "product"/);
  assert.match(board, /data-ai-action="requirement.mind-map.filter-content"[\s\S]*<label class="product-search-field">/);
  assert.match(board, /searchParams\.set\("mindMapContent", mindMapContent\.value\)/);
  assert.match(board, /function resetFilters[\s\S]*if \(mindMapContentEnabled\.value\) mindMapContent\.value = "all"/);
  assert.match(api, /matchedCount:.*item\.matchedCount \?\? item\.count/);
  assert.match(api, /commentCount:.*data\?\.commentCount \?\? data\?\.total/);
  assert.match(popover, /response\.commentCount \?\? response\.total/);
  assert.match(popover, /search: requestedSearch/);
  assert.match(popover, /requirement.product-comments.view-all/);
  assert.match(popover, /\.product-comment-popover\.has-content-filter \{ z-index: var\(--dev-management-layer-page-popover, 80\)/);
});
