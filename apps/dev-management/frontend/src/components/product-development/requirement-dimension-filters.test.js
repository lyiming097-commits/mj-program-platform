import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { DEFAULT_SOFTWARE_REQUIREMENT_FILTER_STAGES, defaultRequirementFilterStages, matchesRequirementDimensions, normalizeRequirementFilterValues } from "./requirement-dimension-filters.js";

test("default stages use each entity's actual metadata without adding review to software", () => {
  assert.deepEqual(defaultRequirementFilterStages(["待审核", "未排期", "待讨论", "排期中", "开发中", "暂停", "已完成"]), ["待审核", "未排期", "待讨论", "排期中", "开发中"]);
  assert.deepEqual(defaultRequirementFilterStages(["未排期", "待讨论", "排期中", "开发中", "暂停", "已完成"]), ["未排期", "待讨论", "排期中", "开发中"]);
  assert.deepEqual(defaultRequirementFilterStages(["未排期", "排期中", "开发中", "暂停", "已完成"]), ["未排期", "排期中", "开发中"]);
  assert.deepEqual(defaultRequirementFilterStages(["开发中", "排期中", "待讨论", "未排期"]), ["开发中", "排期中", "待讨论", "未排期"], "defaults follow metadata order");
  assert.deepEqual(defaultRequirementFilterStages([]), []);
});

test("both boards connect default stage selection to their own user preference", () => {
  for (const name of ["RequirementsBoard.vue", "SoftwareDefectsBoard.vue"]) {
    const source = readFileSync(new URL(name, import.meta.url), "utf8");
    const argumentsSource = source.match(/useRequirementDimensionFilters\(\{([\s\S]*?)\}\)/)?.[1];
    assert.ok(argumentsSource, `${name} uses the shared filters`);
    assert.match(argumentsSource, /defaultStagesEnabled\s*:/, `${name} respects the saved stage preference`);
  }
});

test("type and stage choices match OR within a field and AND between fields", () => {
  const selections = { types: ["产品优化", "问题修复"], stages: ["未排期", "开发中"] };
  assert.equal(matchesRequirementDimensions("问题修复", "开发中", selections), true);
  assert.equal(matchesRequirementDimensions("产品优化", "未排期", selections), true);
  assert.equal(matchesRequirementDimensions("新产品开发", "开发中", selections), false);
  assert.equal(matchesRequirementDimensions("产品优化", "已完成", selections), false);
  assert.equal(matchesRequirementDimensions("新产品开发", "已完成", { types: [], stages: [] }), true);
  assert.equal(matchesRequirementDimensions("问题修复", "已完成", { ...selections, stages: [] }), true);
  assert.equal(matchesRequirementDimensions("问题修复", "待讨论", { ...selections, stages: ["待讨论"] }), true);
});

test("software explicit defaults include discussion and follow the metadata order", () => {
  const stages = Object.freeze(["未排期", "排期中", "待讨论", "开发中", "暂停", "已完成"]);
  const defaults = DEFAULT_SOFTWARE_REQUIREMENT_FILTER_STAGES;
  assert.deepEqual(defaultRequirementFilterStages(stages, defaults), ["未排期", "排期中", "待讨论", "开发中"]);
  assert.deepEqual(defaultRequirementFilterStages(["开发中", "待讨论", "未排期"], defaults), ["开发中", "待讨论", "未排期"]);
  assert.deepEqual(defaultRequirementFilterStages([], defaults), []);
  assert.deepEqual(defaultRequirementFilterStages(["待审核", ...stages, "已驳回"], defaults), ["未排期", "排期中", "待讨论", "开发中"]);
});

test("metadata normalization removes obsolete and duplicate choices and produces stable signatures", () => {
  const values = ["已完成", "未排期", "已完成", "过期阶段"];
  assert.deepEqual(normalizeRequirementFilterValues(values, ["未排期", "开发中", "已完成"]), ["未排期", "已完成"]);
  assert.deepEqual(normalizeRequirementFilterValues([...values].reverse(), ["未排期", "开发中", "已完成"]), ["未排期", "已完成"]);
  assert.deepEqual(normalizeRequirementFilterValues([], ["未排期"]), []);
  assert.deepEqual(values, ["已完成", "未排期", "已完成", "过期阶段"]);
});

test("one filter state survives viewport changes and late preferences preserve user choices", async () => {
  const { effectScope, nextTick, ref } = await import("vue");
  const { useRequirementDimensionFilters } = await import("./requirement-dimension-filters.js");
  const scope = effectScope();
  const enabled = ref(null), stages = ref(["全部阶段", "待审核", "未排期", "已完成"]);
  const filters = scope.run(() => useRequirementDimensionFilters({ typeOptions: () => ["新增", "优化"], stageOptions: () => stages.value, defaultStagesEnabled: enabled }));
  assert.deepEqual(filters.stageValue.value, []);
  filters.stageValue.value = ["已完成"];
  filters.typeValue.value = ["优化"];
  enabled.value = true;
  await nextTick();
  assert.deepEqual(filters.selections.value, { types: ["优化"], stages: ["已完成"] });
  assert.equal("desktop" in filters, false);
  filters.reset();
  assert.deepEqual(filters.selections.value, { types: [], stages: ["待审核", "未排期"] });
  enabled.value = false;
  await nextTick();
  assert.deepEqual(filters.stageValue.value, []);
  filters.stageValue.value = ["已完成"];
  stages.value = ["全部阶段", "待审核", "未排期"];
  await nextTick();
  assert.deepEqual(filters.stageValue.value, []);
  scope.stop();
});
