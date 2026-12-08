import assert from "node:assert/strict";
import test from "node:test";
import {
  REQUIREMENT_LANE_VIEWS, buildRequirementLaneSections, loadRequirementLaneGroupingState,
  normalizeRequirementLaneGroupingState, requirementLaneGroupingOptions, requirementLaneGroupingStorageKey,
  requirementLaneSectionDomId, requirementLaneSectionKey, saveRequirementLaneGroupingState,
} from "./requirement-lane-grouping.js";

const context = {
  priorities: ["P0", "P1", "P2", "P3"], types: ["优化", "修复"], stages: ["待审核", "未排期", "待讨论", "排期中", "已完成"],
  taxonomy: [{ productDomain: "设备", categoryA: "控制", categoryB: "系列A" }, { productDomain: "设备", categoryA: "控制", categoryB: "系列B" }],
  customTrees: [{ id: 7, name: "软件树", nodes: [{ id: 71, name: "系列A", parentId: null }, { id: 72, name: "子产品", parentId: 71 }] }],
};
const items = [
  { id: 1, priority: "P2", requirementType: "修复", stage: "已完成", targetMonth: "2020-01", productDomain: "设备", productCategoryA: "控制", productCategoryB: "系列B" },
  { id: 2, priority: "P0", requirementType: "优化", stage: "待讨论", targetMonth: "2030-02", productDomain: "设备", productCategoryA: "控制", productCategoryB: "系列A" },
  { id: 3, priority: "P5", requirementType: "历史类型", stage: "历史阶段", targetMonth: "", productSource: "custom", customTreeId: 7, customScopeNodeId: 72 },
  { id: 4, priority: "", requirementType: "", stage: "", targetMonth: "invalid" },
];
const ids = (groups) => groups.flatMap((group) => group.items.map((item) => item.id));
const store = () => {
  const values = new Map();
  return { values, localStorage: { getItem: (key) => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) } };
};

test("all five lane dimensions exclude themselves for both requirement kinds", () => {
  for (const kind of ["hardware", "software"]) for (const view of REQUIREMENT_LANE_VIEWS) {
    const choices = requirementLaneGroupingOptions(view, kind);
    assert.equal(choices.length, 5);
    assert.equal(choices[0].value, "none");
    assert(!choices.some((choice) => choice.value === view));
  }
  for (const view of ["product", "partition", "archive", "custom", "unknown"]) assert.deepEqual(requirementLaneGroupingOptions(view), []);
});

test("every grouping partitions the lane without dropping, duplicating or modifying records", () => {
  const original = structuredClone(items);
  for (const strategy of ["none", ...REQUIREMENT_LANE_VIEWS]) {
    const groups = buildRequirementLaneSections(items, strategy, context);
    assert.deepEqual(ids(groups).sort(), [1, 2, 3, 4]);
    if (strategy !== "none") {
      assert(groups.every((group) => group.items.length > 0 && group.collapsible));
      assert.deepEqual(buildRequirementLaneSections([], strategy, context), []);
    } else assert.equal(groups[0].items, items);
  }
  assert.deepEqual(items, original);
});

test("known dimensions follow business order and retain unknowns in one trailing group", () => {
  for (const [strategy, labels] of [["priority", ["P0", "P2", "其他／未指定"]], ["type", ["优化", "修复", "其他／未指定"]], ["stage", ["待讨论", "已完成", "其他／未指定"]]]) {
    const groups = buildRequirementLaneSections(items, strategy, context);
    assert.deepEqual(groups.map((group) => group.label), labels);
    assert(groups.at(-1).items.some((item) => item.id === 4));
  }
});

test("month sections keep completed historical and future records, with unplanned first", () => {
  const groups = buildRequirementLaneSections(items, "month", context);
  assert.deepEqual(groups.map((group) => group.label), ["待规划", "2020年01月", "2030年02月", "其他／未指定"]);
  assert.deepEqual(ids(groups), [3, 1, 2, 4]);
});

test("series respect catalog order, complete paths and custom tree identity, keeping historical and unassigned records", () => {
  const sample = [...items,
    { id: 5, productDomain: "家具", productCategoryA: "控制", productCategoryB: "系列A" },
    { id: 6, productSource: "custom", customTreeId: 8, customScopeNodeId: 71, productPath: [{ id: 71, name: "系列A" }] },
    { id: 7, productDomain: "旧设备", productCategoryA: "旧分类", productCategoryB: "旧系列" },
    { id: 8, productSource: "custom", customTreeId: 9 },
  ];
  const groups = buildRequirementLaneSections(sample, "self-made", context);
  assert.deepEqual(ids(groups).sort(), [1, 2, 3, 4, 5, 6, 7, 8]);
  assert.deepEqual(groups.slice(0, 3).map((group) => group.label), ["设备 / 控制 / 系列A", "系列B", "软件树 / 系列A"]);
  assert(groups.some((group) => group.label === "家具 / 控制 / 系列A"));
  assert(groups.some((group) => group.label === "历史产品树 8 / 系列A"));
  assert(groups.some((group) => group.label === "旧系列"));
  assert.deepEqual(groups.find((group) => group.label === "未指定产品系列").items.map((item) => item.id), [4, 8]);
});

test("corrupt and cyclic product paths fall back without losing a requirement", () => {
  const corrupt = { customTrees: [{ id: 7, nodes: [{ id: 1, parentId: 2 }, { id: 2, parentId: 1 }] }] };
  const groups = buildRequirementLaneSections([{ id: 1, productSource: "custom", customTreeId: 7, customScopeNodeId: 1, productPath: null }], "self-made", corrupt);
  assert.deepEqual(ids(groups), [1]);
  assert.equal(groups[0].label, "未指定产品系列");
});

test("new preferences persist per kind and lane, with expansion isolated by strategy", () => {
  const browser = store();
  const state = normalizeRequirementLaneGroupingState(null);
  assert(Object.values(state.strategies).every((value) => value === "none"));
  state.strategies.month = "type";
  state.strategies.type = "priority";
  state.expanded[requirementLaneSectionKey("month", "type", "2026-11", "优化")] = true;
  assert(saveRequirementLaneGroupingState("hardware", state, browser));
  assert.deepEqual(loadRequirementLaneGroupingState("hardware", browser), state);
  assert.deepEqual(loadRequirementLaneGroupingState("software", browser), normalizeRequirementLaneGroupingState(null));
  assert.notEqual(requirementLaneSectionKey("month", "type", "same", "same"), requirementLaneSectionKey("month", "stage", "same", "same"));
  assert.notEqual(requirementLaneSectionDomId("hardware", "month", "type", "same", "same"), requirementLaneSectionDomId("software", "month", "type", "same", "same"));
});

test("legacy enabled settings migrate to type except on the type lane, retaining applicable expansion", () => {
  for (const [kind, legacyKind] of [["hardware", "requirement"], ["software", "software-defect"]]) {
    const browser = store();
    browser.values.set(`mj-dev-management.${legacyKind}-lane-folding.v1`, JSON.stringify({ enabled: true, expanded: {
      '["priority","P1","修复"]': true, '["type","修复","修复"]': true, bad: true,
    } }));
    const state = loadRequirementLaneGroupingState(kind, browser);
    assert.equal(state.strategies.type, "none");
    REQUIREMENT_LANE_VIEWS.filter((view) => view !== "type").forEach((view) => assert.equal(state.strategies[view], "type"));
    assert.deepEqual(Object.keys(state.expanded), [requirementLaneSectionKey("priority", "type", "P1", "修复")]);
    assert(saveRequirementLaneGroupingState(kind, state, browser));
    browser.values.set(`mj-dev-management.${legacyKind}-lane-folding.v1`, '{"enabled":false}');
    assert.deepEqual(loadRequirementLaneGroupingState(kind, browser), state, "v2 takes precedence after migration");
  }
});

test("disabled legacy, invalid strategy, damaged data and unavailable storage are safe", () => {
  const browser = store();
  browser.values.set("mj-dev-management.requirement-lane-folding.v1", '{"enabled":false}');
  assert.deepEqual(loadRequirementLaneGroupingState("hardware", browser), normalizeRequirementLaneGroupingState(null));
  browser.values.set("mj-dev-management.requirement-lane-folding.v1", JSON.stringify({ enabled: false, expanded: { '["month","2026-11","优化"]': true } }));
  const disabled = loadRequirementLaneGroupingState("hardware", browser);
  assert(Object.values(disabled.strategies).every((strategy) => strategy === "none"));
  assert.equal(disabled.expanded[requirementLaneSectionKey("month", "type", "2026-11", "优化")], true);
  browser.values.set(requirementLaneGroupingStorageKey("hardware"), "{bad-json");
  assert.deepEqual(loadRequirementLaneGroupingState("hardware", browser), normalizeRequirementLaneGroupingState(null));
  const normalized = normalizeRequirementLaneGroupingState({ strategies: { month: "month", type: "bad", priority: "stage" }, expanded: { bad: true } });
  assert.equal(normalized.strategies.month, "none");
  assert.equal(normalized.strategies.type, "none");
  assert.equal(normalized.strategies.priority, "stage");
  const blocked = {};
  Object.defineProperty(blocked, "localStorage", { get() { throw new Error("blocked"); } });
  assert.deepEqual(loadRequirementLaneGroupingState("hardware", blocked), normalizeRequirementLaneGroupingState(null));
  assert.equal(saveRequirementLaneGroupingState("hardware", normalized, blocked), false);
  assert.equal(saveRequirementLaneGroupingState("hardware", normalized, {}), false);
});
