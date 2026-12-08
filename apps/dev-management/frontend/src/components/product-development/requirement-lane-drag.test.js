import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  canDragRequirementForView,
  canDropRequirementInLane,
  groupRequirementsByStage,
  groupRequirementsByType,
  horizontalEdgeScrollDelta,
  orderRequirementStageLanes,
  REQUIREMENT_FINE_POINTER_QUERY,
  REQUIREMENT_OTHER_TYPE_LANE,
  requirementLaneMutation,
} from "./requirement-lane-drag.js";
import {
  requirementCardDescription,
  requirementCardProduct,
} from "./requirement-card-content.js";

test("dimension cards normalize optional requirement descriptions", () => {
  assert.equal(requirementCardDescription(), "");
  assert.equal(requirementCardDescription({ description: "" }), "");
  assert.equal(requirementCardDescription({ description: "   \n  " }), "");
  assert.equal(
    requirementCardDescription({ description: "  第一行\n第二行  " }),
    "第一行\n第二行",
  );
});

test("dimension cards format concrete products and directory scopes", () => {
  const catalog = [{
    productArchiveId: 17,
    name: "产品全称",
    abbr: "产品简称",
    model: "MODEL-17",
    isActive: true,
  }];
  assert.equal(requirementCardProduct({
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 17,
    productIsActive: true,
    product: "历史产品名称",
  }, catalog), "产品简称 MODEL-17");
  assert.equal(requirementCardProduct({
    productSource: "custom",
    productScopeLevel: "customProduct",
    customScopeNodeId: 73,
    customProduct: { name: "自定义全称", abbr: "自定义简称", model: "CUSTOM-73" },
  }), "自定义简称 CUSTOM-73");
  assert.equal(requirementCardProduct({
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 18,
    productIsActive: false,
    product: "历史产品全称",
  }), "历史产品全称");
  assert.equal(requirementCardProduct({
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 19,
    productIsActive: true,
    product: "产品十九",
  }, [{ productArchiveId: 19, name: "产品十九", model: "MODEL-19", isActive: true }]), "产品十九 MODEL-19");
  assert.equal(requirementCardProduct({
    productScopeLevel: "categoryB",
    productPath: [{ name: "产品域" }, { name: "产品系列" }, { name: "产品分类" }],
  }), "产品域 / 产品系列 / 产品分类");
  assert.equal(requirementCardProduct({
    productSource: "custom",
    productScopeLevel: "customDirectory",
    productPath: [{ name: "自定义域" }, { name: "一级目录" }],
  }), "自定义域 / 一级目录");
  assert.equal(requirementCardProduct({
    productScopeLevel: "categoryA",
    productDomain: "历史产品域",
    productCategoryA: "历史系列",
  }), "历史产品域 / 历史系列");
  assert.equal(requirementCardProduct({}), "未指定产品归属");
});

test("requirement lane dragging follows view permissions and fine-pointer support", () => {
  assert.equal(REQUIREMENT_FINE_POINTER_QUERY, "(hover: hover) and (pointer: fine)");
  assert.equal(canDragRequirementForView({ view: "priority", finePointer: true, canEdit: true }), true);
  assert.equal(canDragRequirementForView({ view: "priority", finePointer: false, canEdit: true }), false);
  assert.equal(canDragRequirementForView({ view: "type", finePointer: true, canEdit: true }), true);
  assert.equal(canDragRequirementForView({ view: "type", finePointer: true, canEdit: false }), false);
  assert.equal(canDragRequirementForView({ view: "type", finePointer: false, canEdit: true }), false);
  assert.equal(canDragRequirementForView({ view: "month", finePointer: true, canEdit: true }), false);
  assert.equal(canDragRequirementForView({ view: "month", finePointer: true, canManage: true }), true);
  assert.equal(canDragRequirementForView({
    view: "stage", finePointer: true, canManage: true, canReview: true, stage: "未排期",
  }), true);
  assert.equal(canDragRequirementForView({
    view: "stage", finePointer: true, canManage: true, canReview: true, stage: "待审核",
  }), true);
  assert.equal(canDragRequirementForView({
    view: "stage", finePointer: true, canManage: true, canReview: true, stage: "开发中",
  }), false);
  assert.equal(canDragRequirementForView({
    view: "stage", finePointer: true, canManage: true, canReview: false, stage: "排期中",
  }), false);
  assert.equal(canDragRequirementForView({
    view: "stage", finePointer: true, canManage: true, canReview: false, stage: "待审核",
  }), false);
});

test("cross-lane moves include discussion after approval", () => {
  assert.equal(canDropRequirementInLane("priority", "P1", "P1"), false);
  assert.equal(canDropRequirementInLane("priority", "P1", "P2"), true);
  assert.equal(canDropRequirementInLane("month", "1月", "12月"), true);
  assert.equal(canDropRequirementInLane("type", "产品优化", "新产品开发"), true);
  assert.equal(canDropRequirementInLane("type", REQUIREMENT_OTHER_TYPE_LANE, "问题修复"), true);
  assert.equal(canDropRequirementInLane("type", "产品优化", "产品优化"), false);
  assert.equal(canDropRequirementInLane("type", "产品优化", REQUIREMENT_OTHER_TYPE_LANE), false);
  assert.equal(canDropRequirementInLane("stage", "未排期", "排期中"), true);
  assert.equal(canDropRequirementInLane("stage", "排期中", "未排期"), true);
  assert.equal(canDropRequirementInLane("stage", "待审核", "未排期"), true);
  assert.equal(canDropRequirementInLane("stage", "待审核", "排期中"), true);
  assert.equal(canDropRequirementInLane("stage", "未排期", "待审核"), false);
  assert.equal(canDropRequirementInLane("stage", "开发中", "排期中"), false);
  assert.equal(canDropRequirementInLane("stage", "未排期", "开发中"), false);
  for (const origin of ["未排期", "待讨论", "排期中"]) {
    for (const target of ["未排期", "待讨论", "排期中"]) {
      assert.equal(canDropRequirementInLane("stage", origin, target), origin !== target);
    }
  }
  assert.equal(canDropRequirementInLane("stage", "待审核", "待讨论"), false);
  assert.equal(canDragRequirementForView({
    view: "stage", finePointer: true, canManage: true, canReview: true, stage: "待讨论",
  }), true);
});

test("stage grouping keeps pending Mall requirements in the pending review lane", () => {
  const groups = groupRequirementsByStage([
    { id: 1, stage: "待审核", productArchiveId: 10 },
    { id: 2, stage: "未排期", productArchiveId: 10 },
    { id: 3, stage: "待讨论", productArchiveId: 10 },
  ], ["待审核", "未排期", "待讨论", "排期中"]);

  assert.deepEqual(groups.map((group) => [group.key, group.items.map((item) => item.id)]), [
    ["待审核", [1]],
    ["未排期", [2]],
    ["待讨论", [3]],
    ["排期中", []],
  ]);
});

test("stage and type lane totals follow rendered cards instead of the filtered input", async () => {
  const items = [
    { id: 1, stage: "未排期", requirementType: "产品优化", priority: "P0" },
    { id: 2, stage: "已驳回", requirementType: "历史类型", priority: "" },
    { id: 3, stage: "待审核", requirementType: "产品优化", priority: "P1" },
  ];
  const total = (groups) => groups.reduce((sum, group) => sum + group.items.length, 0);
  const stages = ["待审核", "未排期", "排期中"];
  const priorityGroups = ["P0", "P1", "P2", "P3"].map((priority) => ({
    items: items.filter((item) => item.priority === priority),
  }));
  assert.deepEqual(priorityGroups.map((group) => group.items.length), [1, 1, 0, 0]);
  assert.equal(total(priorityGroups), 2);
  assert.deepEqual(groupRequirementsByStage(items, stages).map((group) => group.items.length), [1, 1, 0]);
  assert.equal(total(groupRequirementsByStage(items, stages)), 2);
  assert.equal(total(groupRequirementsByStage([items[1]], stages)), 0);
  assert.equal(total(groupRequirementsByStage([{ ...items[1], stage: "未排期" }], stages)), 1);
  assert.equal(total(groupRequirementsByType(items, ["产品优化"])), 3);
  assert.equal(total(groupRequirementsByType([], ["产品优化"])), 0);

  const board = await readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const countSource = board.match(/const displayedRequirementCount = computed\([\s\S]*?(?=const archiveScopeAncestorExpandedIds)/)?.[0] || "";
  assert.match(countSource, /groupedRequirements\.value\.reduce\(\(count, group\) => count \+ group\.items\.length, 0\)/);
  assert.match(board, /<span>{{ requirementLaneDimensionLabel }} · {{ group\.items\.length }} 条硬件需求<\/span>/);
  assert.match(board, /v-if="!initialLoading && requirementBadgeCount !== null"[\s\S]*?{{ requirementBadgeCount }}/);
  assert.doesNotMatch(countSource, /filteredRequirements\.value\.length/);
});

test("discussion lanes follow unscheduled without changing metadata or other stage order", () => {
  const workflow = { unscheduledStage: "未排期", discussionStage: "待讨论", scheduledStage: "排期中" };
  const hardware = Object.freeze(["待审核", "未排期", "排期中", "待讨论", "开发中", "暂停", "已完成"]);
  const software = Object.freeze(["未排期", "排期中", "待讨论", "开发中", "暂停", "已完成"]);
  const hardwareOrder = orderRequirementStageLanes(hardware, workflow);
  assert.deepEqual(hardwareOrder, ["待审核", "未排期", "待讨论", "排期中", "开发中", "暂停", "已完成"]);
  assert.deepEqual(hardware, ["待审核", "未排期", "排期中", "待讨论", "开发中", "暂停", "已完成"]);
  assert.deepEqual(orderRequirementStageLanes(software, workflow), ["未排期", "待讨论", "排期中", "开发中", "暂停", "已完成"]);
  assert.deepEqual(software, ["未排期", "排期中", "待讨论", "开发中", "暂停", "已完成"]);
  assert.deepEqual(orderRequirementStageLanes(["待讨论", "自定义阶段", "未排期", "排期中", "暂停"], workflow), ["自定义阶段", "未排期", "待讨论", "排期中", "暂停"]);
  assert.deepEqual(orderRequirementStageLanes(["待讨论", "自定义阶段", "排期中", "暂停"], workflow), ["待讨论", "自定义阶段", "排期中", "暂停"]);
  assert.deepEqual(orderRequirementStageLanes(["未排期", "排期中"], workflow), ["未排期", "排期中"]);
  assert.deepEqual(orderRequirementStageLanes(["未排期", "待讨论"], workflow), ["未排期", "待讨论"]);
  assert.deepEqual(orderRequirementStageLanes(hardware), hardware);
  assert.deepEqual(orderRequirementStageLanes(["排期中", "未排期", "待讨论", "开发中"], workflow), ["排期中", "未排期", "待讨论", "开发中"]);
  assert.deepEqual(orderRequirementStageLanes(["discussion", "active", "queue"], { unscheduledStage: "queue", discussionStage: "discussion" }), ["active", "queue", "discussion"]);
  assert.deepEqual(orderRequirementStageLanes([], workflow), []);
  assert.deepEqual(groupRequirementsByStage([{ id: 1, stage: "待讨论" }], hardwareOrder)
    .map((group) => [group.key, group.items.length]), hardwareOrder.map((stage) => [stage, Number(stage === "待讨论")]));
});

test("lane mutations map to narrow fields and canonical requirement stages", () => {
  const workflow = { unscheduledStage: "未排期", discussionStage: "待讨论", scheduledStage: "排期中" };
  assert.deepEqual(requirementLaneMutation("priority", "P0", workflow), {
    kind: "priority", field: "priority", value: "P0",
  });
  assert.deepEqual(requirementLaneMutation("month", "8月", workflow), {
    kind: "month", field: "targetMonth", value: "8月",
  });
  assert.deepEqual(requirementLaneMutation("type", "问题修复", workflow), {
    kind: "type", field: "requirementType", value: "问题修复",
  });
  assert.equal(requirementLaneMutation("type", REQUIREMENT_OTHER_TYPE_LANE, workflow), null);
  assert.deepEqual(requirementLaneMutation("stage", "未排期", workflow), {
    kind: "stage", field: "stage", value: "未排期",
  });
  assert.deepEqual(requirementLaneMutation("stage", "排期中", workflow), {
    kind: "stage", field: "stage", value: "排期中",
  });
  assert.deepEqual(requirementLaneMutation("stage", "待讨论", workflow), {
    kind: "stage", field: "stage", value: "待讨论",
  });
  assert.equal(requirementLaneMutation("stage", "待讨论", {}), null);
  assert.equal(requirementLaneMutation("stage", "开发中", workflow), null);
  assert.equal(requirementLaneMutation("stage", "待审核", workflow), null);
});

test("type grouping keeps standard lanes and appends one historical fallback lane", () => {
  const types = ["产品优化", "新产品开发", "问题修复"];
  const requirements = [
    { id: 1, requirementType: "问题修复" },
    { id: 2, requirementType: "产品优化" },
    { id: 3, requirementType: "历史类型" },
    { id: 4, requirementType: "" },
    { id: 5 },
    { id: 6, requirementType: "问题修复" },
  ];

  const groups = groupRequirementsByType(requirements, types);

  assert.deepEqual(groups.map((group) => group.key), [
    ...types,
    REQUIREMENT_OTHER_TYPE_LANE,
  ]);
  assert.deepEqual(groups.map((group) => group.label), [
    ...types,
    "其他/未指定",
  ]);
  assert.deepEqual(groups.map((group) => group.items.map((item) => item.id)), [
    [2],
    [],
    [1, 6],
    [3, 4, 5],
  ]);

  const emptyGroups = groupRequirementsByType([], types);
  assert.deepEqual(emptyGroups.map((group) => group.key), types);
});

test("month edge scrolling accelerates toward either board edge", () => {
  const bounds = { left: 100, right: 500 };
  assert.ok(horizontalEdgeScrollDelta(101, bounds) < 0);
  assert.equal(horizontalEdgeScrollDelta(300, bounds), 0);
  assert.ok(horizontalEdgeScrollDelta(499, bounds) > 0);
  assert.ok(Math.abs(horizontalEdgeScrollDelta(101, bounds)) > Math.abs(horizontalEdgeScrollDelta(145, bounds)));
});

test("board uses narrow requests, optimistic replacement, rollback, and native drag events", async () => {
  const [board, api] = await Promise.all([
    readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8"),
  ]);

  assert.match(api, /updateRequirementPriority\(id, priority\)[\s\S]*?\{ priority \}/);
  assert.match(api, /updateRequirementMonth\(id, targetMonth\)[\s\S]*?\{ devYear, devMonth \}/);
  assert.match(api, /updateRequirementType\(id, requirementType\)[\s\S]*?\{ requirementType \}/);
  assert.match(api, /transitionRequirement\(id, values\)[\s\S]*?requirements\/\$\{id\}\/transition/);
  assert.doesNotMatch(api, /updateRequirementStatus|reviewRequirement/);
  assert.match(board, /:draggable="canDragRequirementCard\(item\)"/);
  assert.match(board, /@dragstart="startRequirementDrag\(item, \$event\)"/);
  assert.match(board, /@drop="dropRequirementInLane\(group\.key, \$event\)"/);
  assert.match(board, /replaceRequirementInState\(requirementId, \{ \.\.\.original, \[mutation\.field\]: mutation\.value \}\)/);
  assert.match(board, /catch \(error\) \{\s*replaceRequirementInState\(requirementId, original\)/);
  assert.match(board, /mutation\.kind === "type"[\s\S]*?updateRequirementType\(requirementId, mutation\.value\)/);
  assert.match(board, /replaceRequirementInState\(requirementId, item\);\s*expandRequirementLaneItemSection\(view, laneKey, item\);/);
  assert.match(board, /openRequirementCard\(item, \$event\)/);
  assert.match(board, /updateMonthBoardAutoScroll\(event\.clientX\)/);
  assert.match(board, /requestPendingPlanningCompletion\(original, mutation\.value, trigger, missingFields\)/);
  assert.match(board, /error\?\.code === REQUIREMENT_PENDING_FIELDS_ERROR_CODE/);
  assert.match(board, /let item = await save\([\s\S]*?item = await transitionRequirement\(item\.id, \{ stage: requestedStage \}\)/);
  assert.match(board, /title="硬件需求信息尚未完整"[\s\S]*?confirm-text="去补充"/);
  assert.match(board, /useRequirementPagePolling\([\s\S]*?refresh: async[\s\S]*refreshRequirementsOnly\(\)[\s\S]*refreshReadOnlySoftwareRequirements\(\)/);
});

test("type lanes reuse the dimension card and remain visible when filters match nothing", async () => {
  const board = await readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const dimensionCardTemplates = board.match(/<article\s+v-for="item in section\.items"/g) || [];

  assert.equal(dimensionCardTemplates.length, 1);
  assert.match(board, /activeView\.value === "type"[\s\S]*?groupRequirementsByType\(filteredRequirements\.value, requirementTypeOptions\)/);
  assert.match(board, /type: "硬件需求类型"/);
  assert.match(board, /!filteredRequirements\.length && !\[[^\]]*'type'[^\]]*\]\.includes\(activeView\)/);
  assert.match(board, /requirementTypeOptions\.includes\(item\?\.requirementType\)[\s\S]*?REQUIREMENT_OTHER_TYPE_LANE/);
  assert.match(board, /'has-other-type-lane': hasOtherRequirementTypeLane/);
});

test("dimension cards replace catalog metadata with the complete optional description", async () => {
  const board = await readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const dimensionCard = board.match(
    /<article\s+v-for="item in section\.items"[\s\S]*?<\/article>/,
  )?.[0] || "";

  assert.match(dimensionCard, /v-if="requirementCardDescription\(item\)"/);
  assert.match(dimensionCard, /class="mini-requirement-description"/);
  assert.match(dimensionCard, /\{\{ requirementCardDescription\(item\) \}\}/);
  assert.doesNotMatch(dimensionCard, /requirementScopePath\(item\)|item\.productSource|item\.requirementType|item\.targetMonth/);
  assert.match(board, /\.mini-requirement-description \{[^}]*overflow-wrap: anywhere;[^}]*white-space: pre-wrap;/);
  assert.doesNotMatch(board, /\.mini-requirement-description \{[^}]*(?:line-clamp|max-height|text-overflow)/);
});

test("dimension cards replace creator and owner with a wrapping product association", async () => {
  const board = await readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const dimensionCard = board.match(
    /<article\s+v-for="item in section\.items"[\s\S]*?<\/article>/,
  )?.[0] || "";

  assert.match(dimensionCard, /class="mini-requirement-product"[\s\S]*?<b>关联产品：<\/b>[\s\S]*requirementCardProduct\(item, catalogProducts\)/);
  assert.doesNotMatch(dimensionCard, /创建人|负责人|requirementCreator\(item\)|item\.owner/);
  assert.match(board, /\.mini-requirement-product \{[^}]*grid-template-columns: max-content minmax\(0, 1fr\);/);
  assert.match(board, /\.mini-requirement-product span \{[^}]*overflow-wrap: anywhere;[^}]*white-space: normal;/);
  assert.doesNotMatch(board, /\.mini-requirement-(?:people|person|person-value)/);
});

test("new requirements default to the selectable unplanned month", async () => {
  const [board, canvas, api, fields, validation] = await Promise.all([
    readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("./RequirementMindMapCanvas.vue", import.meta.url), "utf8"),
    readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8"),
    readFile(new URL("./RequirementCreateFields.vue", import.meta.url), "utf8"),
    readFile(new URL("./requirement-create.js", import.meta.url), "utf8"),
  ]);
  const modal = board.match(/<section class="product-new-modal" role="dialog"[\s\S]*?<footer class="product-modal-foot">/)?.[0] || "";

  assert.match(board, /targetMonth: UNPLANNED_DEVELOPMENT_PERIOD/);
  assert.match(board, /requirementCreateErrors\(newDraft/);
  assert.match(validation, /isSelectableRequirementDevelopmentPeriod\(draft\.targetMonth, currentPeriod\)/);
  assert.match(fields, /执行月份 <em>\*<\/em>/);
  assert.match(fields, /aria-label="选择执行月份（必填）"/);
  assert.doesNotMatch(modal, /<section v-if="canManageRequirements" class="product-edit-card">\s*<header[^>]*><h3>执行安排/);

  assert.doesNotMatch(board, /item\.targetMonth \|\| "未排期"/);
  assert.doesNotMatch(canvas, /targetMonth \|\| "未排期"/);
  assert.match(api, /targetMonth: developmentPeriodFromParts\(item\.devYear, item\.devMonth\)/);
  assert.doesNotMatch(api, /monthOf\(item\.targetDate\)/);
});
